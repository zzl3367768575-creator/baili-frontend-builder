#!/usr/bin/env python3
"""全部模板全量自检：字号阶梯 + 明度阶梯 + 对齐 + 留白节奏 + 极端值。

为什么单独有这一个脚本：
type_scale.py 和 ladder_check.py 每次只量一个目录，而技能自带全部模板。
「模板自己达不达标」这件事从来没被系统查过——上一轮挨个手跑，五套里四套
不达标（quote-sheet 14 级、landing-page 6 级、admin 26/22/18.72 差 1.18 倍）。
模板差一截，等于把「差一截」教给每个抄它的人。

用法：
    python assets_check.py                   # 全跑
    python assets_check.py --only quote-sheet
    python assets_check.py --browser "C:/.../msedge.exe"

退出码：
    0  全过
    1  有模板不达标
    2  一套都没找到（不是通过）
"""

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets"

# 哪些模板不适合量明度序列：整页只有一张纸，没有「换段」这回事。
# 写在这里而不是靠退出码猜——SKIP 和 FAIL 必须是两回事，也不能混进 PASS。
NO_LADDER = {"shop-one-pager": "整页一屏，没有换段"}


def _run(script: str, target: Path, extra: list) -> tuple:
    cmd = [sys.executable, str(HERE / script), str(target)] + extra
    p = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _key_lines(out: str, limit: int = 3, rc: int = 0) -> list:
    """从输出里挑出结论行，用于失败时说明为什么。"""
    keep = []
    for line in out.splitlines():
        s = line.strip()
        if rc != 2 and (s.startswith("✗") or s.startswith("❌")):
            keep.append(s)
        elif any(k in s for k in ("主要阶梯", "实测序列", "比了", "留白档位", "峰孤立", "跨度", "大字")):
            keep.append(s)
    return keep[:limit]


def main() -> int:
    ap = argparse.ArgumentParser(description="全部模板的字号与明度全量自检")
    ap.add_argument("--browser", help="浏览器可执行文件路径，不给就自动找")
    ap.add_argument("--only", help="只跑某一套（目录名）")
    args = ap.parse_args()

    if not ASSETS.is_dir():
        print(f"✗ 找不到 assets 目录：{ASSETS}")
        return 2

    sets = sorted(d for d in ASSETS.iterdir()
                  if d.is_dir() and (d / "index.html").exists())
    if args.only:
        sets = [d for d in sets if d.name == args.only]
    if not sets:
        print("✗ 没有可测的模板（assets/*/index.html）——这个是没得测，不是通过")
        return 2

    extra = ["--browser", args.browser] if args.browser else []

    print(f"全部模板自检：{len(sets)} 套\n{'=' * 60}")
    fails, skips, details = 0, 0, []

    for d in sets:
        rc_t, out_t = _run("type_scale.py", d, extra)
        rc_a, out_a = _run("align_check.py", d, extra)
        rc_r, out_r = _run("rhythm_check.py", d, extra)
        rc_e, out_e = _run("extreme_check.py", d, extra)
        if d.name in NO_LADDER:
            rc_l, out_l, note = 0, "", f"SKIP（{NO_LADDER[d.name]}）"
            skips += 1
        else:
            rc_l, out_l = _run("ladder_check.py", d, extra)
            if rc_l == 2:
                note = "SKIP（脚本没量到段落）"
                skips += 1
            elif rc_l == 0:
                note = "明度 ✓"
            else:
                note = "明度 ✗"

        def mark(rc, ok="✓", skip_ok=True):
            if rc == 0:
                return ok
            return "SKIP" if (rc == 2 and skip_ok) else "✗"

        t_state = "字号 " + mark(rc_t)
        a_state = "对齐 " + mark(rc_a)
        r_state = "节奏 " + mark(rc_r)
        e_state = "峰值 " + mark(rc_e)
        if rc_a == 2:
            skips += 1
        if rc_r == 2:
            skips += 1
        if rc_e == 2:
            skips += 1

        print(f"\n▍ {d.name}")
        print(f"   {t_state}　{note}　{a_state}　{r_state}　{e_state}")
        lines = _key_lines(out_t)
        if d.name not in NO_LADDER:
            lines += _key_lines(out_l)
        lines += _key_lines(out_a, rc_a) + _key_lines(out_r, rc_r) + _key_lines(out_e, rc_e)
        for line in lines:
            print(f"     {line}")

        bad = rc_t != 0 or rc_a not in (0, 2) or rc_r not in (0, 2) or rc_e not in (0, 2) or \
              (d.name not in NO_LADDER and rc_l not in (0, 2))
        if bad:
            fails += 1
            details.append(d.name)

    print(f"\n{'=' * 60}")
    print(f"通过 {len(sets) - fails} / {len(sets)}　跳过 {skips}　不达标 {fails}")

    if fails:
        print(f"\n❌ 不达标：{'、'.join(details)}")
        print("   模板自己不达标，等于把不达标教给每个抄它的人。")
        print("   先改模板，再谈规范——规范写十遍，不如模板做对一遍。")
        return 1

    print(f"\n✅ {len(sets)} 套模板都站得住：字号成阶、明度分段、排得成线、呼吸成拍、有一处够狠。")
    if skips:
        print("   （跳过的那几项没验到，不算通过。）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
