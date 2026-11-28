# H1-J (docs/research/hydra-20261029): J1 = Bonsai alone with the projector on the GPU, the 6 V4b items it lost to an
# OOM; J2a / J2b = the VL head on the CPU, op offload on / off, 120 items each, VRAM sampled every second.
# Waits until no llama-server runs (H1-I done). One job at a time; every process stopped by its PID.
# powershell -NoProfile -File tools\h1j_rig.ps1 [-SkipJ1] [-Arms J2b]   (rerun after a session restart broke a run)
param([switch]$SkipJ1, [string]$Arms = 'J2a,J2b')
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$O = "$G\docs\research\hydra-20261029\data"
$Srv = 'C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe'
$env:PYTHONIOENCODING = 'utf-8'
function Say($m) { $l = "{0} {1}" -f (Get-Date -Format HH:mm), $m; Write-Output $l; Add-Content "$O\h1j.log" $l }
function Smi($file) {  # VRAM in use, every second, until stopped
    Start-Process nvidia-smi -PassThru -WindowStyle Hidden -RedirectStandardOutput $file `
        -ArgumentList '--query-gpu=timestamp,memory.used', '--format=csv,noheader,nounits', '-lms', '1000'
}

while (Get-Process llama-server -ErrorAction SilentlyContinue) { Start-Sleep 30 }
Start-Sleep 10
Say "rig free; idle VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) MiB"

# J1: Bonsai alone, projector on the GPU, the missing V4b items (v4_rig.ps1 resumes; its VL part has nothing left)
if (-not $SkipJ1) {
    $m = Smi "$O\J1-vram.csv"
    $env:BONSAI_MMPROJ_GPU = '1'
    & powershell -NoProfile -ExecutionPolicy Bypass -File "$G\tools\v4_rig.ps1" -Shard 3/6 -VlPort 18095 | ForEach-Object { Say "j1 $_" }
    Remove-Item Env:\BONSAI_MMPROJ_GPU
    Stop-Process -Id $m.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep 10
    if (Get-Process llama-server -ErrorAction SilentlyContinue) { Say 'a llama-server is still running after J1: stop'; exit 1 }
}

# J2: VL on the CPU, op offload on (a) and off (b)
foreach ($arm in @(@('J2a', @()), @('J2b', @('--no-op-offload')))) {
    $tag = $arm[0]; $out = "$O\H1-$tag-vl-cpu"
    if (($Arms -split ',') -notcontains $tag) { continue }
    New-Item -ItemType Directory -Force $out | Out-Null
    $m = Smi "$out\vram.csv"
    Start-Sleep 3
    $a = @('-m', "$G\models\LFM3-VL-2B-Q4_K_M.gguf", '--mmproj', "$G\models\mmproj-LFM3-VL-2B-Q8_0.gguf", '--port', '18092',
           '-c', '8192', '-np', '1', '-ngl', '0', '--no-mmproj-offload', '-t', '8', '-fit', 'off', '-lm', 'none',
           '--temp', '0.1', '--top-k', '50', '--top-p', '1.0', '--min-p', '0', '--repeat-penalty', '1.1') + $arm[1]
    $p = Start-Process $Srv -PassThru -WindowStyle Hidden -RedirectStandardOutput "$out\server.out" -RedirectStandardError "$out\server.log" -ArgumentList $a
    $up = $false
    for ($i = 0; $i -lt 120; $i += 2) {
        try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 'http://127.0.0.1:18092/health').Content -match '"ok"') { $up = $true; break } } catch {}
        Start-Sleep 2
    }
    Say "$tag up $up"
    if ($up) {
        $q = Start-Process python -NoNewWindow -Wait -PassThru -RedirectStandardOutput "$out\bench.log" -RedirectStandardError "$out\bench.err.log" `
            -ArgumentList "$G\tools\vl_bench.py", '--base', 'http://127.0.0.1:18092', '--data', "$G\data\evals", '--out', $out,
            '--bench', 'chartqa,ocrbench,countbench,rwqa', '--np', '1', '--shard', '0/6', '--limit', '180'
        Say "$tag bench exit $($q.ExitCode)"
    }
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep 5
    Stop-Process -Id $m.Id -Force -ErrorAction SilentlyContinue
    if (Get-Process llama-server -ErrorAction SilentlyContinue) { Say "a llama-server is still running after ${tag}: stop"; exit 1 }
}
Say '== done'
