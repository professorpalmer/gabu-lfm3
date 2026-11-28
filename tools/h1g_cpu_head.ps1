# H1-G (exploratory, no gate): LFM3-VL-2B Q4_K_M entirely on the CPU (-ngl 0, projector on the CPU): VRAM held and
# wall time for 5 ChartQA images. powershell -NoProfile -File tools\h1g_cpu_head.ps1
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$O = "$G\docs\research\hydra-20261029\data"
$Srv = 'C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe'
$env:PYTHONIOENCODING = 'utf-8'
function VramMiB { [int]((& nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) | Select-Object -First 1) }
$base = VramMiB
$p = Start-Process $Srv -PassThru -WindowStyle Hidden -RedirectStandardOutput "$O\H1-G.server.out" -RedirectStandardError "$O\H1-G.server.log" `
    -ArgumentList '-m', "$G\models\LFM3-VL-2B-Q4_K_M.gguf", '--mmproj', "$G\models\mmproj-LFM3-VL-2B-Q8_0.gguf", '--port', '18092',
    '-c', '4096', '-np', '1', '-ngl', '0', '--no-mmproj-offload', '-fit', 'off', '-lm', 'none', '-t', '8'
for ($i = 0; $i -lt 120; $i += 2) {
    try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 'http://127.0.0.1:18092/health').Content -match '"ok"') { break } } catch {}
    Start-Sleep 2
}
"base $base up $(VramMiB)" | Out-File "$O\H1-G.log"
foreach ($item in 0, 6, 12, 18, 24) {
    & python "$G\tools\h1_head_probe.py" --base http://127.0.0.1:18092 --name cpu --item $item 2>$null | Add-Content "$O\H1-G.log"
}
"after $(VramMiB)" | Add-Content "$O\H1-G.log"
Stop-Process -Id $p.Id -Force
