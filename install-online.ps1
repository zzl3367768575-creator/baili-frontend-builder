# 一行命令安装：自动下载仓库并调用 install.ps1
# 用法（在 PowerShell 里粘贴这一整行）：
#   irm https://raw.githubusercontent.com/zzl3367768575-creator/baili-frontend-builder/main/install-online.ps1 | iex
#
# 这条脚本做三件事：下载 ZIP → 解压到临时目录 → 交给 install.ps1
# 不依赖 git，不依赖当前目录。

$ErrorActionPreference = "Stop"

$zipUrl = "https://github.com/zzl3367768575-creator/baili-frontend-builder/archive/refs/heads/main.zip"
$zipPath = Join-Path $env:TEMP "baili-fb-download.zip"
$workDir = Join-Path $env:TEMP "baili-fb-extract"

Write-Host ""
Write-Host "1/3  下载中..." -ForegroundColor Cyan
$ProgressPreference = "SilentlyContinue"
Invoke-WebRequest -Uri $zipUrl -OutFile $zipPath -UseBasicParsing

Write-Host "2/3  解压中..." -ForegroundColor Cyan
if (Test-Path $workDir) { Remove-Item $workDir -Recurse -Force }
Expand-Archive -Path $zipPath -DestinationPath $workDir -Force

$root = Get-ChildItem $workDir -Directory | Select-Object -First 1
if (-not $root) { throw "解压后找不到目录，下载可能不完整" }

$installer = Join-Path $root.FullName "install.ps1"
if (-not (Test-Path $installer)) { throw "找不到 install.ps1，仓库结构可能变了" }

Write-Host "3/3  开始安装..." -ForegroundColor Cyan
& $installer

Write-Host ""
Write-Host "临时文件在 $workDir，可以手动删。" -ForegroundColor DarkGray
