# H1-H (exploratory, no gate): LFM3-Omni-2B Q4_K_M on speech, entirely on the CPU vs lean on the GPU: VRAM held and
# seconds per utterance on the first 40 LibriSpeech test-clean items (WER on those 40 as a sanity check).
# powershell -NoProfile -File tools\h1h_omni_cpu.ps1
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$O = "$G\docs\research\hydra-20261029\data"
$Srv = 'C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe'
$env:PYTHONIOENCODING = 'utf-8'
function VramMiB { [int]((& nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) | Select-Object -First 1) }
$arms = @(
    @('cpu', @('-ngl', '0', '--no-mmproj-offload', '-t', '8')),
    @('gpu', @('-ngl', '99', '-ub', '256', '-b', '256'))
)
foreach ($arm in $arms) {
    $tag = "H1-H-omni-$($arm[0])"
    $base = VramMiB
    $a = @('-m', "$G\models\LFM3-Omni-2B-Q4_K_M.gguf", '--mmproj', "$G\models\mmproj-LFM3-Omni-2B-Q8_0.gguf", '--port', '18093',
           '-c', '4096', '-np', '1', '-fit', 'off', '-lm', 'none') + $arm[1]
    $p = Start-Process $Srv -PassThru -WindowStyle Hidden -ArgumentList $a -RedirectStandardOutput "$O\$tag.server.out" -RedirectStandardError "$O\$tag.server.log"
    for ($i = 0; $i -lt 120; $i += 2) {
        try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 'http://127.0.0.1:18093/health').Content -match '"ok"') { break } } catch {}
        Start-Sleep 2
    }
    $up = VramMiB
    $q = Start-Process python -NoNewWindow -Wait -PassThru -RedirectStandardOutput "$O\$tag.bench.log" -RedirectStandardError "$O\$tag.bench.err" `
        -ArgumentList "$G\tools\vl_bench.py", '--base', 'http://127.0.0.1:18093', '--data', "$G\data\evals", '--out', "$O\$tag", '--bench', 'ls-clean', '--np', '1', '--limit', '40'
    "$tag base $base up $up after $(VramMiB)" | Add-Content "$O\H1-H.log"
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep 4
}
