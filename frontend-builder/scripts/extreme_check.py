#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""极端值：这一页有没有「一处故意做得过分」。

为什么要有这一条
----------------
前面九道尺子——字号阶梯、明度序列、对齐、留白节奏、对比度——**全都在判「有没有病」**。
它们保证一页不难看，但保证不了一页**好看**。

这套技能从头到尾的主张是：**「高级」和「贵」是两码事**。编辑排版能做到高级，
做不出贵；贵靠**面积的奢侈**。而所有量尺都是「别超过」「别少于」「别差不够」，
没有一条问过「哪里够狠」。

结果就是：一页没有病，也没有劲。字号齐了、留白齐了、明度分层了，读起来正确、
平淡、像模板。用户说的「low」，很多时候不是丑，是**平**。

它怎么量
--------
「贵」的量化特征不是尺寸大，是**动态范围大**：

  · 最大的那个，比第二大的明显再大一截（不是 128 和 96，是 128 和 48）
  · 最大那个占的字数很少（大字必须奢侈地少，写一整段就是廉价）
  · 大和小的总跨度够开（正文 16，标题 96–160）

再加上一条：留白的峰值 / 中位 ≥ 1.4——有的段落呼吸很长，才叫节奏。

判据
----
1. **跨度**：最大字号 / 正文字号 ≥ 5.5（桌面 1440）
2. **峰孤立**：最大字号 / 第二档 ≥ 1.6。两个都在喊，等于没喊。
3. **大字节约**：最大档的字数 ≤ 全页可见字数的 12%
4. **留白峰值**：最大留白 / 最小留白 ≥ 1.6

为什么手机上跨度要降，另外三条不降
----------------------------------
跨度受**屏幕物理宽度**限制：手机一屏只放得下 8 个汉字宽的大字，500px 宽时最大就是
62px 上下，正文最小可读 14px（12px 是密排特例）——手机天然的天花板就是 4.5 倍。
要求 5.5 等于要求正文掉到 11px，比可读下限还低，那是逼人做错事。

所以跨度按宽度分档：≥1200 用 5.5，768–1199 用 4.0，<768 用 3.0。

**峰孤立、大字节约、留白峰值三条不降**：它们一个是纯比值、一个是占比、一个是像素级
的绝对留白，都跟屏宽无关。手机上做不到「最大档甩开第二档 1.6 倍」，只有一种原因——
中间那几级字号挤在一块了（clamp 下限全落到 30–40 区间）。那是真问题，该修模板，
不该改判据。

用法
----
python extreme_check.py <产物目录>
python extreme_check.py <产物目录> --width 1440
python extreme_check.py <产物目录> --width 500     # 手机，跨度门槛自动降到 3.0

退出码：0 有峰值 / 1 平 / 2 没得测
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
<style>html,body{margin:0;padding:0}iframe{display:block;border:0;width:__W__px;height:__VH__px}</style>
<iframe id="f" src="__SRC__"></iframe>
<pre id="out">@@EX@@ pending</pre>
<script>
var f = document.getElementById('f'), out = document.getElementById('out');
f.addEventListener('load', function () {
  var d = f.contentDocument, w = f.contentWindow;
  if (!d) { out.textContent = '@@EX@@ {"error":"no-doc"}'; return; }
  var H = w.innerHeight;
  var realH = Math.max(d.body.scrollHeight, d.documentElement.scrollHeight, H);
  f.style.height = (realH + 2) + 'px';
  setTimeout(function () {
    var texts = [], blocks = [];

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

    // 只收「自己带着文字」的元素：一个字只有一次发言权
    var all = d.querySelectorAll('body *');
    for (var i = 0; i < all.length; i++) {
      var el = all[i];
      if (el.closest('[aria-hidden="true"]')) continue;
      if (/^(SCRIPT|STYLE|NOSCRIPT|SVG|CANVAS|IFRAME)$/.test(el.tagName)) continue;
      if (!shown(el)) continue;
      var own = '';
      for (var k = 0; k < el.childNodes.length; k++) {
        var nd = el.childNodes[k];
        if (nd.nodeType === 3) own += nd.textContent;
      }
      own = own.replace(/\\s+/g, ' ').trim();
      if (!own) continue;
      var st = w.getComputedStyle(el);
      var fs = parseFloat(st.fontSize) || 0;
      if (fs < 10) continue;
      var r = el.getBoundingClientRect();
      texts.push({
        cls: cls(el),
        fs: Math.round(fs * 10) / 10,
        n: own.length,
        top: Math.round(r.top + w.scrollY),
        text: own.slice(0, 24)
      });
    }

    var secs = d.querySelectorAll('main > section, body > section, header, footer');
    for (var j = 0; j < secs.length; j++) {
      var sec = secs[j];
      if (!shown(sec)) continue;
      var rr = sec.getBoundingClientRect();
      if (rr.height < 120) continue;
      var ss = w.getComputedStyle(sec);
      var tp = parseFloat(ss.paddingTop) || 0;
      var bp = parseFloat(ss.paddingBottom) || 0;
      if (tp < 8 && bp < 8) continue;
      blocks.push({ cls: cls(sec), top: Math.round(tp), bot: Math.round(bp) });
    }

    out.textContent = '@@EX@@ ' + JSON.stringify({ viewport: H, h: realH, texts: texts, blocks: blocks });
  }, 250);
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


def probe(browser, page: Path, width: int, vh: int = 900):
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        wrap = t / "ex.html"
        wrap.write_text(PROBE.replace("__W__", str(width)).replace("__VH__", str(vh)).replace("__SRC__", to_uri(page)),
                        encoding="utf-8")
        r = subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--allow-file-access-from-files", "--force-device-scale-factor=1",
             "--force-prefers-reduced-motion",
             f"--window-size={width},1000", "--virtual-time-budget=9000",
             "--user-data-dir=" + str(t / "prof"), "--dump-dom", to_uri(wrap)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=90, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    m = re.search(r"@@EX@@ (\{.*?\})\s*</pre>", r.stdout or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def cluster(values, tol=2):
    """字号归档：差 2px（或 5%）以内算同一档。返回 [(字号, 字数, 元素数), ...] 从大到小。"""
    groups = []
    for fs, n in sorted(values, key=lambda x: -x[0]):
        hit = None
        for g in groups:
            if abs(g[0] - fs) <= max(tol, g[0] * 0.05):
                hit = g
                break
        if hit:
            total_fs = (hit[0] * hit[2] + fs) / (hit[2] + 1)
            hit[0] = round(total_fs, 1)
            hit[1] += n
            hit[2] += 1
        else:
            groups.append([fs, n, 1])
    groups.sort(key=lambda g: -g[0])
    return [(g[0], g[1], g[2]) for g in groups]


def span_floor(width: int) -> float:
    """跨度的下限随屏宽走。

    手机上「最大字 / 正文」的天花板由物理宽度定死：一屏放得下 8 个汉字宽的大字，
    500px 时最大约 62px，正文最小可读 14px，天花板就是 4.5 倍。要求 5.5 是逼人把
    正文压到 11px。桌面没有这个约束（1440 宽放得下 160px 的大字），所以保持 5.5。
    """
    if width >= 1200:
        return 5.5
    if width >= 768:
        return 4.0
    return 3.0


def main() -> int:
    ap = argparse.ArgumentParser(description="极端值：这页有没有一处故意做得过分")
    ap.add_argument("target")
    ap.add_argument("--page", default="index.html")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--min-span", type=float, default=None,
                    help="跨度门槛，不给就按屏宽自动定（≥1200 用 5.5 / 768–1199 用 4.0 / <768 用 3.0）")
    ap.add_argument("--min-peak", type=float, default=1.6)
    ap.add_argument("--max-share", type=float, default=0.12)
    ap.add_argument("--min-breath", type=float, default=1.6)
    ap.add_argument("--browser")
    ap.add_argument("--json", action="store_true",
                    help="只吐读数（JSON），给 before_after.py 做改版前后对比用")
    args = ap.parse_args()
    if args.min_span is None:
        args.min_span = span_floor(args.width)

    root = Path(args.target).resolve()
    page = root / args.page
    if not page.exists():
        print(f"找不到 {page}")
        return 2

    browser = find_browser(args.browser)
    if not browser:
        print("没有可用的浏览器，量不了")
        return 2

    data = probe(browser, page, args.width, args.height)
    if not data or data.get("error"):
        print("探测失败（页面打不开或没等到渲染）")
        return 2

    h = data.get("h") or 0
    vh = data.get("viewport") or 900
    texts = data.get("texts") or []
    chars = sum(t["n"] for t in texts)
    # 「够不够长」不能只看像素：密排页 1182px 里塞了 900 字，密度是普通页的
    # 两倍多，按屏数算会把它当"单张传单"放过——而它恰恰是长篇。
    if not texts:
        print("一个带文字的元素都没读到")
        return 2

    total_chars = chars
    groups = cluster([(t["fs"], t["n"]) for t in texts])

    # 正文 = 字数最多的那一档。一页的「正常尺寸」由字数投票，不由作者声明的多。
    body = max(groups, key=lambda g: g[1])
    body_fs = body[0]
    head = groups[0]

    # 「短」不能单独当作放过的理由。一屏之内如果已经有 5 倍以上的字号跨度，
    # 那正是「把一个态度塞进一屏」的做法（96 对 15 就是），
    # 拿「传单不适合谈极端值」打掉它，等于否掉它唯一的武器。
    coarse_span = head[0] / body_fs if body_fs else 0
    # 门槛和 grade_check 的 span_floor 保持一致：桌面 5.5 / 平板 4.0 / 手机 3.0。
    # 写死 5.0 会把手机上已经够狠的页（46 对 15）冤成「传单」。
    try:
        _w = args.width
    except NameError:
        _w = 1440
    _floor = 5.5 if _w >= 1200 else (4.0 if _w >= 768 else 3.0)
    if h and h < vh * 1.8 and chars < 600 and coarse_span < _floor:
        print(f"页高 {h}px 不到 {vh*1.8:.0f}px（1.8 屏），正文只有 {chars} 字——")
        print("一屏之内是「看」，不是「读」，极端值是长页的武器，这种页面不适用（后台、单张传单）")
        return 2

    print(f"字号档位（{len(groups)} 档，正文 {body_fs:g}px，全页 {total_chars} 字）")
    for fs, n, c in groups[:8]:
        bar = "█" * max(1, int(round(n / max(1, total_chars) * 40)))
        print(f"  {fs:>6.1f}px  {n:>5} 字  {c:>2} 处  {bar}")

    problems = []
    notes = []

    # 1 跨度
    span = head[0] / body_fs if body_fs else 0
    if span < args.min_span - 0.005:
        problems.append(f"最大 {head[0]:g}px 只有正文的 {span:.2f} 倍（要 ≥{args.min_span:g}）"
                        f"——大和小的总跨度不够，读起来是平的一页")
    else:
        notes.append(f"跨度 {span:.2f} 倍（{head[0]:g} / {body_fs:g}）")

    # 2 峰孤立：最大档 vs 第二档
    if len(groups) >= 2:
        second = groups[1][0]
        peak = head[0] / second
        if peak < args.min_peak - 0.005:
            problems.append(f"最大 {head[0]:g}px 和第二档 {second:g}px 只差 {peak:.2f} 倍"
                            f"（要 ≥{args.min_peak:g}）——两个都在喊，等于没喊")
        else:
            notes.append(f"峰孤立 {peak:.2f} 倍（{head[0]:g} / {second:g}）")
    else:
        problems.append("只有一个字号档——这页根本没有层级")

    # 3 大字节约
    share = head[1] / total_chars if total_chars else 0
    if share > args.max_share:
        problems.append(f"最大档写了 {head[1]} 字，占全页 {share*100:.0f}%（要 ≤{args.max_share*100:.0f}%）"
                        f"——大字写多了就不奢侈了，那是标题党")
    else:
        notes.append(f"大字 {head[1]} 字占 {share*100:.0f}%")

    # 4 留白峰值
    pads = []
    for b in data.get("blocks") or []:
        pads.append(b["top"])
        pads.append(b["bot"])
    pads = [p for p in pads if p >= 16]
    if len(pads) >= 4:
        s = sorted(pads)
        breath = s[-1] / s[0] if s[0] else 0
        if breath < args.min_breath - 0.005:
            problems.append(f"最大留白 {s[-1]}px 和最小 {s[0]}px 只差 {breath:.2f} 倍"
                            f"（要 ≥{args.min_breath:g}）——每段都在中等，没有一段真的松下来")
        else:
            notes.append(f"呼吸落差 {breath:.2f} 倍（{s[-1]} / {s[0]}）")
    else:
        notes.append("区块太少，留白峰值没得测")

    # 那一处「过分」到底是哪
    top = max(texts, key=lambda t: t["fs"])
    print(f"\n最重的一处：{top['fs']:g}px · {top['n']} 字 · {top['cls']} · 「{top['text']}」")

    # 给 before_after.py 用的读数。人在上面看叙述，机器在这里看数字。
    if args.json:
        loc = locals()
        print(json.dumps({
            "width": args.width,
            "height": args.height,
            "chars": total_chars,
            "body_fs": body_fs,
            "head_fs": head[0],
            "head_chars": head[1],
            "span": round(span, 3),
            "peak": round(loc.get("peak") or 0, 3),
            "share": round(share, 4),
            "breath": round(loc.get("breath") or 0, 3),
            "groups": [[g[0], g[1]] for g in groups],
            "problems": problems,
        }, ensure_ascii=False))
        return 1 if problems else 0

    print()
    for n in notes:
        print(f"  ✓ {n}")
    for p in problems:
        print(f"  ✗ {p}")

    print()
    if problems:
        print(f"✗ 这页是平的：{len(problems)} 处没拉开。前面九道都过了也只说明「不难看」。")
        return 1
    print("✅ 有一处撑得起来：跨度够、峰值孤、大字省、呼吸有峰值。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
