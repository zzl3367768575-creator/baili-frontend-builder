#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打开速度：这一页送到客户手机上，他等不等得住。

为什么要有这一道：
    前面十一道门的每一道都在量「好不好看」。没有一道量「打不打得开」。
    而真实世界里，看的那一步排在打开之后——老安卓机在 4G 下刷三秒还没
    内容，人就退出了。排版再贵也没人看见。

    这一道不为「优秀」定线，为「不让人等」定线。所以门槛是宽的：
    它抓的是「原图直出」「整包字体」「五个阻塞脚本」这类一眼就该改的东西，
    不是「还能再压 20KB」。

它查七件（都是静态的，不启动浏览器——这一道要快，每页都跑）：
    1. 单页总重      HTML + CSS + JS + 本地图片，超过 1.5MB
    2. 单张图        超过 300KB（1440 宽的照片压成 WebP q75 大约 120–200KB）
    3. 大图用 PNG    超过 200KB 的 PNG（照片类存 PNG 通常是原图直出）
    4. 字体体积      单个 @font-face 指向的文件超过 300KB（中文没子集化，
                     完整字重 5–10MB，首屏必崩）
    5. 阻塞脚本      <script src> 没有 defer / async
    6. 样式表数量    <link rel=stylesheet> 超过 2 个（说明没合并）
    7. 重复引入      同一个 css / js 引了两次

不查什么（说明白，免得以为过了就万事大吉）：
    · 首屏渲染时间、LCP / CLS —— 要真设备真网络，无头浏览器量的数不可信
    · 服务端 gzip / brotli —— 那是部署侧的事，本地文件量不到
    · 图片像素和展示尺寸是否匹配 —— 要量布局，交给 stress_check 那一类工具
    这三件在收尾时会明确列出来，不算通过。

用法：
    python perf_check.py <产物目录>
    python perf_check.py <产物目录> --page index.html
    python perf_check.py <产物目录> --budget 2.0      # 总重放宽到 2MB（长图多的落地页）

退出码：0 达标 / 1 有超线 / 2 前提不成立（目录、入口页）
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

# 门槛。改之前先想清楚这几条各自防的是什么事故，不是「凭感觉定个数」。
TOTAL_MB = 1.5          # 4G 下约 2 秒，加解析渲染，首屏 3 秒内能出内容
IMG_KB = 300            # 1440 宽照片压 WebP q75 约 120–200KB，超 300 是原图直出
PNG_KB = 200            # 照片存 PNG 是浪费，同样画质大 3–8 倍
FONT_KB = 300           # 中文子集化后 40–120KB，300KB 是「至少做了子集化」的下限
MAX_CSS = 2             # 超过两个样式表说明没合并

IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".svg"}


def human(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f}MB"
    if n >= 1024:
        return f"{n / 1024:.0f}KB"
    return f"{n}B"


def img_size(p: Path):
    """读图片头拿像素。只读前几百字节——整图读进来没有意义。
    PNG / JPEG / GIF 三种够用；WebP / AVIF 拿不到就返回 None，不瞎猜。"""
    try:
        with p.open("rb") as f:
            head = f.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
                w, h = struct.unpack(">II", head[16:24])
                return w, h
            if head[:6] in (b"GIF87a", b"GIF89a"):
                w, h = struct.unpack("<HH", head[6:10])
                return w, h
            if head[:2] == b"\xff\xd8":
                f.seek(2)
                while True:
                    b = f.read(1)
                    while b and b != b"\xff":
                        b = f.read(1)
                    marker = f.read(1)
                    if not marker:
                        return None
                    if marker[0] in (0xD8, 0xD9) or 0xD0 <= marker[0] <= 0xD7:
                        continue
                    seg_len = struct.unpack(">H", f.read(2))[0]
                    if 0xC0 <= marker[0] <= 0xCF and marker[0] not in (0xC4, 0xC8, 0xCC):
                        f.read(1)
                        h, w = struct.unpack(">HH", f.read(4))
                        return w, h
                    f.seek(seg_len - 2, 1)
    except Exception:
        return None
    return None


def local_refs(html: str, base: Path):
    """从 HTML 里挑出本地引用。外链（http/https/data:）不算体积——那些不是我们发的包。"""
    out = {"css": [], "js": [], "img": []}
    for m in re.finditer(r'<link[^>]+rel\s*=\s*["\']?stylesheet["\']?[^>]*>', html, re.I):
        tag = m.group(0)
        href = re.search(r'href\s*=\s*["\']([^"\']+)["\']', tag)
        if href and not re.match(r"^(https?:)?//|^data:", href.group(1)):
            out["css"].append((href.group(1), tag))
    for m in re.finditer(r"<script\b[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"'][^>]*>", html, re.I):
        if re.match(r"^(https?:)?//|^data:", m.group(1)):
            continue
        out["js"].append((m.group(1), m.group(0)))
    for m in re.finditer(r"<img\b[^>]*>", html, re.I):
        src = re.search(r'\bsrc\s*=\s*["\']([^"\']+)["\']', m.group(0))
        if src and not re.match(r"^(https?:)?//|^data:", src.group(1)):
            out["img"].append((src.group(1), m.group(0)))
    return out


def resolve(base: Path, ref: str):
    p = (base / ref.split("?")[0].split("#")[0]).resolve()
    return p if p.exists() and p.is_file() else None


def main(argv):
    ap = argparse.ArgumentParser(description="打开速度：这一页送到客户手机上，他等不等得住")
    ap.add_argument("target", nargs="?", default=".")
    ap.add_argument("--page", default="index.html")
    ap.add_argument("--budget", type=float, default=TOTAL_MB, help="总重上限（MB），默认 1.5")
    args = ap.parse_args(argv[1:])

    root = Path(args.target).resolve()
    page = root / args.page
    if not page.exists():
        print(f"✗ 找不到入口页：{page}")
        return 2

    html = page.read_text(encoding="utf-8", errors="replace")
    refs = local_refs(html, root)

    print(f"打开速度：{args.page}")
    print("=" * 56)

    problems = []
    total = page.stat().st_size
    stat = {"html": total, "css": 0, "js": 0, "img": 0}

    # ---- 1 样式表：数量、体积、重复 ----
    css_files = []
    seen_css = set()
    for href, tag in refs["css"]:
        p = resolve(root, href)
        if p is None:
            problems.append(f"样式表引了但找不到：{href}")
            continue
        if p in seen_css:
            problems.append(f"同一个样式表引了两次：{href}——第二次是白等的请求")
            continue
        seen_css.add(p)
        css_files.append(p)
        stat["css"] += p.stat().st_size
    if len(css_files) > MAX_CSS:
        names = "、".join(p.name for p in css_files)
        problems.append(f"{len(css_files)} 个样式表（{names}）——超过 {MAX_CSS} 个说明没合并，"
                        "每个都是阻塞渲染的请求")

    # ---- 2 脚本：阻塞与重复 ----
    js_files = []
    seen_js = set()
    for src, tag in refs["js"]:
        p = resolve(root, src)
        if p is None:
            problems.append(f"脚本引了但找不到：{src}")
            continue
        if p in seen_js:
            problems.append(f"同一个脚本引了两次：{src}")
            continue
        seen_js.add(p)
        js_files.append(p)
        stat["js"] += p.stat().st_size
        low = tag.lower()
        if "defer" not in low and "async" not in low and "module" not in low:
            problems.append(f"{src} 没有 defer / async——它会把后面的解析全停住")

    # ---- 3 图片：体积、格式、像素 ----
    big_imgs, png_imgs = [], []
    for src, tag in refs["img"]:
        p = resolve(root, src)
        if p is None:
            problems.append(f"图片引了但找不到：{src}")
            continue
        sz = p.stat().st_size
        stat["img"] += sz
        if sz > IMG_KB * 1024:
            dim = img_size(p)
            dims = f"{dim[0]}×{dim[1]}，" if dim else ""
            big_imgs.append(f"{p.name}（{dims}{human(sz)}）")
        if p.suffix.lower() == ".png" and sz > PNG_KB * 1024:
            png_imgs.append(f"{p.name}（{human(sz)}）")
        if p.suffix.lower() in (".png", ".jpg", ".jpeg") and '<img' in tag.lower() \
                and "loading=" not in tag.lower() and "fetchpriority" not in tag.lower():
            # 首屏之外的图应该懒加载。这里只能提示——哪张在首屏，静态分析看不出来。
            pass

    if big_imgs:
        problems.append(f"{len(big_imgs)} 张图超过 {IMG_KB}KB：" + "、".join(big_imgs[:4])
                        + "——照片类压成 WebP q75 通常能到 1/3 体积")
    if png_imgs:
        problems.append(f"{len(png_imgs)} 张 PNG 超过 {PNG_KB}KB：" + "、".join(png_imgs[:4])
                        + "——同样是画质，照片存 PNG 比 WebP 大 3–8 倍")

    # ---- 4 字体：@font-face 指向的本地文件 ----
    font_files = []
    for css in css_files:
        text = css.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"@font-face\s*\{[^}]*\}", text):
            block = m.group(0)
            fam = re.search(r"font-family\s*:\s*([^;]+);", block)
            for u in re.finditer(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", block):
                p = resolve(css.parent, u.group(1))
                if p is None:
                    continue
                sz = p.stat().st_size
                total += sz
                font_files.append((p.name, sz, (fam.group(1).strip() if fam else "?")))
    for name, sz, fam in font_files:
        if sz > FONT_KB * 1024:
            problems.append(f"字体 {name} 有 {human(sz)}（{fam}）——中文完整字重 5–10MB，"
                            f"超过 {FONT_KB}KB 基本是没子集化，首屏会先白一下再跳字")

    total += stat["css"] + stat["js"] + stat["img"]

    # ---- 报体积 ----
    print(f"\n  体积")
    print(f"    HTML   {human(stat['html']):>8}")
    print(f"    CSS    {human(stat['css']):>8}   {len(css_files)} 个文件")
    print(f"    JS     {human(stat['js']):>8}   {len(js_files)} 个文件")
    print(f"    图片   {human(stat['img']):>8}   {len(refs['img'])} 张")
    if font_files:
        print(f"    字体   {human(sum(s for _, s, _ in font_files)):>8}   {len(font_files)} 个文件")
    print(f"    ────────────────")
    line = args.budget * 1024 * 1024
    mark = "✓" if total <= line else "✗"
    print(f"    {mark} 合计 {human(total)}   （线 {args.budget:g}MB）")
    if total > line:
        problems.append(f"整包 {human(total)}，超过 {args.budget:g}MB——"
                        "4G 下要等三秒以上才有内容，人已经退出了")

    # ---- 判 ----
    print()
    if problems:
        print(f"✗ {len(problems)} 处：")
        for p in problems:
            print(f"  · {p}")
        print("\n  先改最上面一条。体积这一项和别的门不一样：改一条能省一大块，")
        print("  不像字号阶梯要一条条调。压一张图、给一个脚本加 defer，比打磨间距值当得多。")
    else:
        print("✓ 体积达标：总重在线内，图片和字体没超，脚本不阻塞。")

    print("\n它查不了的三件（不是通过，是没测）：")
    print("  1. 首屏什么时候真的画出东西（LCP / CLS）——要真设备真网络，无头浏览器量的不可信")
    print("  2. 服务器有没有开 gzip / brotli——本地量不到，部署时确认一下")
    print("  3. 图片像素和它被显示的框差多少——要量布局，看 stress_check 那一类")
    return 1 if problems else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    sys.exit(main(sys.argv))
