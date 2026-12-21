# 注册「登录后自动开刷」的计划任务（真正的开机自启后台刷课）
# 用法： pwsh -File .\install-task.ps1 -Interval 60
#        pwsh -File .\install-task.ps1 -Uninstall
param(
    [int]$Interval = 60,
    [string]$TaskName = 'ChaoxingStudyDaemon',
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "已卸载计划任务 $TaskName" -ForegroundColor Green
    exit 0
}

$py = (Get-Command python).Source
$action = New-ScheduledTaskAction -Execute $py `
    -Argument "run.py daemon --interval $Interval" -WorkingDirectory $here
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Days 30) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 5)

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Description '学习通后台自动刷课' -Force | Out-Null

Write-Host "已注册计划任务 $TaskName（登录时启动，每 $Interval 分钟一轮）" -ForegroundColor Green
Write-Host "查看：Get-ScheduledTask -TaskName $TaskName"
Write-Host "立即跑一次：Start-ScheduledTask -TaskName $TaskName"
Write-Host "卸载： pwsh -File .\install-task.ps1 -Uninstall"
