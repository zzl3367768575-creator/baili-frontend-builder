#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对齐：同一排的卡片，底边有没有齐。

为什么要有这一条
----------------
前面六个量尺（lint / 对比度 / 明度 / 字号 / preflight / 留痕）全在判
「有没有病」——有没有违规写法、对比够不够、级数超没超。**没有一条在判
「排得整不整齐」**。而「对不齐」恰恰是排版看起来廉价最直接的原因：
读者说不出哪里错了，但一眼就觉得没做完。

上一轮人眼看出 landing-page 右侧两张卡片底边差一截，手上没有工具能查，
只能靠眼睛——眼睛在长页面上会疲劳，第 4 屏之后基本靠猜。

它怎么判
--------
在真浏览器里找所有 flex-row / grid 容器，取直接子元素，只看**视觉容器**
（有背景色 / 边框 / 阴影 / 圆角之一的，纯文字块不算——纯文字的底边本来
就不该齐，内容长度不同）。

按 top 分排（±2px 算同一排），同一排里若底边最大差超过 2px，报。
判定用的是 `getBoundingClientRect`，量的是渲染结果，不是 CSS 文本。

为什么是 2px
------------
亚像素渲染会让真正的同高元素差 0.5–1px，这是正常的。差到 2px 以上，
人眼在正常字号下能看出来；差 24px 那种，整排都是斜的。

用法
----
python align_check.py <产物目录>
python align_check.py <产物目录> --page index.html --width 1440

退出码：0 齐 / 1 有不齐 / 2 没得测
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
<pre id="out">@@AL@@ pending</pre>
<script>
var f = document.getElementById('f'), out = document.getElementById('out');
f.addEventListener('load', function () {
  var d = f.contentDocument, w = f.contentWindow;
  if (!d) { out.textContent = '@@AL@@ {"error":"no-doc"}'; return; }
  f.style.height = (d.documentElement.scrollHeight + 2) + 'px';
  setTimeout(function () {
    var rows = [], edges = [], seen = 0, pairs = 0;

    function cls(el) {
      var c = (el.getAttribute('class') || '').trim();
      return c ? '.' + c.split(/\\s+/)[0] : el.tagName.toLowerCase();
    }

    function visual(st) {
      // 「有面」才算卡片：有底、四边有线、有影、有圆角。
      // 单边线（border-top 之类）是分隔线，不是容器——一列带分隔线的文字，
      // 底边本来就不该齐：内容长的就长，那是编辑排版，不是 bug。
      // landing-page 的 .features 就是这么被误报的：两列差 171px，
      // 差的是内容量，不是没排。
      var bg = st.backgroundColor && st.backgroundColor !== 'rgba(0, 0, 0, 0)'
               && st.backgroundColor !== 'transparent';
      var bd = parseFloat(st.borderTopWidth) > 0 && parseFloat(st.borderBottomWidth) > 0
               && parseFloat(st.borderLeftWidth) > 0 && parseFloat(st.borderRightWidth) > 0;
      var sh = st.boxShadow && st.boxShadow !== 'none';
      var rd = parseFloat(st.borderTopLeftRadius) > 0;
      return bg || bd || sh || rd;
    }

    var boxes = d.querySelectorAll('body *');
    for (var i = 0; i < boxes.length; i++) {
      var box = boxes[i];
      if (box.closest('[aria-hidden="true"],[data-mock]')) continue;
      var bst = w.getComputedStyle(box);
      var isFlex = bst.display === 'flex' || bst.display === 'inline-flex';
      var isGrid = bst.display === 'grid' || bst.display === 'inline-grid';
      if (!isFlex && !isGrid) continue;
      if (isFlex && bst.flexDirection.indexOf('row') !== 0) continue;

      var kids = [];
      for (var j = 0; j < box.children.length; j++) {
        var k = box.children[j];
        var ks = w.getComputedStyle(k);
        if (ks.display === 'none' || ks.visibility === 'hidden') continue;
        if (ks.position === 'absolute' || ks.position === 'fixed') continue;
        var r = k.getBoundingClientRect();
        if (r.width < 24 || r.height < 24) continue;
        if (!visual(ks)) continue;
        kids.push({ cls: cls(k), top: r.top, bottom: r.bottom, h: r.height });
      }
      if (kids.length < 2) continue;
      seen++;

      // 按 top 分排：±2px 算同一排（亚像素渲染会让同高元素差不到 1px）
      kids.sort(function (a, b) { return a.top - b.top; });
      var bands = [];
      for (var m = 0; m < kids.length; m++) {
        var cur = kids[m], put = false;
        for (var n = 0; n < bands.length; n++) {
          if (Math.abs(bands[n].top - cur.top) <= 2) { bands[n].items.push(cur); put = true; break; }
        }
        if (!put) bands.push({ top: cur.top, items: [cur] });
      }

      for (var b = 0; b < bands.length; b++) {
        var it = bands[b].items;
        if (it.length < 2) continue;
        var lo = Infinity, hi = -Infinity;
        for (var q = 0; q < it.length; q++) {
          if (it[q].bottom < lo) lo = it[q].bottom;
          if (it[q].bottom > hi) hi = it[q].bottom;
        }
        if (hi - lo > 2) {
          rows.push({
            parent: cls(box),
            gap: Math.round(hi - lo),
            items: it.map(function (x) {
              return { cls: x.cls, top: Math.round(x.top), bottom: Math.round(x.bottom), h: Math.round(x.h) };
            })
          });
        }
      }
    }
    // ---- 2. 纵向重复条目：同一组里的同名元素，左右边缘该落在同一条线上 ----
    // 报价单三行价格、价目表四行规格、步骤列表五步——这类"一组同类条目"，
    // 第 2 条的左边缘比第 1 条偏 8px，读者说不上来，但整张单子就是散的。
    var alls = d.querySelectorAll('body *');
    for (var i2 = 0; i2 < alls.length; i2++) {
      var p2 = alls[i2];
      if (p2.closest('[aria-hidden="true"],[data-mock]')) continue;
      if (p2.children.length < 3) continue;
      var byClass = {};
      for (var j2 = 0; j2 < p2.children.length; j2++) {
        var k2 = p2.children[j2];
        var ks2 = w.getComputedStyle(k2);
        if (ks2.display === 'none') continue;
        var c3 = (k2.getAttribute('class') || '').trim().split(/\\s+/)[0];
        if (!c3) continue;
        (byClass[c3] = byClass[c3] || []).push(k2);
      }
      for (var cn in byClass) {
        var g = byClass[cn];
        if (g.length < 3) continue;
        // 必须真的是纵向堆叠：每一条的 top 都不一样，否则是横排，归第 1 条管
        var tops = [];
        for (var q0 = 0; q0 < g.length; q0++) tops.push(Math.round(g[q0].getBoundingClientRect().top));
        var dup = false;
        for (var q1 = 0; q1 < tops.length && !dup; q1++)
          for (var q2 = q1 + 1; q2 < tops.length; q2++)
            if (tops[q1] === tops[q2]) { dup = true; break; }
        if (dup) continue;

        // 组内共同出现的子 class（每一条都有的），才有"该不该对齐"这回事
        var common = null;
        for (var q3 = 0; q3 < g.length; q3++) {
          var set = {};
          for (var r3 = 0; r3 < g[q3].children.length; r3++) {
            var sc3 = (g[q3].children[r3].getAttribute('class') || '').trim().split(/\\s+/)[0];
            if (sc3) set[sc3] = true;
          }
          if (common === null) { common = set; }
          else {
            for (var key in common) if (!set[key]) delete common[key];
          }
        }
        if (!common) continue;

        for (var sc in common) {
          var lefts = [], rights = [], ok = true;
          for (var q4 = 0; q4 < g.length; q4++) {
            var found = null;
            for (var r4 = 0; r4 < g[q4].children.length; r4++) {
              var el4 = g[q4].children[r4];
              var c4 = (el4.getAttribute('class') || '').trim().split(/\\s+/)[0];
              if (c4 === sc) { found = el4; break; }
            }
            if (!found) { ok = false; break; }
            var rr = found.getBoundingClientRect();
            lefts.push(rr.left); rights.push(rr.right);
          }
          if (!ok) continue;
          pairs++;   // 这一对真的比过了。pairs=0 才是「没得测」
          var lmin = Math.min.apply(null, lefts), lmax = Math.max.apply(null, lefts);
          var rmin = Math.min.apply(null, rights), rmax = Math.max.apply(null, rights);
          if (lmax - lmin > 2) {
            edges.push({ group: cls(p2) + ' .' + sc, side: '左', gap: Math.round(lmax - lmin), n: g.length });
          }
          if (rmax - rmin > 2) {
            edges.push({ group: cls(p2) + ' .' + sc, side: '右', gap: Math.round(rmax - rmin), n: g.length });
          }
        }
      }
    }

    out.textContent = '@@AL@@ ' + JSON.stringify({ rows: rows, edges: edges, containers: seen, pairs: pairs });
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
        wrap = t / "al.html"
        wrap.write_text(PROBE.replace("__W__", str(width)).replace("__SRC__", to_uri(page)),
                        encoding="utf-8")
        r = subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--allow-file-access-from-files", "--force-device-scale-factor=1",
             # 不带这个，带进场动画的卡片会停在 opacity:0，整排都被跳过
             "--force-prefers-reduced-motion",
             f"--window-size={width},1000", "--virtual-time-budget=9000",
             "--user-data-dir=" + str(t / "prof"), "--dump-dom", to_uri(wrap)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=90, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    m = re.search(r"@@AL@@ (\{.*?\})\s*</pre>", r.stdout or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="对齐：同一排的卡片，底边有没有齐")
    ap.add_argument("target")
    ap.add_argument("--page", default="index.html")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--tolerance", type=int, default=2,
                    help="底边差多少 px 以内算齐，默认 2")
    ap.add_argument("--browser")
    args = ap.parse_args()

    root = Path(args.target).resolve()
    page = (root / args.page).resolve()
    print(f"对齐检查：{page.name}（宽 {args.width}）")
    print("=" * 52)

    if not page.exists():
        print(f"✗ 没有 {page}——用 --page 指定入口页")
        return 2

    browser = find_browser(args.browser)
    if not browser:
        print("✗ 没找到浏览器——位置只能在真浏览器里量")
        return 2

    data = probe(browser, page, args.width)
    if not data or data.get("error"):
        print("✗ 页面没打开")
        return 2

    rows = data.get("rows") or []
    edges = data.get("edges") or []
    containers = data.get("containers") or 0
    pairs = data.get("pairs") or 0

    if containers == 0 and pairs == 0:
        print("✗ 既没有横排容器，也没有成组的重复条目——这是「没得测」，不是齐")
        return 2

    print(f"· 比了 {containers} 个横排容器、{pairs} 组成组条目")

    rows = [r for r in rows if r["gap"] > args.tolerance]
    edges = [e for e in edges if e["gap"] > args.tolerance]
    if not rows and not edges:
        print("\n✅ 卡片行底边齐，成组条目左右边缘也齐。")
        return 0

    print()
    for r in rows:
        print(f"  ✗ {r['parent']}：{len(r['items'])} 张卡片，底边差 {r['gap']}px")
        for it in r["items"]:
            print(f"      {it['cls']:<28} top {it['top']:>5}  bottom {it['bottom']:>5}  高 {it['h']}")

    for e in edges:
        print(f"  ✗ {e['group']}：{e['n']} 条的{e['side']}边缘差 {e['gap']}px")

    print()
    print(f"❌ {len(rows)} 排底边不齐，{len(edges)} 组条目边缘不齐。")
    print("   同一排的卡片，底边必须落在同一条线上；同一组的条目，同名元素必须在同一条竖线上。")
    print("   差 2px 以内是亚像素，差到 20px 以上，整排看起来就是斜的——")
    print("   读者说不出哪里错，只觉得没做完。")
    print("   修法：容器给 align-items: stretch，卡片去掉写死的高度；")
    print("   条目里的数字用 text-align: right + 同宽容器，别让内容长度决定右边缘。")
    print("   如果是故意错落（瀑布流、拼贴），在视觉主张卡上写明，别让它看起来像 bug。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
