# 比对仓库副本和本机已安装的技能，看有没有分叉
# 用法：.\sync-check.ps1
# 退出码：0 = 两边一致；1 = 有差异（列出具体文件）

$ErrorActionPreference = "Stop"

$repo = Join-Path $PSScriptRoot "frontend-builder"
$live = Join-Path $env:LOCALAPPDATA "Doubao\User Data\Default\.doubao\agent_mode\workspace\.user_skills\frontend-builder"

if (-not (Test-Path $live)) {
    Write-Host "本机还没装：$live" -ForegroundColor Yellow
    Write-Host "先运行 .\install.ps1"
    exit 1
}

function Get-Tree($root) {
    $map = @{}
    Get-ChildItem $root -Recurse -File | Where-Object {
        $_.FullName -notmatch '\\__pycache__\\' -and $_.Extension -ne ".pyc"
    } | ForEach-Object {
        $rel = $_.FullName.Substring($root.Length).TrimStart("\", "/")
        $map[$rel] = (Get-FileHash $_.FullName -Algorithm SHA256).Hash
    }
    return $map
}

$a = Get-Tree $repo
$b = Get-Tree $live

$onlyRepo = $a.Keys | Where-Object { -not $b.ContainsKey($_) } | Sort-Object
$onlyLive = $b.Keys | Where-Object { -not $a.ContainsKey($_) } | Sort-Object
$differ = $a.Keys | Where-Object { $b.ContainsKey($_) -and $a[$_] -ne $b[$_] } | Sort-Object

if (-not $onlyRepo -and -not $onlyLive -and -not $differ) {
    Write-Host "两边一致（$($a.Count) 个文件）" -ForegroundColor Green
    exit 0
}

Write-Host "两边不一致：" -ForegroundColor Red
if ($differ)   { Write-Host "`n内容不同（$($differ.Count)）：" -ForegroundColor Yellow; $differ   | ForEach-Object { "  $_" } }
if ($onlyRepo) { Write-Host "`n只在仓库里有（$($onlyRepo.Count)）：" -ForegroundColor Yellow; $onlyRepo | ForEach-Object { "  $_" } }
if ($onlyLive) { Write-Host "`n只在本机技能目录里有（$($onlyLive.Count)）：" -ForegroundColor Yellow; $onlyLive | ForEach-Object { "  $_" } }

Write-Host "`n判断：" -ForegroundColor Cyan
Write-Host "  「只在本机有 / 内容不同」但你确定是自己手改的 -> 说明有人直接改了技能目录。"
Write-Host "  规矩是只改仓库那份，跑完回归再 .\install.ps1 覆盖回来。"
Write-Host "  想保住手改的内容，先手动复制进 $repo 再跑回归。"
exit 1
