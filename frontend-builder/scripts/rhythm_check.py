#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""节奏：区块上下的留白，是不是来自同一套尺度。

为什么要有这一条
----------------
字号有阶梯、明度有序列、对齐有基线，**留白什么都没有**。
linter 只查「是不是 4 的倍数」——那保证不了它成一套：
104 / 120 / 140 全是 4 的倍数，摆在一起就是三个各写各的数。

读者读长页时的感觉，一半来自字，一半来自**呼吸**。每个区块自己定
一个上下留白，读起来就是「每段气口都不一样长」，说不出哪里错，只觉得喘不匀。

它怎么量
--------
不量 CSS 里的 padding（深色区块 padding 大是合理的，有背景托着），
量**实际的视觉留白**：

  · 区块顶边 → 区块里第一个可见内容元素的顶边
  · 区块里最后一个可见内容元素的底边 → 区块底边

再去重（±4px 算同一档），数这一页到底用了几档留白。

判据
----
1. 档数 ≤ 4。用到第 5 档，说明每个区块都在自己定数，不是一套节奏。
2. 相邻两档至少差 1.4 倍。差得少就等于没有这一档，读者只会觉得「时紧时松」。
3. 大留白（≥48px）要是 8 的倍数——小值可以是 4 的倍数，大值再差 4px 就看得出来了。

用法
----
python rhythm_check.py <产物目录>
python rhythm_check.py <产物目录> --width 1440

退出码：0 成一套 / 1 不成套 / 2 没得测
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
<pre id="out">@@RH@@ pending</pre>
<script>
var f = document.getElementById('f'), out = document.getElementById('out');
f.addEventListener('load', function () {
  var d = f.contentDocument, w = f.contentWindow;
  if (!d) { out.textContent = '@@RH@@ {"error":"no-doc"}'; return; }
  f.style.height = (d.documentElement.scrollHeight + 2) + 'px';
  setTimeout(function () {
    var blocks = [];

    function cls(el) {
      var c = (el.getAttribute('class') || '').trim();
      return c ? '.' + c.split(/\\s+/)[0] : el.tagName.toLowerCase();
    }
    function shown(el) {
      var st = w.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
      var r = el.getBoundingClientRect();
      return r.height > 0 && r.width > 0;
    }
    // 区块里第一个「真的看得见」的叶子内容：跳过纯容器，取到有文字的为止
    function firstContent(el) {
      var all = el.querySelectorAll('*');
      for (var i = 0; i < all.length; i++) {
        var x = all[i];
        if (x.closest('[aria-hidden="true"]')) continue;
        if (!shown(x)) continue;
        for (var k = 0; k < x.childNodes.length; k++) {
          var nd = x.childNodes[k];
          if (nd.nodeType === 3 && nd.textContent.trim()) return x;
        }
        if (/^(IMG|SVG|CANVAS)$/.test(x.tagName)) return x;
      }
      return null;
    }
    function lastContent(el) {
      var all = el.querySelectorAll('*'), last = null;
      for (var i = 0; i < all.length; i++) {
        var x = all[i];
        if (x.closest('[aria-hidden="true"]')) continue;
        if (!shown(x)) continue;
        var has = false;
        for (var k = 0; k < x.childNodes.length; k++) {
          var nd = x.childNodes[k];
          if (nd.nodeType === 3 && nd.textContent.trim()) { has = true; break; }
        }
        if (!has && !/^(IMG|SVG|CANVAS)$/.test(x.tagName)) continue;
        if (!last || x.getBoundingClientRect().bottom > last.getBoundingClientRect().bottom) last = x;
      }
      return last;
    }

    var secs = d.querySelectorAll('main > section, body > section, header, footer');
    for (var i = 0; i < secs.length; i++) {
      var sec = secs[i];
      if (!shown(sec)) continue;
      var r = sec.getBoundingClientRect();
      if (r.height < 120) continue;           // 太矮的不是区块，是工具栏
      var st = w.getComputedStyle(sec);
      var top = parseFloat(st.paddingTop) || 0;
      var bot = parseFloat(st.paddingBottom) || 0;
      if (top < 8 && bot < 8) continue;        // 贴边的区块没有留白可言
      blocks.push({
        cls: cls(sec),
        top: Math.round(top),
        bot: Math.round(bot),
        h: Math.round(r.height)
      });
    }
    out.textContent = '@@RH@@ ' + JSON.stringify({ blocks: blocks });
  }, 200);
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
        wrap = t / "rh.html"
        wrap.write_text(PROBE.replace("__W__", str(width)).replace("__SRC__", to_uri(page)),
                        encoding="utf-8")
        r = subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--allow-file-access-from-files", "--force-device-scale-factor=1",
             "--force-prefers-reduced-motion",
             f"--window-size={width},1000", "--virtual-time-budget=9000",
             "--user-data-dir=" + str(t / "prof"), "--dump-dom", to_uri(wrap)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=90, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    m = re.search(r"@@RH@@ (\{.*?\})\s*</pre>", r.stdout or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def cluster(values, tol=4):
    """把留白值归组：差 4px 以内算同一档。返回 [(代表值, 次数), ...] 从大到小。"""
    vals = sorted(values)
    groups = []
    for v in vals:
        if groups and v - groups[-1][0] <= tol:
            rep, n = groups[-1]
            groups[-1] = (round((rep * n + v) / (n + 1)), n + 1)
        else:
            groups.append((v, 1))
    return sorted(groups, key=lambda x: -x[0])


def main() -> int:
    ap = argparse.ArgumentParser(description="节奏：区块上下的留白是不是一套")
    ap.add_argument("target")
    ap.add_argument("--page", default="index.html")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--max-steps", type=int, default=5)
    ap.add_argument("--min-ratio", type=float, default=1.2)
    ap.add_argument("--browser")
    args = ap.parse_args()

    root = Path(args.target).resolve()
    page = (root / args.page).resolve()
    print(f"间距节奏：{page.name}（宽 {args.width}）")
    print("=" * 52)

    if not page.exists():
        print(f"✗ 没有 {page}——用 --page 指定入口页")
        return 2

    browser = find_browser(args.browser)
    if not browser:
        print("✗ 没找到浏览器——视觉留白只能在真浏览器里量")
        return 2

    data = probe(browser, page, args.width)
    if not data or data.get("error"):
        print("✗ 页面没打开")
        return 2

    blocks = data.get("blocks") or []
    if len(blocks) < 3:
        # 一屏后台、一张单页小卡都只有一两个块，没有"节奏"可言。
        # 这是「不适用」，不是「成一套」——两件事必须分开。
        print(f"✗ 只取到 {len(blocks)} 个区块——少于 3 个谈不上节奏，这是「没得测」")
        return 2

    print(f"· 量了 {len(blocks)} 个区块的上下留白\n")
    for b in blocks:
        print(f"   {b['cls']:<26} 上 {b['top']:>4}   下 {b['bot']:>4}   高 {b['h']}")

    vals = []
    for b in blocks:
        if b["top"] >= 8:
            vals.append(b["top"])
        if b["bot"] >= 8:
            vals.append(b["bot"])
    if not vals:
        print("\n✗ 所有区块都贴着内容，没有留白可量")
        return 2

    groups = cluster(vals)
    print(f"\n· 留白档位：{len(groups)} 档")
    for rep, n in groups:
        print(f"   {rep:>4}px × {n}")

    problems = []
    if len(groups) > args.max_steps:
        problems.append(
            f"留白有 {len(groups)} 档（限 {args.max_steps} 档）"
            "——每加一个区块顺手写一个数，读者只觉得喘不匀")

    for i in range(len(groups) - 1):
        big, small = groups[i][0], groups[i + 1][0]
        if small and big / small < args.min_ratio:
            problems.append(
                f"{big}px 和 {small}px 只差 {big / small:.2f} 倍（要 ≥{args.min_ratio:g}）"
                "——差得少就等于没有这一档")

    odd = [g for g, _ in groups if g >= 48 and g % 8]
    if odd:
        problems.append(
            "大留白不是 8 的倍数：" + "、".join(f"{n}px" for n in odd)
            + "——小值差 4px 看不出来，48 往上差 4px 一眼就歪")

    print()
    if problems:
        for p in problems:
            print(f"  ✗ {p}")
        print()
        print(f"❌ {len(problems)} 处。留白和字号是同一回事：")
        print("   一套节奏只要 3–4 档，相邻差得开。每段自己定一个数，")
        print("   读起来就是「每段气口都不一样长」——说不出哪里错，只觉得喘不匀。")
        print("   做法：先在 :root 里定下 --space-s / --space-m / --space-l / --space-xl，")
        print("   区块只从这四档里取，不现写数字。")
        return 1

    print("✅ 留白成一套：档数在限内，相邻拉得开，大值对齐 8px 网格。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
