# M-LFM (docs/research/hydra-20261029): Marionette's driver-eval ladder with an LFM3 text model as the driver (plain
# llama-server, Liquid sampling, thinking as the template default), the same tools\marionette_eval.py as M3.
# powershell -NoProfile -File tools\m_lfm_rig.ps1 [-Model LFM3-1.7B-Q8_0.gguf] [-Tag M-lfm]
param([string]$Model = 'LFM3-1.7B-Q8_0.gguf', [string]$Tag = 'M-lfm')
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$O = "$G\docs\research\hydra-20261029\data\$Tag"
$env:PYTHONIOENCODING = 'utf-8'
New-Item -ItemType Directory -Force $O | Out-Null
Set-Content -Path "$O\nokey.txt" -Value 'none' -NoNewline   # marionette_eval.py wants a key file; this server has none
function Say($m) { $l = "{0} {1}" -f (Get-Date -Format HH:mm), $m; Write-Output $l; Add-Content "$O\m.log" $l }
while (Get-Process llama-server -ErrorAction SilentlyContinue) { Start-Sleep 30 }
$S = Start-Process 'C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe' -PassThru -WindowStyle Hidden `
    -ArgumentList '-m', "$G\models\$Model", '--port', '18096', '-c', '32768', '-np', '1', '-ngl', '99', '-fit', 'off', '-lm', 'none',
    '--temp', '0.1', '--top-k', '50', '--top-p', '1.0', '--min-p', '0', '--repeat-penalty', '1.05' `
    -RedirectStandardOutput "$O\server.out" -RedirectStandardError "$O\server.log"
$up = $false
for ($i = 0; $i -lt 120 -and -not $up; $i += 2) {
    try { $up = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 'http://127.0.0.1:18096/health').Content -match '"ok"' } catch {}
    if (-not $up) { Start-Sleep 2 }
}
Say "$Model up $up"
if ($up) {
    $p = Start-Process 'C:\Users\owner\Projects\marionette\.venv\Scripts\python.exe' -NoNewWindow -PassThru `
        -ArgumentList "$G\tools\marionette_eval.py", '--key-file', "$O\nokey.txt", '--base', 'http://127.0.0.1:18096/v1',
                      '--name', $Model, '--out', "$O\eval.json", '--raw-log', "$O\raw.jsonl" `
        -RedirectStandardOutput "$O\eval.log" -RedirectStandardError "$O\eval.err"
    $p.WaitForExit()
    Say "eval exit $($p.ExitCode): $((Select-String -Path "$O\eval.log" -Pattern '^mean') -join ' | ')"
}
Stop-Process -Id $S.Id -Force -ErrorAction SilentlyContinue
Start-Sleep 5
Say '== done'
