# 停止后台守护进程
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$pidFile = Join-Path $here 'daemon.pid'
if (-not (Test-Path $pidFile)) {
    Write-Host '没有 daemon.pid，未在运行' -ForegroundColor Yellow
    exit 0
}
$id = (Get-Content $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
if ($id -and (Get-Process -Id $id -ErrorAction SilentlyContinue)) {
    Stop-Process -Id $id -Force
    Write-Host "已停止 PID=$id" -ForegroundColor Green
} else {
    Write-Host "进程 $id 不存在" -ForegroundColor Yellow
}
Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
