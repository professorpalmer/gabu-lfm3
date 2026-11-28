# H1-I (VL entirely on the CPU, V4 shard 0/6 items) then V4 shard 3/6 (tools\v4_rig.ps1). One job at a time.
# powershell -NoProfile -File tools\h1i_then_v4b.ps1
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$O = "$G\docs\research\hydra-20261029\data"
$Srv = 'C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe'
$env:PYTHONIOENCODING = 'utf-8'
function Say($m) { $l = "{0} {1}" -f (Get-Date -Format HH:mm), $m; Write-Output $l; Add-Content "$O\h1i.log" $l }
$out = "$O\H1-I-vl-cpu-0of6"
New-Item -ItemType Directory -Force $out | Out-Null
$p = Start-Process $Srv -PassThru -WindowStyle Hidden -RedirectStandardOutput "$out\server.out" -RedirectStandardError "$out\server.log" `
    -ArgumentList '-m', "$G\models\LFM3-VL-2B-Q4_K_M.gguf", '--mmproj', "$G\models\mmproj-LFM3-VL-2B-Q8_0.gguf", '--port', '18092',
    '-c', '8192', '-np', '1', '-ngl', '0', '--no-mmproj-offload', '-t', '8', '-fit', 'off', '-lm', 'none',
    '--temp', '0.1', '--top-k', '50', '--top-p', '1.0', '--min-p', '0', '--repeat-penalty', '1.1'
for ($i = 0; $i -lt 120; $i += 2) {
    try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 'http://127.0.0.1:18092/health').Content -match '"ok"') { break } } catch {}
    Start-Sleep 2
}
Say 'H1-I vl cpu up'
$q = Start-Process python -NoNewWindow -Wait -PassThru -RedirectStandardOutput "$out\bench.log" -RedirectStandardError "$out\bench.err.log" `
    -ArgumentList "$G\tools\vl_bench.py", '--base', 'http://127.0.0.1:18092', '--data', "$G\data\evals", '--out', $out,
    '--bench', 'chartqa,ocrbench,countbench,rwqa', '--np', '1', '--shard', '0/6'
Say "H1-I bench exit $($q.ExitCode)"
Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
Start-Sleep 5
if (Get-Process llama-server -ErrorAction SilentlyContinue) { Say 'a llama-server is still running: stop'; exit 1 }
& powershell -NoProfile -ExecutionPolicy Bypass -File "$G\tools\v4_rig.ps1" -Shard 3/6 | ForEach-Object { Say "v4b $_" }
Say '== done'
