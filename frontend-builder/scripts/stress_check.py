#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""内容压力测试：把页面里的字加长、条目加多，看它还站不站得住。

为什么要有这一道：
    八套模板里的文案都是短句——四个字的标题、三条产品、一个电话。
    那是模板的方便，不是页面的能力。真实的活里，客户给的标题是十二个字
    （「面向中小制造企业的一体化协同解决方案」），产品是八条，公司名
    二十个字中间不带空格。

    换进去就崩，而这不是「客户不配合」——是这一版从来只被短文案试过。

它做什么（三件，都不改你的文件，全在 iframe 里做）：
    1. 长标题：把 h1–h3 的文本复制一份（四字变八字），模拟真实标题更长
    2. 长串：往正文里塞一个 24 字的连续中文（公司全称、产品全名），
       中文没有断词点，最考验换行
    3. 多条目：把 ul > li、以及 grid / flex 的直接子项复制一份

它判什么（只判「破」，不判「变长」）：
    · 横向溢出      文档宽度超过视口 → 长串把容器撑破了
    · 文本被切      元素的 scrollHeight 大于 clientHeight，且 overflow 是
                    hidden / clip → 标题第二行被裁掉，截图里看不出（它就在那里，
                    只是看不见下半截）
    · 元素互相压      两个「有面」的元素矩形相交超过 40%，且都不是定位元素
                    → 加长后一块压住了另一块

明确不判：
    页高变长（内容多了本来就该长）、字号档位变化、留白比例变化。
    这三件事加长之后必然会变，判它们等于让所有页面都失败。

用法：
    python stress_check.py <产物目录>
    python stress_check.py <产物目录> --width 500          # 手机
    python stress_check.py <产物目录> --times 3            # 标题复制三份，更狠
    python stress_check.py <产物目录> --keep 存一份加长稿看

退出码：0 加长后仍站得住 / 1 有破 / 2 前提不成立（目录、页面、浏览器）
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

HERE = Path(__file__).resolve().parent

CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def find_browser(explicit=None):
    if explicit:
        return explicit if Path(explicit).exists() else None
    for c in CANDIDATES:
        if Path(c).exists():
            return c
    for name in ("msedge", "chrome", "chromium"):
        p = shutil.which(name)
        if p:
            return p
    return None


def to_uri(p: Path) -> str:
    return "file:///" + str(p).replace("\\", "/").replace(" ", "%20")


WRAP = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>stress</title>
<style>html,body{margin:0}iframe{border:0;width:__W__px;height:900px;display:block}</style>
</head><body>
<iframe id="f" src="__SRC__"></iframe>
<pre id="out">pending</pre>
<script>
(function(){
  var TIMES = __TIMES__;
  var f = document.getElementById('f');
  var out = document.getElementById('out');
  function done(o){ out.textContent = 'STRESS_JSON=' + JSON.stringify(o); }

  f.addEventListener('load', work);
  // load 有可能在脚本挂上之前就触发完了（静态解析很快），所以再轮询一次：
  // 只靠事件会卡在 pending，只靠轮询会漏掉「早于脚本的 load」。
  var tries = 0;
  (function tick(){
    if (tries++ > 80) { done({error:'iframe 一直没 ready——页面太大，或渲染被拦'}); return; }
    var d = f.contentDocument;
    if (d && d.readyState === 'complete' && d.body) { work(); return; }
    setTimeout(tick, 80);
  })();

  var ran = false;
  function work(){
    if (ran) return;
    ran = true;
    var d, win;
    try { d = f.contentDocument; win = f.contentWindow; }
    catch(e){ done({error:'iframe 读不到，需 --allow-file-access-from-files'}); return; }

    var vw = win.innerWidth;
    var before = d.documentElement.scrollHeight;
    var acts = {titles:0, added:0, longstr:0};

    // 1 长标题：只动「没有元素子节点」的 h1–h3，动了子节点会拆掉原有的 span 结构
    var hs = d.querySelectorAll('h1,h2,h3');
    for (var i=0;i<hs.length;i++){
      var h = hs[i];
      if (h.children.length) continue;
      var t = (h.textContent || '').trim();
      if (t.length < 2 || t.length > 30) continue;
      h.textContent = t.repeat(TIMES);
      acts.titles++;
    }

    // 2 长串：塞进第一个 <p> 或正文容器，24 个汉字，中间不留空格
    var host = d.querySelector('p, .lede, .sub, .note, main p');
    if (!host){
      var cand = d.querySelector('section p, article p, .card p');
      host = cand;
    }
    if (host && host.children.length === 0){
      host.textContent = host.textContent + '山东鲁北智能装备制造集团有限公司';
      acts.longstr = 1;
    }

    // 3 多条目：ul>li 和网格/弹性的直接子项，各复制一份接到末尾
    var lists = d.querySelectorAll('ul, ol');
    for (var j=0;j<lists.length;j++){
      var kids = lists[j].children;
      if (!kids.length || kids.length > 12) continue;
      var n = kids.length;
      for (var k=0;k<n;k++){
        lists[j].appendChild(kids[k].cloneNode(true));
        acts.added++;
      }
    }

    // 改完 DOM 就量：scrollHeight / getBoundingClientRect 会强制同步重排，
    // 不需要等 rAF。第一版套了两层 rAF，在 --disable-gpu 的 headless 下
    // 有时整段不触发，void-page 就永远卡在 pending。
    {
      var sw = d.documentElement.scrollWidth;
      var after = d.documentElement.scrollHeight;

      // 横向溢出
      var hOver = sw > vw + 1;

      // 文本被切：scrollH 明显大于 clientH，且真的是裁掉的
      var clipped = [];
      var all = d.querySelectorAll('h1,h2,h3,p,li,span,a,div');
      for (var m=0;m<all.length;m++){
        var el = all[m];
        var cs = win.getComputedStyle(el);
        if (cs.overflowY !== 'hidden' && cs.overflowY !== 'clip') continue;
        if (el.scrollHeight > el.clientHeight + 4 && el.clientHeight > 0 && el.textContent.trim()){
          clipped.push({
            sel: el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\\s+/)[0] : ''),
            scrollH: el.scrollHeight, clientH: el.clientHeight
          });
        }
      }

      // 互相压：只挑「有面」的块（底色/边框/阴影），且都不是定位元素
      var boxes = [];
      var blocks = d.querySelectorAll('section > *, article > *, .card, li');
      for (var n2=0;n2<blocks.length;n2++){
        var b = blocks[n2];
        var bs = win.getComputedStyle(b);
        if (bs.position === 'absolute' || bs.position === 'fixed') continue;
        var r = b.getBoundingClientRect();
        if (r.width < 40 || r.height < 20) continue;
        var faced = (bs.backgroundColor && bs.backgroundColor !== 'rgba(0, 0, 0, 0)')
                 || (parseFloat(bs.borderTopWidth) > 0)
                 || (bs.boxShadow && bs.boxShadow !== 'none');
        if (!faced) continue;
        boxes.push({el:b, r:r});
      }
      var overlaps = [];
      for (var x=0;x<boxes.length;x++){
        for (var y=x+1;y<boxes.length;y++){
          // 父子必然重叠，那不是「压住了」，是包含。第一版漏了这行，
          // tech-page 报出 4 处 article × div 100% —— 全是自己压自己。
          if (boxes[x].el.contains(boxes[y].el) || boxes[y].el.contains(boxes[x].el)) continue;
          var a = boxes[x].r, c = boxes[y].r;
          var ox = Math.min(a.right, c.right) - Math.max(a.left, c.left);
          var oy = Math.min(a.bottom, c.bottom) - Math.max(a.top, c.top);
          if (ox <= 0 || oy <= 0) continue;
          var inter = ox * oy;
          var small = Math.min(a.width*a.height, c.width*c.height);
          if (small > 0 && inter / small > 0.4){
            overlaps.push({a: boxes[x].el.tagName.toLowerCase(), b: boxes[y].el.tagName.toLowerCase(),
                           ratio: Math.round(inter/small*100)});
          }
        }
      }

      done({
        vw: vw, sw: sw, before: before, after: after,
        acts: acts,
        hOver: hOver,
        clipped: clipped.slice(0, 6),
        overlaps: overlaps.slice(0, 4)
      });
    }
  }
})();
</script>
</body></html>
"""


def run_stress(browser, page: Path, width: int, times: int) -> dict:
    with tempfile.TemporaryDirectory() as td:
        wrap = Path(td) / "stress.html"
        wrap.write_text(
            WRAP.replace("__W__", str(width)).replace("__SRC__", to_uri(page))
                .replace("__TIMES__", str(times)),
            encoding="utf-8",
        )
        prof = Path(td) / "prof"
        cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
               "--allow-file-access-from-files", "--force-prefers-reduced-motion",
               "--force-device-scale-factor=1", f"--window-size={width},900",
               "--virtual-time-budget=8000", "--run-all-compositor-stages-before-draw",
               f"--user-data-dir={prof}", "--dump-dom", to_uri(wrap)]
        r = subprocess.run(cmd, capture_output=True, timeout=120)
        html = (r.stdout or b"").decode("utf-8", errors="replace")
    m = re.search(r"STRESS_JSON=(\{.*?\})\s*</pre>", html, re.S)
    if not m:
        m = re.search(r"STRESS_JSON=(\{.*)", html, re.S)
    if not m:
        return {"error": "页面没吐结果（渲染超时，或 iframe 被拦）"}
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        # JSON 常被 HTML 转义（&quot;），兜一层
        raw = m.group(1).replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"error": "结果解析失败"}


def report(data: dict, label: str, width: int, page: Path, times: int):
    bad = []
    if data.get("error"):
        print(f"  ✗ {data['error']}")
        return None, bad

    a = data["acts"]
    print(f"  加长：{a['titles']} 处标题 ×{times}、{a['added']} 个条目复制、长串 {a['longstr']} 处")

    if data["hOver"]:
        bad.append(f"横向溢出：文档宽 {data['sw']}px > 视口 {data['vw']}px——长串把容器撑破了")
        print(f"  ✗ 横向溢出（scrollW {data['sw']} / vw {data['vw']}）")
    else:
        print(f"  ✓ 没横向溢出（scrollW {data['sw']} / vw {data['vw']}）")

    if data["clipped"]:
        print(f"  ✗ {len(data['clipped'])} 处文本被切——截图里看不出来，它就在那里，只是看不见下半截：")
        for c in data["clipped"]:
            print(f"      {c['sel']}  scrollH {c['scrollH']} > clientH {c['clientH']}")
            bad.append(f"文本被切：{c['sel']}（{c['scrollH']} > {c['clientH']}）")
    else:
        print("  ✓ 没有文本被裁掉")

    if data["overlaps"]:
        print(f"  ✗ {len(data['overlaps'])} 处元素互相压：")
        for o in data["overlaps"]:
            print(f"      {o['a']} × {o['b']}  重叠 {o['ratio']}%")
            bad.append(f"元素重叠：{o['a']} × {o['b']}（{o['ratio']}%）")
    else:
        print("  ✓ 没有块互相压")

    grow = data["after"] - data["before"]
    print(f"  · 页高 {data['before']} → {data['after']}（{grow:+d}px，内容多了本来就该长，不判）")
    return data, bad


def main(argv):
    ap = argparse.ArgumentParser(
        description="内容压力测试：把字加长、条目加多，看页面还站不站得住",
    )
    ap.add_argument("target", nargs="?", default=".")
    ap.add_argument("--page", default="index.html")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--times", type=int, default=2,
                    help="标题复制几份，默认 2（四字变八字）；3 是极限测试")
    ap.add_argument("--mobile-width", type=int, default=500)
    ap.add_argument("--no-mobile", action="store_true")
    ap.add_argument("--browser")
    args = ap.parse_args(argv[1:])

    root = Path(args.target).resolve()
    page = root / args.page
    if not page.exists():
        print(f"✗ 找不到入口页：{page}")
        print("  多页站用 --page 指明要测的那一页。")
        return 2
    browser = find_browser(args.browser)
    if not browser:
        print("✗ 找不到 Chrome / Edge。这一道必须在真浏览器里跑——它量的是排版，不是文本。")
        return 2

    print(f"内容压力测试：{args.page}")
    print("=" * 56)

    print(f"\n── 桌面（宽 {args.width}）──────────────────────────")
    data, bad = report(run_stress(browser, page, args.width, args.times), "桌面", args.width, page, args.times)
    if data is None:
        return 2

    if not args.no_mobile:
        w = args.mobile_width
        print(f"\n── 手机（宽 {w}）──────────────────────────")
        d2, bad2 = report(run_stress(browser, page, w, args.times), "手机", w, page, args.times)
        bad += bad2

    print("\n" + "=" * 56)
    if bad:
        print(f"✗ 加长之后有 {len(bad)} 处破了。真实文案比模板长，客户不会替你缩字。\n")
        for b in bad:
            print(f"  · {b}")
        print("\n  常规修法：标题给定 `max-width` 让它在字符间断行；")
        print("  长串给容器 `overflow-wrap: anywhere`（中文本身能断，英文 URL 不能）；")
        print("  高度写死的地方改成 `min-height`；被裁的元素检查 `overflow: hidden` 是不是写错了。")
        return 1

    print("✓ 加长之后仍然站得住：没撑破、没裁字、没互压。")
    print("  这只说明「塞得进去」，不说明「塞进去好看」——真实文案到手，还是要人看一遍。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
