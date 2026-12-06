#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""明度阶梯检查：从上到下，相邻两块底色分不分得开。

`skeleton-plan.md` 1.0 的第 ④ 项要求把整页按底色写成一条序列，并写死了判据——
「深色页上差 4 级肉眼分不出，要 8–10 级」「同一个色值连写三遍，就是这页没往下走」。

这条判据一直没人验。`contrast_check.py` 明确说它「只列色值，不判谁挨着谁」，
而人眼对着两张截图比"这块到底比那块亮几个点"根本比不出来。结果就是
`tech-page` 第 22 个提交才补掉的那个事故：**四个区块一个色，光晕白做**。

这个脚本把话说死：
  1. 打开页面，按垂直位置把顶层区块排成一条
  2. 取每块的**实际**底色（没设背景就沿父级往上找），换成 HSL 的 L（0–100）
  3. 相邻两块合并同色（差 < 1 视为同一段），再看相邻段差

阈值跟着页面基调走：深色页（平均 L < 40）差 < 8 报，浅色页差 < 5 报。
用 L 不用 WCAG 相对亮度，因为 L 更接近「看着差多少」——理由见 contrast_check.lightness。

用法
----
python ladder_check.py <产物目录>
python ladder_check.py <产物目录> --page index.html --width 1440
python ladder_check.py <产物目录> --browser "C:\\...\\msedge.exe"

退出码：0 通过 / 1 有相邻段太近 / 2 没得测（没有 section、没有浏览器）
**2 不算通过**——取不到区块就说明这页没按 ① 骨架用 section 分块，
那"从上到下的序列"这句话在产品里根本不存在。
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contrast_check import lightness, parse_color  # noqa: E402

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
]

# 顶层区块的选择器。① 骨架那道要求用语义标签分块，所以这里只认它们——
# 全靠 div 搭的页面会在退出码 2 上停住，这本身就是个该修的问题。
BAND_SEL = "header, nav, main > section, main > article, body > section, " \
           "body > article, footer, body > div[data-band]"

PROBE = """<!doctype html><meta charset="utf-8">
<style>html,body{margin:0;padding:0}iframe{display:block;border:0;width:__W__px;height:6000px}</style>
<iframe id="f" src="__SRC__"></iframe>
<pre id="out">@@LD@@ pending</pre>
<script>
var f = document.getElementById('f'), out = document.getElementById('out');
f.addEventListener('load', function () {
  var d = f.contentDocument, w = f.contentWindow;
  if (!d) { out.textContent = '@@LD@@ {"error":"no-doc"}'; return; }
  // 先把 iframe 撑到整页高，rect 才是文档坐标而不是视口坐标
  f.style.height = (d.documentElement.scrollHeight + 2) + 'px';

  setTimeout(function () {
    function bgOf(el) {
      var e = el;
      while (e && e.nodeType === 1) {
        var c = w.getComputedStyle(e).backgroundColor;
        if (c && c !== 'transparent' && !/rgba\\(\\s*0,\\s*0,\\s*0,\\s*0\\s*\\)/.test(c)) return c;
        e = e.parentElement;
      }
      return 'rgb(255,255,255)';
    }
    var els = [].slice.call(d.querySelectorAll('__SEL__'));
    var items = [], seen = [];
    for (var i = 0; i < els.length; i++) {
      var el = els[i], r = el.getBoundingClientRect();
      if (r.height < 60) continue;                       // 分隔条、细线不算一段
      if (w.getComputedStyle(el).display === 'none') continue;
      // 被祖先区块整个包住的，不单算（避免 section 套 section 时重复）
      var dup = false;
      for (var j = 0; j < seen.length; j++) {
        var o = seen[j];
        if (r.top >= o.top - 1 && r.bottom <= o.bottom + 1) { dup = true; break; }
      }
      if (dup) continue;
      seen.push(r);
      items.push({
        top: Math.round(r.top + w.scrollY),
        h: Math.round(r.height),
        bg: bgOf(el),
        tag: el.tagName.toLowerCase(),
        cls: (el.className || '').toString().slice(0, 32)
      });
    }
    items.sort(function (a, b) { return a.top - b.top; });
    out.textContent = '@@LD@@ ' + JSON.stringify({ items: items });
  }, 120);
});
</script>
"""


def find_browser(explicit: str | None) -> str | None:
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


def probe(browser: str, page: Path, width: int):
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        wrap = t / "ladder.html"
        wrap.write_text(
            PROBE.replace("__W__", str(width))
                 .replace("__SRC__", to_uri(page))
                 .replace("__SEL__", BAND_SEL),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--allow-file-access-from-files", "--force-device-scale-factor=1",
             f"--window-size={width},1000", "--virtual-time-budget=9000",
             "--user-data-dir=" + str(t / "prof"), "--dump-dom", to_uri(wrap)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=90,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        dom = proc.stdout or ""
    m = re.search(r"@@LD@@ (\{.*?\})\s*</pre>", dom, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def merge(items):
    """同色相邻合并成一段——nav 透明、hero 和 tree 同一个底，人看到的是同一段。"""
    bands = []
    for it in items:
        rgb = parse_color(it["bg"]) or (255, 255, 255)
        L = lightness(rgb)
        name = it["tag"] + ("." + it["cls"] if it["cls"] else "")
        if bands and abs(bands[-1]["L"] - L) < 1:
            bands[-1]["h"] += it["h"]
            bands[-1]["n"] += 1
            bands[-1].setdefault("tags", [bands[-1]["tag"]]).append(name)
        else:
            bands.append({"L": L, "h": it["h"], "n": 1, "bg": it["bg"],
                          "tag": name, "tags": [name], "cls": it["cls"]})
    return bands


def main() -> int:
    ap = argparse.ArgumentParser(
        description="明度阶梯：从上到下相邻区块的底色分不分得开")
    ap.add_argument("target", help="产物目录")
    ap.add_argument("--page", default="index.html", help="入口页，默认 index.html")
    ap.add_argument("--width", type=int, default=1440, help="桌面宽度，默认 1440")
    ap.add_argument("--browser", help="浏览器可执行文件路径，不给就自动找")
    args = ap.parse_args()

    root = Path(args.target).resolve()
    page = (root / args.page).resolve()
    print(f"明度阶梯：{page.name}（宽 {args.width}）")
    print("=" * 52)

    if not page.exists():
        print(f"✗ 没有 {page}——路径不对，用 --page 指定入口页")
        return 2

    browser = find_browser(args.browser)
    if not browser:
        print("✗ 没找到浏览器（Edge / Chrome）。这条检查必须在真浏览器里量——"
              "计算样式拿不到，明度就只能是猜的")
        return 2

    data = probe(browser, page, args.width)
    if not data or data.get("error"):
        print("✗ 页面没打开或读不到 DOM")
        return 2
    items = data.get("items") or []
    if not items:
        print(f"✗ 一个区块都没取到。选择器是语义标签（{BAND_SEL.split(',')[0]} 起），"
              "整页用 div 搭的页面在这里没有「段」")
        print("  → 回 ① 骨架：区块用 <section>，别用 div 套 div")
        return 2

    bands = merge(items)
    avg_L = round(sum(b["L"] for b in bands) / len(bands))
    dark = avg_L < 40
    limit = 8 if dark else 5
    print(f"整页基调：平均 L={avg_L}（{'深色' if dark else '浅色'}页），"
          f"相邻两段至少差 {limit}")
    print()

    print("  段   L    高度    底色                 来源")
    for i, b in enumerate(bands, 1):
        src = " + ".join(b["tags"]) if b.get("tags") else b["tag"]
        if b["n"] > 1:
            src += f"（{b['n']} 块）"
        print(f"  {i:>2}  {b['L']:>3}  {b['h']:>5}  {b['bg']:<20} {src}")

    print()
    seq = " → ".join(str(b["L"]) for b in bands)
    print(f"实测序列：{seq}")

    bad = []
    for i in range(len(bands) - 1):
        d = abs(bands[i]["L"] - bands[i + 1]["L"])
        if d < limit:
            bad.append((i + 1, bands[i]["L"], bands[i + 1]["L"], d))

    print()
    if bad:
        for i, a, b_, d in bad:
            print(f"  ✗ 第 {i} 段和第 {i+1} 段只差 {d} 级（{a} vs {b_}）——"
                  "肉眼读作同一块")
        print()
        print(f"❌ {len(bad)} 处阶梯太浅。两个办法，别混着用：")
        print("   ① 换底色：把其中一段抬 8–10 级（深色页一路黑，就抬成 #17171c 这种）")
        print("   ② 靠材质分：加一条 1px 边线、一块光晕、一段网格——但材质只能补一处，"
              "整页都靠材质分，等于没分")
        return 1

    print(f"✅ {len(bands)} 段全部拉开 ≥{limit} 级。")
    if len(bands) >= 3 and len(set(b["L"] for b in bands)) == 1:
        print("  ⚠ 只有一种底色——「同一个色值连写三遍就是没往下走」，看看是不是漏了填充")
    print("  · 量的是段落之间。卡片、高亮块这类嵌在段落里的深色块不在此列——"
          "那些归 5.6 对人眼。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
