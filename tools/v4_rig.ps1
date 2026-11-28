# V4 on the rig (docs/research/specialist-20261028, V4): Bonsai 27B product launcher with its vision projector, then
# LFM3-VL-2B Q4 with one slot, on the same items. One GPU job at a time; every process stopped by its PID.
# powershell -NoProfile -File tools\v4_rig.ps1 [-Shard 0/6] [-WaitFor <log that must contain "== done">]
param([string]$Shard = '0/6', [string]$WaitFor = '', [string]$VlPort = '18092')
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$BS = 'C:\Users\owner\Projects\bonsai-2-27b-serve'
$O = "$G\docs\research\specialist-20261028\data"
$Tag = $Shard -replace '/', 'of'
$Bench = 'chartqa,ocrbench,countbench,rwqa'
$env:PYTHONIOENCODING = 'utf-8'

function Say($m) { Write-Output ("{0} {1}" -f (Get-Date -Format HH:mm), $m) }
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
function Bench($base, $out, $extra) {  # own process and log files: stderr never stops this script
    $a = @("$G\tools\vl_bench.py", '--base', $base, '--data', "$G\data\evals", '--out', $out, '--bench', $Bench,
           '--np', '1', '--shard', $Shard) + $extra
    $p = Start-Process python -ArgumentList $a -NoNewWindow -Wait -PassThru `
        -RedirectStandardOutput "$out\bench.log" -RedirectStandardError "$out\bench.err.log"
    Say "bench $out exit $($p.ExitCode)"
}

if ($WaitFor) {
    while (-not (Select-String -Path $WaitFor -Pattern '== done' -Quiet -ErrorAction SilentlyContinue)) { Start-Sleep 60 }
    Start-Sleep 20
    Say "rig free ($WaitFor done)"
}

# 1. Bonsai 27B, product launcher as shipped, plus the projector. The layer on :8080 wants the local API key.
$env:BONSAI_MMPROJ = 'Ternary-Bonsai-2-27B-mmproj-Q8_0.gguf'
$bOut = "$O\V4-bonsai-$Tag"
New-Item -ItemType Directory -Force $bOut | Out-Null
$L = Start-Process powershell -PassThru -WindowStyle Hidden -WorkingDirectory $BS `
    -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$BS\start-server.ps1" `
    -RedirectStandardOutput "$bOut\launcher.log" -RedirectStandardError "$bOut\launcher.err.log"
Say "bonsai launcher pid $($L.Id)"
if (Wait-Health 'http://127.0.0.1:18080' 900) {
    Say 'bonsai up'
    Bench 'http://127.0.0.1:8080' $bOut @('--sampling', 'server', '--api-key-file', "$BS\artifacts\api_key.txt")
} else { Say 'bonsai never healthy' }
Stop-Tree $L.Id
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -like "*$BS*" -and $_.ProcessId -ne $PID } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 10
Remove-Item Env:\BONSAI_MMPROJ

# 2. LFM3-VL-2B Q4_K_M, one slot, Liquid sampling (the speed side on the same card)
$vOut = "$O\V4-vl-rig-$Tag"
New-Item -ItemType Directory -Force $vOut | Out-Null
$S = Start-Process "C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe" -PassThru -WindowStyle Hidden `
    -ArgumentList '-m', "$G\models\LFM3-VL-2B-Q4_K_M.gguf", '--mmproj', "$G\models\mmproj-LFM3-VL-2B-Q8_0.gguf", '--port', $VlPort,
    '-c', '20480', '-np', '1', '-ngl', '99', '-fit', 'off', '-lm', 'none', '--temp', '0.1', '--top-k', '50', '--top-p', '1.0',
    '--min-p', '0', '--repeat-penalty', '1.1' -RedirectStandardOutput "$vOut\server.out.log" -RedirectStandardError "$vOut\server.log"
if (Wait-Health "http://127.0.0.1:$VlPort" 300) {
    Say 'vl up'
    Bench "http://127.0.0.1:$VlPort" $vOut @()
} else { Say 'vl never healthy' }
Stop-Tree $S.Id
Say '== done'
