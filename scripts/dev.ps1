[CmdletBinding()]
param(
    [ValidateSet("up", "down", "logs")]
    [string]$Action = "up",
    [string]$Service = ""
)

$ErrorActionPreference = "Stop"
if (-not (Test-Path ".env")) {
    Write-Error "Missing .env. Copy .env.example to .env and replace all CHANGE-ME values first."
}

switch ($Action) {
    "up" { docker compose --env-file .env up --build }
    "down" { docker compose --env-file .env down }
    "logs" {
        if ($Service) { docker compose --env-file .env logs -f $Service }
        else { docker compose --env-file .env logs -f }
    }
}
