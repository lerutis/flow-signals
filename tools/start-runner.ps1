# Startar runnern dolt nu och vid varje inloggning (inget fönster, stör inte spel).
# Körs efter att runnern har konfigurerats (config.cmd).
$ErrorActionPreference = "Stop"
$Run = "C:\flow-runner\runner\run.cmd"
if (-not (Test-Path "C:\flow-runner\runner\.runner")) { throw "Runnern är inte konfigurerad än (config.cmd saknas/inte körd)." }

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
  -Argument "-NoProfile -WindowStyle Hidden -Command `"Start-Process -WindowStyle Hidden -FilePath '$Run' -WorkingDirectory 'C:\flow-runner\runner'`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 7
Register-ScheduledTask -TaskName "FlowSignalsRunner" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName "FlowSignalsRunner"
Start-Sleep 8
if (Get-Process -Name "Runner.Listener" -ErrorAction SilentlyContinue) {
  Write-Host "Runnern kör dolt i bakgrunden och startar automatiskt vid inloggning." -ForegroundColor Green
} else {
  Write-Host "Runnern verkar inte ha startat – kontrollera C:\flow-runner\runner\_diag" -ForegroundColor Red
}
