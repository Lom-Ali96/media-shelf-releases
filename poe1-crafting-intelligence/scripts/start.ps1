# Starts the local server on http://127.0.0.1:8765 and opens the app window once it answers.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$port = if ($env:POECI_PORT) { $env:POECI_PORT } else { "8765" }
$url = "http://127.0.0.1:$port"
# own window, where it was last time; without Edge the default browser
$open = @'
$place = ""
try {
    $w = (Invoke-RestMethod "$url/api/ui" -TimeoutSec 5).window
    if ($w.maximized) { $place = " --start-maximized" }
    elseif ($w) { $place = " --window-position=$($w.x),$($w.y) --window-size=$($w.width),$($w.height)" }
} catch {}
try { Start-Process msedge "--app=$url$place" -ErrorAction Stop } catch { Start-Process $url }
'@
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Ignore) {
    Invoke-Expression $open  # already running
    exit
}
Start-Job {
    for ($i = 0; $i -lt 240; $i++) {
        if (Get-NetTCPConnection -LocalPort $using:port -State Listen -ErrorAction Ignore) { $url = $using:url; Invoke-Expression $using:open; break }
        Start-Sleep -Milliseconds 500
    }
} | Out-Null
# The shortcut starts this without a window; messages go to data\server.log
$log = Join-Path (Get-Location) "data\server.log"
$p = Start-Process .\.venv\Scripts\python.exe "-m poeci" -NoNewWindow -Wait -PassThru -RedirectStandardOutput $log -RedirectStandardError "$log.err"
if ($p.ExitCode -ne 0) {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show("PoE Crafting stopped with an error. Details: $log.err", "PoE Crafting") | Out-Null
}
