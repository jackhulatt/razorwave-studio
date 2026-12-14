<#
Razorwave Studio: run things on the VPS from your Windows PC.

  .\scripts\vps.ps1 session-start "Thor grind"   # before a stream
  .\scripts\vps.ps1 session-end                  # after it (re-run if Wargaming lags)
  .\scripts\vps.ps1 session-diff [ID]            # re-print a session
  .\scripts\vps.ps1 ship Thor                    # stat card for guide research
  .\scripts\vps.ps1 dashboard                    # SSH tunnel + open the dashboard
  .\scripts\vps.ps1 pull-data                    # copy today's database to data\vps\
  .\scripts\vps.ps1 import-reach data\reach_2027-01-05.json
  .\scripts\vps.ps1 status | logs | update

Setup (once): see docs/DEPLOY.md. The script connects to the SSH host in $env:RW_VPS
(default: the alias "rw-vps" from ~/.ssh/config) and the repo folder in $env:RW_VPS_DIR
(default: razorwave-studio, in your home folder on the VPS).

If PowerShell refuses to run scripts:
  powershell -ExecutionPolicy Bypass -File .\scripts\vps.ps1 status
#>
param(
    [Parameter(Position = 0)][string]$Command = "help",
    [Parameter(Position = 1, ValueFromRemainingArguments = $true)][string[]]$Rest
)

$ErrorActionPreference = "Stop"
$Vps = if ($env:RW_VPS) { $env:RW_VPS } else { "rw-vps" }
$Dir = if ($env:RW_VPS_DIR) { $env:RW_VPS_DIR } else { "razorwave-studio" }
$Repo = Split-Path -Parent $PSScriptRoot
$Port = if ($env:RW_DASHBOARD_PORT) { $env:RW_DASHBOARD_PORT } else { "8501" }

function Quote([string]$s) { "'" + ($s -replace "'", "'\''") + "'" }   # for the remote shell

function Remote([string]$cmd) {
    ssh $Vps "cd $Dir && $cmd"
    if ($LASTEXITCODE -ne 0) { throw "Command failed on the VPS (exit $LASTEXITCODE)" }
}

function Run([string]$module, [string[]]$moduleArgs) {
    $quoted = ($moduleArgs | Where-Object { $_ } | ForEach-Object { Quote $_ }) -join " "
    Remote "docker compose run --rm -T pipeline python -m $module $quoted"
}

$text = ($Rest -join " ").Trim()
switch ($Command) {
    "session-start" { Run "wows" @("session-start", $text) }
    "session-end"   { Run "wows" @("session-end", $text) }
    "session-diff"  { Run "wows" @("session-diff", $text) }
    "ship"          { Run "wows" @("ship", $text) }
    "status"        { Run "analytics" @("status") }
    "logs"          { Remote "docker compose logs --tail 60 pipeline" }
    "update"        { Remote "git pull --ff-only && docker compose up -d --build" }
    "dashboard" {
        Write-Host "Dashboard: http://localhost:$Port  (Ctrl+C here closes the tunnel)"
        Start-Process "http://localhost:$Port"
        ssh -N -L "${Port}:localhost:${Port}" $Vps
    }
    "pull-data" {
        # The scheduler writes data/copy/razorwave.duckdb after each daily run (a consistent
        # copy; the live file may be mid-write). It goes to data\vps\, not data\, so it never
        # replaces the database your local stream tools use.
        $dest = Join-Path $Repo "data\vps"
        New-Item -ItemType Directory -Force -Path $dest | Out-Null
        $file = Join-Path $dest "razorwave.duckdb"
        if (Test-Path $file) { Copy-Item $file "$file.bak" -Force }
        scp "${Vps}:$Dir/data/copy/razorwave.duckdb" $file
        if ($LASTEXITCODE -ne 0) { throw "Copy failed. Has the scheduler run yet? Try: vps.ps1 status" }
        Write-Host "Saved $file"
        Write-Host "Dashboard on this copy:  `$env:RW_DATA_DIR='data/vps'; uv run streamlit run dashboard/app.py"
    }
    "import-reach" {
        if (-not $text -or -not (Test-Path $text)) { throw "Give the path of the reach JSON file" }
        $name = Split-Path -Leaf $text
        ssh $Vps "mkdir -p $Dir/data/imports"
        scp $text "${Vps}:$Dir/data/imports/$name"
        Run "analytics" @("import-reach", "data/imports/$name")
    }
    "reach-ids" { Run "analytics" @("reach-ids") }
    default { Get-Content $PSCommandPath -TotalCount 15 | Select-Object -Skip 1 | Write-Host }
}
