# 后台（无窗口）启动守护进程
# 用法：  pwsh -File .\start-bg.ps1 -Interval 30
#         pwsh -File .\start-bg.ps1 -Interval 30 -OnlyVideo
#         pwsh -File .\start-bg.ps1 -Interval 30 -DryRun
param(
    [int]$Interval = 30,
    [switch]$DryRun,
    [switch]$OnlyVideo
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$logDir = Join-Path $here 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$pidFile = Join-Path $here 'daemon.pid'
if (Test-Path $pidFile) {
    $old = Get-Content $pidFile -ErrorAction SilentlyContinue
    if ($old -and (Get-Process -Id $old -ErrorAction SilentlyContinue)) {
        Write-Host "已在运行，PID=$old（先跑 stop-bg.ps1）" -ForegroundColor Yellow
        exit 1
    }
}

$py = (Get-Command python).Source
$argv = @('run.py', 'daemon', '--interval', "$Interval")
if ($OnlyVideo) { $argv += '--only-video' }
if ($DryRun) { $argv += '--dry-run' }

$out = Join-Path $logDir ('daemon-{0}.out.log' -f (Get-Date -Format 'yyyyMMdd'))
$err = Join-Path $logDir ('daemon-{0}.err.log' -f (Get-Date -Format 'yyyyMMdd'))

$p = Start-Process -FilePath $py -ArgumentList $argv -WorkingDirectory $here `
    -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err -PassThru

$p.Id | Out-File -FilePath $pidFile -Encoding ascii
Write-Host "已后台启动  PID=$($p.Id)" -ForegroundColor Green
Write-Host "  工作目录 : $here"
Write-Host "  间隔     : $Interval 分钟"
Write-Host "  标准输出 : $out"
Write-Host "  错误输出 : $err"
Write-Host "  停止     : pwsh -File .\stop-bg.ps1"
