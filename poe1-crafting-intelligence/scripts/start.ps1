# Starts the local server on http://127.0.0.1:8765 without a window and opens the app window once it answers.
# The desktop shortcut runs this hidden; the server writes its messages to data\server.log.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$port = if ($env:POECI_PORT) { $env:POECI_PORT } else { "8765" }
$url = "http://127.0.0.1:$port"
$listening = {  # a quick connect is much faster than Get-NetTCPConnection
    $c = New-Object Net.Sockets.TcpClient
    try { $c.ConnectAsync("127.0.0.1", [int]$port).Wait(150) } catch { $false } finally { $c.Dispose() }
}

$log = Join-Path (Get-Location) "data\server.log"
$running = & $listening
if (-not $running) {  # start the server first: it loads while the rest of this script gets ready
    $p = Start-Process .\.venv\Scripts\python.exe "-m poeci" -NoNewWindow -PassThru -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    $null = $p.Handle  # without this PowerShell forgets the exit code
}

# Edge ignores the window size when it is already running, so the window is put in place here.
Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices;
public static class AppWin {
    delegate bool EnumProc(IntPtr h, IntPtr p);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr p);
    [DllImport("user32.dll")] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr h);
    [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr h, int x, int y, int w, int ht, bool r);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
    public static IntPtr Find(string title) {
        IntPtr found = IntPtr.Zero;
        EnumWindows((h, p) => { var s = new StringBuilder(256); GetWindowText(h, s, 256);
            if (IsWindowVisible(h) && s.ToString().StartsWith(title)) { found = h; return false; } return true; }, IntPtr.Zero);
        return found;
    }
}
"@

function Open-AppWindow {
    $w = $null
    try { $w = (Invoke-RestMethod "$url/api/ui" -TimeoutSec 5).window } catch {}
    $place = if ($w.maximized) { " --start-maximized" } elseif ($w) { " --window-position=$($w.x),$($w.y) --window-size=$($w.width),$($w.height)" } else { "" }
    try { Start-Process msedge "--app=$url$place" -ErrorAction Stop } catch { Start-Process $url; return }
    if (-not $w) { return }
    for ($i = 0; $i -lt 400; $i++) {  # up to 10 seconds
        $h = [AppWin]::Find("PoE1 Companion")
        if ($h -ne [IntPtr]::Zero) {
            if ($w.maximized) {
                if (-not [AppWin]::IsZoomed($h)) {  # first onto the right screen, then maximise
                    [void][AppWin]::MoveWindow($h, $w.x, $w.y, $w.width, $w.height, $true)
                    [void][AppWin]::ShowWindow($h, 3)
                }
            } else {
                if ([AppWin]::IsZoomed($h)) { [void][AppWin]::ShowWindow($h, 9) }  # a maximised window cannot be moved
                [void][AppWin]::MoveWindow($h, $w.x, $w.y, $w.width, $w.height, $true)
            }
            return
        }
        Start-Sleep -Milliseconds 25
    }
}

if ($running) { Open-AppWindow; exit }

for ($i = 0; $i -lt 1200 -and -not $p.HasExited; $i++) {  # up to 2 minutes
    if (& $listening) { Open-AppWindow; break }
    Start-Sleep -Milliseconds 50
}
$p.WaitForExit()
if ($p.ExitCode -ne 0) {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show("PoE Crafting stopped with an error. Details: $log.err", "PoE Crafting") | Out-Null
}
