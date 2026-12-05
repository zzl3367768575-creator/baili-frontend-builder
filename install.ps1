# 安装 / 更新 frontend-builder 到豆包用户技能目录
# 用法：在仓库根目录运行 .\install.ps1

$ErrorActionPreference = "Stop"

$src = Join-Path $PSScriptRoot "frontend-builder"
if (-not (Test-Path $src)) {
    Write-Host "找不到 frontend-builder 目录。请在仓库根目录运行这个脚本。" -ForegroundColor Red
    exit 1
}

# Python 检查：脚本用了 str.removesuffix，需要 3.9+
try {
    $ver = (& python -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null)
} catch {
    $ver = $null
}
if (-not $ver) {
    Write-Host "找不到 python。装一个 Python 3.9+ 并加进 PATH 再来。" -ForegroundColor Red
    exit 1
}
$major, $minor = $ver.Split(".")
if ([int]$major -lt 3 -or ([int]$major -eq 3 -and [int]$minor -lt 9)) {
    Write-Host "Python 是 $ver，需要 3.9+。脚本用了 str.removesuffix。" -ForegroundColor Red
    exit 1
}
Write-Host "Python $ver  OK"

$destRoot = Join-Path $env:LOCALAPPDATA "Doubao\User Data\Default\.doubao\agent_mode\workspace\.user_skills"
if (-not (Test-Path $destRoot)) {
    New-Item -ItemType Directory -Force -Path $destRoot | Out-Null
    Write-Host "已创建技能目录：$destRoot"
}

$dest = Join-Path $destRoot "frontend-builder"
if (Test-Path $dest) {
    $bak = "$dest.bak"
    if (Test-Path $bak) { Remove-Item $bak -Recurse -Force }
    Copy-Item $dest $bak -Recurse
    Write-Host "旧版本已备份到 frontend-builder.bak（确认没问题可以删）"
    Remove-Item $dest -Recurse -Force
}

Copy-Item $src $dest -Recurse
Get-ChildItem $dest -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

Write-Host ""
Write-Host "跑自检（78 项）..."
& python (Join-Path $dest "scripts\regression_check.py")
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "回归没过。上面的 ✗ 行就是原因——如果是语法错，多半是 Python 版本不够。" -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "装好了：$dest" -ForegroundColor Green
Write-Host '用法：在会话里说「用 frontend-builder 做这个页」，或者 $frontend-builder'
Write-Host ""
Write-Host "改技能请改仓库里的 frontend-builder\ 再跑 .\install.ps1，别直接改上面那个目录。"
