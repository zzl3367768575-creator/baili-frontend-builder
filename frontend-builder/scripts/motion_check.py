#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""动效：动的东西有因果吗，动错地方了吗。

技能里关于动效此前只有四条禁令（过渡 <200ms、不用 ease-in、高频 0ms、
循环动画去掉），全是「别做错」，没有「怎么做」。references/motion-library.md
补了后者；这道门验前者，外加几条以前没人管的硬伤。

它不判「好不好看」——那只能人看。它判四件事：

  ERROR（真坏，交出去会出事）
    1. transition: all          会把所有可动画属性都挂上过渡，包括你没想到的
                                width。改一次布局就掉帧，且浏览器算不出来。
    2. 进场先隐藏，但没挂 .js   opacity:0 / visibility:hidden 写在全局规则上，
                                脚本没跑起来、被禁、或被安全策略拦掉——
                                整页空白，且搜索引擎抓到的是空白。
    3. 有动效但无减弱兜底      全包没有任何 prefers-reduced-motion。前庭功能
                                障碍的人会眩晕，这是 WCAG 2.3.3 的硬要求。

  WARN（能用，但不一致）
    4. 用了 ease-in            起步慢，松手之后才开始动，观感是卡了一下。
    5. 时长档超过五档          120/200/400/640/1200 之外的值越多，整站越像
                                七个人拼的。
    6. 动布局属性              过渡 width/height/top/left/margin 会触发重排，
                                中低端机直接卡成幻灯片。只该动 transform/opacity。
    7. infinite 循环           不是不许，是要有理由（光晕呼吸算，图标转圈不算）。
    8. scroll 事件里改样式     有 IntersectionObserver 却还在 scroll 里逐帧写
                                style，等于两套机制打架。

  INFO
    9. 有 animation 但没 IO    纯 CSS 一次性播放是允许的，只是提醒一句：
                                首屏以下的元素，用户滚到时动画早放完了。

不查什么：
    · 动效好不好看、有没有因果（motion-library 第 5 节五条，人判）
    · 真机上掉不掉帧（要跑起来，还得有性能面板）
    · 每帧的合成层情况

用法：
    python motion_check.py <目录>
    python motion_check.py <目录> --json --strict

退出码：0 没有 ERROR / 1 有 ERROR / 2 目录里没有样式文件（不是通过，是不适用）
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

STYLE_EXTS = {".css", ".scss", ".less"}
SCRIPT_EXTS = {".js", ".mjs", ".jsx", ".ts", ".tsx", ".vue"}

# 只要动这几个属性就会重排。transform / opacity / filter 走合成层，不在表里。
LAYOUT_PROPS = {
    "width", "height", "top", "left", "right", "bottom",
    "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
    "padding", "padding-top", "padding-right", "padding-bottom", "padding-left",
    "font-size", "line-height", "border-width", "flex-basis", "gap",
}

TIME_RE = re.compile(r"\b(\d+(?:\.\d+)?)(ms|s)\b")
RULE_RE = re.compile(r"([^{}@;]+)\{([^{}]*)\}")
DECL_RE = re.compile(r"([-a-zA-Z]+)\s*:\s*([^;{}]+)")

# 五档之外的值不算错，只是会被数出来
BASE_DURATIONS = {120, 200, 400, 640, 1200}


def cut_at_blocks(css: str, tag: str):
    """把 @tag 的整块切出来（含嵌套花括号），返回 (剩余文本, 块列表)。"""
    rest, blocks, i = [], [], 0
    pat = re.compile(r"@" + re.escape(tag) + r"\b[^{]*\{")
    while True:
        m = pat.search(css, i)
        if not m:
            break
        depth, j = 0, m.end() - 1
        while j < len(css):
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        rest.append(css[i:m.start()])
        blocks.append(css[m.start():j + 1])
        i = j + 1
    rest.append(css[i:])
    return "".join(rest), blocks


def to_ms(value: str) -> float:
    m = TIME_RE.search(value)
    if not m:
        return 0.0
    n = float(m.group(1))
    return n if m.group(2) == "ms" else n * 1000


def strip_comments(text: str, ext: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    if ext in {".css", ".scss", ".less"}:
        return text
    return re.sub(r"(?m)^\s*//.*$", "", text)


def collect(root: Path):
    css_files, js_files, html_files = [], [], []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if any(part in {"__pycache__", "node_modules", ".git"} for part in p.parts):
            continue
        ext = p.suffix.lower()
        if ext in STYLE_EXTS:
            css_files.append(p)
        elif ext in SCRIPT_EXTS:
            js_files.append(p)
        elif ext == ".html":
            html_files.append(p)
    return css_files, js_files, html_files


def analyse_css(path: Path, raw: str, findings: list, durations: set, stats: dict):
    ext = path.suffix.lower()
    css = strip_comments(raw, ext)

    # 内联 <style> 也算
    if ext == ".html":
        css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", raw, re.S | re.I))

    css, keyframe_blocks = cut_at_blocks(css, "keyframes")
    # -webkit-keyframes 单独切
    kf2, blocks2 = [], []
    for chunk in [css]:
        left, bl = cut_at_blocks(chunk, "-webkit-keyframes")
        kf2.append(left)
        blocks2.extend(bl)
    css = "".join(kf2)
    keyframe_blocks.extend(blocks2)

    has_motion_here = False

    for kb in keyframe_blocks:
        has_motion_here = True
        for decl in DECL_RE.finditer(kb):
            prop = decl.group(1).lower()
            if prop in LAYOUT_PROPS:
                findings.append(("WARN", path, "动布局属性",
                                 f"@keyframes 里动了 {prop}：会触发逐帧重排，只该动 transform / opacity"))
    for kb in keyframe_blocks:
        if re.search(r"\binfinite\b", kb):
            stats["infinite"] = stats.get("infinite", 0) + 1

    for m in RULE_RE.finditer(css):
        selector = " ".join(m.group(1).split())
        body = m.group(2)
        if not selector or "{" in body:
            continue
        props = {}
        for d in DECL_RE.finditer(body):
            props[d.group(1).lower()] = d.group(2).strip()
        if not props:
            continue

        trans = props.get("transition", "") + " " + props.get("transition-property", "")
        anim = props.get("animation", "") + " " + props.get("animation-name", "")
        if not trans.strip() and not anim.strip():
            # 光有 opacity:0 也算隐患：没有任何动效，却把内容藏了
            if "opacity" in props and re.fullmatch(r"0(?:\.0+)?", props["opacity"].strip()):
                if ".js" not in selector and "javascript" not in selector:
                    findings.append(("ERROR", path, "内容会被藏起来",
                                     f"{selector} 写了 opacity:0 却没挂 .js——"
                                     f"脚本没跑起来时这块内容永久不可见"))
            continue

        has_motion_here = True

        # 1) transition: all
        if re.search(r"\ball\b", trans):
            findings.append(("ERROR", path, "transition: all",
                             f"{selector} 用了 transition: all——会把 width 一起挂上过渡，"
                             f"改一次布局就掉帧；逐个列属性"))

        # 2) 进场隐藏没挂 .js
        hidden = ("opacity" in props and re.fullmatch(r"0(?:\.0+)?", props["opacity"].strip())) \
            or props.get("visibility", "").strip() == "hidden"
        if hidden and ".js" not in selector and "javascript" not in selector and "[hidden]" not in selector:
            findings.append(("ERROR", path, "内容会被藏起来",
                             f"{selector} 先隐藏再显示，但选择器没挂 .js——"
                             f"无脚本时这块内容永久不可见"))

        # 4) ease-in
        value = (trans + " " + anim).lower()
        for hit in re.finditer(r"ease-in(?!-out)", value):
            findings.append(("WARN", path, "用了 ease-in",
                             f"{selector}：起步慢，松手后它才动，观感是卡了一下；"
                             f"换成 cubic-bezier(0.2, 0.7, 0.2, 1)"))
            break

        # 5) 时长
        # calc(var(--i) * 48ms) 里的 48ms 是错峰间隔，不是时长档，先剥掉再数
        timing = re.sub(r"\*\s*\d+(?:\.\d+)?m?s\b", "", trans + " " + anim)
        for t in TIME_RE.finditer(timing):
            ms = to_ms(t.group(0))
            if 0 < ms <= 3000:
                durations.add(int(round(ms)))

        # 6) 动布局属性
        explicit = props.get("transition-property", "")
        targets = []
        if explicit:
            targets = [x.strip() for x in explicit.split(",")]
        elif props.get("transition"):
            for part in props["transition"].split(","):
                tok = part.strip().split()
                if tok and not TIME_RE.fullmatch(tok[0]) and tok[0] not in {"linear", "ease", "ease-in",
                                                                           "ease-out", "ease-in-out"} \
                        and not tok[0].startswith("cubic-bezier"):
                    targets.extend(x.strip() for x in tok[0].split())
        bad = [t for t in targets if t.lower() in LAYOUT_PROPS]
        if bad:
            findings.append(("WARN", path, "动布局属性",
                             f"{selector} 过渡了 {'、'.join(sorted(set(bad)))}："
                             f"会触发重排，只该动 transform / opacity"))

        # 7) infinite
        # 装饰伪元素上的「呼吸」是合法的（tech-page 的光晕就靠它），
        # 只要它只动 opacity 且整包有减弱兜底。内容元素上的无限动画才是真问题。
        if re.search(r"\binfinite\b", anim):
            stats["infinite"] = stats.get("infinite", 0) + 1
            decorative = "::before" in selector or "::after" in selector
            if decorative:
                findings.append(("INFO", path, "装饰层呼吸",
                                 f"{selector}：装饰伪元素的循环只动 opacity 就没问题，"
                                 f"确认它出现在 prefers-reduced-motion 的关闭名单里"))
            else:
                findings.append(("WARN", path, "无限循环",
                                 f"{selector}：infinite 只在「呼吸 / 光标 / 进度」这类"
                                 f"本身就是持续状态的地方才成立，其余一律删"))

    return has_motion_here


def analyse_js(path: Path, raw: str, findings: list, stats: dict):
    code = strip_comments(raw, path.suffix.lower())
    if "scroll" in code and "addEventListener" in code:
        scroll_handler = re.search(r"""addEventListener\(\s*['"]scroll['"]""", code)
        writes = re.search(r"\.style\.(transform|left|top|width|height|opacity)\s*=", code)
        if scroll_handler and writes:
            if "IntersectionObserver" in code:
                findings.append(("WARN", path, "两套机制打架",
                                 "已经在用 IntersectionObserver，scroll 里还在逐帧写 style——"
                                 "留一套就够"))
            else:
                findings.append(("WARN", path, "逐帧监听滚动",
                                 "scroll 里直接写 style：滚动事件每秒几十次，要在 rAF 里合并，"
                                 "或者改用 IntersectionObserver"))
    if re.search(r"setInterval\s*\(", code) and re.search(r"\.style\.|textContent\s*=", code):
        stats["setInterval"] = stats.get("setInterval", 0) + 1


def main():
    ap = argparse.ArgumentParser(description="动效：因果、时长档、掉帧属性、减弱兜底")
    ap.add_argument("project_dir", nargs="?", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true", help="WARN 也算失败")
    args = ap.parse_args()

    root = Path(args.project_dir).resolve()
    if not root.exists():
        print(f"目录不存在：{root}")
        sys.exit(2)

    css_files, js_files, html_files = collect(root)
    if not css_files and not html_files:
        print(f"没有样式文件（{root}）——不是通过，是不需要检查。")
        sys.exit(2)

    findings = []
    durations = set()
    stats = {}
    moved = False

    for p in css_files + html_files:
        moved = analyse_css(p, p.read_text(encoding="utf-8", errors="replace"), findings, durations, stats) or moved
    for p in js_files:
        analyse_js(p, p.read_text(encoding="utf-8", errors="replace"), findings, stats)

    # 3) 全局减弱兜底
    all_text = ""
    for p in css_files + html_files:
        all_text += p.read_text(encoding="utf-8", errors="replace")
    has_reduce = "prefers-reduced-motion" in all_text
    if moved and not has_reduce:
        findings.append(("ERROR", root, "没有减弱兜底",
                         "有过渡或动画，但全包找不到 prefers-reduced-motion——"
                         "前庭功能障碍的人会眩晕，WCAG 2.3.3 要求必须能关"))

    # 5) 时长档
    extra = sorted(d for d in durations if d not in BASE_DURATIONS)
    if len(durations) > 5:
        findings.append(("WARN", root, "时长档太多",
                         f"出现 {len(durations)} 种时长（{', '.join(str(d) + 'ms' for d in sorted(durations))}）；"
                         f"只留 120/200/400/640/1200 五档，其余归到最近的"))

    # 9) 有 animation 没 IO
    has_anim = any("animation" in p.read_text(encoding="utf-8", errors="replace") for p in css_files)
    has_io = any("IntersectionObserver" in p.read_text(encoding="utf-8", errors="replace") for p in js_files)
    if has_anim and not has_io:
        findings.append(("INFO", root, "没有滚动触发",
                         "有 CSS 动画但没有 IntersectionObserver：首屏以下的元素，"
                         "用户滚到时动画早就放完了。一次性播放可以接受，只是提醒"))

    order = {"ERROR": 0, "WARN": 1, "INFO": 2}
    findings.sort(key=lambda f: (order[f[0]], str(f[1])))

    errors = sum(1 for f in findings if f[0] == "ERROR")
    warns = sum(1 for f in findings if f[0] == "WARN")
    infos = sum(1 for f in findings if f[0] == "INFO")

    if args.json:
        print(json.dumps({
            "root": str(root),
            "durations_ms": sorted(durations),
            "counts": {"ERROR": errors, "WARN": warns, "INFO": infos},
            "findings": [
                {"level": lv, "file": str(fp), "rule": rule, "message": msg}
                for lv, fp, rule, msg in findings
            ],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"动效检查：{root}")
        print(f"  时长档：{', '.join(str(d) + 'ms' for d in sorted(durations)) or '（没有过渡）'}")
        if not findings:
            print("✅ 没有发现问题：进场都挂了 .js、有减弱兜底、没动布局属性、时长在五档内。")
            print("   但机器判不了「这个动有没有因果」——motion-library 第 5 节那五条还得自己过。")
        for lv, fp, rule, msg in findings:
            name = fp.name if isinstance(fp, Path) else str(fp)
            print(f"  [{lv}] {name}  {rule}")
            print(f"      {msg}")
        if findings:
            print(f"\n汇总：ERROR {errors} / WARN {warns} / INFO {infos}")

    if errors or (args.strict and warns):
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
