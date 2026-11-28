# L on the rig (docs/research/hydra-20261029): the VRAM lease in the Bonsai engine (branch lease/vram-lease).
# L1 + L2: one Bonsai server, tools\lease_l1.py. L3: per depth, arm A (no lease cycle) and arm L (lease + lean VL head +
# image + head stopped + return), each on a fresh Bonsai: decode before, in the middle (L: while leased), after.
# Same lease build and env in every arm. One GPU job at a time; every process stopped by its PID.
# powershell -NoProfile -File tools\lease_rig.ps1 [-Parts L1,L3] [-Depths 32000,64000,128000] [-Frac 0.25]
param([string]$Parts = 'L1,L3', [string]$Depths = '32000,64000,128000', [string]$Frac = '0.25', [string]$Tag = 'L')
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$R = 'C:\Users\owner\Projects\bonsai-lease-root'
$BS = 'C:\Users\owner\Projects\bonsai-2-27b-serve'
$O = "$G\docs\research\hydra-20261029\data\$Tag"
$Key = "$R\artifacts\api_key.txt"
$env:PYTHONIOENCODING = 'utf-8'
New-Item -ItemType Directory -Force $O | Out-Null

function Say($m) { $l = "{0} {1}" -f (Get-Date -Format HH:mm), $m; Write-Output $l; Add-Content "$O\lease.log" $l }
function Stop-Tree($procId) {
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$procId" | ForEach-Object { Stop-Tree $_.ProcessId }
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
}
function Stop-Bonsai($L) {
    Stop-Tree $L.Id
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -like "*$R*" -and $_.ProcessId -ne $PID } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep 8
}
function Wait-Health($url, $sec) {
    for ($i = 0; $i -lt $sec; $i += 5) {
        try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "$url/health").Content -match '"ok"') { return $true } } catch {}
        Start-Sleep 5
    }
    return $false
}
function Start-Bonsai($log) {
    $env:GGML_CUDA_KV_TIER_LEASE = '1'
    $env:GGML_CUDA_KV_TIER_DEMOTE_FRAC = $Frac
    # L3 repeats the same prompts three times per server: lookup drafting would learn them (80 -> 147 -> 169 tok/s in
    # run 2's arm A), so it is off in L3 (both arms)
    if ($script:inL3) { $env:BONSAI_LOOKUP = '0' } else { Remove-Item Env:\BONSAI_LOOKUP -ErrorAction SilentlyContinue }
    $L = Start-Process powershell -PassThru -WindowStyle Hidden -WorkingDirectory $R `
        -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$R\start-server.ps1" `
        -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    Remove-Item Env:\GGML_CUDA_KV_TIER_LEASE, Env:\GGML_CUDA_KV_TIER_DEMOTE_FRAC
    if (-not (Wait-Health 'http://127.0.0.1:18080' 900)) { Say "bonsai never healthy ($log)" }
    return $L
}
function Py($out, [string[]]$a) {
    # not -Wait: it also waits for the child processes (lease_cycle.py up leaves the head server running)
    $p = Start-Process python -ArgumentList $a -NoNewWindow -PassThru -RedirectStandardOutput $out -RedirectStandardError "$out.err"
    $p.WaitForExit()
    return $p.ExitCode
}
function Tps($tag) {
    $f = "$O\$tag.tps.txt"
    Py $f @("$BS\bench\quick_tps.py", '--base', 'http://127.0.0.1:8080', '--key-file', $Key, '--depth', $script:d) | Out-Null
    Say "$tag : $((Get-Content $f -Tail 1))"
}

while (Get-Process llama-server -ErrorAction SilentlyContinue) { Start-Sleep 30 }
Say "rig free; idle VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) MiB; frac $Frac"

if ($Parts -match 'L1') {
    $L = Start-Bonsai "$O\L1.launcher.log"
    Say "L1 bonsai up"
    $x = Py "$O\L1.jsonl" @("$G\tools\lease_l1.py", '--bonsai', 'http://127.0.0.1:18080', '--key-file', $Key, '--tokens', '60000',
                            '--src', 'C:\Users\owner\Projects\wt-lease\tools\server\server-context.cpp')
    Say "L1 exit $x : $((Get-Content "$O\L1.jsonl" -Tail 1))"
    Stop-Bonsai $L
}

if ($Parts -match 'L3') {
    $script:inL3 = $true
    foreach ($dd in $Depths.Split(',')) {
        $script:d = $dd
        foreach ($arm in 'A', 'L') {
            $tag = "L3-$arm-d$dd"
            $L = Start-Bonsai "$O\$tag.launcher.log"
            Say "$tag bonsai up"
            Tps "$tag-1"
            if ($arm -eq 'L') {
                Py "$O\$tag.up.json" @("$G\tools\lease_cycle.py", 'up', '--key-file', $Key, '--out', "$O\$tag") | Out-Null
                Say "$tag up : $((Get-Content "$O\$tag.up.json") -join ' ')"
            }
            Tps "$tag-2"
            if ($arm -eq 'L') {
                Py "$O\$tag.down.json" @("$G\tools\lease_cycle.py", 'down', '--key-file', $Key, '--out', "$O\$tag") | Out-Null
                Say "$tag down : $((Get-Content "$O\$tag.down.json") -join ' ')"
            }
            Tps "$tag-3"
            Stop-Bonsai $L
            if (Get-Process llama-server -ErrorAction SilentlyContinue) { Say 'a llama-server is still running: stop'; exit 1 }
        }
    }
}
Say '== done'
