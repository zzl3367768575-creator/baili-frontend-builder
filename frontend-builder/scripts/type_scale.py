#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字号阶梯：这页到底用了几级字，相邻两级拉不拉得开。

`build-order.md` 第 ② 道写死了三条判据，一条都没被机器验过：
  · 字号阶梯 3–5 级，「用到第 6 级，说明在用小字号制造精致，那是伪精致」
  · 「相邻两级至少差 1.4 倍，差得少就等于没有这一级」
  · 卡上第 ③ 项要写具体数值（「主标题 128px」），写了就得真的存在

人眼数不出来——**你分不清 15px 和 16px 到底是两级还是一级忘改了**。
浏览器知道：每个元素的 computedStyle.fontSize 都是确定的数。

它怎么数
--------
只数**直接承载文字**的元素（有非空文本子节点的），跳过 display:none。
按字号归组，大于等于 `--major`（默认 18px）的算"主要阶梯"，其余算"小字档"。
主要阶梯判级数和相邻倍率；小字档只判"有没有挤成一团"（相邻差 < 1.1 倍且挤了三档以上）。

为什么把 18px 以下单算
----------------------
`build-order.md` 自己举的例子是 128 / 40 / 20 / 16 / 13——20 到 16 只有 1.25 倍，
按"相邻至少 1.4 倍"这条它自己就不合格。说明那条倍率判据只适用于**撑起层级的大字**，
13–16 这一档是正文尺度的微调，混在一起判永远报警。

用法
----
python type_scale.py <产物目录>
python type_scale.py <产物目录> --claim docs/vision-claim.md
python type_scale.py <产物目录> --major 18 --width 1440

退出码：0 通过 / 1 阶梯超标或承诺未兑现 / 2 没得测
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]

PROBE = """<!doctype html><meta charset="utf-8">
<style>html,body{margin:0;padding:0}iframe{display:block;border:0;width:__W__px;height:6000px}</style>
<iframe id="f" src="__SRC__"></iframe>
<pre id="out">@@TS@@ pending</pre>
<script>
var f = document.getElementById('f'), out = document.getElementById('out');
f.addEventListener('load', function () {
  var d = f.contentDocument, w = f.contentWindow;
  if (!d) { out.textContent = '@@TS@@ {"error":"no-doc"}'; return; }
  f.style.height = (d.documentElement.scrollHeight + 2) + 'px';
  setTimeout(function () {
    var all = d.querySelectorAll('body *'), map = {};
    for (var i = 0; i < all.length; i++) {
      var el = all[i], tag = el.tagName.toLowerCase();
      if (tag === 'script' || tag === 'style' || tag === 'noscript') continue;
      // 示意区里的字不算页面的阶梯：色卡上的 "Aa"、缩略窗口里的假标题，
      // 它们是「物」的一部分，和正文层级没关系。判据用 aria-hidden 和 data-mock，
      // 都是页面自己声明的，脚本不猜。
      if (el.closest('[aria-hidden="true"],[data-mock]')) continue;
      // 只数直接带文字的元素：父容器虽然 textContent 也有字，但它不决定字号
      var hasText = false;
      for (var k = 0; k < el.childNodes.length; k++) {
        var nd = el.childNodes[k];
        if (nd.nodeType === 3 && nd.textContent.trim()) { hasText = true; break; }
      }
      if (!hasText) continue;
      var st = w.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') continue;
      var fs = parseFloat(st.fontSize);
      if (!fs) continue;
      var key = fs.toFixed(1);
      if (!map[key]) {
        map[key] = { fs: fs, n: 0, sample: '', weight: st.fontWeight,
                     cls: (el.className || '').toString().slice(0, 24) };
      }
      map[key].n++;
      if (!map[key].sample) map[key].sample = el.textContent.trim().slice(0, 16);
    }
    var arr = [];
    for (var k in map) arr.push(map[k]);
    arr.sort(function (a, b) { return b.fs - a.fs; });
    out.textContent = '@@TS@@ ' + JSON.stringify({ sizes: arr });
  }, 150);
});
</script>
"""


def find_browser(explicit):
    if explicit:
        return explicit if Path(explicit).exists() else None
    for c in BROWSERS:
        if Path(c).exists():
            return c
    for name in ("msedge", "chrome", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            return p
    return None


def to_uri(p: Path) -> str:
    return "file:///" + str(p.resolve()).replace("\\", "/")


def probe(browser, page: Path, width: int):
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        wrap = t / "ts.html"
        wrap.write_text(PROBE.replace("__W__", str(width)).replace("__SRC__", to_uri(page)),
                        encoding="utf-8")
        r = subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--allow-file-access-from-files", "--force-device-scale-factor=1",
             # 不带这个，带进场动画的标题会停在 opacity:0，被当成「看不见」跳过——
             # 结果量出来的最高一级是 metrics 的 96，而首屏那个 128 不在表里。
             "--force-prefers-reduced-motion",
             f"--window-size={width},1000", "--virtual-time-budget=9000",
             "--user-data-dir=" + str(t / "prof"), "--dump-dom", to_uri(wrap)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=90, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    m = re.search(r"@@TS@@ (\{.*?\})\s*</pre>", r.stdout or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def read_claim(path: Path):
    """从卡里抓第 ③ 项的数字。抓不到就返回 None（不猜）。"""
    if not path.exists():
        return None
    txt = path.read_text(encoding="utf-8", errors="replace")
    # ③ 那一行可能跨行，取 ③ 之后到下一个 ④ / 空行双换行之前
    m = re.search(r"③[^\n]*?(?=\n\s*\n|\n\s*④|\Z)", txt, re.S)
    seg = m.group(0) if m else txt
    nums = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*px", seg)]
    return nums or None


def main() -> int:
    ap = argparse.ArgumentParser(description="字号阶梯：用了几个字号，相邻拉不拉得开")
    ap.add_argument("target")
    ap.add_argument("--page", default="index.html")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--major", type=float, default=18.0,
                    help="多少 px 以上算「主要阶梯」，默认 18")
    ap.add_argument("--max-levels", type=int, default=5)
    ap.add_argument("--min-ratio", type=float, default=1.4)
    ap.add_argument("--claim", help="视觉主张卡路径，验第 ③ 项的数值有没有落地")
    ap.add_argument("--json", action="store_true",
                    help="只吐读数（JSON），给 before_after.py 做改版前后对比用")
    ap.add_argument("--browser")
    args = ap.parse_args()

    root = Path(args.target).resolve()
    page = (root / args.page).resolve()
    print(f"字号阶梯：{page.name}（宽 {args.width}）")
    print("=" * 52)

    if not page.exists():
        print(f"✗ 没有 {page}——用 --page 指定入口页")
        return 2

    browser = find_browser(args.browser)
    if not browser:
        print("✗ 没找到浏览器——计算样式只能在真浏览器里读")
        return 2

    data = probe(browser, page, args.width)
    if not data or data.get("error") or not data.get("sizes"):
        print("✗ 页面没打开，或一个带文字的元素都没取到")
        return 2

    sizes = data["sizes"]
    major = [s for s in sizes if s["fs"] >= args.major]
    small = [s for s in sizes if s["fs"] < args.major]

    print(f"每一行的数字是「字号 × 元素数」，括号里是第一段示例文字：")
    print()
    for s in sizes:
        band = "▍" if s["fs"] >= args.major else " "
        print(f" {band} {s['fs']:>6.1f}px ×{s['n']:<3} {s['sample']}")
    print(f"\n主要阶梯（≥{args.major:g}px）：{len(major)} 级 　"
          f"小字档（<{args.major:g}px）：{len(small)} 档")

    problems = []

    if not major:
        problems.append(f"一个 ≥{args.major:g}px 的字都没有——这页没有「大」")
    elif len(major) > args.max_levels:
        names = " / ".join(f"{s['fs']:g}" for s in major)
        problems.append(f"主要阶梯 {len(major)} 级（{names}），超过 {args.max_levels} 级"
                        "——第 6 级起是在用小字号制造精致，那是伪精致")

    tight = []
    for i in range(len(major) - 1):
        hi, lo = major[i]["fs"], major[i + 1]["fs"]
        if hi / lo < args.min_ratio:
            tight.append((hi, lo, round(hi / lo, 2)))
    for hi, lo, r in tight:
        problems.append(f"{hi:g}px 和 {lo:g}px 只差 {r} 倍（要 ≥{args.min_ratio}）"
                        "——差得少就等于没有这一级，读者只会觉得「字号乱」")

    # 小字档不判倍率（13–16 是正文尺度的微调），只挑「挤成一团」
    crowd = []
    for i in range(len(small) - 1):
        hi, lo = small[i]["fs"], small[i + 1]["fs"]
        if hi - lo < 1.0:
            crowd.append((hi, lo))
    if len(crowd) >= 2:
        pairs = "、".join(f"{a:g}/{b:g}" for a, b in crowd[:3])
        problems.append(f"小字档里有 {len(crowd)} 对差不到 1px（{pairs}）"
                        "——这不是阶梯，是每次改文案时随手写的新数字")

    # 卡上第 ③ 项的数值有没有真的存在
    if args.claim:
        claim_path = Path(args.claim)
        if not claim_path.is_absolute():
            claim_path = root / claim_path
        nums = read_claim(claim_path)
        if nums is None:
            print("\n· 卡上第 ③ 项没抓到位数（或文件不在），这一项跳过——"
                  "不是通过，是没验")
        else:
            have = {round(s["fs"], 1) for s in sizes}
            missing = [n for n in nums if not any(abs(n - h) <= 1.0 for h in have)]
            shown = "、".join(f"{n:g}px" for n in nums)
            if missing:
                bad = "、".join(f"{n:g}px" for n in missing)
                problems.append(f"卡上写了 {shown}，页面上没有 {bad}"
                                "——承诺的那一处过分没落地，或者落地时缩水了")
            else:
                print(f"\n✓ 卡上写的 {shown}，页面上真的在")

    # 给 before_after.py 用的读数。人看的是上面那几行，机器看的是这一段。
    if args.json:
        print(json.dumps({
            "width": args.width,
            "sizes": [{"fs": s["fs"], "n": s["n"]} for s in sizes],
            "major": [s["fs"] for s in major],
            "small": [s["fs"] for s in small],
            "problems": problems,
        }, ensure_ascii=False))
        return 1 if problems else 0

    print()
    if problems:
        for p in problems:
            print(f"  ✗ {p}")
        print()
        print(f"❌ {len(problems)} 处。字号阶梯只解决「层级清楚」，不解决「好看」——")
        print("   先把级数收到 5 级以内，再让相邻差够 1.4 倍，剩下的交给排版间距。")
        return 1

    print("✅ 阶梯干净：级数在限内，相邻拉得开。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
