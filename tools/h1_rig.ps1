# H1 on the rig (docs/research/hydra-20261029): Bonsai product launcher alone (A), with VL + Omni heads resident (B),
# and with the heads' projectors on the CPU (C). A fresh Bonsai start per depth (a one-server depth table warms up).
# powershell -NoProfile -File tools\h1_rig.ps1 [-Arms A,B,C] [-WaitFor <log that must contain "== done">]
param([string]$Arms = 'A,B,C', [string]$WaitFor = '', [string]$Depths = '0,32000,64000,128000')
$ErrorActionPreference = 'Continue'
$G = 'C:\Users\owner\Projects\tinnin'
$BS = 'C:\Users\owner\Projects\bonsai-2-27b-serve'
$O = "$G\docs\research\hydra-20261029\data"
$Srv = 'C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe'
$Key = "$BS\artifacts\api_key.txt"
$env:PYTHONIOENCODING = 'utf-8'
New-Item -ItemType Directory -Force $O | Out-Null

function Say($m) { $l = "{0} {1}" -f (Get-Date -Format HH:mm), $m; Write-Output $l; Add-Content "$O\h1.log" $l }
function Stop-Tree($procId) {
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$procId" | ForEach-Object { Stop-Tree $_.ProcessId }
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
}
function Stop-Bonsai($L) {
    Stop-Tree $L.Id
    Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -like "*$BS*" -and $_.ProcessId -ne $PID } |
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
function VramMiB { [int]((& nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) | Select-Object -First 1) }
function Start-Bonsai($log) {
    $L = Start-Process powershell -PassThru -WindowStyle Hidden -WorkingDirectory $BS `
        -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$BS\start-server.ps1" `
        -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    if (-not (Wait-Health 'http://127.0.0.1:18080' 900)) { Say "bonsai never healthy ($log)" }
    return $L
}
function Start-Head($model, $mmproj, $port, $cpuProj, $log, $lean = $false) {
    $ctx = $(if ($lean) { '4096' } else { '8192' })
    $a = @('-m', "$G\models\$model", '--mmproj', "$G\models\$mmproj", '--port', "$port", '-c', $ctx, '-np', '1', '-ngl', '99',
           '-fit', 'off', '-lm', 'none')
    if ($lean) { $a += @('-ub', '256', '-b', '256') }  # H1-D lean settings
    if ($cpuProj) { $a += '--no-mmproj-offload' }
    $p = Start-Process $Srv -PassThru -WindowStyle Hidden -ArgumentList $a -RedirectStandardOutput "$log.out" -RedirectStandardError $log
    if (-not (Wait-Health "http://127.0.0.1:$port" 300)) { Say "head on $port never healthy" }
    return $p
}

if ($WaitFor) {
    while (-not (Select-String -Path $WaitFor -Pattern '== done' -Quiet -ErrorAction SilentlyContinue)) { Start-Sleep 60 }
    Start-Sleep 20
}
Say ("rig free; GPU clocks: " + ((& nvidia-smi --query-gpu=clocks.max.memory,clocks.max.graphics --format=csv,noheader) -join ' '))

foreach ($arm in $Arms.Split(',')) {
    $heads = @()
    $base = VramMiB
    $probes = @(@('vl', 18092), @('omni', 18093))
    if ($arm -eq 'E') {  # amendment: lean VL only, projector on the GPU
        $heads += Start-Head 'LFM3-VL-2B-Q4_K_M.gguf' 'mmproj-LFM3-VL-2B-Q8_0.gguf' 18092 $false "$O\H1-$arm-vl.server.log" $true
        $probes = @(, @('vl', 18092))
    } elseif ($arm -ne 'A') {
        $cpu = ($arm -eq 'C')
        $heads += Start-Head 'LFM3-VL-2B-Q4_K_M.gguf' 'mmproj-LFM3-VL-2B-Q8_0.gguf' 18092 $cpu "$O\H1-$arm-vl.server.log"
        $heads += Start-Head 'LFM3-Omni-2B-Q4_K_M.gguf' 'mmproj-LFM3-Omni-2B-Q8_0.gguf' 18093 $cpu "$O\H1-$arm-omni.server.log"
    }
    Say "arm $arm heads $($heads.Count), VRAM before $base MiB, with heads $(VramMiB) MiB"
    foreach ($d in $Depths.Split(',')) {
        $L = Start-Bonsai "$O\H1-$arm-d$d.launcher.log"
        Say "arm $arm depth $d bonsai up, VRAM $(VramMiB) MiB"
        $p = Start-Process python -ArgumentList "$BS\bench\quick_tps.py", '--base', 'http://127.0.0.1:8080', '--key-file', $Key, '--depth', $d `
            -NoNewWindow -Wait -PassThru -RedirectStandardOutput "$O\H1-$arm-d$d.tps.txt" -RedirectStandardError "$O\H1-$arm-d$d.tps.err"
        Say "arm $arm depth ${d}: $((Get-Content "$O\H1-$arm-d$d.tps.txt" -Tail 1))"
        if ($d -eq '0' -and $arm -ne 'A') {  # heads answer an image while Bonsai idles
            foreach ($h in $probes) {
                $q = Start-Process python -ArgumentList "$G\tools\h1_head_probe.py", '--base', "http://127.0.0.1:$($h[1])", '--name', $h[0] `
                    -NoNewWindow -Wait -PassThru -RedirectStandardOutput "$O\H1-$arm-$($h[0]).probe.json" -RedirectStandardError "$O\H1-$arm-$($h[0]).probe.err"
                Say "arm $arm head $($h[0]): $((Get-Content "$O\H1-$arm-$($h[0]).probe.json") -join ' ')"
            }
        }
        Stop-Bonsai $L
    }
    foreach ($h in $heads) { Stop-Tree $h.Id }
    Start-Sleep 5
}
Say '== done'
