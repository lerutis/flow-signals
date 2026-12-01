# Installerar och startar prenumerantläsaren på StorErik – allt i ett.
# Körs en gång i PowerShell:  irm https://raw.githubusercontent.com/lerutis/flow-signals/main/tools/setup-storerik.ps1 | iex
$ErrorActionPreference = "Stop"
$Base = "C:\flow-runner"
$Repo = "https://github.com/lerutis/flow-signals"
New-Item -ItemType Directory -Force -Path $Base, "$Base\runner", "$Base\login" | Out-Null

function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}

Write-Host "`n[1/7] Python" -ForegroundColor Cyan
$hasPy = $false
try { $hasPy = ((& python --version 2>&1) -match "Python 3") } catch {}
if (-not $hasPy) {
  winget install --id Python.Python.3.12 -e --scope user --accept-package-agreements --accept-source-agreements
  Refresh-Path
}
python --version

Write-Host "`n[2/7] Git" -ForegroundColor Cyan
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
  winget install --id Git.Git -e --accept-package-agreements --accept-source-agreements
  Refresh-Path
}
git --version

Write-Host "`n[3/7] Osynlig webbläsare (Playwright)" -ForegroundColor Cyan
python -m pip install --upgrade --quiet pip playwright
python -m playwright install chromium

Write-Host "`n[4/7] GitHub-runner" -ForegroundColor Cyan
if (-not (Test-Path "$Base\runner\config.cmd")) {
  $rel = Invoke-RestMethod "https://api.github.com/repos/actions/runner/releases/latest"
  $asset = $rel.assets | Where-Object { $_.name -like "actions-runner-win-x64-*.zip" } | Select-Object -First 1
  Invoke-WebRequest $asset.browser_download_url -OutFile "$Base\runner.zip"
  Expand-Archive "$Base\runner.zip" -DestinationPath "$Base\runner" -Force
  Remove-Item "$Base\runner.zip"
}

Write-Host "`n[5/7] Koppla runnern till GitHub" -ForegroundColor Cyan
if (-not (Test-Path "$Base\runner\.runner")) {
  Start-Process "$Repo/settings/actions/runners/new?arch=x64&os=win"
  Write-Host "GitHub-sidan har öppnats i webbläsaren." -ForegroundColor Yellow
  Write-Host "Kopiera raden under 'Configure' som börjar med ./config.cmd --url ... --token ..." -ForegroundColor Yellow
  $line = Read-Host "Klistra in raden här och tryck Enter"
  $token = [regex]::Match($line, "--token\s+['`"]?([A-Za-z0-9]{20,})").Groups[1].Value
  if (-not $token) { throw "Hittade ingen giltig --token i raden. Ladda om GitHub-sidan och klistra in hela config-raden igen." }
  Write-Host ("Token läst: {0}…{1} ({2} tecken)" -f $token.Substring(0,4), $token.Substring($token.Length-3), $token.Length)
  Remove-Item "$Base\runner\.credentials*", "$Base\runner\.runner" -ErrorAction SilentlyContinue
  Push-Location "$Base\runner"
  & .\config.cmd --url $Repo --token $token --name "StorErik" --unattended --replace
  Pop-Location
  if (-not (Test-Path "$Base\runner\.runner")) { throw "Runnern kunde inte kopplas – se felet ovan." }
}

Write-Host "`n[6/7] Starta runnern dolt (även vid varje inloggning)" -ForegroundColor Cyan
$Run = "$Base\runner\run.cmd"
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
  -Argument "-NoProfile -WindowStyle Hidden -Command `"Start-Process -WindowStyle Hidden -FilePath '$Run' -WorkingDirectory '$Base\runner'`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 7
Register-ScheduledTask -TaskName "FlowSignalsRunner" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
if (-not (Get-Process -Name "Runner.Listener" -ErrorAction SilentlyContinue)) { Start-ScheduledTask -TaskName "FlowSignalsRunner"; Start-Sleep 8 }
if (Get-Process -Name "Runner.Listener" -ErrorAction SilentlyContinue) { Write-Host "Runnern kör dolt i bakgrunden." -ForegroundColor Green }
else { Write-Host "Runnern verkar inte ha startat – se $Base\runner\_diag" -ForegroundColor Red }

Write-Host "`n[7/7] Logga in på X (en gång)" -ForegroundColor Cyan
foreach ($f in "agent.py", "subscriber_reader.py") {
  Invoke-WebRequest "https://raw.githubusercontent.com/lerutis/flow-signals/main/$f" -OutFile "$Base\login\$f"
}
Write-Host "Ett fönster öppnas nu. Logga in på X med kontot som prenumererar på Flow God och STÄNG sedan fönstret." -ForegroundColor Yellow
Push-Location "$Base\login"; python subscriber_reader.py --login; Pop-Location

Write-Host "`nALLT KLART. Prenumerantläsaren körs nu var 5:e minut under börstid, osynligt." -ForegroundColor Green
