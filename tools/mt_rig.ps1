# R on the rig (docs/research/harness-20261029): start one server, run seeded-bug tasks through Marionette's real loop
# (tools\mar_task.py, Marionette worktree venv), stop the server. One GPU job at a time; processes stopped by PID.
# powershell -NoProfile -File tools\mt_rig.ps1 -Arm B|L|M|X [-Tag R-B] [-Tasks mi-windowed,tz-topk] [-MaxSeconds 1800]
param([string]$Arm = 'B', [string]$Tag = '', [string]$Tasks = '', [int]$MaxSeconds = 1800, [int]$Continues = 0, [switch]$Chain,
      [string]$Model = 'LFM3-1.7B-Q8_0.gguf', [string]$Harness = 'C:\Users\owner\Projects\wt-marionette-bench',
      [string]$OutRoot = '',   # -OutRoot: results folder (arm X writes into the private mirai-xs repo)
      [string]$Capture = '')   # -Capture: a python capture proxy script; the harness talks to it on :8090 (raw requests + streams in <out>\capture)
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$BS = 'C:\Users\owner\Projects\bonsai-2-27b-serve'
$MPY = "$Harness\.venv\Scripts\python.exe"   # frozen Marionette checkouts: wt-marionette-bench = d79de7a3 (every R arm), wt-marionette-bench-fix = aa54e949 (#651)
if (-not $Tag) { $Tag = "R-$Arm" }
$O = if ($OutRoot) { "$OutRoot\$Tag" } else { "$G\docs\research\harness-20261029\data\$Tag" }
$env:PYTHONIOENCODING = 'utf-8'
New-Item -ItemType Directory -Force $O | Out-Null
function Say($m) { $l = "{0} {1}" -f (Get-Date -Format HH:mm), $m; Write-Output $l; Add-Content "$O\rig.log" $l }
function Stop-Tree($procId) {
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$procId" | ForEach-Object { Stop-Tree $_.ProcessId }
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
}
if (-not $Tasks) { $Tasks = ((Get-Content "$G\tools\mtasks_spec.json" -Raw | ConvertFrom-Json).tasks | ForEach-Object { $_.id }) -join ',' }
while (Get-Process llama-server -ErrorAction SilentlyContinue) { Start-Sleep 30 }

if ($Arm -eq 'M' -or $Arm -eq 'X') {   # Mirai S product launcher (layer :8080, llama-server :18080); its own key; stop.ps1 below
    $BS = 'C:\Users\owner\Projects\mirai-release-root'   # public bundle 20261026 as extracted; models + layer runtime = junctions
    if ($Arm -eq 'X') {   # Mirai S 6 GiB (private, mirai-xs): test root = launcher copy + packed-tape build
        $BS = 'C:\Users\owner\Projects\mirai-xs-root'
        $env:MIRAI_MODEL = if ($env:X_MODEL) { $env:X_MODEL } else { 'C:\Users\owner\Projects\mirai-xs\gguf\S6-mtpq4.gguf' }
        $env:MIRAI_MIN_BYTES = '1000000000'
        $env:MIRAI_WEIGHTS_MIB = if ($env:X_WEIGHTS_MIB) { $env:X_WEIGHTS_MIB } else { '6658' }
    }
    $env:MIRAI_STDERR_FILE = "$O\mirai.stderr"   # server timing lines
    $S = Start-Process powershell -PassThru -WindowStyle Hidden -WorkingDirectory $BS `
        -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$BS\start-server.ps1" `
        -RedirectStandardOutput "$O\launcher.log" -RedirectStandardError "$O\launcher.log.err"
    $health = 'http://127.0.0.1:18080/health'; $base = 'http://127.0.0.1:8080/v1'; $name = 'mirai'
    $keyArgs = @('--key-file', "$BS\artifacts\api_key.txt")
} elseif ($Arm -eq 'B') {
    $S = Start-Process powershell -PassThru -WindowStyle Hidden -WorkingDirectory $BS `
        -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$BS\start-server.ps1" `
        -RedirectStandardOutput "$O\launcher.log" -RedirectStandardError "$O\launcher.log.err"
    $health = 'http://127.0.0.1:18080/health'; $base = 'http://127.0.0.1:8080/v1'; $name = 'bonsai'
    $keyArgs = @('--key-file', "$BS\artifacts\api_key.txt")
} else {
    $S = Start-Process 'C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe' -PassThru -WindowStyle Hidden `
        -ArgumentList '-m', "$G\models\$Model", '--port', '18096', '-c', '65536', '-np', '1', '-ngl', '99', '-fit', 'off', '-lm', 'none',
        '--temp', '0.1', '--top-k', '50', '--top-p', '1.0', '--min-p', '0', '--repeat-penalty', '1.05' `
        -RedirectStandardOutput "$O\server.out" -RedirectStandardError "$O\server.log"
    $health = 'http://127.0.0.1:18096/health'; $base = 'http://127.0.0.1:18096/v1'; $name = ($Model -replace '\.gguf$', '')
    $keyArgs = @()
}
$up = $false
for ($i = 0; $i -lt 900 -and -not $up; $i += 5) {
    try { $up = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 $health).Content -match '"ok"' } catch {}
    if (-not $up) { Start-Sleep 5 }
}
if ($up -and $Arm -ne 'L') {   # the layer comes up after llama-server
    for ($i = 0; $i -lt 120; $i += 2) {
        try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 'http://127.0.0.1:8080/v1/models' -ErrorAction Stop | Out-Null; break } catch {
            if ($_.Exception.Response) { break }; Start-Sleep 2 }
    }
}
Say "arm $Arm up $up"
$cap = $null
if ($up -and $Capture) {
    $cap = Start-Process python -PassThru -WindowStyle Hidden -ArgumentList '-I', $Capture, '--out', "$O\capture", '--port', '8090',
        '--upstream', ($base -replace '/v1$', '') -RedirectStandardOutput "$O\capture.out" -RedirectStandardError "$O\capture.err"
    Start-Sleep 3
    $base = 'http://127.0.0.1:8090/v1'
    Say "capture proxy pid $($cap.Id) -> $base"
}
if ($up) {
    $list = if ($Chain) { @($Tasks) } else { $Tasks.Split(',') }   # -Chain: one session, the issues in order
    foreach ($t in $list) {
        $n = if ($Chain) { 'chain' } else { $t }
        $ta = @("$G\tools\mar_task.py", '--task', $t, '--out', "$O\$n", '--base-url', $base, '--model', $name,
                '--max-seconds', "$MaxSeconds", '--continues', "$Continues") + $keyArgs
        $p = Start-Process $MPY -NoNewWindow -PassThru -ArgumentList $ta `
            -RedirectStandardOutput "$O\$n.out" -RedirectStandardError "$O\$n.err"
        $p.WaitForExit()
        Say "$n exit $($p.ExitCode): $(Get-Content "$O\$n.out" -Tail 1)"
    }
}
if ($cap) { Stop-Process -Id $cap.Id -Force -ErrorAction SilentlyContinue }
if ($Arm -eq 'M' -or $Arm -eq 'X') {   # the launcher supervises (restarts) its server: stop.ps1 writes the stop marker first
    & powershell -NoProfile -ExecutionPolicy Bypass -File "$BS\tooling\stop.ps1" | Out-Null
}
Stop-Tree $S.Id
if ($Arm -ne 'L') {
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -like "*$BS*" -and $_.ProcessId -ne $PID } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
Start-Sleep 8
if (Get-Process llama-server -ErrorAction SilentlyContinue) { Say 'a llama-server is still running' }
Say '== done'
