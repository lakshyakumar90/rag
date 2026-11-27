<#
  Run the API on the Windows host so LLM providers backed by local CLIs
  (OpenCode / Codex / Claude) can use their installed executables and auth.

  The rest of the stack (Postgres, Redis, MinIO, Qdrant, workers, web) stays
  in Docker. This script reads the same root .env as the containers.
#>
param([int]$Port = 8000)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$apiDir = Join-Path $repoRoot "apps\api"

if (-not (Test-Path $python)) {
  throw "Python environment not found at $python. Run 'uv sync --all-groups' first."
}

$env:PYTHONPATH = $apiDir
Push-Location $apiDir
try {
  Write-Host "Starting native API on http://localhost:$Port (CLI providers enabled from .env)"
  $env:API_PORT = "$Port"
  & $python (Join-Path $repoRoot "scripts\serve_native.py")
}
finally {
  Pop-Location
}
