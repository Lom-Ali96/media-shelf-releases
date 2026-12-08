# Starts the local server on http://127.0.0.1:8765 and opens the app window once it answers.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$port = if ($env:POECI_PORT) { $env:POECI_PORT } else { "8765" }
$url = "http://127.0.0.1:$port"
$open = "try { Start-Process msedge '--app=$url' -ErrorAction Stop } catch { Start-Process '$url' }"  # own window; without Edge the default browser
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Ignore) {
    Invoke-Expression $open  # already running
    exit
}
Start-Job {
    for ($i = 0; $i -lt 240; $i++) {
        if (Get-NetTCPConnection -LocalPort $using:port -State Listen -ErrorAction Ignore) { Invoke-Expression $using:open; break }
        Start-Sleep -Milliseconds 500
    }
} | Out-Null
.\.venv\Scripts\python -m poeci
