#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""改版对照：同一页改之前和改之后，各跑一遍尺子，把读数摆在一起。

从零做页的时候只有一个版本，尺子回答的是「够不够」。
改版的时候有两个版本，真正要回答的是另一件事：**这一改有没有把对的改坏。**

为什么要有这个脚本：
    改版最常见的失败不是「没改好」，是「改好的地方被顺手改坏了」——
    加一个区块，把首屏的留白吃掉；换个字体，把跨度收紧；修一处对齐，
    把峰孤立从 2.4 压到 1.5。单看新版，尺子可能还是绿的，但页面比上一版平。
    这是「越改越差」唯一能被机器抓到的地方。

判退化的五条（不放宽）：
    · 跨度         降超 12%
    · 峰孤立       降超 12%
    · 呼吸落差     降超 12%
    · 大字占比     涨超 3 个百分点（大字写多了就不奢侈，那是标题党）
    · 问题条数     增加
    12% 是「肉眼能看出来」的量；1–2% 的抖动来自字体度量与抗锯齿，不判。

明确不判退化（免得机器把正确改法当错误）：
    · 主要档位数变少而跨度没降  → 这是合并小级，本来就应该做
    · 页变短、字数变少          → 删内容是对的
    · 正文字号在 ±1px 内浮动    → 14 / 15 / 16 都是正文尺度
    · 颜色、圆角、阴影、动效    → 不进尺子，机器看不见，只能人看

用法：
    # 两个目录各一份
    python before_after.py 新版目录 --old 旧版目录
    # 就地改完，从 git 取上一版（最常用）
    python before_after.py . --from HEAD
    # 顺手出一张 markdown 表，贴进交付说明
    python before_after.py . --from HEAD --md docs/revision.md
    # 只比桌面，不比手机（明确「这页只交桌面版」时才用）
    python before_after.py . --from HEAD --no-mobile

退出码：0 没有退化 / 1 有指标退化 / 2 前提不成立（目录、页面、浏览器、git）
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

# 退化阈值。改这三个数字之前先想清楚：12% 以下是渲染噪声，不是改版效果。
SPAN_DROP = 0.12
PEAK_DROP = 0.12
BREATH_DROP = 0.12
SHARE_RISE = 0.03


# ---------- 取上一版 ----------

def git_toplevel(p: Path):
    r = subprocess.run(["git", "-C", str(p), "rev-parse", "--show-toplevel"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        return None
    return Path(r.stdout.strip())


def export_ref(toplevel: Path, ref: str, dest: Path) -> bool:
    """把 git 里的某一版整棵树导到 dest。用 zip 而不是 tar：
    Windows 自带的 tar 版本参差，zipfile 是标准库，稳。"""
    dest.mkdir(parents=True, exist_ok=True)
    z = dest.parent / "prev.zip"
    r = subprocess.run(["git", "-C", str(toplevel), "archive", "--format=zip",
                        "-o", str(z), ref],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(f"✗ git archive {ref} 失败：" + (r.stderr or "").strip()[:300])
        print("  查一下这个 ref 存不存在：git log --oneline -5")
        return False
    with zipfile.ZipFile(z) as zf:
        zf.extractall(dest)
    z.unlink(missing_ok=True)
    return True


# ---------- 读尺子 ----------

def read_json(script: str, args: list):
    """跑一把尺子的 --json 模式，取最后一行 JSON。
    拿不到就返回 None——极端值对一屏内的页本来就 exit 2，那不是错。"""
    r = subprocess.run([sys.executable, str(HERE / script)] + args,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    for line in reversed((r.stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return None


def measure(root: Path, page: str, width: int, browser, mobile: bool) -> dict:
    ts_args = [str(root), "--page", page, "--width", str(width), "--json"]
    ex_args = [str(root), "--page", page, "--width", str(width), "--json"]
    if browser:
        ts_args += ["--browser", browser]
        ex_args += ["--browser", browser]
    return {
        "type": read_json("type_scale.py", ts_args),
        "extreme": read_json("extreme_check.py", ex_args),
    }


# ---------- 摆表格 ----------

def dwidth(s) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(s))


def pad(s, n: int) -> str:
    s = str(s)
    return s + " " * max(0, n - dwidth(s))


def pct(old, new):
    if not old:
        return "—"
    d = (new - old) / old
    if abs(d) < 0.005:
        return "持平"
    return f"{d * 100:+.0f}%"


def compare(old: dict, new: dict, width: int, label: str):
    """返回 (行列表, 退化说明列表)。行 = (指标, 旧值, 新值, 变化, 判)。"""
    rows, bad = [], []
    ot, nt = old["type"], new["type"]
    oe, ne = old["extreme"], new["extreme"]

    def ok(flag):
        return "✓" if flag else "✗ 退"

    if ot and nt:
        o_major, n_major = len(ot["major"]), len(nt["major"])
        rows.append(("主要档位数", f"{o_major} 级", f"{n_major} 级", f"{n_major - o_major:+d}", "不判"))
        rows.append(("最大字号", f"{max(ot['major'] or [0]):g}px",
                     f"{max(nt['major'] or [0]):g}px", "—", "不判"))
        o_p, n_p = len(ot["problems"]), len(nt["problems"])
        flag = n_p <= o_p
        rows.append(("字号问题", f"{o_p} 处", f"{n_p} 处", f"{n_p - o_p:+d}", ok(flag)))
        if not flag:
            bad.append(f"字号问题从 {o_p} 处涨到 {n_p} 处，新版比旧版更不合阶")
        if n_major < o_major and oe and ne and ne["span"] >= oe["span"]:
            rows.append(("· 说明", "—", "—", "—", "合并小级，正确"))

    if oe and ne:
        for key, name, unit, thresh, direction in (
            ("span", "跨度", "倍", SPAN_DROP, -1),
            ("peak", "峰孤立", "倍", PEAK_DROP, -1),
            ("breath", "呼吸落差", "倍", BREATH_DROP, -1),
        ):
            o, n = oe.get(key) or 0, ne.get(key) or 0
            if not o:
                continue
            d = (n - o) / o
            flag = d >= -thresh - 1e-9
            rows.append((name, f"{o:.2f}", f"{n:.2f}", pct(o, n), ok(flag)))
            if not flag:
                bad.append(f"{name} {o:.2f} → {n:.2f}（{pct(o, n)}）——这一改把它压下去了")
        o, n = oe.get("share") or 0, ne.get("share") or 0
        flag = n - o <= SHARE_RISE + 1e-9
        rows.append(("大字占比", f"{o * 100:.0f}%", f"{n * 100:.0f}%",
                     f"{(n - o) * 100:+.0f}pp", ok(flag)))
        if not flag:
            bad.append(f"大字占比 {(n - o) * 100:+.0f} 个百分点——大字写多了就不奢侈")
        o_p, n_p = len(oe["problems"]), len(ne["problems"])
        flag = n_p <= o_p
        rows.append(("极端值问题", f"{o_p} 处", f"{n_p} 处", f"{n_p - o_p:+d}", ok(flag)))
        if not flag:
            bad.append(f"极端值问题从 {o_p} 处涨到 {n_p} 处")
    elif oe and not ne:
        rows.append(("极端值", "可测", "不适用", "—", "跳过"))

    if not rows:
        rows.append(("读数", "—", "—", "—", "没测出来"))
    return rows, bad


def render(rows, width: int, label: str, old_name: str, new_name: str, out=print):
    out(f"\n── {label}（宽 {width}）─────────────────────────────")
    out(f"  旧：{old_name}")
    out(f"  新：{new_name}")
    out("")
    out(f"  {pad('指标', 14)}{pad('旧', 10)}{pad('新', 10)}{pad('变化', 10)}判")
    out("  " + "─" * 56)
    for r in rows:
        out(f"  {pad(r[0], 14)}{pad(r[1], 10)}{pad(r[2], 10)}{pad(r[3], 10)}{r[4]}")


def md_table(rows, label: str, width: int) -> str:
    lines = [f"### {label}（宽 {width}）", "",
             "| 指标 | 旧 | 新 | 变化 | 判 |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} |")
    return "\n".join(lines) + "\n"


def main(argv):
    ap = argparse.ArgumentParser(
        description="改版对照：改之前和改之后各跑一遍尺子，看这一改有没有把对的改坏",
    )
    ap.add_argument("new", nargs="?", default=".", help="新版目录（就是你现在在改的那个）")
    ap.add_argument("--old", help="旧版目录。和 --from 二选一")
    ap.add_argument("--from", dest="from_ref",
                    help="从 git 里取上一版（HEAD / HEAD~1 / 某个 sha）。就地改完时最常用")
    ap.add_argument("--page", default="index.html")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--mobile-width", type=int, default=500)
    ap.add_argument("--no-mobile", action="store_true",
                    help="跳过手机那一栏。只在明确「这页只交桌面版」时用")
    ap.add_argument("--md", help="把对照表写成 markdown，贴进交付说明用")
    ap.add_argument("--browser")
    args = ap.parse_args(argv[1:])

    new_root = Path(args.new).resolve()
    if not (new_root / args.page).exists():
        print(f"✗ 新版找不到入口页：{new_root / args.page}")
        print("  多页站用 --page 指明要对比的那一页。")
        return 2
    if not args.old and not args.from_ref:
        print("✗ 得给一个旧版：--old 旧版目录，或 --from HEAD（从 git 取上一版）")
        print("  就地改完的常规用法：python before_after.py . --from HEAD")
        return 2
    if args.old and args.from_ref:
        print("✗ --old 和 --from 只能给一个。")
        return 2

    tmpdir = None
    if args.from_ref:
        top = git_toplevel(new_root)
        if not top:
            print(f"✗ {new_root} 不在 git 仓库里，--from 取不到上一版。改完请用 --old 指定一份拷贝。")
            return 2
        try:
            rel = new_root.relative_to(top)
        except ValueError:
            print(f"✗ {new_root} 不在仓库 {top} 里面")
            return 2
        tmpdir = Path(tempfile.mkdtemp(prefix="ba-"))
        if not export_ref(top, args.from_ref, tmpdir / "prev"):
            return 2
        old_root = tmpdir / "prev" / rel
        old_name = f"{args.from_ref}（git）"
    else:
        old_root = Path(args.old).resolve()
        old_name = str(old_root)

    if not (old_root / args.page).exists():
        print(f"✗ 旧版找不到入口页：{old_root / args.page}")
        print("  旧版那一份是不是漏了子目录？--old 要给到与新版同层的目录。")
        return 2

    new_name = str(new_root)
    print(f"改版对照：{args.page}")
    print(f"  宽度 {args.width}" + ("" if args.no_mobile else f" + {args.mobile_width}（手机）"))

    md_parts = [f"# 改版对照：{args.page}", "",
                f"- 旧：{old_name}", f"- 新：{new_name}", ""]
    all_bad = []

    old_d = measure(old_root, args.page, args.width, args.browser, False)
    new_d = measure(new_root, args.page, args.width, args.browser, False)
    if not old_d["type"] and not new_d["type"]:
        print("✗ 两边都没读出字号——浏览器没起来，或页面打不开")
        return 2
    rows, bad = compare(old_d, new_d, args.width, "桌面")
    render(rows, args.width, "桌面", old_name, new_name)
    md_parts.append(md_table(rows, "桌面", args.width))
    all_bad += [("桌面", b) for b in bad]

    if not args.no_mobile:
        w = args.mobile_width
        rows_m, bad_m = compare(
            measure(old_root, args.page, w, args.browser, True),
            measure(new_root, args.page, w, args.browser, True),
            w, "手机",
        )
        render(rows_m, w, "手机", old_name, new_name)
        md_parts.append(md_table(rows_m, "手机", w))
        all_bad += [("手机", b) for b in bad_m]

    print("\n" + "=" * 62)
    if all_bad:
        print(f"✗ 有 {len(all_bad)} 项退化。改版把对的改坏了，回去看这几处：\n")
        for where, b in all_bad:
            print(f"  [{where}] {b}")
        print("\n  这几条不放宽：它们量的不是「好不好看」，是「这页还敢不敢大面积留白、")
        print("  敢不敢让一处明显跳出」。让这四件事掉下去，页面就回到中等。")
        if args.md:
            write_md(args.md, md_parts, all_bad)
        return 1

    print("✓ 没有退化。改版要么把某一项推上去了，要么原地没动。")
    print("  可这不等于「更好看了」——尺子只管「平不平」，好不好看还得人看。")
    if args.md:
        write_md(args.md, md_parts, all_bad)
    if tmpdir:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)
    return 0


def write_md(path, parts, bad):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tail = "\n## 结论\n\n"
    if bad:
        tail += f"有 {len(bad)} 项退化：\n\n" + "\n".join(f"- [{w}] {b}" for w, b in bad) + "\n"
    else:
        tail += "没有退化。\n"
    p.write_text("\n".join(parts) + tail, encoding="utf-8")
    print(f"\n  对照表已写到 {p}")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
