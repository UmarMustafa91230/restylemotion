# ReStyleMotion - start everything.
#
#   Double-click start.bat in the project folder (it runs this file).
#   Options:  start.bat -Clean      delete the frontend build cache first (fixes an unstyled page)
#             start.bat -NoBrowser  do not open the browser
#
# What it does, in order:
#   1. first-time setup if something is missing (Python environment, packages, .env)
#   2. starts the backend (port 8000) and the frontend (port 3000) in the background
#   3. waits until both answer
#   4. asks the backend whether the remote lip-sync GPU (Colab) can be used, and says so
# It never prints tokens or keys. Stop everything with stop.bat.
#
# Written for Windows PowerShell 5.1 (the one built into Windows). ASCII only.

# -ApiPort / -WebPort exist for testing the script next to servers that are already running.
# Use the defaults for real work: the backend only accepts the frontend on port 3000 (CORS).
param([switch]$Clean, [switch]$NoBrowser, [int]$ApiPort = 8000, [int]$WebPort = 3000)

$ErrorActionPreference = "Stop"
$Root     = Split-Path -Parent $PSScriptRoot
$Api      = Join-Path $Root "restylemotion-api"
$Web      = Join-Path $Root "frontend"
$Logs     = Join-Path $Root "logs"
$RunFile  = Join-Path $Logs "run.json"
$Python   = Join-Path $Root ".venv\Scripts\python.exe"
$ApiUrl   = "http://localhost:$ApiPort"
$WebUrl   = "http://localhost:$WebPort"

function Say($text, $color = "Gray") { Write-Host $text -ForegroundColor $color }
function Step($text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Stop-WithMessage($text) {
    Write-Host ""
    Write-Host "STOPPED: $text" -ForegroundColor Red
    exit 1
}

function Test-Port($port) {
    $c = New-Object System.Net.Sockets.TcpClient
    try {
        $r = $c.BeginConnect("127.0.0.1", $port, $null, $null)
        $open = $r.AsyncWaitHandle.WaitOne(400) -and $c.Connected
        return [bool]$open
    } catch { return $false } finally { $c.Close() }
}

function Get-Json($url, $timeout = 10) {
    try {
        return Invoke-RestMethod -Uri $url -TimeoutSec $timeout -UseBasicParsing
    } catch { return $null }
}

function Wait-Url($url, $seconds, $proc, $name, $log) {
    $until = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $until) {
        try {
            $r = Invoke-WebRequest -Uri $url -TimeoutSec 5 -UseBasicParsing
            if ($r.StatusCode -eq 200) { return $true }
        } catch { }
        if ($proc -and $proc.HasExited) {
            Say "The $name stopped while starting. Last lines of $log :" "Red"
            if (Test-Path $log) { Get-Content $log -Tail 15 | ForEach-Object { Say "   $_" } }
            return $false
        }
        Write-Host "." -NoNewline
        Start-Sleep -Seconds 2
    }
    return $false
}

function Read-EnvNames($file) {
    # names of the variables that have a value in an env file (values are never returned)
    $names = @()
    if (Test-Path $file) {
        foreach ($line in Get-Content $file) {
            if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\S.*)$') { $names += $Matches[1] }
        }
    }
    return $names
}

Write-Host ""
Write-Host "  ReStyleMotion" -ForegroundColor Magenta
Write-Host "  starting backend, frontend and checking the lip-sync GPU"

if (-not (Test-Path $Api) -or -not (Test-Path $Web)) {
    Stop-WithMessage "The folders restylemotion-api and frontend were not found next to this script."
}
New-Item -ItemType Directory -Force $Logs | Out-Null

# ---------------------------------------------------------------- 1. setup
Step "1/4  Checking the setup"

if (-not (Test-Path $Python)) {
    Say "Python environment not found: creating it (first run only, takes a few minutes)..." "Yellow"
    $py = Get-Command python -ErrorAction SilentlyContinue
    if (-not $py) { Stop-WithMessage "Python is not installed. Install Python 3.12 from python.org, then run this again." }
    & $py.Source -m venv (Join-Path $Root ".venv")
    if (-not (Test-Path $Python)) { Stop-WithMessage "The Python environment could not be created." }
    & $Python -m pip install --upgrade pip
    & $Python -m pip install -r (Join-Path $Api "requirements.txt")
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage "The Python packages could not be installed (see the messages above)." }
} else {
    & $Python -c "import fastapi, uvicorn, gradio_client, cv2, rembg, edge_tts, httpx" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Say "Some Python packages are missing: installing them..." "Yellow"
        & $Python -m pip install -r (Join-Path $Api "requirements.txt")
        if ($LASTEXITCODE -ne 0) { Stop-WithMessage "The Python packages could not be installed (see the messages above)." }
    }
}
Say "Python environment: ok" "Green"

$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $npm) { Stop-WithMessage "Node.js is not installed. Install the LTS version from nodejs.org, then run this again." }
if (-not (Test-Path (Join-Path $Web "node_modules\next"))) {
    Say "Frontend packages not found: installing them (first run only, takes a few minutes)..." "Yellow"
    Push-Location $Web
    & $npm.Source install
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { Stop-WithMessage "The frontend packages could not be installed (see the messages above)." }
}
Say "Frontend packages: ok" "Green"

$EnvFile = Join-Path $Api ".env"
if (-not (Test-Path $EnvFile)) {
    Copy-Item (Join-Path $Api ".env.example") $EnvFile
    Say "Created restylemotion-api\.env from the example." "Yellow"
    Say "Open it, fill in your Hugging Face tokens and the LatentSync address and key, then run this again." "Yellow"
    Start-Process notepad.exe $EnvFile
    exit 1
}
$set = Read-EnvNames $EnvFile
if ($set -notcontains "HF_TOKEN_TRYON")   { Say "Warning: HF_TOKEN_TRYON is empty in .env - try-on will use the small anonymous quota." "Yellow" }
if ($set -notcontains "HF_TOKEN_VIDEO_1") { Say "Warning: HF_TOKEN_VIDEO_1 is empty in .env - video will use the small anonymous quota." "Yellow" }
Say "Backend settings (.env): ok" "Green"

$WebEnv = Join-Path $Web ".env.local"
$webSet = Read-EnvNames $WebEnv
if (($webSet -notcontains "GMAIL_USER") -or ($webSet -notcontains "GMAIL_PASS")) {
    Say "Warning: GMAIL_USER / GMAIL_PASS are not set in frontend\.env.local - sign-up and reset emails will not be sent." "Yellow"
}

# ---------------------------------------------------------------- 2. start
Step "2/4  Starting the servers"

$run = @{ backend = $null; frontend = $null; started = (Get-Date).ToString("s") }
if (Test-Path $RunFile) {
    try {
        $old = Get-Content $RunFile -Raw | ConvertFrom-Json
        $run.backend = $old.backend
        $run.frontend = $old.frontend
    } catch { }
}

$apiProc = $null
$apiLog = Join-Path $Logs "backend.log"
if (Test-Port $ApiPort) {
    Say "Port $ApiPort is already in use: the backend seems to be running, so it is not started again." "Yellow"
} else {
    $apiProc = Start-Process -FilePath $Python `
        -ArgumentList "-m", "uvicorn", "main:app", "--port", "$ApiPort" `
        -WorkingDirectory $Api -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $apiLog -RedirectStandardError (Join-Path $Logs "backend.err.log")
    $run.backend = $apiProc.Id
    Say "Backend started (process $($apiProc.Id)), log: logs\backend.err.log"
}

$webProc = $null
$webLog = Join-Path $Logs "frontend.log"
if (Test-Port $WebPort) {
    Say "Port $WebPort is already in use: the frontend seems to be running, so it is not started again." "Yellow"
} else {
    if ($Clean) {
        $cache = Join-Path $Web ".next"
        if (Test-Path $cache) {
            Remove-Item -Recurse -Force $cache -Confirm:$false
            Say "Deleted the frontend build cache (.next)."
        }
    }
    $webProc = Start-Process -FilePath "cmd.exe" `
        -ArgumentList "/c", "npm run dev -- -p $WebPort" `
        -WorkingDirectory $Web -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $webLog -RedirectStandardError (Join-Path $Logs "frontend.err.log")
    $run.frontend = $webProc.Id
    Say "Frontend started (process $($webProc.Id)), log: logs\frontend.log"
}
($run | ConvertTo-Json) | Out-File -FilePath $RunFile -Encoding ascii

# ---------------------------------------------------------------- 3. wait
Step "3/4  Waiting for the servers to answer"

Write-Host "Backend " -NoNewline
$apiOk = Wait-Url "$ApiUrl/api/health" 120 $apiProc "backend" (Join-Path $Logs "backend.err.log")
Write-Host ""
if (-not $apiOk) {
    Stop-WithMessage "The backend did not answer on $ApiUrl. Read logs\backend.err.log, then run stop.bat and try again."
}
Say "Backend is ready:  $ApiUrl" "Green"

Write-Host "Frontend " -NoNewline
$webOk = Wait-Url "$WebUrl/login" 180 $webProc "frontend" $webLog
Write-Host ""
if (-not $webOk) {
    Say "The frontend did not answer on $WebUrl yet. Read logs\frontend.log. If the page is unstyled, run: start.bat -Clean" "Red"
} else {
    Say "Frontend is ready: $WebUrl" "Green"
}

$health = Get-Json "$ApiUrl/api/health"
if ($health -and $health.demo_mode) { Say "Note: DEMO_MODE is on - no AI model is called, saved demo results are used." "Yellow" }

# ---------------------------------------------------------------- 4. lip-sync
Step "4/4  Checking the remote lip-sync GPU (Colab)"

$ls = Get-Json "$ApiUrl/api/ads/lipsync/health?force=true" 40
if (-not $ls) {
    Say "The backend could not report the lip-sync status." "Yellow"
} elseif (-not $ls.enabled) {
    Say "Lip-sync is turned off (LATENTSYNC_ENABLED is not true). Advertisements are made without lip-sync." "Yellow"
} elseif ($ls.ok) {
    $gpu = "GPU"
    if ($ls.gpu_name) { $gpu = $ls.gpu_name }
    if ($ls.busy) {
        Say "Lip-sync server: ONLINE ($gpu), busy with another request right now. Clips will wait for it." "Yellow"
    } else {
        Say "Lip-sync server: ONLINE ($gpu), free." "Green"
    }
} else {
    Say "Lip-sync server: NOT AVAILABLE" "Red"
    Say "   Reason: $($ls.error)" "Red"
    Say "   What to do:"
    Say "     1. Open the Colab notebook and make sure it is still running."
    Say "     2. Copy the new ngrok address it prints (it changes every time Colab restarts)."
    Say "     3. Put it in restylemotion-api\.env as LATENTSYNC_API_URL=..."
    Say "     4. Run stop.bat, then start.bat again."
    if ($ls.fallback) {
        Say "   The app still works: advertisements are made with the voice-over but without lip-sync." "Yellow"
    } else {
        Say "   LATENTSYNC_FALLBACK is false: advertisements with a voice-over will stop at the lip-sync step." "Yellow"
    }
}

# ---------------------------------------------------------------- done
Write-Host ""
Write-Host "  Open:    $WebUrl" -ForegroundColor Magenta
Write-Host "  Stop:    double-click stop.bat"
Write-Host "  Logs:    the logs folder (backend.err.log, frontend.log)"
Write-Host "  Check lip-sync again later:  $ApiUrl/api/ads/lipsync/health?force=true"
Write-Host ""
if ($webOk -and -not $NoBrowser) { Start-Process $WebUrl }
