# Starts the local server on http://127.0.0.1:8765 and opens the browser once it answers.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$port = if ($env:POECI_PORT) { $env:POECI_PORT } else { "8765" }
$url = "http://127.0.0.1:$port"
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Ignore) {
    Start-Process $url  # already running
    exit
}
Start-Job {
    for ($i = 0; $i -lt 240; $i++) {
        if (Get-NetTCPConnection -LocalPort $using:port -State Listen -ErrorAction Ignore) { Start-Process $using:url; break }
        Start-Sleep -Milliseconds 500
    }
} | Out-Null
.\.venv\Scripts\python -m poeci
