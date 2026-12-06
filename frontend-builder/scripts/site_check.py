#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多页站：这些页是不是一个人做的。

为什么要有这一道：
    前面十三道门都是单页的——`preflight` 一次跑一页，跑完这一页就算这一页合格。
    但真实交付常常是三到五页：首页 / 产品 / 关于 / 联系。

    而多页站最容易出的问题不是「哪一页不合格」，是「几页像几个人做的」：
    首页标题 128px、产品页 96px；首页正文 16、联系页 14；两页共用一套色，
    第三页自己调了一个近似色。每一页单看都过得去，连起来看是拼的。

    这件事只有把几页摆在一起才看得出来。

它判什么（三条，只判「像不像一套」）：
    1. 共用样式表    两页引的是不是同一份 css（同路径同内容）。共用 = 一套 token
    2. 正文基准字号  各页的 body_fs（字数最多的那一档）相差不超过 1px
    3. 峰值字号      各页最大字号相差不超过 15%——可以不同的峰值，但不能差一个量级

不判什么（写清楚，免得以为过了就万事大吉）：
    · 每页内部的字号阶梯、对齐、留白 —— 那是各页自己的事，跑 preflight
    · 各页的文案口吻 —— 那是「一致性核验」5.7 的活，机器判不了
    · 导航是否每页都一致（哪一页漏了一个菜单项）—— 这要人看，或者另写

它只在一个目录里有**互相链接**的多个 html 时才跑。八套模板每套只有一个
index.html，跑它会给「这不是多页站」并退出 2——那不是失败，是不适用。

用法：
    python site_check.py <目录>
    python site_check.py <目录> --page index.html       # 只从这一页出发找同站
    python site_check.py <目录> --json

退出码：0 像一套 / 1 不像 / 2 不是多页站（只有一页，或页面之间不互链）
"""
from __future__ import annotations

import argparse
import hashlib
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

SKIP_DIRS = {"docs", "node_modules", ".git", "_backup", "backup", "备份", "dist"}
SKIP_NAME = re.compile(r"(copy|副本|备份|old|bak|\.min\.)", re.I)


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


def html_pages(root: Path):
    out = []
    for f in root.rglob("*.html"):
        rel = f.relative_to(root)
        if any(part.lower() in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        if SKIP_NAME.search(f.name):
            continue
        out.append(f)
    return sorted(out)


def links_to(page: Path, root: Path):
    """这页的 a[href] 指向本地的另一页。只认 .html 结尾或空（目录下的 index）。"""
    try:
        html = page.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    out = set()
    for m in re.finditer(r'<a\b[^>]*\bhref\s*=\s*["\']([^"\']+)["\']', html, re.I):
        href = m.group(1).split("?")[0].split("#")[0]
        if not href or re.match(r"^(https?:)?//|^mailto:|^tel:|^javascript:", href):
            continue
        p = (page.parent / href).resolve()
        if p.is_dir():
            p = p / "index.html"
        if p.suffix.lower() != ".html" and not p.exists():
            p = p.with_suffix(".html")
        try:
            p.relative_to(root)
        except ValueError:
            continue
        if p.exists() and p.is_file():
            out.add(p)
    return out


def components(pages, root):
    """互相链接的连通分量。孤立的单页不算一个站。"""
    graph = {p: links_to(p, root) for p in pages}
    seen, comps = set(), []
    for p in pages:
        if p in seen:
            continue
        stack, comp = [p], set()
        while stack:
            cur = stack.pop()
            if cur in comp:
                continue
            comp.add(cur)
            seen.add(cur)
            for nb in graph.get(cur, ()):
                if nb in pages and nb not in comp:
                    stack.append(nb)
            # 被链接的页也要能反向找到（单向往回）
            for src, dsts in graph.items():
                if cur in dsts and src not in comp:
                    stack.append(src)
        comps.append(sorted(comp))
    return comps


def stylesheets(page: Path):
    try:
        html = page.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for m in re.finditer(r'<link[^>]+rel\s*=\s*["\']?stylesheet["\']?[^>]*>', html, re.I):
        href = re.search(r'href\s*=\s*["\']([^"\']+)["\']', m.group(0))
        if not href or re.match(r"^(https?:)?//", href.group(1)):
            continue
        p = (page.parent / href.group(1).split("?")[0]).resolve()
        if p.exists():
            digest = hashlib.sha1(p.read_bytes()).hexdigest()[:12]
            out.append((p.name, digest))
    return out


def read_metrics(browser, page: Path, width: int):
    """只依赖 type_scale 的读数。

    不用 extreme_check：它对「一屏之内」的页会 exit 2（后台、短宣传页本来就不适用），
    而多页站里常见的就是短页。正文和峰值从字号档里自己算：
    正文 = 字数最多的那一档，峰值 = 最大那一档。这两条定义和 extreme_check 一致。
    """
    r = subprocess.run([sys.executable, str(HERE / "type_scale.py"), str(page.parent),
                        "--page", page.name, "--width", str(width), "--json"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    data = None
    for line in reversed((r.stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                pass
            break
    if not data or not data.get("sizes"):
        return None
    sizes = data["sizes"]
    body = max(sizes, key=lambda s: s["n"])["fs"]
    head = max(sizes, key=lambda s: s["fs"])["fs"]
    return {"body": body, "head": head, "levels": len(data.get("major") or [])}


def main(argv):
    ap = argparse.ArgumentParser(description="多页站：这些页是不是一个人做的")
    ap.add_argument("target", nargs="?", default=".")
    ap.add_argument("--page", help="只从这一页出发找同站（多站并存时用）")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--browser")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv[1:])

    root = Path(args.target).resolve()
    if not root.is_dir():
        print(f"✗ 不是目录：{root}")
        return 2
    pages = html_pages(root)
    if not pages:
        print(f"✗ 目录里没有 html：{root}")
        return 2

    if args.page:
        start = (root / args.page).resolve()
        if not start.exists():
            print(f"✗ 找不到 {args.page}")
            return 2
        comps = [sorted({start} | links_to(start, root))]
    else:
        comps = components(pages, root)

    sites = [c for c in comps if len(c) >= 2]
    if not sites:
        print(f"多页站检查：{root}")
        print(f"  找到 {len(pages)} 个 html，但它们之间没有互相链接——"
              f"这不是一个站，是 {len(pages)} 个独立的页。")
        print("  单页请用 preflight.py；确认是一个站、只是还没加导航的话，先加导航。")
        return 2

    browser = find_browser(args.browser)
    if not browser:
        print("✗ 找不到 Chrome / Edge——量和排版有关，只能真浏览器里跑")
        return 2

    print(f"多页站检查：{root}")
    print(f"  一个站，{len(sites[0])} 页：")
    for p in sites[0]:
        print(f"    · {p.relative_to(root)}")

    # 共享样式表
    sheets = {p: stylesheets(p) for p in sites[0]}
    digests = {}
    for p, lst in sheets.items():
        for name, dg in lst:
            digests.setdefault(dg, []).append(str(p.relative_to(root)))
    shared = [v for v in digests.values() if len(v) >= 2]

    # 逐页读数
    print("\n  逐页读数（宽 %d）" % args.width)
    print(f"    {pad('页', 18)}{pad('正文', 8)}{pad('峰值', 10)}{pad('档数', 6)}")
    data = {}
    for p in sites[0]:
        m = read_metrics(browser, p, args.width)
        body = m["body"] if m else None
        head = m["head"] if m else None
        major = m["levels"] if m else None
        data[p] = (body, head, major)
        print(f"    {pad(str(p.relative_to(root)), 18)}"
              f"{pad(f'{body:g}px' if body else '—', 8)}"
              f"{pad(f'{head:g}px' if head else '—', 10)}"
              f"{pad(major if major is not None else '—', 6)}")

    problems = []
    if shared:
        print(f"\n  ✓ 有 {len(shared)} 组页共用同一份样式（同内容同 hash）——token 是同一套")
    else:
        problems.append("没有两页共用同一份样式表——要么各写各的，要么路径不同但内容一样"
                        "（那就该合并成一份）")

    bodies = [(p, v[0]) for p, v in data.items() if v[0]]
    heads = [(p, v[1]) for p, v in data.items() if v[1]]
    if len(bodies) >= 2:
        lo = min(b for _, b in bodies)
        hi = max(b for _, b in bodies)
        if hi - lo > 1.0:
            detail = "、".join(f"{p.name} {b:g}px" for p, b in bodies)
            problems.append(f"正文基准字号不一致：{detail}——差 {hi - lo:.1f}px。"
                            "正文是读的那一层，差 1px 读者就会觉得「这页的字好像小一点」")
        else:
            print(f"  ✓ 正文基准一致（{lo:g}px）")
    if len(heads) >= 2:
        lo = min(h for _, h in heads)
        hi = max(h for _, h in heads)
        if lo and (hi - lo) / lo > 0.15:
            detail = "、".join(f"{p.name} {h:g}px" for p, h in heads)
            problems.append(f"峰值字号相差 {((hi - lo) / lo) * 100:.0f}%：{detail}——"
                            "各页可以有不同的峰值，但差超过 15% 就是两套系统了")
        else:
            print(f"  ✓ 峰值字号在同一档（{lo:g}–{hi:g}px）")

    print()
    if args.json:
        print(json.dumps({"pages": [str(p.relative_to(root)) for p in sites[0]],
                          "problems": problems}, ensure_ascii=False))
    if problems:
        print(f"✗ {len(problems)} 处，这几页不像一个人做的：")
        for p in problems:
            print(f"  · {p}")
        print("\n  多页站的一致性不是「每页都合格」能凑出来的。三页共用一份 token 表，")
        print("  改字号改那一处，别在每页的 css 里各写一遍——那是最常见的分裂来源。")
        return 1

    print("✓ 像一个站：共用同一份样式，正文和峰值在同一档。")
    print("  这不管每页自身合不合格（那是 preflight 的活），也不管导航有没有漏项（那要人看）。")
    return 0


def pad(s, n):
    import unicodedata
    w = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(s))
    return str(s) + " " * max(0, n - w)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    sys.exit(main(sys.argv))
