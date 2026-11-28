# M on the rig (docs/research/hydra-20261029): the Bonsai product launcher as shipped, then Marionette's driver-eval
# ladder through tools\marionette_eval.py (Marionette's venv). One GPU job at a time; every process stopped by its PID.
# powershell -NoProfile -File tools\m_rig.ps1 [-Tag M1] [-Stages v2,s4]
param([string]$Tag = 'M1', [string]$Stages = 'v2,s4', [switch]$NoInterpreter)
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$BS = 'C:\Users\owner\Projects\bonsai-2-27b-serve'
$O = "$G\docs\research\hydra-20261029\data\$Tag"
$env:PYTHONIOENCODING = 'utf-8'
New-Item -ItemType Directory -Force $O | Out-Null
function Say($m) { $l = "{0} {1}" -f (Get-Date -Format HH:mm), $m; Write-Output $l; Add-Content "$O\m.log" $l }
function Stop-Tree($procId) {
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$procId" | ForEach-Object { Stop-Tree $_.ProcessId }
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
}
while (Get-Process llama-server -ErrorAction SilentlyContinue) { Start-Sleep 30 }
$L = Start-Process powershell -PassThru -WindowStyle Hidden -WorkingDirectory $BS `
    -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$BS\start-server.ps1" `
    -RedirectStandardOutput "$O\launcher.log" -RedirectStandardError "$O\launcher.log.err"
$up = $false
for ($i = 0; $i -lt 900 -and -not $up; $i += 5) {
    try { $up = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 'http://127.0.0.1:18080/health').Content -match '"ok"' } catch {}
    if (-not $up) { Start-Sleep 5 }
}
Say "bonsai up $up"
if ($up) {
    $ea = @("$G\tools\marionette_eval.py", '--key-file', "$BS\artifacts\api_key.txt", '--stages', $Stages, '--out', "$O\eval.json",
            '--raw-log', "$O\raw.jsonl")
    if ($NoInterpreter) { $ea += '--no-interpreter' }
    $p = Start-Process 'C:\Users\owner\Projects\marionette\.venv\Scripts\python.exe' -NoNewWindow -PassThru `
        -ArgumentList $ea `
        -RedirectStandardOutput "$O\eval.log" -RedirectStandardError "$O\eval.err"
    $p.WaitForExit()
    Say "eval exit $($p.ExitCode): $((Select-String -Path "$O\eval.log" -Pattern '^mean') -join ' | ')"
}
Stop-Tree $L.Id
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -like "*$BS*" -and $_.ProcessId -ne $PID } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 8
if (Get-Process llama-server -ErrorAction SilentlyContinue) { Say 'a llama-server is still running' }
Say '== done'
