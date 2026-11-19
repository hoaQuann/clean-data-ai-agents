<#
.SYNOPSIS
  Đăng ký tác vụ Windows Task Scheduler tự động chạy AI Data Analyst Agent vào mỗi sáng
  để quét thư mục data/inbox/ và xuất báo cáo + mô hình Dim-Fact tự động.
#>
param(
    [string]$TaskName = "AI_Data_Analyst_Morning_Pipeline",
    [string]$Time = "07:00"
)

$ProjectDir = Split-Path -Parent $PSScriptRoot
$UvExe = (Get-Command uv -ErrorAction Stop).Source

$Action = New-ScheduledTaskAction `
    -Execute $UvExe `
    -Argument "run analyst-agent run-morning" `
    -WorkingDirectory $ProjectDir

$Trigger = New-ScheduledTaskTrigger -Daily -At $Time
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Tự động làm sạch CSV, EDA, sinh Dim-Fact (có DimDate) và xuất báo cáo mỗi sáng." `
    -Force

Write-Host "Đã đăng ký thành công Windows Task '$TaskName' chạy hàng ngày lúc $Time tại $ProjectDir" -ForegroundColor Green
