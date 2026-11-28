# Hydra harness smoke (docs/research/hydra-20261029, H2-0): arm P = Bonsai (lease build) behind tools\hydra_proxy.py
# (dormant VL head); arm V = Bonsai's own vision (product launcher + projector on the CPU, the product default).
# Both: tools\hydra_ask.py on each test screenshot, without and with a 30k-token context in front.
# powershell -NoProfile -File tools\hydra_smoke.ps1 [-Arms P,V] [-Fillers 0,30000]
# arm Q (H2-0b): as P, with the proxy's question-aware reading (--read question)
param([string]$Arms = 'P,V', [string]$Fillers = '0,30000', [string]$Tag = 'H2-0', [string]$Screens = 'pytest_fail,ts_error')
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$R = 'C:\Users\owner\Projects\bonsai-lease-root'
$O = "$G\docs\research\hydra-20261029\data\$Tag"
$Key = "$R\artifacts\api_key.txt"
$env:PYTHONIOENCODING = 'utf-8'
New-Item -ItemType Directory -Force $O | Out-Null

function Say($m) { $l = "{0} {1}" -f (Get-Date -Format HH:mm), $m; Write-Output $l; Add-Content "$O\smoke.log" $l }
function Stop-Tree($procId) {
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$procId" | ForEach-Object { Stop-Tree $_.ProcessId }
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
}
function Wait-Health($url, $sec) {
    for ($i = 0; $i -lt $sec; $i += 5) {
        try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "$url/health").Content -match '"ok"') { return $true } } catch {}
        Start-Sleep 5
    }
    return $false
}
function Py($out, [string[]]$a) {  # not -Wait (it waits for child processes too)
    $p = Start-Process python -ArgumentList $a -NoNewWindow -PassThru -RedirectStandardOutput $out -RedirectStandardError "$out.err"
    $p.WaitForExit()
    return $p.ExitCode
}

while (Get-Process llama-server -ErrorAction SilentlyContinue) { Start-Sleep 30 }
Say "rig free; idle VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) MiB"
& python "$G\tools\make_screens.py" | ForEach-Object { Say $_ }
& python "$G\tools\make_screens_hard.py" | ForEach-Object { Say $_ }

foreach ($arm in $Arms.Split(',')) {
    if ($arm -ne 'V') { $env:GGML_CUDA_KV_TIER_LEASE = '1'; $env:GGML_CUDA_KV_TIER_DEMOTE_FRAC = '0.25' }
    else { $env:BONSAI_MMPROJ = 'Ternary-Bonsai-2-27B-mmproj-Q8_0.gguf' }
    $L = Start-Process powershell -PassThru -WindowStyle Hidden -WorkingDirectory $R `
        -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$R\start-server.ps1" `
        -RedirectStandardOutput "$O\$arm.launcher.log" -RedirectStandardError "$O\$arm.launcher.log.err"
    Remove-Item Env:\GGML_CUDA_KV_TIER_LEASE, Env:\GGML_CUDA_KV_TIER_DEMOTE_FRAC, Env:\BONSAI_MMPROJ -ErrorAction SilentlyContinue
    if (-not (Wait-Health 'http://127.0.0.1:18080' 900)) { Say "$arm bonsai never healthy" }
    $P = $null
    $base = 'http://127.0.0.1:8080'
    $ka = @('--key-file', $Key)
    if ($arm -ne 'V') {
        # P = full reading, head thinking on (run 1); F = full, thinking off; Q = question, off; T = question, on
        $rd = $(if ($arm -in 'Q', 'T') { 'question' } else { 'full' })
        $th = $(if ($arm -in 'P', 'T') { 'on' } else { 'off' })
        $P = Start-Process python -PassThru -WindowStyle Hidden -RedirectStandardOutput "$O\proxy-$arm.out" -RedirectStandardError "$O\proxy-$arm.err" `
            -ArgumentList "$G\tools\hydra_proxy.py", '--key-file', $Key, '--port', '8090', '--log', "$O\proxy-$arm.jsonl", '--read', $rd, '--head-think', $th
        Start-Sleep 3
        $base = 'http://127.0.0.1:8090'
        $ka = @()
    }
    Say "$arm up (VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) MiB)"
    foreach ($f in $Fillers.Split(',')) {
        foreach ($s in $Screens.Split(',')) {
            $x = Py "$O\$arm-$s-f$f.jsonl" (@("$G\tools\hydra_ask.py", '--base', $base, '--screen', $s, '--filler-tokens', $f) + $ka)
            Say "$arm $s filler $f exit $x : $((Get-Content "$O\$arm-$s-f$f.jsonl") -join ' | ')"
        }
    }
    if ($P) { Stop-Process -Id $P.Id -Force -ErrorAction SilentlyContinue }
    Stop-Tree $L.Id
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -like "*$R*" -and $_.ProcessId -ne $PID } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep 8
    if (Get-Process llama-server -ErrorAction SilentlyContinue) { Say 'a llama-server is still running: stop'; exit 1 }
}
Say '== done'
