#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付前核验：视觉主张卡、对账表、截图，三样是不是真的留下了。

`frontend_lint.py` 查的是**代码**，这个脚本查的是**过程有没有留痕**。
两者都要过才算交付：代码干净但卡没填，等于没人在开工前对过"这页该长什么样"；
对账表没写，等于交付时没人回头看过"做出来的还是不是当初要的"。

它只判"在不在"，不判"写得好不好"——写得好不好是人的事（`references/verification-gates.md` 5.6）。
它的唯一价值是把"完全没写"从"大家都忘了但没人发现"变成一条红色。

用法：
    python delivery_check.py <产物目录>

退出码：
    0  通过（可能带 ⚠ 提示）
    1  有硬缺失
    2  没得测——产物目录或 docs/ 不存在，不当作通过
"""

import re
import struct
import sys
from pathlib import Path

# 视觉主张的四项。用的是关键词而不是固定格式：
# 要求"必须写成这个句式"，人会去凑句式；只要那件事真的写过，关键词一定在。
CLAIM_MARKS = [
    ("① 喻体（这页在现实里是什么东西）", lambda t: "喻体" in t or "在现实里是什么" in t or "现实里是" in t),
    ("② 首屏摆什么物", lambda t: "首屏" in t and ("物" in t or "放什么" in t)),
    ("③ 哪一处故意做得过分", lambda t: "过分" in t),
    ("④ 从上到下的明度序列", lambda t: "明度序列" in t or ("明度" in t and "→" in t)),
]

VERDICTS = ("符合", "偏离", "没做")

# PNG 的 IHDR 在第 8–24 字节：8 字节签名 + 4 字节长度 + 4 字节类型 + 宽高各 4 字节。
# 只读头 24 字节，不加载整张图——截图动辄几 MB，全读进来没有意义。
def png_size(path: Path):
    try:
        with open(path, "rb") as f:
            head = f.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def find_claim(prod: Path):
    """在 docs/ 下找视觉主张四项。requirements 和 vision-claim 都认——
    一屏页面只落两份文件时，四项多半写在 requirements 里，别逼人再建一个文件。"""
    candidates = [prod / "docs" / "vision-claim.md", prod / "docs" / "requirements.md"]
    text = "\n".join(read(p) for p in candidates if p.exists())
    if not text.strip():
        return None
    return [(name, ok(text)) for name, ok in CLAIM_MARKS]


def find_recon(prod: Path):
    """对账表：docs/reconciliation.md 里要有 ≥4 行带判定的表格行。
    一行里同时出现两个判定词（比如备注里写「原本判偏离，已改」）不算——那说明这行已经被人改乱了。"""
    p = prod / "docs" / "reconciliation.md"
    if not p.exists():
        return None
    rows = []
    for line in read(p).splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        if sum(v in s for v in VERDICTS) == 1:
            rows.append(s)
    return rows


def find_shots(prod: Path):
    d = prod / "docs" / "screens"
    if not d.is_dir():
        return None
    shots = []
    for f in sorted(d.glob("*.png")):
        wh = png_size(f)
        if wh:
            shots.append((f.name, wh[0], wh[1]))
    return shots


def main(argv):
    if len(argv) != 2:
        print("用法：python delivery_check.py <产物目录>")
        return 2

    prod = Path(argv[1])
    if not prod.exists():
        print(f"✗ 产物目录不存在：{prod}")
        return 2
    if not (prod / "docs").is_dir():
        print(f"✗ {prod} 下没有 docs/ ——")
        print("  要么这不是交付物（模板、草稿），要么项目根本没走骨架方案那一步。")
        print("  交付物至少要留 requirements + 令牌两份；截图和卡是对账的凭据。")
        return 2

    hard = []   # 硬缺失，exit 1
    warn = []   # 提示，不影响退出码

    print(f"产物：{prod}")

    # ---- 1. 视觉主张 ----
    print("\n— 视觉主张卡（skeleton-plan 1.0）—")
    claim = find_claim(prod)
    if claim is None:
        hard.append("没有视觉主张：docs/ 下既没有 vision-claim.md，requirements.md 里也找不到")
        print("  ✗ 四项一个都没找到")
    else:
        for name, ok in claim:
            print(f"  {'✓' if ok else '✗'} {name}")
            if not ok:
                hard.append(f"视觉主张缺 {name}")
        if all(ok for _, ok in claim):
            print("  ✓ 四项齐全（只证明写过，写得好不好得人对）")

    # ---- 2. 对账表 ----
    print("\n— 视觉主张对账（verification-gates 5.6）—")
    rows = find_recon(prod)
    if rows is None:
        hard.append("没有对账表：docs/reconciliation.md 不存在——交付时没人回头对过成品")
        print("  ✗ 没有 docs/reconciliation.md")
    elif len(rows) < 4:
        hard.append(f"对账表只有 {len(rows)} 行判定，四项要对齐")
        print(f"  ✗ 只有 {len(rows)} 行带判定，四项都该有一行")
    else:
        print(f"  ✓ {len(rows)} 行带判定")
        # 判"符合"却不给证据，是这张表最常见的放水方式：
        # 四行全写"符合"，截图里却什么都没对上，也没人看得出来。
        thin = [r for r in rows if "符合" in r and len(r) < 34]
        if thin:
            warn.append(f"{len(thin)} 行判了「符合」但几乎没有证据")
            print(f"  ⚠ {len(thin)} 行判「符合」但没跟证据——证据为空时「符合」等于没对")

    # ---- 3. 截图 ----
    print("\n— 截图（docs/screens）—")
    shots = find_shots(prod)
    if shots is None:
        hard.append("没有 docs/screens/ 目录——没截过图就说做完了")
        print("  ✗ 没有 docs/screens/ 目录")
    elif not shots:
        hard.append("docs/screens/ 里没有可读的 PNG")
        print("  ✗ 目录在，但没有 PNG（Edge 写出 .jpg 的，本脚本读不了宽高）")
    else:
        desktop = [s for s in shots if s[1] >= 1200]
        mobile = [s for s in shots if 300 <= s[1] <= 700]
        if desktop:
            print(f"  ✓ 桌面 {desktop[0][0]} {desktop[0][1]}×{desktop[0][2]}")
        else:
            hard.append("没有桌面截图（宽 ≥1200）")
            print("  ✗ 没有桌面截图（宽 ≥1200 的那张）")
        if mobile:
            print(f"  ✓ 移动 {mobile[0][0]} {mobile[0][1]}×{mobile[0][2]}")
        else:
            hard.append("没有移动截图（宽 300–700）")
            print("  ✗ 没有移动截图（宽 300–700 的那张）")
        # 只有一张全页、桌面移动各半的情况见过：1440 宽截了但只有 800 高，等于只截了首屏。
        short = [s for s in desktop if s[2] < 1200]
        if short:
            warn.append(f"{short[0][0]} 只有 {short[0][2]}px 高，可能只截到首屏")
            print(f"  ⚠ {short[0][0]} 高 {short[0][2]}px——整页比这高的话，下半页没看过")

    # ---- 结论 ----
    print()
    if hard:
        print(f"✗ {len(hard)} 项没过：")
        for h in hard:
            print(f"  · {h}")
        return 1
    if warn:
        print(f"✓ 硬项全过，{len(warn)} 条提示：")
        for w in warn:
            print(f"  · {w}")
        return 0
    print("✓ 卡、对账、截图，三样都在。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
