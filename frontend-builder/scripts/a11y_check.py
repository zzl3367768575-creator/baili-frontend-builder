#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""键盘走得通吗：Tab 一路按下去，焦点是不是顺着页面的视觉流走。

为什么单独有这一道：
    对比度、alt、label、outline 这些 lint 都能查——它们是「逐个元素」的规矩。
    但有一类病只在「元素之间」才出现，元素本身全合规：

      · 视觉上 A 在 B 上面，DOM 里 A 在 B 后面 → Tab 从 A 跳到 B 时往上跑
      · 弹窗开着，Tab 能跑到弹窗外面的链接上 → 用户在看不见的地方按回车
      · 标题从 h1 直接跳到 h3 → 屏幕阅读器按标题导航时，以为漏了一节

    这三条都没法靠读源码发现，第一条要布局，第二条要运行，第三条要上下文。
    而它们恰好是「看起来没问题、键盘用户走两步就迷路」的来源。

它查六件：
    1. Tab 顺序 vs 视觉顺序   焦点回跳超过视口高的 40% 就是错的
    2. tabindex 大于 0        反模式，一律报：它把元素插到自然顺序前面，
                              后面每个元素的焦点位置都得跟着重算
    3. h1 的数量              一页一个；0 个或 3 个都报
    4. 标题跳级               h1 直接到 h3，屏幕阅读器的层级就断了
    5. 可聚焦但没名字          按钮 / 链接没有文字，也没有 aria-label

不查什么：
    焦点样式好不好看（lint 的 A11Y 查 outline: none 有没有替代）、
    屏幕阅读器实际念得对不对、颜色对比（那是 contrast_check 的活）。

用法：
    python a11y_check.py <产物目录>
    python a11y_check.py <产物目录> --page about.html
    python a11y_check.py <产物目录> --width 500

退出码：0 通过 / 1 有问题 / 2 前提不成立
"""
from __future__ import annotations

import argparse
import json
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
<html lang="zh-CN"><head><meta charset="utf-8"><title>a11y</title>
<style>html,body{margin:0}iframe{border:0;width:__W__px;height:900px;display:block}</style>
</head><body>
<iframe id="f" src="__SRC__"></iframe>
<pre id="out">pending</pre>
<script>
(function(){
  var f = document.getElementById('f');
  var out = document.getElementById('out');
  function done(o){ out.textContent = 'A11Y_JSON=' + JSON.stringify(o); }
  function work(){
    var d, win;
    try { d = f.contentDocument; win = f.contentWindow; }
    catch(e){ done({error:'iframe 读不到，需 --allow-file-access-from-files'}); return; }

    var vh = win.innerHeight || 900;
    var sel = 'a[href], button, input:not([type=hidden]), select, textarea, [tabindex]';
    var nodes = d.querySelectorAll(sel);

    var items = [], positiveTab = [];
    for (var i=0;i<nodes.length;i++){
      var el = nodes[i];
      var cs = win.getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      var r = el.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) continue;

      var ti = el.getAttribute('tabindex');
      if (ti !== null && parseInt(ti,10) > 0) {
        positiveTab.push({tag: el.tagName.toLowerCase(), tabindex: ti,
                          text: (el.textContent||'').trim().slice(0,14)});
      }
      // 名字：可见文字 / aria-label / aria-labelledby / title / value / alt
      var name = (el.textContent||'').trim()
              || el.getAttribute('aria-label') || ''
              || el.getAttribute('title') || ''
              || el.getAttribute('alt') || ''
              || (el.tagName === 'INPUT' ? (el.value||'') : '');
      var hasLabel = !!el.getAttribute('aria-label') || !!el.getAttribute('aria-labelledby')
                  || !!el.getAttribute('title');
      var labelled = false;
      if (el.id) {
        var lab = d.querySelector('label[for="' + el.id + '"]');
        if (lab) labelled = true;
      }
      if (el.closest && el.closest('label')) labelled = true;

      // 触摸目标要的料：尺寸，以及"这东西看起来像不像一个按钮"。
      // 有底色或有可见边框 = 用户会当成按钮去点；纯文字链接嵌在段落里有上下文，
      // WCAG 2.5.8 明确豁免，不该套 44px。
      var bg = cs.backgroundColor || '';
      var looksBtn = (bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent')
                  || (parseFloat(cs.borderTopWidth)||0) >= 1
                  || (parseFloat(cs.borderLeftWidth)||0) >= 1;
      items.push({
        i: i, tag: el.tagName.toLowerCase(),
        cls: (typeof el.className === 'string' ? el.className : '').trim().split(/\\s+/)[0] || '',
        top: Math.round(r.top + (win.scrollY||0)),
        left: Math.round(r.left),
        w: Math.round(r.width),
        h: Math.round(r.height),
        role: el.getAttribute('role') || '',
        looksBtn: !!looksBtn,
        text: name.slice(0, 12),
        named: !!(name || hasLabel || labelled || el.tagName === 'INPUT' && el.type === 'submit')
      });
    }

    // Tab 顺序 vs 视觉顺序：DOM 序里后面的元素，视觉 top 不该比前面小。
    // 阈值取「一块卡片的高度」——比这更大的回跳，按 Tab 的人会明显感到「跳上去了」。
    // 第一版用 0.4×视口（360px），结果 flex-column-reverse 那种 180px 的回跳没抓到。
    var limit = Math.max(100, vh * 0.12);
    var jumps = [];
    for (var k=1;k<items.length;k++){
      var prev = items[k-1], cur = items[k];
      var back = prev.top - cur.top;
      if (back > limit) {
        jumps.push({
          from: prev.tag + (prev.cls ? '.'+prev.cls : '') + (prev.text ? '「'+prev.text+'」' : ''),
          to:   cur.tag  + (cur.cls  ? '.'+cur.cls  : '')  + (cur.text  ? '「'+cur.text+'」'  : ''),
          backPx: back
        });
      }
    }

    // 标题层级
    var hs = [], levels = [];
    var hh = d.querySelectorAll('h1,h2,h3,h4,h5,h6');
    for (var m=0;m<hh.length;m++){
      var lv = parseInt(hh[m].tagName.slice(1), 10);
      levels.push(lv);
      hs.push({lv: lv, text: (hh[m].textContent||'').trim().slice(0, 16)});
    }
    var skips = [];
    for (var n=1;n<levels.length;n++){
      if (levels[n] - levels[n-1] > 1) {
        skips.push({from: 'h'+levels[n-1], to: 'h'+levels[n], text: hs[n].text});
      }
    }

    var unnamed = items.filter(function(x){ return !x.named; });

    done({
      vw: win.innerWidth, vh: vh,
      count: items.length,
      // 触摸目标判定要尺寸和"像不像按钮"，只带必需的字段，免得把整份 items 塞进 JSON 变大
      items: items.map(function(it){
        return {tag: it.tag, w: it.w, h: it.h, role: it.role,
                looksBtn: it.looksBtn, text: it.text};
      }),
      jumps: jumps.slice(0, 5),
      positiveTab: positiveTab.slice(0, 5),
      h1: levels.filter(function(l){return l===1;}).length,
      skips: skips.slice(0, 4),
      unnamed: unnamed.slice(0, 6)
    });
  }

  f.addEventListener('load', work);
  var tries = 0;
  (function tick(){
    if (tries++ > 80) { done({error:'iframe 一直没 ready'}); return; }
    var d = f.contentDocument;
    if (d && d.readyState === 'complete' && d.body) { work(); return; }
    setTimeout(tick, 80);
  })();
})();
</script>
</body></html>
"""


def probe(browser, page: Path, width: int):
    with tempfile.TemporaryDirectory() as td:
        wrap = Path(td) / "a11y.html"
        wrap.write_text(
            WRAP.replace("__W__", str(width)).replace("__SRC__", to_uri(page)),
            encoding="utf-8",
        )
        cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
               "--allow-file-access-from-files", "--force-prefers-reduced-motion",
               "--force-device-scale-factor=1", f"--window-size={width},900",
               "--virtual-time-budget=8000", "--run-all-compositor-stages-before-draw",
               f"--user-data-dir={Path(td) / 'prof'}", "--dump-dom", to_uri(wrap)]
        r = subprocess.run(cmd, capture_output=True, timeout=120)
        html = (r.stdout or b"").decode("utf-8", errors="replace")
    m = re.search(r"A11Y_JSON=(\{.*?\})\s*</pre>", html, re.S) or re.search(r"A11Y_JSON=(\{.*)", html, re.S)
    if not m:
        return {"error": "页面没吐结果（渲染超时，或 iframe 被拦）"}
    raw = m.group(1)
    for esc, ch in (("&quot;", '"'), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">")):
        raw = raw.replace(esc, ch)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"error": "结果解析失败"}


def main(argv):
    ap = argparse.ArgumentParser(description="键盘走得通吗：Tab 一路按下去，焦点顺不顺")
    ap.add_argument("target", nargs="?", default=".")
    ap.add_argument("--page", default="index.html")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--mobile-width", type=int, default=500)
    ap.add_argument("--no-mobile", action="store_true")
    ap.add_argument("--browser")
    args = ap.parse_args(argv[1:])

    root = Path(args.target).resolve()
    page = root / args.page
    if not page.exists():
        print(f"✗ 找不到入口页：{page}")
        return 2
    browser = find_browser(args.browser)
    if not browser:
        print("✗ 找不到 Chrome / Edge——Tab 顺序要量布局，只能真浏览器里跑")
        return 2

    print(f"键盘可达性：{args.page}")

    def check(width, label):
        print("\n" + "=" * 56)
        print(f"── {label}（宽 {width}）")
        d = probe(browser, page, width)
        if d.get("error"):
            print(f"  ✗ {d['error']}")
            return None
        bad = []

        print(f"  可聚焦元素 {d['count']} 个")
        if d["count"] and d["count"] < 3:
            print("  · 只有不到 3 个可聚焦元素——单页宣传页这样正常，但如果页上有表单，说明控件没进焦点序")

        if d["jumps"]:
            print(f"  ✗ Tab 顺序往回跳 {len(d['jumps'])} 处：")
            for j in d["jumps"]:
                print(f"      {j['from']} → {j['to']}   往上跳 {j['backPx']}px")
            bad.append(f"Tab 顺序往回跳 {len(d['jumps'])} 处")
        else:
            print("  ✓ 焦点顺着视觉流往下走")

        if d["positiveTab"]:
            print(f"  ✗ {len(d['positiveTab'])} 个元素写了 tabindex > 0：")
            for t in d["positiveTab"]:
                print(f"      <{t['tag']} tabindex=\"{t['tabindex']}\"> 「{t['text']}」")
            bad.append(f"{len(d['positiveTab'])} 个 tabindex > 0")
        else:
            print("  ✓ 没有 tabindex > 0（没人往自然顺序里插队）")

        if d["h1"] != 1:
            print(f"  ✗ h1 有 {d['h1']} 个——一页一个。0 个是「没有名字的一页」，多个是「两页拼在一起」")
            bad.append(f"h1 数量是 {d['h1']}")
        else:
            print("  ✓ h1 恰好一个")

        if d["skips"]:
            print(f"  ✗ 标题跳级 {len(d['skips'])} 处：")
            for s in d["skips"]:
                print(f"      {s['from']} → {s['to']}  「{s['text']}」")
            bad.append(f"标题跳级 {len(d['skips'])} 处")
        else:
            print("  ✓ 标题层级没断")

        if d["unnamed"]:
            print(f"  ✗ {len(d['unnamed'])} 个可聚焦元素没有名字（屏幕阅读器只会念「按钮」）：")
            for u in d["unnamed"]:
                print(f"      <{u['tag']}> {u['cls'] and '.'+u['cls'] or ''}")
            bad.append(f"{len(d['unnamed'])} 个可聚焦元素没名字")
        else:
            print("  ✓ 每个可聚焦元素都有名字")

        # 触摸目标：只有手机宽度才判。
        # 桌面靠鼠标，44px 那条线在那儿没有意义；手指比鼠标指针粗得多。
        # 只判"看起来像按钮"的（有底色 / 有边框）：文字链接嵌在句子里有上下文，
        # WCAG 2.5.8 的例外条款就是为它们写的，一刀切会让整页文字链接全报错。
        # 原生控件（select / checkbox / radio）的尺寸由浏览器定，改不了，不判。
        if width < 768 and d.get("items"):
            tooSmall, tight, skipped = [], [], 0
            for it in d["items"]:
                tag, role = it.get("tag", ""), it.get("role", "")
                if tag not in ("a", "button") and role != "button":
                    continue
                if not it.get("looksBtn"):
                    skipped += 1
                    continue
                m = min(it.get("w", 0), it.get("h", 0))
                if m < 24:
                    tooSmall.append((it, m))
                elif m < 44:
                    tight.append((it, m))
            if tooSmall:
                print(f"  ✗ {len(tooSmall)} 个按钮小于 24×24——手指按不准，会点到旁边那个：")
                for it, m in tooSmall[:6]:
                    print(f"      <{it['tag']}> 「{it['text']}」 {it.get('w')}×{it.get('h')}px")
                bad.append(f"{len(tooSmall)} 个按钮小于 24×24")
            elif tight:
                print(f"  · {len(tight)} 个按钮在 24–44px 之间（能点中，但手指得瞄准）：")
                for it, m in tight[:4]:
                    print(f"      <{it['tag']}> 「{it['text']}」 {it.get('w')}×{it.get('h')}px")
            else:
                print("  ✓ 按钮的触摸目标都不小于 44×44")
            if skipped:
                print(f"    （另有 {skipped} 个纯文字链接没参与判定——它们嵌在段落里有上下文，"
                      "WCAG 2.5.8 豁免）")

        return bad

    allbad = []
    r1 = check(args.width, "桌面")
    if r1 is None:
        return 2
    allbad += r1
    if not args.no_mobile:
        r2 = check(args.mobile_width, "手机")
        if r2 is not None:
            allbad += r2

    print("\n" + "=" * 56)
    if allbad:
        print(f"✗ {len(allbad)} 类问题。键盘用户走两步就迷路，而截图里一切正常。")
        print("\n  修法：")
        print("  · 焦点回跳：DOM 顺序调回视觉顺序（别用 order: / row-reverse 翻转布局，那只改视觉）")
        print("  · tabindex > 0：删掉，改成 0 或让 DOM 顺序说话")
        print("  · h1 数量：多页站的每页各一个；单页只有一个主标题")
        print("  · 标题跳级：中间补一级，或者把 h3 改成 h2")
        print("  · 没名字：图标按钮加 aria-label，链接里的图标旁写一行 sr-only 文字")
        print("  · 按钮太小：手机上内边距给到 12px 以上、高度 44px，别让手指去瞄准")
        return 1

    print("✓ 键盘走得通：焦点顺着视觉流、没插队、标题层级完整、每个可点的地方都有名字。")
    print("  这不等于「无障碍达标」——对比度、焦点样式、屏幕阅读器的实际朗读还得另看。")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    sys.exit(main(sys.argv))
