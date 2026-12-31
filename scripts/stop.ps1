# ReStyleMotion - stop the servers that start.bat started.
#
# Only the processes recorded in logs\run.json are stopped (with the processes they started,
# for example the node process behind "npm run dev"). Nothing else on the computer is touched.
# If a server was started by hand in another window, close that window yourself.
#
# Written for Windows PowerShell 5.1. ASCII only.

$Root    = Split-Path -Parent $PSScriptRoot
$RunFile = Join-Path $Root "logs\run.json"

function Say($text, $color = "Gray") { Write-Host $text -ForegroundColor $color }

function Test-Port($port) {
    $c = New-Object System.Net.Sockets.TcpClient
    try {
        $r = $c.BeginConnect("127.0.0.1", $port, $null, $null)
        return [bool]($r.AsyncWaitHandle.WaitOne(400) -and $c.Connected)
    } catch { return $false } finally { $c.Close() }
}

function Stop-Tree($id, $name, $expected) {
    if (-not $id) { Say "$name : was not started by start.bat." ; return }
    $p = Get-Process -Id $id -ErrorAction SilentlyContinue
    if (-not $p) { Say "$name : already stopped." ; return }
    # The number could have been given to another program since; only stop what we expect.
    if ($expected -notcontains $p.ProcessName.ToLower()) {
        Say "$name : process $id is now '$($p.ProcessName)', not ours - left alone." "Yellow"
        return
    }
    & taskkill.exe /PID $id /T /F | Out-Null
    Say "$name : stopped (process $id)." "Green"
}

Write-Host ""
Write-Host "  ReStyleMotion - stopping" -ForegroundColor Magenta
Write-Host ""

if (-not (Test-Path $RunFile)) {
    Say "Nothing to stop: start.bat has not started anything (logs\run.json not found)." "Yellow"
} else {
    $run = $null
    try { $run = Get-Content $RunFile -Raw | ConvertFrom-Json } catch { }
    if (-not $run) {
        Say "logs\run.json could not be read; nothing was stopped." "Yellow"
    } else {
        Stop-Tree $run.backend  "Backend " @("python", "pythonw")
        Stop-Tree $run.frontend "Frontend" @("cmd", "node")
        Remove-Item $RunFile -Force -Confirm:$false
    }
}

Start-Sleep -Milliseconds 800
foreach ($pair in @(@(8000, "backend"), @(3000, "frontend"))) {
    if (Test-Port $pair[0]) {
        Say "Port $($pair[0]) is still in use: a $($pair[1]) started by hand is running. Close its window to stop it." "Yellow"
    }
}
Write-Host ""
