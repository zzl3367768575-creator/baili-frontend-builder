#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图片的像素，和它被放进的那个框，差多少。

为什么单开一道：
    perf_check 只看文件多大（>300KB 报）。一张 2400×1600 的图压到 280KB
    它是合格的——可这图被塞进一个 320px 宽的卡片里，等于让用户下载了
    七倍于需要的像素，手机上一个首页就这么白烧掉一两兆。

    反过来也常见：客户给了张 600px 的图，被 CSS 拉成整幅 hero，在 2x 屏上
    放大到 4.8 倍，糊得能看见马赛克。文件才 40KB，perf_check 一声不响。

    这两种都是「尺寸对不上」，只有把 DOM 的框和图片的真实像素摆在一起才看得见。

它判四件：
    1. 浪费     原图像素 > 需要像素（框宽 × dpr）的 1.5 倍 → 报「可缩到多少」
    2. 糊       原图像素 < 需要像素的 0.85 倍 → 报「2x 屏上放大了几倍」
    3. 拉伸     object-fit 不是 cover / contain，且原图比例和框比例差 >3%
    4. 抖动     没有 width/height 属性、CSS 也没给定高 → 图片加载完页面会跳（CLS）

不判什么：
    · CSS 背景图（background-image: url(...)）—— 拿不到"原始像素"这个量，
      而且它常被 background-size 控制，是另一套账
    · 图本身好不好看、裁切位置对不对 —— 那是眼睛的事
    · 格式该不该换 WebP —— perf_check 已经提了

dpr 默认按 2 算：不是按你眼前这台显示器，是按拿到链接的人手机上的视网膜屏。
一张在 1x 上"刚好清晰"的图，在 2x 上就是糊的。

用法：
    python image_fit.py <目录>
    python image_fit.py <目录> --page index.html --dpr 3
    python image_fit.py <目录> --json

退出码：0 都对得上 / 1 有对不上的 / 2 前提不成立（没页面、没浏览器、页里没图）
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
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

WASTE = 1.5      # 原图 > 需要 ×1.5 才算浪费（1.5 以内的余量是合理的，缩放算法要它）
SOFT = 0.85      # 原图 < 需要 ×0.85 才算糊
ASPECT = 0.03    # 比例差 3% 以内算同一比例
MARK = "IMAGE_FIT_JSON="

PROBE = r"""<!doctype html>
<html><head><meta charset="utf-8"><style>html,body{margin:0}</style></head>
<body>
<iframe id="f" src="__URL__" sandbox="allow-same-origin" style="width:__W__px;height:900px;border:0"></iframe>
<script>
// 必须用 src 指向原文件：srcdoc 里的相对路径会按父页面解析，图片全 404。
// file:// 下读 contentDocument 要浏览器带 --allow-file-access-from-files。
setTimeout(() => {
  const d = document.getElementById('f').contentDocument;
  const out = [];
  d.querySelectorAll('img').forEach((im, i) => {
    if (!im.getBoundingClientRect) return;
    const r = im.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return;   // display:none 之类
    const cs = getComputedStyle(im);
    out.push({
      i: i,
      src: (im.getAttribute('src') || '').split('/').pop(),
      css_w: Math.round(r.width),
      css_h: Math.round(r.height),
      nat_w: im.naturalWidth,
      nat_h: im.naturalHeight,
      object_fit: cs.objectFit || 'fill',
      has_attrs: im.hasAttribute('width') && im.hasAttribute('height'),
      loading: im.getAttribute('loading') || ''
    });
  });
  document.title = 'done';
  const pre = document.createElement('pre');
  pre.id = 'out';
  pre.textContent = 'IMAGE_FIT_JSON=' + JSON.stringify(out);
  document.body.appendChild(pre);
}, 1200);
</script>
</body></html>"""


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


def pick_page(root: Path, page: str | None):
    if page:
        p = (root / page).resolve()
        return p if p.exists() else None
    for name in ("index.html", "index.htm"):
        p = root / name
        if p.exists():
            return p
    found = sorted(root.glob("*.html"))
    return found[0] if found else None


def run_browser(browser: str, url: str, width: int):
    tmp = Path(tempfile.mkdtemp(prefix="imgfit-"))
    out = tmp / "dom.html"
    cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
           "--allow-file-access-from-files", "--force-prefers-reduced-motion",
           "--force-device-scale-factor=1", f"--window-size={width},900",
           "--virtual-time-budget=5000", f"--user-data-dir={tmp / 'ud'}",
           "--dump-dom", url]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=90)
        m = re.search(re.escape(MARK) + r"(\[.*?\])", r.stdout or "", re.S)
        if not m:
            return None
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def local_size(page: Path, src: str):
    if not src or src.startswith(("http://", "https://", "//", "data:")):
        return None
    p = (page.parent / src.split("?")[0]).resolve()
    if p.exists() and p.is_file():
        return p.stat().st_size
    return None


def nice_width(n: int):
    """建议一个落地的宽度：常见的 16:9 素材档，往上取。"""
    for std in (320, 480, 640, 800, 960, 1200, 1440, 1600, 1920, 2560, 3840):
        if std >= n:
            return std
    return int(n)


def main(argv):
    ap = argparse.ArgumentParser(description="图片像素 vs 显示框")
    ap.add_argument("target", nargs="?", default=".")
    ap.add_argument("--page")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--dpr", type=float, default=2.0,
                    help="按几倍屏算（默认 2：拿到链接的人手机上的视网膜屏）")
    ap.add_argument("--browser")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv[1:])

    root = Path(args.target).resolve()
    if not root.is_dir():
        print(f"✗ 不是目录：{root}")
        return 2
    page = pick_page(root, args.page)
    if not page:
        print(f"✗ 找不到入口页（试过 index.html 和任意 *.html）：{root}")
        print("  用 --page 指明。")
        return 2

    html = page.read_text(encoding="utf-8", errors="replace")
    if not re.search(r"<img\b", html, re.I):
        print(f"图片尺寸检查：{page.name}")
        print("  这一页没有 <img>。")
        print("  纯排版页面（靠字号、留白、线条做视觉的）没有图是正常的事。")
        print("  这一项判「不适用」，不是「没测成」——没图就没有尺寸可量，结论是确定的。")
        print("  区别很重要：定档工具把「没测成」当未知，会把每一套纯排版模板都压成「高级」。")
        return 0

    browser = find_browser(args.browser)
    if not browser:
        print("✗ 找不到 Chrome / Edge——要量框的实际宽度，只能在真浏览器里跑")
        return 2

    probe = PROBE.replace("__W__", str(args.width))
    tmp = Path(tempfile.mkdtemp(prefix="imgfit-p-"))
    try:
        page_url = "file:///" + str(page).replace("\\", "/")
        probe = probe.replace("__URL__", page_url)
        pfile = tmp / "probe.html"
        pfile.write_text(probe, encoding="utf-8")
        url = "file:///" + str(pfile).replace("\\", "/")
        items = run_browser(browser, url, args.width)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if not items:
        print("✗ 浏览器没量出来（超时或脚本没跑到）。")
        return 2

    print(f"图片尺寸检查：{page.name}　宽 {args.width}　按 {args.dpr:g}x 屏算")
    print()
    print(f"  {'图':<20}{'显示框':>10}{'原始像素':>12}{'倍数':>8}")
    problems, rows = [], []
    for it in items:
        need_w = it["css_w"] * args.dpr
        need_h = it["css_h"] * args.dpr
        nat_w, nat_h = it["nat_w"], it["nat_h"]
        if not nat_w or not nat_h:
            problems.append(f"{it['src'] or '(内联图)'} 没加载出来，量不到原始像素——"
                            "路径对不对？")
            continue
        ratio = nat_w / need_w if need_w else 0
        rows.append({**it, "need_w": round(need_w), "ratio": round(ratio, 2)})
        print(f"  {it['src'][:19]:<20}{it['css_w']:>9}px{nat_w:>11}px{ratio:>7.2f}x")

        # 1 浪费
        if ratio > WASTE:
            target = nice_width(int(need_w))
            size = local_size(page, it["src"])
            save = ""
            if size:
                keep = (target / nat_w) ** 2
                save = f"，这一张能从 {size / 1024:.0f}KB 降到约 {size * keep / 1024:.0f}KB"
            problems.append(
                f"{it['src']} 原图 {nat_w}px 宽，实际只在 {it['css_w']}px 的框里显示"
                f"（{args.dpr:g}x 屏需要 {int(need_w)}px）——多了 {ratio:.1f} 倍像素。"
                f"缩到 {target}px 宽就够{save}")
        # 2 糊
        elif ratio < SOFT:
            up = 1 / ratio
            problems.append(
                f"{it['src']} 原图只有 {nat_w}px，却放在 {it['css_w']}px 的框里——"
                f"{args.dpr:g}x 屏上等于放大 {up:.1f} 倍，一定糊。要么换大图，"
                f"要么把框收窄到 {int(nat_w / args.dpr)}px 以内")

        # 3 拉伸
        if it["object_fit"] not in ("cover", "contain"):
            nat_ar = nat_w / nat_h
            box_ar = it["css_w"] / it["css_h"]
            diff = abs(nat_ar - box_ar) / nat_ar
            if diff > ASPECT:
                problems.append(
                    f"{it['src']} 比例对不上：原图 {nat_ar:.2f}，框 {box_ar:.2f}"
                    f"（差 {diff * 100:.0f}%），object-fit 是 {it['object_fit']}——"
                    "图会被拉变形。加 object-fit: cover，或者改框的比例")

        # 4 抖动
        if not it["has_attrs"]:
            problems.append(
                f"{it['src']} 没有 width / height 属性——图加载完页面会往下跳一截"
                "（CLS，手机上最明显）。写上真实像素，CSS 里再用 max-width: 100% 收")

    print()
    if args.json:
        print(json.dumps({"page": page.name, "items": rows, "problems": problems},
                         ensure_ascii=False))
    if problems:
        print(f"✗ {len(problems)} 处对不上：")
        for p in problems:
            print(f"  · {p}")
        print()
        print("  这几条都不会让页面「看起来坏」，所以最容易漏——首屏在 2x 手机上糊、")
        print("  或者一个卡片偷走一兆流量，都是交付之后才被发现的。")
        return 1

    print("✓ 每张图的像素都和它被放的框对得上。")
    print("  背景图（CSS url）没查；图裁在哪、好不好看，机器也判不了。")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    sys.exit(main(sys.argv))
