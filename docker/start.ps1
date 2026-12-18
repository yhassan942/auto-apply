# Runs AIHawk in its Linux container on Windows, with Docker Desktop. Arguments go to aihawk, e.g.:
#   docker\start.ps1 /resumes/cv.pdf      (a file in your Documents folder)
#   docker\start.ps1 --usage
#   docker\start.ps1 --build              (rebuild the image first, after changing dependencies)
# Watch the browser at http://localhost:6080
# If Windows refuses to run scripts, start it with: powershell -ExecutionPolicy Bypass -File docker\start.ps1 /resumes/cv.pdf
$ErrorActionPreference = "Stop"
# compose.yml finds your settings and Documents through HOME, which Windows does not set.
if (-not $env:HOME) { $env:HOME = $env:USERPROFILE }
# Run from the repository root, whatever folder the script is started from.
Set-Location (Join-Path $PSScriptRoot "..")
New-Item -ItemType Directory -Force -Path (Join-Path $env:HOME ".aihawk") | Out-Null
$rest = @($args)
if ($rest.Count -gt 0 -and $rest[0] -eq "--build") {
    $rest = @($rest | Select-Object -Skip 1)
    docker compose -f docker/compose.yml build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
# Only one AIHawk can hold the viewer's port: clear any earlier run left behind (a closed window leaves its container up).
$old = docker ps -aq --filter label=com.docker.compose.project=docker --filter label=com.docker.compose.oneoff=True
if ($old) {
    Write-Host "Stopping an earlier AIHawk run..."
    docker rm -f $old | Out-Null
}
docker compose -f docker/compose.yml run --rm --service-ports aihawk aihawk @rest
exit $LASTEXITCODE
