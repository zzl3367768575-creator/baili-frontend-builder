#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""这个包，能不能就这么交出去。

lint 查了「页间链接指向的 .html 存不存在」，但只查了这一种。真正让交付翻车的
是另外五种，全都看不见：

    1. 断链     <img src="img/hero.png"> 文件不在 —— 图上是一个裂图标。
                <link href="css/style.css"> 不在 —— 整站裸奔，纯文字。
                CSS 里 url(../fonts/x.woff2) 不在 —— 字体掉回系统默认,
                这个最阴，因为它不报错，只是"看起来不太对"。
    2. 绝对路径  src="/css/style.css"。两种场景都死：双击打开时 "/" 是盘根；
                传到服务器子目录（/project/、GitHub Pages 的 /repo/）时
                "/" 是域名根。本地起个根服务器自测，永远发现不了。
    3. 本机路径  C:\\Users\\zhihu\\...、/Users/zhihu/...、file:///D:/...
                换台机器就废，而且把目录结构漏给别人。
    4. 空引用    src="" href=""。浏览器不会跳过，它会重新请求当前页——
                一个页面里几个空的 src，等于多下几遍自己。
    5. 大小写    Windows 不区分，Linux 服务器区分。img src="Hero.PNG" 而文件
                叫 hero.png，在你这台机器上 100% 正常，一上服务器 404。
                这一条只有在一台不区分大小写的机器上查才有意义——正好是这台。

后两条（4、5）是"本地永远复现不了"的那类。所以这道门不是锦上添花：
它在替将来的服务器看一眼。

不查什么：
    · 远程资源能不能访问（要联网，且随时会变）
    · 引用的文件内容对不对（比如 style.css 里少了哪条规则）
    · 图片尺寸 / 体积 —— perf_check 与 image_fit 的活

用法：
    python bundle_check.py <目录>
    python bundle_check.py <目录> --json

退出码：0 可以交 / 1 交出去会坏 / 2 目录里没有页面
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

SKIP_DIRS = {"node_modules", ".git", "dist", "docs", ".github", "__pycache__"}

# 页面里"指向一个本地文件"的属性
ATTR_RES = [
    re.compile(r'<img\b[^>]*?\bsrc\s*=\s*["\']([^"\']*)["\']', re.I),
    re.compile(r'<script\b[^>]*?\bsrc\s*=\s*["\']([^"\']*)["\']', re.I),
    re.compile(r'<link\b[^>]*?\bhref\s*=\s*["\']([^"\']*)["\']', re.I),
    re.compile(r'<source\b[^>]*?\bsrc\s*=\s*["\']([^"\']*)["\']', re.I),
    re.compile(r'<(?:video|audio|iframe|embed)\b[^>]*?\bsrc\s*=\s*["\']([^"\']*)["\']', re.I),
    re.compile(r'<object\b[^>]*?\bdata\s*=\s*["\']([^"\']*)["\']', re.I),
]

CSS_URL_RE = re.compile(r'url\(\s*["\']?([^"\')]+)["\']?\s*\)', re.I)
CSS_IMPORT_RE = re.compile(r'@import\s+(?:url\(\s*)?["\']([^"\')]+)["\']', re.I)
STYLE_ATTR_RE = re.compile(r'style\s*=\s*["\']([^"\']*)["\']', re.I)

SKIP_PREFIX = ("http://", "https://", "//", "data:", "mailto:", "tel:",
               "javascript:", "#", "?", "about:", "blob:")
DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")
HOME_RE = re.compile(r"^(?:file:)?/(?:Users|home)/[^/]+/", re.I)


def is_external(ref: str) -> bool:
    r = ref.strip()
    if not r:
        return False            # 空引用留给专门一条判据
    low = r.lower()
    return any(low.startswith(p) for p in SKIP_PREFIX)


def rel_paths(root: Path):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS]
        for fn in filenames:
            yield Path(dirpath) / fn


def strip_query(ref: str) -> str:
    return re.split(r"[?#]", ref, maxsplit=1)[0]


def resolve_case_insensitive(base: Path, ref: str):
    """返回 (状态, 真实路径)。状态：ok / missing / case。

    只有 Windows / macOS 这类不区分大小写的机器才需要这一步：文件系统会
    老老实实把 Hero.PNG 打开，而 Linux 服务器不会。
    """
    cur = base
    parts = [p for p in re.split(r"[\\/]+", ref) if p not in ("", ".")]
    if not parts:
        return "ok", cur
    for i, seg in enumerate(parts):
        if seg == "..":
            cur = cur.parent
            continue
        nxt = cur / seg
        if nxt.exists():
            # 名字对得上吗？同一目录里有没有只差大小写的？
            try:
                names = os.listdir(cur) if cur.exists() else []
            except OSError:
                names = []
            if seg not in names:
                exact = [n for n in names if n.lower() == seg.lower()]
                if exact:
                    return "case", cur / exact[0]
                return "missing", nxt
            cur = nxt
        else:
            return "missing", nxt
    return "ok", cur


def scan(root: Path):
    pages = [p for p in rel_paths(root) if p.suffix.lower() in (".html", ".htm")]
    styles = [p for p in rel_paths(root) if p.suffix.lower() in (".css",)]

    findings = []   # (kind, where, message)
    checked = 0

    def check_ref(src_file: Path, ref: str, kind_hint: str):
        nonlocal checked
        ref = ref.strip()
        if not ref:
            return
        if ref.lower().startswith(("http://", "https://", "//", "data:", "mailto:",
                                   "tel:", "javascript:", "#", "?", "about:", "blob:")):
            return
        if DRIVE_RE.match(ref) or HOME_RE.match(ref) or ref.lower().startswith("file:"):
            findings.append(("本机路径", str(src_file.relative_to(root)),
                             f"{ref} 是本机绝对路径——换台电脑就打不开，"
                             "而且把目录结构露给了对方。改成相对路径"))
            return
        if ref.startswith("/"):
            findings.append(("绝对路径", str(src_file.relative_to(root)),
                             f"{ref} 以 / 开头：双击打开时 / 是盘根，"
                             "传到子目录（/project/）时 / 是域名根——两种都 404。改成相对路径"))
            return
        clean = strip_query(ref)
        if not clean:
            return
        checked += 1
        status, real = resolve_case_insensitive(src_file.parent, clean)
        if status == "missing":
            findings.append((f"断链（{kind_hint}）", str(src_file.relative_to(root)),
                             f"{ref} 指向的文件不存在——打开就是裂图标 / 没样式 / 字体掉回系统默认"))
        elif status == "case":
            findings.append(("大小写", str(src_file.relative_to(root)),
                             f"{ref} 在 Windows 上能打开，但磁盘上的名字是 "
                             f"{real.name}——Linux 服务器区分大小写，上线就是 404。"
                             "本地测一百遍都正常，这一条只有在这儿才查得出来"))

    for page in pages:
        try:
            text = page.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        # 空引用
        for m in re.finditer(r'\b(src|href)\s*=\s*["\']\s*["\']', text, re.I):
            findings.append(("空引用", str(page.relative_to(root)),
                             f'{m.group(1)}="" 不是"什么都不做"——浏览器会重新请求当前页，'
                             "几个空的 src 等于多下几遍自己。要么删掉，要么填真地址"))
        for rx in ATTR_RES:
            for m in rx.finditer(text):
                check_ref(page, m.group(1), "页面引用")
        for m in STYLE_ATTR_RE.finditer(text):
            for u in CSS_URL_RE.finditer(m.group(1)):
                check_ref(page, u.group(1), "内联样式")

    for sheet in styles:
        try:
            text = sheet.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in CSS_URL_RE.finditer(text):
            check_ref(sheet, m.group(1), "样式表")
        for m in CSS_IMPORT_RE.finditer(text):
            check_ref(sheet, m.group(1), "样式表")

    return pages, styles, checked, findings


def main(argv):
    ap = argparse.ArgumentParser(description="这个包能不能就这么交出去")
    ap.add_argument("target", nargs="?", default=".")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv[1:])

    root = Path(args.target).resolve()
    if not root.is_dir():
        print(f"✗ 不是目录：{root}")
        return 2

    pages, styles, checked, findings = scan(root)
    if not pages:
        print(f"✗ 目录里没有 html：{root}")
        return 2

    print(f"交付包检查：{root.name}")
    print(f"  {len(pages)} 个页面、{len(styles)} 个样式表，核了 {checked} 处本地引用")
    print()

    if args.json:
        print(json.dumps({"pages": len(pages), "refs": checked,
                          "findings": [{"kind": k, "at": w, "msg": m} for k, w, m in findings]},
                         ensure_ascii=False))

    if not findings:
        print("✓ 引用都落得到实处，路径都是相对路径，大小写也都对。")
        print("  没查远程资源通不通（要联网），也没查引用的文件里内容对不对。")
        return 0

    # 按类归拢，同一类只说一次做法
    order = ["断链（页面引用）", "断链（样式表）", "断链（内联样式）",
             "绝对路径", "本机路径", "空引用", "大小写"]
    groups = {}
    for k, w, m in findings:
        groups.setdefault(k, []).append((w, m))

    for k in order + [x for x in groups if x not in order]:
        if k not in groups:
            continue
        items = groups[k]
        print(f"✗ {k}　{len(items)} 处")
        for w, m in items[:8]:
            print(f"    · [{w}] {m}")
        if len(items) > 8:
            print(f"    · 还有 {len(items) - 8} 处同类")
        print()

    total = len(findings)
    print(f"❌ {total} 处会让交付出问题。")
    if any(k == "大小写" for k, _, _ in findings):
        print("  大小写那几条最值得停下来看：它们在你自己的机器上是好的，")
        print("  只有换到一台区分大小写的机器（绝大多数服务器）才会裂。")
    return 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    sys.exit(main(sys.argv))
