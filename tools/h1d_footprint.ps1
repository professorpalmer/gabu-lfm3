# H1-D (docs/research/hydra-20261029): each head alone with lean settings; VRAM held after start and after one image
# request, and the request's wall time. powershell -NoProfile -File tools\h1d_footprint.ps1
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$O = "$G\docs\research\hydra-20261029\data"
$Srv = 'C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe'
$env:PYTHONIOENCODING = 'utf-8'
function VramMiB { [int]((& nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) | Select-Object -First 1) }
function Say($m) { $l = "{0} {1}" -f (Get-Date -Format HH:mm), $m; Write-Output $l; Add-Content "$O\h1d.log" $l }
function Wait-Health($url, $sec) {
    for ($i = 0; $i -lt $sec; $i += 2) {
        try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "$url/health").Content -match '"ok"') { return $true } } catch {}
        Start-Sleep 2
    }
    return $false
}
$heads = @(@('vl', 'LFM3-VL-2B-Q4_K_M.gguf', 'mmproj-LFM3-VL-2B-Q8_0.gguf'), @('omni', 'LFM3-Omni-2B-Q4_K_M.gguf', 'mmproj-LFM3-Omni-2B-Q8_0.gguf'))
foreach ($h in $heads) {
    foreach ($cpu in @($false, $true)) {
        $tag = "H1-D-$($h[0])-" + $(if ($cpu) { 'projcpu' } else { 'projgpu' })
        $base = VramMiB
        $a = @('-m', "$G\models\$($h[1])", '--mmproj', "$G\models\$($h[2])", '--port', '18092', '-c', '4096', '-np', '1',
               '-ub', '256', '-b', '256', '-ngl', '99', '-fit', 'off', '-lm', 'none')
        if ($cpu) { $a += '--no-mmproj-offload' }
        $p = Start-Process $Srv -PassThru -WindowStyle Hidden -ArgumentList $a -RedirectStandardOutput "$O\$tag.server.out" -RedirectStandardError "$O\$tag.server.log"
        if (-not (Wait-Health 'http://127.0.0.1:18092' 300)) { Say "$tag never healthy"; Stop-Process -Id $p.Id -Force; continue }
        $up = VramMiB
        $q = Start-Process python -ArgumentList "$G\tools\h1_head_probe.py", '--base', 'http://127.0.0.1:18092', '--name', $tag `
            -NoNewWindow -Wait -PassThru -RedirectStandardOutput "$O\$tag.probe.json" -RedirectStandardError "$O\$tag.probe.err"
        $after = VramMiB
        Say "$tag base $base up $up after-image $after (held $($after - $base) MiB): $((Get-Content "$O\$tag.probe.json") -join ' ')"
        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        Start-Sleep 4
    }
}
Say '== done'
