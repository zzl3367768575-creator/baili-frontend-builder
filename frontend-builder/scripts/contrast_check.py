#!/usr/bin/env python3
"""
Contrast matrix for a stylesheet's theme variables.

Reads colour declarations from a CSS file, guesses which ones are backgrounds
and which are text, and prints every combination with its WCAG 2.1 contrast
ratio.

Why this exists: `--color-warning: #d97706` on a pale amber pill is 2.86:1 and
looks perfectly normal on screen. Nobody catches that by eye, and the ai-slop
checklist says "颜色对比达标（WCAG 2.1 AA）" without saying how to check. Run this
after touching any theme color.

Usage:
    python contrast_check.py <style.css> [more.css ...]
    python contrast_check.py assets/*/css/style.css

Reading the output:
    4.5+  body text passes AA
    3.0+  only passes for large text (>= 24px, or >= 18.66px bold)
    < 3   fails everything, fix it

Exit code:
    0  every pair that could be formed passes AA
    1  some pair is below 3.0 — fix it
    2  nothing could be checked (no colour variables / values unparseable)
       **2 is not a pass.** A stylesheet full of `color: #777` in the rules
       never enters the matrix; saying nothing would read as "all fine".

Colour syntax understood: `#rgb`, `#rgba`, `#rrggbb`, `#rrggbbaa`,
`rgb()` / `rgba()`, `hsl()` / `hsla()`. Anything else (`oklch()`, `color-mix()`)
is reported as unparseable rather than silently dropped.
"""

import re
import sys
import unicodedata
from pathlib import Path

# 同 regression_check：Windows 控制台默认非 UTF-8，中文输出会直接把脚本打断。
if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

# `--name: <anything up to ; or }>`, then parse the value as a colour.
VAR_RE = re.compile(r"(--[\w-]+)\s*:\s*([^;{}]+)")
# Every colour token in the file, used to count what the matrix did NOT cover.
COLOR_TOKEN_RE = re.compile(
    r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)|hsla?\([^)]*\)"
    r"|\b(?:oklch|oklab|lch|lab|color-mix)\([^)]*\)",
)
# 真正影响可读性的只有文字色和底色。`box-shadow: … rgba(0,0,0,.08)` 不参与
# 文字对比度，把它算进「没核」只是噪音。
COLOR_PROP_RE = re.compile(r"(?:^|[;{\n])\s*(background(?:-color)?|color)\s*:\s*([^;{}]+)")
# 值整串就是一坨颜色语法（而不是 `0 4px 12px rgba()` 这种复合值）才算「认不出」。
MAYBE_COLOR_RE = re.compile(
    r"^(?:#[0-9a-fA-F]{3,8}|rgba?\(.*\)|hsla?\(.*\)|oklch\(.*\)|oklab\(.*\)|color-mix\(.*\))$"
)

# A variable counts as a possible background if its name says so, or if it is
# the usual "paper"/"ink" pair that doubles as the page and the dark band.
BG_HINTS = ("bg", "background", "panel", "paper", "surface", "soft", "canvas", "white")
BG_EXACT = {"--ink", "--dark", "--black", "--band", "--night"}
# Lines and borders are never a text background.
BG_EXCLUDE = ("line", "rule", "border", "shadow", "stroke")

# Names that end this way are secondary *text* colours, not surfaces. Without
# this, `--band-soft`（深色带上的浅灰小字）gets treated as a surface too, and
# the matrix then reports `--paper` on it at 2.2 — a combination that never
# occurs on the page, because that grey only ever sits on the dark band.
# 一个横跨深、浅两极的页面必然踩到：它同时有"浅底深字"和"深底浅字"，
# 中间那个灰做前景对两头都够、做背景对两头都不够，数学上无解。
FG_SUFFIX = ("-soft", "-muted", "-dim", "-subtle")
# 一个深色带上的字，只会出现在那条带上。／`--band-soft` 在 `--band` 上是 7.5:1，
# 在 `--paper` 上是 2.3:1——而它从不出现在纸上。把它跟纸色配对判红，是纯误报，
# 而且数学上无解：中间那个灰对 L96 和 L6 不可能同时够 4.5。
# 所以带上的字只跟自己的带判，其余背景一律「不相干」。
BAND_ROOTS = ("--band", "--dark", "--black", "--night")
FG_PREFIX = ("--on-",)


def is_fg_only(name: str) -> bool:
    low = name.lower()
    if any(low.startswith(p) for p in ("--bg", "--surface", "--panel", "--canvas")):
        return False
    if any(low.startswith(p) for p in FG_PREFIX):
        return True
    return any(low.endswith(s) for s in FG_SUFFIX)

AA_TEXT = 4.5
AA_LARGE = 3.0


def _hsl_to_rgb(h: float, s: float, l: float):
    c = (1 - abs(2 * l - 1)) * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = l - c / 2
    sector = int(h // 60) % 6
    r, g, b = [
        (c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x),
    ][sector]
    return tuple(round((v + m) * 255) for v in (r, g, b))


def parse_color(value: str):
    """`#0af` / `#00aaff` / `rgb(0 170 255)` / `hsl(210 100% 50%)` -> (r, g, b)."""
    v = value.strip().lower()
    if v.startswith("#"):
        h = v[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        elif len(h) in (6, 8):
            h = h[:6]
        else:
            return None
        if not re.fullmatch(r"[0-9a-f]{6}", h):
            return None
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

    m = re.fullmatch(r"rgba?\(([^)]*)\)", v)
    if m:
        parts = [p for p in re.split(r"[,\s/]+", m.group(1).strip()) if p]
        if len(parts) < 3:
            return None
        vals = []
        for p in parts[:3]:
            try:
                vals.append(round(float(p[:-1]) * 255 / 100) if p.endswith("%") else round(float(p)))
            except ValueError:
                return None
        return tuple(max(0, min(255, x)) for x in vals)

    m = re.fullmatch(r"hsla?\(([^)]*)\)", v)
    if m:
        parts = [p for p in re.split(r"[,\s/]+", m.group(1).strip()) if p]
        if len(parts) < 3:
            return None
        try:
            h = float(parts[0].removesuffix("deg")) % 360
            s = float(parts[1].rstrip("%")) / 100
            l = float(parts[2].rstrip("%")) / 100
        except ValueError:
            return None
        return _hsl_to_rgb(h, s, l)
    return None


def luminance(rgb) -> float:
    def f(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (f(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def lightness(rgb) -> int:
    """HSL 的 L，0–100。人眼对「明度差」的感受接近它，比 WCAG 相对亮度直观：
    `#fff` 和 `#f4f2ee` 的相对亮度差只有 2，L 差是 5，后者才对得上「看着一样」。"""
    r, g, b = (c / 255 for c in rgb)
    return round((max(r, g, b) + min(r, g, b)) / 2 * 100)


def ratio(a, b) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _dw(s: str) -> int:
    """显示宽度：中日韩全角字符占两格。用 len() 补空格会把表头错开。"""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def _pad(s: str, width: int, right: bool = False) -> str:
    gap = " " * max(0, width - _dw(s))
    return gap + s if right else s + gap


def band_root(name: str, variables) -> str:
    """`--band-soft` 的根是 `--band`。只有根真的存在、且是个局部底色时才成立。"""
    for cand in BAND_ROOTS:
        if name != cand and name.startswith(cand + "-") and cand in variables:
            return cand
    return ""


def classify(variables):
    """Split variables into (text, background) candidate lists."""
    backgrounds, fore = [], []
    for name, rgb in variables.items():
        low = name.lower()
        if any(x in low for x in BG_EXCLUDE):
            continue
        # 名字说了它是字色（-soft / -muted / --on-*），就别再让它当底
        if is_fg_only(name):
            fore.append((name, rgb))
            continue
        is_bg = any(h in low for h in BG_HINTS) or name in BG_EXACT
        (backgrounds if is_bg else fore).append((name, rgb))
    # --ink / --paper double as both; include them on the text side too so a
    # dark band's own text colour gets checked against it.
    for name, rgb in variables.items():
        if name in BG_EXACT and (name, rgb) not in fore:
            fore.append((name, rgb))
    return fore, backgrounds


def check(path: Path) -> int:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"读不了 {path}: {exc}")
        return 2

    variables = {}
    unparseable = []
    for name, raw in VAR_RE.findall(text):
        if name in variables:
            continue                      # first declaration wins
        rgb = parse_color(raw)
        if rgb:
            variables[name] = rgb
        elif MAYBE_COLOR_RE.match(raw.strip()):
            unparseable.append(name)

    # 写了颜色但没进矩阵的位置：只数 color / background 声明，不数阴影、
    # 渐变停靠点那些不参与文字对比度的用法。
    hardcoded = []
    for _prop, val in COLOR_PROP_RE.findall(text):
        if "var(" in val:
            continue
        hardcoded.extend(COLOR_TOKEN_RE.findall(val))

    if not variables:
        # 文件里可能满是颜色，只是都硬编码在规则里。一句「跳过」会读成「没问题」。
        if hardcoded:
            print(f"{path}: 文字色和底色里有 {len(hardcoded)} 处硬编码颜色，"
                  "但没有 `--name: <颜色>` 变量，矩阵无从下手——**跳过不等于通过**。")
            print(f"   例如 {'、'.join(dict.fromkeys(hardcoded))[:80]}")
            print("   要么把主色提成变量再跑，要么用浏览器扩展（如 axe DevTools）人工核一遍。")
        else:
            print(f"{path}: 这个文件里没有文字色 / 底色的颜色声明，跳过（跳过不等于通过）")
        return 2

    fore, backgrounds = classify(variables)
    if not fore or not backgrounds:
        print(f"{path}: 变量不够凑成一对（文字 {len(fore)} / 背景 {len(backgrounds)}），"
              "**跳过不等于通过**——什么也没核。")
        return 2

    print(f"\n{path}")
    header = "".join(_pad(bg[0][:14], 16, right=True) for bg in backgrounds)
    print(_pad("", 22) + header)

    worst = 99.0
    for name, rgb in fore:
        cells = []
        fg_l = luminance(rgb)
        root = band_root(name, variables)
        for bg_name, bg_rgb in backgrounds:
            if root and bg_name != root:
                cells.append(_pad("·", 16, right=True))
                continue
            if name == bg_name:
                cells.append(_pad("—", 16, right=True))
                continue
            bg_l = luminance(bg_rgb)
            # 暗字配暗底、亮字配亮底，现实中不会这样用。
            # 判定它们只会把表刷满红叉，人就不看了——工具也就废了。
            # 带上的字对带本身，必须真算——「深字配深底」的启发式在这里是错的：
            # 深色带上的浅灰小字，两边相对亮度都 < 0.5，但它有 7.5:1。
            if not (root and bg_name == root) and (fg_l > 0.5) == (bg_l > 0.5):
                cells.append(_pad("(同深浅)", 16, right=True))
                continue
            r = ratio(rgb, bg_rgb)
            if r >= AA_TEXT:
                cells.append(_pad(f"{r:.2f}", 16, right=True))
            else:
                worst = min(worst, r)
                mark = "*" if r >= AA_LARGE else "!"
                cells.append(_pad(f"{r:.2f}{mark}", 16, right=True))
        print(_pad(name[:20], 22) + "".join(cells))

    print("  图例：空白=达到正文 AA(4.5)  * = 仅够大字(3.0)  ! = 不合格  — = 同色  (同深浅) = 不会这样配，跳过　· = 不属于这一带")

    # 没进矩阵的颜色必须说出来。一个用了 4 个变量、规则里又硬编码 12 处颜色的页面，
    # 上面这张全部合规的表只覆盖了前 4 个——不说，它就是在替整个页面背书。
    if hardcoded:
        shown = "、".join(list(dict.fromkeys(hardcoded))[:3])
        print(f"   ⓘ 另有 {len(hardcoded)} 处硬编码的文字 / 底色没进矩阵（{shown}"
              + (" 等" if len(dict.fromkeys(hardcoded)) > 3 else "") + "）。这些位置本表没有判断。")
    if unparseable:
        print(f"   ⓘ 这些变量的值认不出是颜色，已跳过：{'、'.join(unparseable[:6])}"
              + (" 等" if len(unparseable) > 6 else ""))

    # 明度阶梯（anti-ai-slop 5.4 第 7 条）。试过直接判「相邻差 < 10 就报」，
    # 结果全是误伤：把 --ink（文字色）当区块底、把 --primary-soft（按钮浅底）
    # 当区块底、给白色后台报「整页只有一层」——白底后台本来就该这样。
    # 脚本不知道哪个变量用在哪块，也不知道这是展示页还是后台。
    # 能算不等于该判：只把色卡摆出来，判断留给人。
    if len(backgrounds) >= 2:
        card = "  ".join(f"{name}(L{l})" for l, name in
                         sorted((lightness(rgb), name) for name, rgb in backgrounds))
        print(f"   ⓘ 背景明度（按色值排序，不是版面顺序）：{card}")
        print("      相邻区块拉开 10 左右才分得开（5.4 第 7 条）。这张卡只列色值，"
              "不判谁挨着谁——展示页看纸色够不够分，后台看面板层级清不清楚。")
    return 0 if worst >= AA_LARGE else 1


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__.strip())
        sys.exit(2)
    worst = 0
    for a in args:
        worst = max(worst, check(Path(a)))
    sys.exit(worst)


if __name__ == "__main__":
    main()
