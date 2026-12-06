#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""定档：这页停在「高级」，还是过了那道坎。

「高级」是减法能到的：去色块、换衬线、统一细线、留白拉到 128px。
方向都对，但都指向同一个终点——越来越少，少到白纸。所以高级有天花板。

「比高级好」只能靠加法，而值钱的加法只有三种：
  ① 一个只有这批内容才有的母题（motif-library）
  ② 一处不讲道理的尺度（peak-library）
  ③ 一份挑不出错的交付（bundle / perf / motion / a11y）

这道脚本把 ①③ 里机器判得了的合成一个档位，②只能人看。
它不加新判据——判据都在各自的门里，这里只做汇总，作用是让你一眼看到
「差哪一口气」，而不是跑完七个脚本对着一屏绿发懵。

用法：
    python grade_check.py <产物目录>
    python grade_check.py <产物目录> --full        # 再加键盘 / 图片尺寸 / 内容压力
    python grade_check.py <产物目录> --json
    python grade_check.py <产物目录> --width 1440 --mobile-width 500

退出码：
    0 比高级好
    1 高级（工程没问题，但尺度还没过分）
    2 合格（工程过关，但这页是平的）
    3 不合格（交付有硬伤）
    4 量不出来（没有浏览器 / 页面打不开）
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# 跨度门槛必须跟 extreme_check 的 span_floor() 一致：窄屏本来就装不下
# 5.5 倍的字，一刀切会把已经达标的移动端判成"不够狠"。
# 峰孤立 / 大字占比 / 呼吸落差三条不放宽——它们跟屏宽无关。
LUXURY = {"peak": 1.6, "share": 0.12, "breath": 1.6}
HIGH = {"peak": 1.4, "share": 0.18, "breath": 1.3}


def span_floor(width):
    if width >= 1200:
        return 5.5
    if width >= 768:
        return 4.0
    return 3.0


def call(script, args):
    res = subprocess.run(
        [sys.executable, str(HERE / script)] + args,
        capture_output=True, text=True, encoding="utf-8",
    )
    return res.returncode, (res.stdout or "") + (res.stderr or "")


def extreme(root, width):
    code, out = call("extreme_check.py", [str(root), "--width", str(width), "--json"])
    for line in reversed(out.strip().splitlines()):
        line = line.strip()
        if line.startswith('{"width"'):
            try:
                return json.loads(line), code
            except json.JSONDecodeError:
                pass
    return None, code


def verdict_of(m):
    if not m:
        return None
    span, peak = m.get("span"), m.get("peak")
    share, breath = m.get("share"), m.get("breath")
    if None in (span, peak, share):
        return None
    floor = span_floor(m.get("width") or 1440)
    # 呼吸落差 = 最大留白 / 最小留白。一屏之内区块少于三个时，extreme 根本
    # 测不出峰值，会报 0——「测不到」不是「零落差」。把两者混为一谈，
    # 所有单屏页都会被冤成「合格」，而单屏页恰恰是最敢在一处过分的。
    breath_na = breath in (None, 0)
    lux_breath = breath_na or breath >= LUXURY["breath"]
    high_breath = breath_na or breath >= HIGH["breath"]
    if span >= floor and peak >= LUXURY["peak"] and share <= LUXURY["share"] and lux_breath:
        return "luxury"
    if span >= floor * 0.72 and peak >= HIGH["peak"] and share <= HIGH["share"] and high_breath:
        return "high"
    return "flat"


def mark(ok):
    return "✓" if ok else "✗"


def main():
    ap = argparse.ArgumentParser(description="定档：高级之上还有没有东西")
    ap.add_argument("project_dir", nargs="?", default=".")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--mobile-width", type=int, default=500)
    ap.add_argument("--full", action="store_true", help="再加键盘 / 图片尺寸 / 内容压力")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    root = Path(args.project_dir).resolve()
    if not root.exists():
        print(f"目录不存在：{root}")
        sys.exit(4)

    # ---- ③ 交付 ----
    gates = []
    for script, label, extra in (
        ("bundle_check.py", "交付包（断链/绝对路径/大小写）", []),
        ("perf_check.py", "打开速度（体积/单图/字体）", []),
        ("motion_check.py", "动效（时长档/掉帧/减弱兜底）", []),
    ):
        code, out = call(script, [str(root)] + extra)
        gates.append((label, code, out))

    if args.full:
        for script, label in (
            ("a11y_check.py", "键盘与触摸目标"),
            ("image_fit.py", "图片尺寸"),
            ("stress_check.py", "内容压力"),
        ):
            code, out = call(script, [str(root)])
            gates.append((label, code, out))

    hard = [(l, o) for l, c, o in gates if c == 1]
    unknown = [(l, o) for l, c, o in gates if c not in (0, 1)]

    # ---- ① 尺度的奢侈 ----
    desk, code_d = extreme(root, args.width)
    mob, code_m = extreme(root, args.mobile_width)
    v_d, v_m = verdict_of(desk), verdict_of(mob)

    if desk is None and mob is None:
        # extreme_check 对后台和极短页退 2：它们本来就不谈「一处过分」。
        # 后台看信息密度，小店单页看可信度——拿尺寸奢侈去量它们，是尺子用错了地方。
        if code_d == 2 or code_m == 2:
            grade, code = "不适用", 0
            print(f"定档 · {root.name}\n")
            print("  这类页面不按「尺寸奢侈」定档：")
            print("    后台看信息密度、状态完整、表格可读（preflight 第 ②–④ 道）")
            print("    小店单页看可信度：电话、地址、营业时间、真实照片")
            print("  拿 5.5 倍的字去量一张后台表格，是把尺子用错了地方。")
            print(f"\n档位判定：{grade}")
            sys.exit(code)
        grade, code = "量不出来", 4
    elif hard:
        grade, code = "不合格", 3
    elif v_d == "luxury" and (v_m in (None, "luxury")):
        grade, code = "比高级好", 0
    elif v_d in ("luxury", "high") or v_m in ("luxury", "high"):
        grade, code = "高级", 1
    else:
        grade, code = "合格", 2

    if args.json:
        print(json.dumps({
            "grade": grade,
            "desktop": desk,
            "mobile": mob,
            "gates": [{"label": l, "exit": c} for l, c, _ in gates],
            "hard": [l for l, _ in hard],
        }, ensure_ascii=False, indent=2))
        sys.exit(code)

    def fmt(m):
        if not m:
            return "量不出来"
        return (f"跨度 {m['span']:.1f} 倍 · 峰孤立 {m['peak']:.1f} · "
                f"大字 {m['share']*100:.0f}% · 呼吸 {m['breath']:.1f}")

    print(f"定档 · {root.name}")
    print()
    print(f"  ① 面积的奢侈      {mark(v_d == 'luxury')} 桌面 {fmt(desk)}")
    print(f"                    {mark(v_m == 'luxury')} 移动 {fmt(mob)}")
    print("  ② 工艺的准确      —— 机器判不了，四条人判（worth-it.md 第 2 节）")
    ok_gates = not hard and not unknown
    print(f"  ③ 交付的无可指摘  {mark(ok_gates)} " +
          ("、".join(l for l, _, _ in gates) if ok_gates else "见下"))
    print()

    if hard:
        for label, out in hard:
            first = next((ln.strip() for ln in out.splitlines() if ln.strip().startswith(("✗", "[ERROR]"))), "")
            print(f"  ✗ {label}：{first[:100]}")
        print()
    if unknown:
        for label, out in unknown:
            print(f"  ? {label}：没测成（不是通过）——{out.strip().splitlines()[-1][:90] if out.strip() else ''}")
        print()

    # ---- 差哪一口气 ----
    gaps = []
    if v_d != "luxury" and desk:
        floor_d = span_floor(desk.get("width") or 1440)
        if desk["span"] < floor_d:
            gaps.append(f"跨度 {desk['span']:.1f} 倍，要 ≥{floor_d:g}——还没有一处真的撑起来")
        if desk["peak"] < LUXURY["peak"]:
            gaps.append(f"峰孤立 {desk['peak']:.1f}，要 ≥1.6——最大那档不够孤立，是整体偏大")
        if desk["share"] > LUXURY["share"]:
            gaps.append(f"大字占 {desk['share']*100:.0f}%，要 ≤12%——不是一处过分，是全文在喊")
        if desk["breath"] < LUXURY["breath"]:
            gaps.append(f"呼吸落差 {desk['breath']:.1f}，要 ≥1.6——留白太均匀，间距处处相等")
    if not args.full:
        gaps.append("③ 还有三项没跑（键盘 / 图片尺寸 / 内容压力），加 --full")
    gaps.append("② 母题、颜色出处、一处不完美、换掉标题还成立吗——这四条自己填")

    print(f"档位判定：{grade}")
    if gaps:
        print("差：")
        for g in gaps:
            print(f"  · {g}")
    if grade == "比高级好":
        print("  这三支点都立住了。剩下只有一件事：② 是不是你自己骗自己。")

    sys.exit(code)


if __name__ == "__main__":
    main()
