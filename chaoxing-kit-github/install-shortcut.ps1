# 在桌面创建「学习通刷课」快捷方式（带自绘图标）
#
# 用法（Windows 自带 PowerShell 5.1 即可，不需要 pwsh）：
#   powershell -ExecutionPolicy Bypass -File .\install-shortcut.ps1
#   powershell -ExecutionPolicy Bypass -File .\install-shortcut.ps1 -Uninstall
#
# 快捷方式目标全部是 .bat / .vbs，运行时不依赖 PowerShell。
param(
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$desktop = [Environment]::GetFolderPath('Desktop')
$ico = Join-Path $here 'chaoxing.ico'

$items = @(
    @{ Name = '学习通刷课'
       Target = (Join-Path $here '启动.bat')
       Args = ''
       Desc = '学习通刷课控制台：登录 / 看课程 / 干跑 / 正式刷 / 后台 / 签到' },
    @{ Name = '学习通后台刷课'
       Target = (Join-Path $here 'bg-start.bat')
       Args = ''
       Desc = '隐藏窗口后台刷课，每 60 分钟一轮，只刷视频' },
    @{ Name = '学习通停止后台'
       Target = (Join-Path $here 'bg-stop.bat')
       Args = ''
       Desc = '停止学习通后台刷课进程' }
)

if ($Uninstall) {
    foreach ($it in $items) {
        $p = Join-Path $desktop ($it.Name + '.lnk')
        if (Test-Path $p) { Remove-Item $p -Force; Write-Host ("已删除 " + $it.Name + ".lnk") -ForegroundColor Yellow }
    }
    exit 0
}

# 图标缺失就现做
if (-not (Test-Path $ico)) {
    Write-Host '图标不存在，正在生成…' -ForegroundColor Cyan
    $py = (Get-Command python -ErrorAction SilentlyContinue).Source
    if ($py) { & $py (Join-Path $here 'make-icon.py') | Out-Null }
}
if (-not (Test-Path $ico)) {
    Write-Host '图标生成失败，将使用系统默认图标' -ForegroundColor Yellow
    $ico = $null
}

$shell = New-Object -ComObject WScript.Shell
foreach ($it in $items) {
    if (-not (Test-Path $it.Target)) {
        Write-Host ("跳过 " + $it.Name + "：找不到 " + $it.Target) -ForegroundColor Yellow
        continue
    }
    $path = Join-Path $desktop ($it.Name + '.lnk')
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $it.Target
    $lnk.Arguments = $it.Args
    $lnk.WorkingDirectory = $here
    if ($ico) { $lnk.IconLocation = "$ico,0" }
    $lnk.Description = $it.Desc
    $lnk.WindowStyle = 1
    $lnk.Save()
    Write-Host ("  创建 " + $it.Name + ".lnk") -ForegroundColor Green
}

Write-Host ''
Write-Host '桌面快捷方式已就绪：' -ForegroundColor Green
Write-Host '  ① 学习通刷课        控制台菜单（先点这个）'
Write-Host '  ② 学习通后台刷课    隐藏窗口，只刷视频，每 60 分钟一轮'
Write-Host '  ③ 学习通停止后台    停掉后台进程'
Write-Host ''
Write-Host "  图标    : $ico"
Write-Host "  工作目录: $here"
Write-Host "  桌面    : $desktop"
Write-Host ''
Write-Host '卸载：powershell -ExecutionPolicy Bypass -File .\install-shortcut.ps1 -Uninstall' -ForegroundColor DarkGray
