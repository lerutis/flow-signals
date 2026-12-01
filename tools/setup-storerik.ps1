# Installerar allt som prenumerantläsaren behöver på StorErik.
# Körs en gång i PowerShell:  irm https://raw.githubusercontent.com/lerutis/flow-signals/main/tools/setup-storerik.ps1 | iex
$ErrorActionPreference = "Stop"
$Base = "C:\flow-runner"
New-Item -ItemType Directory -Force -Path $Base, "$Base\runner", "$Base\login" | Out-Null

function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}

Write-Host "`n[1/5] Python" -ForegroundColor Cyan
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py -or (& python --version 2>&1) -notmatch "Python 3") {
  winget install --id Python.Python.3.12 -e --scope user --accept-package-agreements --accept-source-agreements
  Refresh-Path
}
python --version

Write-Host "`n[2/5] Git" -ForegroundColor Cyan
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
  winget install --id Git.Git -e --accept-package-agreements --accept-source-agreements
  Refresh-Path
}
git --version

Write-Host "`n[3/5] Playwright (osynlig webbläsare)" -ForegroundColor Cyan
python -m pip install --upgrade --quiet pip playwright
python -m playwright install chromium

Write-Host "`n[4/5] GitHub-runner" -ForegroundColor Cyan
if (-not (Test-Path "$Base\runner\config.cmd")) {
  $rel = Invoke-RestMethod "https://api.github.com/repos/actions/runner/releases/latest"
  $asset = $rel.assets | Where-Object { $_.name -like "actions-runner-win-x64-*.zip" } | Select-Object -First 1
  Invoke-WebRequest $asset.browser_download_url -OutFile "$Base\runner.zip"
  Expand-Archive "$Base\runner.zip" -DestinationPath "$Base\runner" -Force
  Remove-Item "$Base\runner.zip"
}
Write-Host "Runner $((Get-Item "$Base\runner\bin\Runner.Listener.dll" -ErrorAction SilentlyContinue).VersionInfo.FileVersion) uppackad i $Base\runner"

Write-Host "`n[5/5] Filer för X-inloggning" -ForegroundColor Cyan
foreach ($f in "agent.py", "subscriber_reader.py") {
  Invoke-WebRequest "https://raw.githubusercontent.com/lerutis/flow-signals/main/$f" -OutFile "$Base\login\$f"
}

Write-Host "`nKLART med installationen." -ForegroundColor Green
Write-Host "Nästa steg (görs av Erik): klistra in GitHubs config-kommando i $Base\runner" -ForegroundColor Yellow
