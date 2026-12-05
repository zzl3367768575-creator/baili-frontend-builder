# baili-frontend-builder

[![check](https://github.com/zzl3367768575-creator/baili-frontend-builder/actions/workflows/check.yml/badge.svg)](https://github.com/zzl3367768575-creator/baili-frontend-builder/actions/workflows/check.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

豆包 AI 前端开发技能。把通用 AI 产出的前端代码，按**可维护、可验收、可上线**的标准交付。

不是"帮你画个页面"——它管工程过程：需求澄清、分步生成、反 AI 味、合规红线、静态扫描、78 项回归。

## 装（30 秒）

**给人用的话，选下面最省事的那条。**

### 方法一：一行命令（推荐，不用 git）

在 PowerShell 里粘这一整行：

```powershell
irm https://raw.githubusercontent.com/zzl3367768575-creator/baili-frontend-builder/main/install-online.ps1 | iex
```

它会自己下载、解压、装到豆包技能目录、跑一遍自检。你只需要有 Python 3.9+。

### 方法二：双击

网页点 **Code → Download ZIP**，解压，**双击 `install.bat`**。

不用敲命令，不用管执行策略——bat 里已经带了 `-ExecutionPolicy Bypass`。

### 方法三：用 git 的人

```powershell
git clone https://github.com/zzl3367768575-creator/baili-frontend-builder.git
cd baili-frontend-builder
.\install.ps1
```

---

`install.ps1` 做三件事：复制到豆包技能目录、跑一遍自检、告诉你能不能用了。

**给别人装之前，先确认他的机器有 Python 3.9+。** 没有的话，让他装 Python 时勾上「Add to PATH」。

## 用法

装好后在会话里说「用 frontend-builder 做这个页」，或者直接 `$frontend-builder`。

它按七步走：澄清 → 骨架方案 → 分步生成 → 规范校对 → 反 AI 味 → 交付前自检 → 留档。

**不是每个请求都走完七步。** 你说「这页很丑」它从第 5 步进，说「帮我看看有什么问题」它只出清单不动代码，说「下载了个模板想改改」它先跑基线 lint 再动。分流表在 `SKILL.md` 里。

## 里面有什么

| 路径 | 内容 |
|---|---|
| `frontend-builder/SKILL.md` | 主文件：七步工作流、任务分流、质量门、合规红线 |
| `references/` | 7 份：骨架方案、反 AI 味、代码清单、合规标准、验证门禁、提示词模板、技术栈 |
| `scripts/` | `frontend_lint.py`（34 条规则）、`contrast_check.py`、`regression_check.py`（78 项）、`viewport_probe.html` |
| `assets/` | 4 套起手模板：落地页 / B 端后台 / 报价页 / 小店单页 |

24 个文件，427 KB，**纯 Python 标准库**。

## 环境

- Python **3.9+**（脚本不用 `pip install` 任何东西）
- Edge（可选，只有无头截图那一步需要）

## 装完自检

```powershell
python frontend-builder\scripts\regression_check.py
```

全绿就是能用。红了大概率是 Python 版本低了（脚本用了 `str.removesuffix`，3.9 才有）。

## 更新

```powershell
git pull
.\install.ps1
```

**只改仓库，别直接改豆包技能目录里那份。** 技能目录里的会被 `install.ps1` 覆盖，手改的内容会丢。要改就改这里的 `frontend-builder/`，跑完回归再 commit。

怀疑两边已经分叉了，跑这个查：

```powershell
.\sync-check.ps1
```

一致就 `exit 0`，不一致会列出**具体哪几个文件**内容不同、哪些只在一边有。它比的是 SHA256，不是时间戳。

## 改之前先跑回归

```powershell
python frontend-builder\scripts\regression_check.py
```

78 项覆盖：正常写法 0 误报、问题样本全部抓到、CLI 入口、能力边界表、默认档、文档交叉引用。**改 lint 规则必须同步加一对最小正反例**，否则回归会红。

CI（`.github/workflows/check.yml`）每次 push 自动跑同一套，绿勾才算能用。

## 三条它守的东西

1. **一个检查有三态**：通过 / 失败 / 没测。压成两态，第三态就会伪装成通过。
2. **绿色的字必须有对应的测量**，没有测量就别用绿色。
3. **能算，不等于该自动判**。算得出但缺一半输入的规则，做出来是稳定的误报源。

第 1 条在退出码上（`0 / 1 / 2`），第 2 条在探针颜色上（绿 / 红 / 灰），第 3 条是明度卡只列色值不下结论。

## 许可

MIT，见 [LICENSE](LICENSE)。模板里的图和邮箱都是占位，换成自己的再上线。
