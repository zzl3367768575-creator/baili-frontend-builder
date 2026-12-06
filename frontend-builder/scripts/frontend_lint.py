#!/usr/bin/env python3
"""
Frontend static checker for the frontend-builder skill.

Scans a project directory for common AI-generated frontend issues and reports
them by severity. It does not compile or execute code; it is a heuristic
static scan to support the delivery checklist.

Rule design bias: **a false positive costs more than a miss.** A missed
superlative is one ad line that slips through and a human catches on review;
a false positive on "正文最大宽度 1200px" teaches the user that this tool
cries wolf, and they turn the whole thing off. So rules stay deliberately
narrow — they match commercial context ("最低价", "国内最大") instead of bare
words ("最大", "唯一") — and every rule is regression-tested against ordinary
human-written pages (Bootstrap, Tailwind, legacy table layout) before it is
trusted. If a new rule fires on those, the rule is wrong, not the page.
**加/改规则后跑 `python scripts/regression_check.py`**，那里面存着五种正常写法和
五种问题样本，两边都过才算改对了。

Usage:
    python frontend_lint.py <project_dir> [--level WARN] [--ext html,css,js]
    python frontend_lint.py assets/ --allow-placeholders   # 只用于自检技能自带的模板

Arguments:
    project_dir   Directory to scan (default: current directory).
    --level       Minimum severity to report: WARN (default), ERROR, INFO.
    --ext         Comma-separated file extensions to scan.
    --allow-placeholders
                  Skip the PLACEHOLDER rule. ONLY for scanning this skill's own
                  template assets under assets/: their demo email is a deliberate
                  placeholder. Never pass this flag when checking a real deliverable.

Severity:
    ERROR  Must fix before delivery, blocks the exit code:
           - hard-coded credentials/secrets
           - demo contact placeholders (example.com / *.example / your@ / xxx@)    WARN   Should review: debug leftovers, inline handlers, missing a11y attrs,
           lorem placeholder text, insecure links, advertising superlatives,
           hard-coded personal numbers, `eval` / `document.write` /
           `new Function` (SECURITY), and anti-AI-slop tells (purple gradients,
           gradient text, glassmorphism, emoji icons, generic fonts, entrance
           effects that hide content by default outside an html.js scope).
           Layout and motion checks (file-level, need a CSS file):
           - LAYOUT: a pinned pseudo-element rule that no breakpoint turns off,
             so it cuts through text once the grid collapses to one column
           - MOTION: `transition: all`
           - MOTION: any transition/animation with no
             `@media (prefers-reduced-motion: reduce)` block, so the OS setting
             cannot switch it off and headless screenshots catch transitions
             mid-flight (the whole page looks washed out)
           - A11Y: `outline: none` with no `:focus-visible` replacement
           - A11Y: `<html>` missing `lang`
           - A11Y: markup uses the `hidden` attribute but no stylesheet has
             `[hidden] { display: none }`, so any author `display: flex/grid`
             wins and the element shows anyway (a modal open on first paint).
             Cross-file: the two halves live in different files.
           - LINK: `href="#"` / `href="javascript:"` dead links
           - FONT: `@font-face` without `font-display`, so text stays invisible
             while the font downloads
           - COPY: half-width `, ; : ! ?` sitting between two Chinese characters
    INFO   Optional notes: commented-out code guesses.

Exit code:
    0 = no ERROR findings; 1 = at least one ERROR finding.
"""

import argparse
import re
import sys
from difflib import get_close_matches
from pathlib import Path

# Windows 控制台默认非 UTF-8（GitHub Actions 的 windows-latest 尤其）：
# 输出中文会抛 UnicodeEncodeError，退出码 1，看着像"查出问题"，实际一个字没扫。
if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

# --- 扩展名集合：定义一次，其余全部引用 --------------------------------
# 这里曾经手写四份：SCAN_EXTS 一份、MARKUP_EXTS 一份、strip_line_comment 里一份、
# 标签级检查里一份。改 .htm 时漏掉后两份，结果 `.html` 有检查、`.htm` 一个都不查。
# 现在只在这一个地方定义，SCAN_EXTS 由它们推导出来，加扩展名不会漂。
#
# MARKUP_EXTS：含 HTML 标签，按标签查（alt / type / rel / 注释 / file:// 等）。
MARKUP_EXTS = {".html", ".htm", ".vue", ".wxml", ".jsx", ".tsx"}
# STYLE_EXTS：语法上就是 CSS 的文件（.vue/.jsx/.tsx 里的 <style> 也算）。
STYLE_EXTS = {".css", ".scss", ".less", ".sass", ".styl", ".vue", ".jsx", ".tsx"}
# STYLEISH_EXTS：.vue 同时是标记与样式载体——<style scoped> 里的间距/动效/100vh 要扫得到。
# 漏了它会对着一个 Vue 项目说"目录里没有样式文件"，而报告里明明刚报过 SPACING。
STYLEISH_EXTS = STYLE_EXTS | {".wxss"}
# WEB_STYLE_EXTS：跑在浏览器里的样式载体。和 STYLEISH_EXTS 只差 .wxss：
# 小程序没有 100svh（官方单位表只有 vh/vw/vmin/vmax/rpx），对它说「改 100svh」是句做不到的话；
# 但 .wxss 的 !important 照查。
WEB_STYLE_EXTS = STYLE_EXTS
# 默认扫描的扩展名：全部由上面推导，不再手写。
SCAN_EXTS = MARKUP_EXTS | STYLEISH_EXTS | {".js", ".ts"}

SEVERITY_ORDER = {"ERROR": 0, "WARN": 1, "INFO": 2}

# --- Rules -----------------------------------------------------------------

# Hard-coded secret-like assignment. Value must look real, not a placeholder.
SECRET_RE = re.compile(
    r"""(?ix)
    (api[_-]?key|secret|access[_-]?key|secret[_-]?key|password|passwd|token|auth[_-]?token|client[_-]?secret)
    \s*[:=]\s*
    ["'`]([^"'`\n]{6,})["'`]
    """
)
PLACEHOLDER_RE = re.compile(
    r"(?i)^(example|your|xxx+|placeholder|mock|dummy|test|changeme|n/?a|替换|占位|请输入|todo)",
)

DEBUG_RE = re.compile(r"\b(console\.(log|debug|info)|debugger)\b")
# Demo contact info that must never ship on a real page.
DEMO_CONTACT_RE = re.compile(
    r"(?i)(?:mailto:\s*)?(?:[a-z0-9._%+-]+@(?:example|test|domain|mailinator)\.(?:com|org|net)"
    r"|[a-z0-9._%+-]+@[a-z0-9.-]+\.example\b"
    r"|\b(?:your|xxx+|demo|sample|admin)@[a-z0-9.-]+\.[a-z]{2,}"
    r"|\bhttps?://(?:www\.)?(?:example|test|domain)\.(?:com|org|net)\b"
    r"|\bhttps?://(?:[\w-]+\.)*example\b)"
)
TODO_RE = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")
# Only real event names. A bare `\son\w+\s*=` also fires on JS like
# `const on_click = ...` or `state.on = true`, which is noise.
INLINE_HANDLER_RE = re.compile(
    r"\son(?:click|dblclick|change|input|submit|reset|select|focus|blur|load|error"
    r"|mouseover|mouseout|mouseenter|mouseleave|mousemove|mousedown|mouseup"
    r"|keydown|keyup|keypress|scroll|contextmenu|touchstart|touchend|touchmove"
    r"|dragstart|drop|wheel)\s*=",
    re.I,
)
INLINE_STYLE_RE = re.compile(r"\sstyle\s*=")
# `\balt=` 会把 data-alt= / aria-alt= 当成 alt：`-` 和 `a` 之间也是词边界。
# 属性区：把「引号里的整段」当成一个不可分割的块。
# 用 `[^>]*` 会在属性值里的 `>` 处提前截断（`alt="a > b"`），于是写在它后面的
# 属性一个都看不见——`<img title="a > b" alt="y">` 被误判成缺 alt。
# 三个分支互斥（第一个显式排除引号），不会回溯爆炸。
_ATTR_CHUNK = r"""(?:[^>"']|"[^"]*"|'[^']*')*"""
# 要求 alt 前面不是字母、数字或连字符，才算真的用了这个属性。
# `alt(?=[\s/>=])` 也收「有 alt 但没写值」的写法（`<img alt>`），无值是合法的空 alt。
IMG_NO_ALT_RE = re.compile(
    r"<img\b(?!" + _ATTR_CHUNK + r"(?<![-\w])alt(?=[\s/>=]))" + _ATTR_CHUNK + r">", re.I
)
BUTTON_NO_TYPE_RE = re.compile(
    r"<button\b(?!" + _ATTR_CHUNK + r"(?<![-\w])type(?=[\s/>=]))" + _ATTR_CHUNK + r">", re.I
)
BLANK_TARGET_RE = re.compile(
    r"<a\b(?=" + _ATTR_CHUNK + r"""target\s*=\s*["']_blank["'])"""
    r"(?!" + _ATTR_CHUNK + r"\brel\s*=)" + _ATTR_CHUNK + r">", re.I
)
# 一个完整的标签区间，属性值里的 `>` 不会提前结束它。
TAG_SPAN_RE = re.compile(r"<" + _ATTR_CHUNK + r">")
# `hidden` as an attribute (not the word inside a class name or a JS property).
HIDDEN_ATTR_RE = re.compile(r"\shidden(?=[\s/>=])", re.I)
HIDDEN_RULE_RE = re.compile(r"\[hidden\]", re.I)
# `href="#"` is a link that goes nowhere; it ships as a dead button.
# HTML5 允许属性值不加引号：`href=#` 和 `href="#"` 完全是同一个链接。
# 漏掉无引号写法等于给"绕过检查"留了一扇门——实测就是这样漏过去的。
# `#` 后面只接引号/空白/`>`/行尾才算空锚，`href=#section` 是有效锚点，放过。
# `href=""` / `href="  "` 也是死链：模板里「先占位、回头补」就长这样，点了一下没反应。
DEAD_HREF_RE = re.compile(
    r"""href\s*=\s*(?:["']\s*)?#\s*(?:["']|\s|>|$)"""
    r"""|href\s*=\s*["']\s*["']"""
    r"""|href\s*=\s*["']?javascript:""",
    re.I,
)
HTML_LANG_RE = re.compile(r"<html\b[^>]*\blang\s*=", re.I)
HTML_TAG_RE = re.compile(r"<html\b", re.I)
HTML_COMMENT_BLOCK_RE = re.compile(r"<!--.*?-->", re.S)
# Reference-integrity family: an anchor or ARIA pointer that resolves to
# nothing is silent on screen and silent in every validator.
ID_ATTR_RE = re.compile(r"""\bid\s*=\s*["']([^"']+)["']""", re.I)
NAME_ANCHOR_RE = re.compile(r"""<a\b[^>]*\bname\s*=\s*["']([^"']+)["']""", re.I)
HASH_HREF_RE = re.compile(r"""href\s*=\s*["']#([^"']+)["']""", re.I)
# 三个栈各自的 HTML 注入口，名字或标签本身就是警示：
# Vue 的 v-html、React 的 dangerouslySetInnerHTML、小程序的 <rich-text>。
XSS_SINK_RE = re.compile(r"\bv-html\b|dangerouslySetInnerHTML|<rich-text\b", re.I)
# 取所有 href 的原始值，给页间链接检查用（判断指向的 .html 是否存在）。
# 第二个分支收无引号写法：HTML5 允许 `href=about.html`，而 `DEAD_HREF_RE` 早就支持了
# 无引号——两条规则对同一个属性支持度不一致，本身就是个洞。
HREF_ATTR_RE = re.compile(r"""href\s*=\s*(?:["']([^"']*)["']|([^\s>"']+))""", re.I)
ARIA_REF_RE = re.compile(
    r"""\b(?:aria-labelledby|aria-describedby|aria-controls|aria-owns)\s*=\s*["']([^"']+)["']""",
    re.I,
)
LABEL_FOR_RE = re.compile(r"""<label\b[^>]*\bfor\s*=\s*["']([^"']+)["']""", re.I)
LOREM_RE = re.compile(r"lorem\s+ipsum", re.I)
COMMENTED_CODE_RE = re.compile(r"^\s*(//|<!--)\s*(const|let|var|function|return|if|import|export|await)\b")
# HTML 注释块。注释正文里不允许出现连续 --（规范明文限制），但 BEM 的
# `.block--modifier` 让人天天在注释里撞这条。
HTML_COMMENT_RE = re.compile(r"<!--(.*?)-->", re.S)
# file:// 下必然失败的两件东西。演示页最常见的交付要求就是"双击能打开"，
# 用本地服务器自测则完全看不出来——服务器会把这些限制全部绕开。
# `type=module` 不带引号也合法（HTML5 属性值可省），和 `type="module"` 一样会被 CORS 拦。
FILE_MODULE_RE = re.compile(r"<script[^>]+type\s*=\s*(?:[\"']module[\"']|module\b)", re.I)
FILE_FETCH_RE = re.compile(r"\b(?:fetch\s*\(|new\s+XMLHttpRequest\b)")
# 字体家族清点。「字体家族 ≤2」是硬规矩，但没人真的数过——人凭印象觉得
# "我就用了两个"，其实标题一个正文一个数字一个引用一个，四个。
FONT_DECL_RE = re.compile(r"(?:font-family\s*:|--[\w-]+\s*:)\s*([^;{}\n]+)", re.I)
GENERIC_FONT_WORDS = {
    "serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui",
    "ui-serif", "ui-sans-serif", "ui-monospace", "ui-rounded", "inherit",
    "initial", "unset", "revert",
}
# 等宽字体靠名字认。认不准比不认好：认成等宽只是少报一次，
# 认成非等宽会把"标题宋体 + 正文黑体 + 数字等宽"这种正经做法判成违规。
MONO_HINT_RE = re.compile(
    r"mono|code|consola|courier|menlo|jetbrains|fira|cascadia|inconsolata|hack\b",
    re.I,
)


def listed_font_families(text):
    """清点字体栈，两种写法都要认。

    现代项目把字体栈存在 CSS 变量里（`--font-display: "Noto Serif SC", serif`），
    只认 `font-family:` 会一个都抓不到——而变量写法才是现在的主流。
    变量声明用"首段带引号 或 末段是通用字族"来识别，避免把 `--gap: 8px` 算进来。
    """
    found = []
    for m in FONT_DECL_RE.finditer(text):
        is_font_prop = m.group(0).lower().startswith("font-family")
        parts = [p.strip() for p in m.group(1).split(",")]
        if not parts or not parts[0]:
            continue
        first = parts[0].strip("\"'").strip()
        if not first or first.startswith("var(") or first.lower() in GENERIC_FONT_WORDS:
            continue
        quoted = parts[0][:1] in ("\"", "'")
        ends_generic = parts[-1].strip().lower() in GENERIC_FONT_WORDS
        if not (is_font_prop or quoted or ends_generic):
            continue
        found.append(first)
    return found

# Plain http:// link; local/example hosts are excluded.
HTTP_URL_RE = re.compile(r"http://[^\s\"'<>)]+")
HTTP_HOST_EXCLUDE_RE = re.compile(r"http://(localhost|127\.0\.0\.1|0\.0\.0\.0|example\.(com|org|net))\b", re.I)

# Advertising-law style absolute claims (review manually; may false-positive).
SUPERLATIVE_RE = re.compile(
    # 只收窄到真正带商业语境的词。裸的「最大/最低/最高/唯一」在中文技术文案里
    # 太常见了："正文最大宽度 1200px""这是全站唯一的入口"——这些报出来就是误报，
    # 而误报的代价比漏报大得多：漏一条广告语只是没抓到，误报一条技术描述会让人
    # 直接不信这个工具，然后把它关掉。
    r"最佳|最好|最强|最优质|最先进|最高级|最领先|"
    r"最大优惠|最大规模|最大品牌|最高品质|最高端|最低价|最低折扣|最低价格|全网最低|全市最低|"
    r"国内最大|全球最大|业内最大|全国最大|全省最大|"
    r"顶级|国家级|世界级|国际领先|行业领先|遥遥领先|"
    r"第一品牌|全国第一|行业第一|销量第一|排名第一|国内第一|全球第一|全省第一|"
    r"唯一选择|全国唯一|唯一指定|唯一官方|独家|首选|冠军|极品|绝无仅有"
)

# --- 文案病：anti-ai-slop 第 7 节里机器判得动的那一半 -----------------------
# 这三条以前只在文档里写着，靠人自觉。上一轮量过：靠自觉的规则命中率是 0/12。
COPY_BUZZ_RE = re.compile(
    # 营销黑话是 AI 文案最稳的指纹。真人写小店不会说"赋能"。
    # 刻意不收「价值」「生态」「体验」——这三个词在日常中文里太常见，
    # 收进来就会把"体验价""生态园"这类真实内容一起报掉。误报一多，整个工具就被关掉。
    r"赋能|一站式|无缝(?:对接|衔接|体验|整合)|"
    r"打造|护城河|抓手|生态位|"
    r"沉淀(?:价值|用户|资产|经验)|颗粒度|"
    r"痛点|解决方案|价值主张|"
    r"全方位|立体化|多维(?:度|化)|"
    r"底层逻辑|顶层设计|组合拳|"
    r"闭环(?:打通|运转|链路|生态)"
)
# 标题数数量：「这四样」「三件事」「四大优势」「五个步骤」。
# 只查 h1–h6——正文里"做了十二年""三种材料"是正常叙述，不是病。
# 量词只收「件/样/步/项/招/大」，**刻意不收「个」「条」**：实测「配色：一个强调色就够」
# 「三天要一条爆款」都会被 `个`/`条` 打成误报，而它们是最普通的量词。
# 代价是「四个步骤」这种写法漏掉——漏报可以接受，误报会让人把整个工具关掉。
HEADING_TEXT_RE = re.compile(r"<h[1-6][^>]*>(.*?)</h[1-6]>", re.I | re.S)
COPY_COUNT_RE = re.compile(r"[一二三四五六七八九十两0-9]+\s*[件样步项招大]")
# 对偶句：一次可以是修辞，两次以上就是模型在排比。
# 断句只认句号/分号/问号/感叹号——中文对偶恰恰是跨逗号的
# （"不改编技艺，只改变它被看见的方式"），拿逗号当断点会把真货全放过。
COPY_PARALLEL_RE = re.compile(
    r"不[^。；！？\n]{0,12}只[^。；！？\n]{0,12}"
    r"|不是[^。；！？\n]{0,12}而是"
    r"|把[^。；！？\n]{0,14}交给"
    r"|不仅[^。；！？\n]{0,12}而且"
)
# 中文正文里的直引号：中文字旁边夹着 ASCII 双引号，该换成中文的 “ ”。
# 只在 markup 里查，且跳过标签内部——`class="x"` 的引号是合法的。
ASCII_QUOTE_CJK_RE = re.compile(r'[\u4e00-\u9fff]"|"[\u4e00-\u9fff]')
# `<head>` 区段里的字不是"正文节奏"。meta description 跟正文用同一句话是正常 SEO 做法，
# 不该被数成"排比成瘾"——qilu 页面就栽在这儿：同一句对偶在 meta 和正文各一次，报成 2 处。
# `<header>` 不会被误认，`<head\b` 要求后面是词边界。
HEAD_OPEN_RE = re.compile(r"<head\b", re.I)
HEAD_CLOSE_RE = re.compile(r"</head\s*>", re.I)
# HTML 注释里的交接笔记。`TODO` 只认英文标记，但中文写的待办（"改号：""待补"）
# 同样会跟着页面交付出去——客户右键查看源代码，看到的是一句"改号：tel: 后两处"。
# 只收「改号」不收「改字/改图」：后者多半是"文案分布在这几处"的说明性注释，
# 实测 rescue 页面 L14「改字：<title>、头部三行」就是这种，报出来是噪音。
HANDOFF_COMMENT_RE = re.compile(
    r"改号|待[补定换改填审]|上线前|交付前(?:改|换|补|删)|"
    r"临时(?:用|放|占)|记得改|别忘了"
)
# 100vh 在移动端会被地址栏挤掉一截，首屏该用 100svh。
# 但 `100vh; 100svh` 双写是旧浏览器兜底的正确写法（admin 模板就这么写），不算违规。
VH100_RE = re.compile(r"\b100vh\b", re.I)
SVH100_RE = re.compile(r"\b100svh\b", re.I)
DVH100_RE = re.compile(r"\b100dvh\b", re.I)
# !important 是优先级失控的信号。例外只有 reduced-motion 兜底四件套与 [hidden] 覆盖——
# 这两处不写 !important 就真压不住，属于正经用法。
IMPORTANT_RE = re.compile(r"!\s*important", re.I)
IMPORTANT_OK_RE = re.compile(
    r"animation-duration|animation-iteration-count|transition-duration|"
    r"scroll-behavior|\[hidden\]",
    re.I,
)

# 手机号 / 身份证。
# **不能用 `\b`**：中文也是 `\w`，「电话13800138000」里汉字和数字之间没有词边界，
# 整个匹配直接不成立——而这是中文页面里最自然的写法，等于这条规则在中文站上漏掉一半。
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
IDCARD_RE = re.compile(r"(?<![\dXx])\d{17}[\dXx](?![\dXx])")

# APIs with no legitimate use in page code. Each one turns a data string into
# executable code, which is how injected content becomes an exploit.
DANGEROUS_API_RE = re.compile(
    r"\b(?:eval|document\.write|document\.writeln)\s*\(|new\s+Function\s*\(",
    re.I,
)

# --- Anti-AI-slop rules ----------------------------------------------------
# Purple/indigo gradient palette: the loudest AI-slop tell.
PURPLE_GRADIENT_RE = re.compile(
    r"(linear-gradient|radial-gradient)[^;{}\n]*"
    r"(#6366f1|#8b5cf6|#7c3aed|#a855f7|#818cf8|#c084fc|#9333ea|#4f46e5|indigo|violet|purple)",
    re.I,
)
PURPLE_HEX_RE = re.compile(r"#(6366f1|8b5cf6|7c3aed|a855f7|818cf8|c084fc|9333ea|4f46e5)\b", re.I)
GRADIENT_TEXT_RE = re.compile(
    r"(-webkit-background-clip\s*:\s*text|background-clip\s*:\s*text)", re.I
)
GLASS_RE = re.compile(r"backdrop-filter\s*:\s*blur", re.I)
# Emoji used as UI content.
EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF\u2b00-\u2bff]"
)
# 这个范围内混着一堆排版符号，不是 emoji：勾、叉、评分星、几何块、箭头。
# 中文页面的清单和评分天天用它们，报出来就是纯噪音。真正要拦的是 🚀✨🎯 那类。
TYPO_SYMBOLS = set(
    "★☆✓✔✕✗✖✘●○◎◐◑◒◓■□▪▫▬▲▼◀▶△▽◁▷◆◇◈※"
    "→←↑↓↔↕⇐⇑⇒⇓⇔"
    "①②③④⑤⑥⑦⑧⑨⑩"
)
# Generic AI fonts.
# `space grotesk` 也要收：一刀切禁掉 Inter 之后，模型会整体转向这一个新默认值，
# 换了个马甲还是同一个味（anti-ai-slop 5 节原话）。
GENERIC_FONT_RE = re.compile(
    r"font-family[^;{}\n]*(inter|roboto|arial|open sans|lato|space grotesk|space-grotesk)\b", re.I
)
# 项目里有不有中文，决定给哪一柜字体候选。
CJK_ANY_RE = re.compile(r"[\u4e00-\u9fff]")
# Entrance effect that hides content by default. Must be scoped under html.js,
# otherwise a JS failure leaves the page blank.
REVEAL_SELECTOR_RE = re.compile(r"(reveal|fade|animate-in|scroll-in)", re.I)
JS_SCOPE_RE = re.compile(r"html\.js|(^|[,\s])\.js\b|\.no-js", re.I)
OPACITY_ZERO_RE = re.compile(r"opacity\s*:\s*0(?:\.0+)?\s*[;!}]", re.I)
SELECTOR_OPEN_RE = re.compile(r"^([^{}]+?)\s*\{")

# --- Layout / motion / a11y rules ------------------------------------------
TRANSITION_ALL_RE = re.compile(r"transition\s*:\s*all\b", re.I)
# 间距必须落在 4px 网格上。只查 margin / padding / gap 的声明与同名变量，
# 不查字号、圆角、行高、边框（那些有自己的尺度逻辑）。
SPACING_DECL_RE = re.compile(
    # `(?<!\$)`：`$gap: 14px` 是 SCSS 变量声明，不是 CSS 的 gap 属性。
    # 不加这条会把"变量值不合规"误说成"gap 属性不合规"——结论巧合对了，理由错了。
    r"(?<!\$)\b(margin|padding|gap|row-gap|column-gap)"
    r"(?:-(?:top|right|bottom|left|inline|block))?\s*:\s*([^;{}]+)",
    re.I,
)
SPACING_VAR_RE = re.compile(
    # SCSS/Less 的变量是 `$pad`，CSS 自定义属性是 `--pad`，两者都要认——
    # stack-guidance 明确说"间距阶梯一律进变量"，而 SCSS 项目里的变量就叫 $pad。
    r"(?:--|\$)(?:pad|gap|space|margin|gutter)[\w-]*\s*:\s*([^;{}]+)", re.I
)
PX_VAL_RE = re.compile(r"(-?\d+(?:\.\d+)?)px", re.I)
MOTION_PROP_RE = re.compile(r"\b(?:transition|animation)\s*:\s*(?!\s*none\b)", re.I)
MOTION_REDUCED_RE = re.compile(r"prefers-reduced-motion", re.I)
OUTLINE_NONE_RE = re.compile(r"outline\s*:\s*(none|0)\s*[;!}]", re.I)
FOCUS_STYLE_RE = re.compile(
    r":focus(-visible)?\b[^{]*\{[^}]*"
    # 断言必须吃掉空白再判断：`outline\s*:\s*(?!none)` 里 \s* 可以退成 0 个字符，
    # 断言就落在空格上而不是 none 上——于是 `:focus { outline: none; }`
    # 被当成"有焦点样式"，把真正该报的 A11Y 豁免掉了。
    r"(outline\s*:\s*(?!\s*(?:none|0)\b)|box-shadow\s*:)",
    re.I | re.S,
)
PSEUDO_LINE_SEL_RE = re.compile(r"::?(before|after)\b", re.I)
POS_ABS_RE = re.compile(r"position\s*:\s*(absolute|fixed)", re.I)
DISPLAY_NONE_RE = re.compile(r"display\s*:\s*none", re.I)
OFFSET_START_RE = re.compile(r"(?<!-)\b(right|left)\s*:", re.I)
OFFSET_END_RE = re.compile(r"(?<!-)\b(top|bottom)\s*:", re.I)
OFFSET_VAL_RE = re.compile(
    r"(?<!-)\b(right|left|top|bottom)\s*:\s*(-?[0-9.]+)\s*(px|rem|em|%|vh|vw)?", re.I
)
BORDER_RADIUS_RE = re.compile(r"border-radius\s*:", re.I)
FONT_FACE_RE = re.compile(r"@font-face\s*\{([^}]*)\}", re.I | re.S)
FONT_DISPLAY_RE = re.compile(r"font-display\s*:", re.I)
# A half-width , ; : ! ? between two Chinese characters is a machine-made tell:
# nobody typing Chinese lands on the ASCII comma mid-sentence.
CJK_HALF_PUNCT_RE = re.compile(r"[\u4e00-\u9fff][,;:!?][\u4e00-\u9fff]")
# 半角 → 全角是一一对应的，没有第二种答案。告警只说「改成全角」，用户还得
# 自己想起是 ，还是 、还是 ；——这属于机器明明知道却不说。
HALF_TO_FULL = {",": "，", ";": "；", ":": "：", "!": "！", "?": "？"}
SIZE_WIDTH_RE = re.compile(r"(?<!max-)(?<!min-)(?<!border-)\bwidth\s*:", re.I)
SIZE_HEIGHT_RE = re.compile(r"(?<!max-)(?<!min-)(?<!border-)\bheight\s*:", re.I)
# Lines pinned closer than this to an edge sit outside the content column and
# survive a one-column collapse without cutting through text.
EDGE_SAFE_PX = 24.0

SKIP_DIRS = {"node_modules", ".git", "dist", "build", ".nuxt", "unpackage", "miniprogram_npm"}


def grid_snap(value: float) -> int:
    """最近的 4 的倍数；正好卡在两格中间时取大的一侧（6→8，10→12）。

    告警里必须给出具体数值。只说「改成最近的 4 倍数」，6px 就是一句
    「4 或 8 都行，你自己选」——9 条这样的告警等于让用户算 9 次。
    """
    n = int(round(value))
    return max(4, ((n + 2) // 4) * 4)


def _is_derived_state(sel: str, part: str) -> bool:
    """`part` 是不是 `sel` 的状态变体（`.card` → `.card:hover` / `.card[aria-x]`）。

    不能只判 startswith：`.card` 会把 `.card-inner:hover` 也算进来，
    于是 transition: all 的建议里冒出 border-color、box-shadow 这些根本不是
    这个元素在变的东西——建议一旦错了，用户照抄就改坏。
    """
    if not part.startswith(sel):
        return False
    rest = part[len(sel):]
    return bool(rest) and rest[0] in ":[. >"


def transition_targets(text: str, sel: str):
    """`transition: all` 这块到底在变哪些属性。

    写 transition: all 的人通常不是懒，是不知道这个元素会变什么。可 CSS 自己知道：
    `:hover` / `:focus` / `.is-open` 里出现的属性名，就是要过渡的东西。
    把这些直接列出来，比「写明要过渡的属性」有用一个量级——后者等于把「你去猜」
    推回给用户，而用户正是猜不出来才写的 all。
    """
    sel = " ".join(sel.split())
    if not sel:
        return []
    props = []
    for _media, head, body, _line in _css_rules(text):
        parts = [p.strip() for p in " ".join(head.split()).split(",")]
        if not any(_is_derived_state(sel, p) for p in parts):
            continue
        for decl in body.split(";"):
            if ":" not in decl:
                continue
            name = decl.split(":", 1)[0].strip()
            if name and not name.startswith("--") and name not in props:
                props.append(name)
    # 状态里改的是 transition 自己、或者改了 display/visibility（不参与过渡）时没意义
    return [p for p in props if p not in {"transition", "animation"}]


def classify_secret(value: str):
    """Return ERROR for real-looking secrets, None for placeholders."""
    if PLACEHOLDER_RE.match(value.strip()):
        return None
    # Long random-looking token: high confidence.
    if re.search(r"[A-Za-z0-9_\-]{16,}", value):
        return "ERROR"
    # Short but non-placeholder value still worth flagging for review.
    return "WARN"


def _match_brace(text: str, open_idx: int) -> int:
    """Index of the brace closing the one at open_idx (naive, ignores comments)."""
    depth = 0
    for i in range(open_idx, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(text) - 1


def _css_rules(text: str):
    """Flatten CSS into [(media_condition_or_None, selector, body, start_line)]."""
    rules = []
    i = 0
    n = len(text)
    buf_start = 0
    at_stack = []  # None for non-media at-rules, condition string for @media
    while i < n:
        ch = text[i]
        if ch == "{":
            head = text[buf_start:i].strip()
            if head.startswith("@"):
                at_stack.append(head if head.lower().startswith("@media") else None)
                buf_start = i + 1
            else:
                end = _match_brace(text, i)
                body = text[i + 1:end]
                line = text.count("\n", 0, buf_start) + 1
                media = next((m for m in reversed(at_stack) if m), None)
                rules.append((media, head, body, line))
                i = end
                buf_start = i + 1
        elif ch == "}":
            if at_stack:
                at_stack.pop()
            buf_start = i + 1
        i += 1
    return rules


def _line_sits_inside(body: str) -> bool:
    """Does this pinned pseudo-element land inside the content column?

    Only the axis perpendicular to the line matters: a vertical rule is placed
    by left/right, a horizontal rule by top/bottom. A rule hugging the edge
    (< 24px) survives a one-column collapse; one at `right: 168px` or
    `left: 30%` ends up over the text.
    """
    has_width = bool(SIZE_WIDTH_RE.search(body))
    has_height = bool(SIZE_HEIGHT_RE.search(body))
    if has_width and has_height:
        return False  # a box or dot, not a line
    axis = ("left", "right") if has_width else ("top", "bottom")
    for match in OFFSET_VAL_RE.finditer(body):
        if match.group(1).lower() not in axis:
            continue
        try:
            value = float(match.group(2))
        except ValueError:
            return True
        unit = (match.group(3) or "px").lower()
        if unit != "px" or abs(value) >= EDGE_SAFE_PX:
            return True  # relative units depend on container width
    return False


def check_structural_lines(text: str):
    """Structural lines drawn with pseudo-elements that no breakpoint turns off.

    A rule like `.timeline::after { position:absolute; right:168px; width:1px }`
    is a column divider. When the layout collapses to one column at a small
    breakpoint the line stays and cuts straight through the content.
    """
    rules = _css_rules(text)
    if not rules or not any(media for media, _, _, _ in rules):
        return []

    base = []
    closed = set()
    for media, sel, body, line in rules:
        cores = [part.strip() for part in sel.split(",") if part.strip()]
        if media:
            if DISPLAY_NONE_RE.search(body):
                closed.update(cores)
        elif PSEUDO_LINE_SEL_RE.search(sel) and POS_ABS_RE.search(body):
            if BORDER_RADIUS_RE.search(body):
                continue  # dots and pills, not lines
            horizontal = OFFSET_START_RE.search(body) and SIZE_WIDTH_RE.search(body)
            vertical = OFFSET_END_RE.search(body) and SIZE_HEIGHT_RE.search(body)
            if (horizontal or vertical) and _line_sits_inside(body):
                base.append((sel.strip(), line, cores))

    findings = []
    for sel, line, cores in base:
        if any(core in closed for core in cores):
            continue
        findings.append((
            "WARN", line, "LAYOUT",
            f"伪元素结构线 `{sel}` 用绝对定位画线，但没有任何断点关闭它；"
            "降为单列后会变成一条穿过内容的线——在该断点内加 display: none",
        ))
    return findings


def comment_syntax(path_suffix: str, region: str) -> str:
    """这一行该按哪套注释语法剥。

    按扩展名判断在这里不够用：`.html` 里的 `<style>` 块用 `/* */`，
    `<script>` 块用 `//`，同一份文件里三种语法并存。
    """
    if region == "style":
        return "css"
    if region == "script":
        return "js"
    if path_suffix in STYLE_EXTS:
        return "css"
    if path_suffix in MARKUP_EXTS:
        return "markup"
    return "js"


def strip_line_comment(line: str, syntax: str, state: dict) -> str:
    """Drop comment text before prose-level checks.

    Rules that look for user-visible wording (superlatives, demo emails, lorem)
    must not fire on the comments that explain those very rules — `/* 唯一的强调色 */`
    is not an advertising claim. Block-comment state carries across lines.
    """
    if syntax == "css":
        out = []
        i = 0
        while i < len(line):
            if state["block"]:
                end = line.find("*/", i)
                if end == -1:
                    return "".join(out)
                state["block"] = False
                i = end + 2
            else:
                start = line.find("/*", i)
                if start == -1:
                    out.append(line[i:])
                    break
                out.append(line[i:start])
                state["block"] = True
                i = start + 2
        return "".join(out)
    if syntax == "markup":
        # `<!-- ... -->` spans lines far more often than not, so a single-line
        # regex misses the whole block: a template header comment explaining
        # "字号最大" would be reported as an advertising claim.
        out = []
        i = 0
        while i < len(line):
            if state["html"]:
                end = line.find("-->", i)
                if end == -1:
                    return "".join(out)
                state["html"] = False
                i = end + 3
            else:
                start = line.find("<!--", i)
                if start == -1:
                    out.append(line[i:])
                    break
                out.append(line[i:start])
                end = line.find("-->", start + 4)
                if end != -1:          # comment opens and closes on one line
                    i = end + 3
                else:
                    state["html"] = True
                    i = start + 4
        return "".join(out)
    # JS：只剥整行的 // 注释和 /* */ 块。
    # 行尾 // 一律不动——`const u = "https://..."` 里的 // 会被当成注释起点，
    # 把后面的代码整段切掉。那是「漏报」，比「把注释当代码」更难发现，
    # 而真实代码里的整行注释远多于需要剥的行尾注释。
    if state["js"]:
        end = line.find("*/")
        if end == -1:
            return ""
        state["js"] = False
        return line[end + 2:]
    stripped = line.lstrip()
    if stripped.startswith("//"):
        return ""
    if stripped.startswith("/*"):
        end = line.find("*/")
        if end == -1:
            state["js"] = True
            return ""
        return line[end + 2:]
    return line


def strip_script_comments(text: str) -> str:
    """`<script>` 块里被注释掉的标签，永远不会进 DOM。

    `<script>` 里的 HTML 字符串是照常查的（九成要进 innerHTML），
    但 `// <img src="x">` 只是一行注释，把它报成缺 alt 是纯噪音。
    只剥注释、保留字符串，行数不动。
    """
    def repl(m):
        body = m.group(1)
        state = {"block": False, "html": False, "js": False}
        lines = [strip_line_comment(ln, "js", state) for ln in body.split("\n")]
        head = m.group(0)[: m.start(1) - m.start(0)]
        tail = m.group(0)[m.end(1) - m.start(0):]
        return head + "\n".join(lines) + tail

    return SCRIPT_BLOCK_RE.sub(repl, text)


def _near_id(target: str, ids) -> str:
    """找一个「多半是它」的候选 id，用来把「没有对应 id」变成「是不是想指这个」。

    `href="#contact"` 指向 `id="contact-us"` 是真实高频错误：改了标题忘了改锚点。
    只说「没有对应的 id」，用户得自己回去翻正文找 id 叫什么——而这答案就在同一个文件里。
    """
    candidates = sorted(ids)
    near = get_close_matches(target, candidates, n=1, cutoff=0.62)
    if near:
        return near[0]
    # difflib 对「短词是多词的前缀」打分很低（contact / contact-us 只有 0.6 上下），
    # 单独兜一遍前缀关系：这类恰恰是最常见的笔误形状。
    for cand in candidates:
        if cand.startswith(target) or target.startswith(cand):
            return cand
    return ""


def check_reference_targets(markup: str):
    """Pointers that resolve to nothing: `#anchor`, `aria-labelledby`, `label[for]`.

    All three fail silently. A dead `#anchor` scrolls nowhere and looks like the
    click was ignored; a dangling `aria-labelledby` leaves a control with no
    accessible name, which no error message ever mentions. Cheap to check
    statically, and invisible in a screenshot.

    Only same-document targets are resolved (`#foo`); cross-file links
    (`page.html#foo`) are left alone because the target lives elsewhere.
    """
    ids = set(ID_ATTR_RE.findall(markup)) | set(NAME_ANCHOR_RE.findall(markup))
    findings = []

    for m in HASH_HREF_RE.finditer(markup):
        target = m.group(1)
        if target in ids or target == "" or target.lower().startswith("top"):
            continue
        near = _near_id(target, ids)
        if near:
            msg = (f"锚点 `#{target}` 没有对应的 id，但文件里有个 `#{near}`——是不是笔误？"
                   f"想指它就写 `href=\"#{near}\"`，否则给目标元素加 `id=\"{target}\"`")
        else:
            msg = (f"锚点 `#{target}` 没有对应的 id，点了不会滚到任何地方："
                   f"给目标元素加 `id=\"{target}\"`，或把这个链接换成 button")
        findings.append((
            "WARN",
            markup[: m.start()].count("\n") + 1,
            "LINK",
            msg,
        ))

    for m in ARIA_REF_RE.finditer(markup):
        missing = [t for t in m.group(1).split() if t and t not in ids]
        if missing:
            near = _near_id(missing[0], ids)
            hint = f"（文件里最接近的是 `#{near}`）" if near else ""
            findings.append((
                "WARN",
                markup[: m.start()].count("\n") + 1,
                "A11Y",
                f"ARIA 指向的 id 不存在：{'、'.join(missing)}{hint}——"
                "给对应控件加 id，或删掉这条 aria 引用（引错了比不写更糟：可访问名称会一直是空的）",
            ))

    for m in LABEL_FOR_RE.finditer(markup):
        if m.group(1) not in ids:
            near = _near_id(m.group(1), ids)
            hint = f"，或这是 `#{near}` 的笔误？" if near else ""
            findings.append((
                "WARN",
                markup[: m.start()].count("\n") + 1,
                "A11Y",
                f"`label[for=\"{m.group(1)}\"]` 找不到同 id 的控件，点标签不会聚焦到输入框："
                f"给控件加 `id=\"{m.group(1)}\"`{hint}",
            ))

    return findings


def _in_quotes(text: str, start: int, end: int) -> bool:
    """命中片段是否被中文引号包住——引号里多半是在举例、引用，不是自己用。

    模板里就有活例子：`不写"赋能""一站式"` 是在举反面教材，报出来就是噪音。
    只认中文引号（“ ” 「 」 『 』），**不认 ASCII 双引号**——HTML 属性满天都是 `"`，
    拿它判断引号会把整页代码当成一个巨大的引号内容。
    """
    before = text[:start]
    for open_q, close_q in (("\u201c", "\u201d"), ("\u300c", "\u300d"), ("\u300e", "\u300f")):
        if before.count(open_q) > before.count(close_q):
            return True
    return False


def strip_html_comments(text: str) -> str:
    """Remove `<!-- -->` blocks, keeping the newlines so line numbers stay put.

    Tag-level rules run over the whole file, so a comment that explains a rule
    by quoting an example (`不要留 href="#"`) would be reported as a real dead
    link. Comments are dropped here, never the code around them.
    """
    return HTML_COMMENT_BLOCK_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)


STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.I | re.S)
SCRIPT_BLOCK_RE = re.compile(r"<script\b[^>]*>(.*?)</script\s*>", re.I | re.S)


def region_mask_of(text: str, n_lines: int):
    """每一行属于哪一层：markup / style / script。

    样式规则原来一律按扩展名判断，`.html` 直接跳过——可「单文件交付页」把样式
    全写在 `<style>` 里，是最常见的交付形态。一个内联样式的页面，间距、100vh、
    `!important` 一条都查不到，报告却照样印 ✅。
    """
    mask = ["markup"] * n_lines
    for regex, name in ((STYLE_BLOCK_RE, "style"), (SCRIPT_BLOCK_RE, "script")):
        for m in regex.finditer(text):
            start = text.count("\n", 0, m.start(1))
            end = text.count("\n", 0, m.end(1))
            for i in range(start, min(end + 1, n_lines)):
                mask[i] = name
    return mask


def style_view_of(text: str) -> str:
    """只保留 `<style>` 块里的内容，其余行置空——行号与原文一一对应。

    文件级样式检查（结构线、`outline: none`、`@font-face`、reduce 开关、字体清点）
    都吃这份文本，行号就不会错位。
    """
    lines = text.splitlines()
    mask = region_mask_of(text, len(lines))
    return "\n".join(line if region == "style" else "" for line, region in zip(lines, mask))


def scan_file(
    path: Path,
    allow_placeholders: bool = False,
    reduced_motion_seen: bool = False,
    focus_style_seen: bool = False,
):
    findings = []
    # 临摹样本（assets/clone-*）不是交付物，是参照物。它的唯一验收标准是
    # 「和参考站逐像素对齐」，所以按交付标准查出来的问题在这里不成立：
    # 照抄的文案必然带行业词、照抄的字体必然不是「有主张的字体」、
    # 照抄的手法可能正好在反 AI 味清单上。结构类规则照常查。
    is_clone_sample = "clone-" in path.as_posix()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        findings.append(("WARN", 0, "READ_FAIL", f"无法读取文件: {exc}"))
        return findings

    lines = text.splitlines()
    # 每一行属于 markup / style / script。单文件交付页的样式全在 <style> 里，
    # 按扩展名判断会把它们整片跳过。
    regions = region_mask_of(text, len(lines))
    # 样式规则的文本来源：外部样式文件是整个文件，markup 里是 <style> 块。
    style_view = text if path.suffix in STYLEISH_EXTS else style_view_of(text)
    # 去掉 HTML 注释、保留行号的同一份文本：拿它判断"这一行是不是纯注释"
    comment_lines = strip_html_comments(text).splitlines()
    inline_style_count = 0
    selector_ctx = ""
    comment_state = {"block": False, "html": False, "js": False}
    copy_buzz = []
    copy_count = []
    copy_parallel = []
    head_state = {"in": False}

    for lineno, line in enumerate(lines, start=1):
        stripped = line.strip()
        region = regions[lineno - 1] if lineno - 1 < len(regions) else "markup"
        # 外部样式文件整份都是样式；markup 文件里只有 <style> 块算样式。
        is_style = path.suffix in STYLEISH_EXTS or region == "style"
        # 跑在浏览器里的样式。和 is_style 的差别只在小程序：.wxss 的 <style> 不存在，
        # 而 .wxml 里不会出现 100vh 建议无效的问题。
        is_web_style = path.suffix in WEB_STYLE_EXTS or region == "style"
        # 维护「当前在哪条规则里」。!important 的告警要带上它：
        # 只说「先找冲突源」，用户不知道去哪找；补上 `.sheet td` 就有的放矢。
        if is_style:
            sel_match = SELECTOR_OPEN_RE.match(stripped)
            if sel_match:
                selector_ctx = sel_match.group(1)
        # Prose-level rules run on comment-free text (see strip_line_comment).
        prose = strip_line_comment(line, comment_syntax(path.suffix, region), comment_state)
        if path.suffix in MARKUP_EXTS:
            # 属性值里的中文（alt、title）不是正文。不剥掉，一行里同时有 class 引号和
            # 中文 alt 就会被 COPY_QUOTE 当成「正文用了直引号」——图片 alt 一长就误报。
            prose = re.sub(r'="[^"]*"', '=""', prose)

        # `<head>` 区段内的字不是正文节奏（meta description 常与正文重复，属正常 SEO）
        if path.suffix in MARKUP_EXTS and HEAD_OPEN_RE.search(line):
            head_state["in"] = True
        in_head = head_state["in"]
        if path.suffix in MARKUP_EXTS and HEAD_CLOSE_RE.search(line):
            head_state["in"] = False

        # Secret-like assignments
        for match in SECRET_RE.finditer(line):
            value = match.group(2)
            level = classify_secret(value)
            if level:
                findings.append((
                    level, lineno, "SECRET",
                    f"疑似硬编码凭证 {match.group(1)} = <已隐藏值>：改成从环境变量或构建时注入，"
                    "别进源码——提交过一次，git 历史里就永远有",
                ))

        # Debug leftovers
        if DEBUG_RE.search(line):
            findings.append(("WARN", lineno, "DEBUG", "调试语句残留（console / debugger）：删掉"))

        # TODO / FIXME
        if TODO_RE.search(line):
            findings.append((
                "WARN", lineno, "TODO",
                "TODO / FIXME 标记还在：做完了就删标记，没做完就挪进交付说明",
            ))

        # eval / document.write / new Function
        if DANGEROUS_API_RE.search(line):
            findings.append((
                "WARN", lineno, "SECURITY",
                "eval / document.write / new Function 把字符串当代码执行，注入的内容会直接变成漏洞；用 DOM 操作或 JSON.parse 替代",
            ))

        # 框架自带的 HTML 注入口：Vue 的 v-html、React 的 dangerouslySetInnerHTML。
        # 名字里就写着危险，用了就说明确实要插 HTML——那必须确认来源可信或已过消毒。
        # 不查 innerHTML：正确写法本来就要用它，模板里 escapeHtml() 过后是安全的。
        xss_hit = XSS_SINK_RE.search(line)
        if xss_hit:
            findings.append((
                "WARN", lineno, "SECURITY",
                f"{xss_hit.group(0).strip('<>')} 把字符串原样当 HTML 插入：只允许可信内容，"
                "否则先过 DOMPurify / sanitize-html，或改回文本插值",
            ))

        # Inline event handler / inline style: both only exist as attributes in
        # markup. `el.onclick = fn` is ordinary DOM0 code, not an inline handler.
        if path.suffix in MARKUP_EXTS:
            if INLINE_HANDLER_RE.search(line):
                findings.append((
                    "WARN", lineno, "INLINE_HANDLER",
                    "onclick= 这类内联绑定：改成 addEventListener，或 data-* 属性 + 事件委托",
                ))

            # Inline style count
            # 按出现次数累加，不是「这一行有就 +1」：压缩过的 HTML 整页只有几行，
            # 40 个 style= 全挤在一行时原来只算 1 次，永远到不了阈值。
            style_hits = len(INLINE_STYLE_RE.findall(line))
            if style_hits:
                inline_style_count += style_hits

        # transition: all — unpredictable and costly
        if TRANSITION_ALL_RE.search(line):
            targets = transition_targets(style_view, selector_ctx)
            if targets:
                shown = "、".join(targets[:4])
                fix = ", ".join(f"{t} .2s" for t in targets[:4])
                tail = " 等" if len(targets) > 4 else ""
                findings.append((
                    "WARN", lineno, "MOTION",
                    f"transition: all 会连带过渡无关属性，开销还大。"
                    f"「{selector_ctx.strip()}」的状态规则里改的是 {shown}{tail}，"
                    f"直接写 `transition: {fix}`",
                ))
            else:
                findings.append((
                    "WARN", lineno, "MOTION",
                    "transition: all 会连带过渡无关属性，改为写明要过渡的属性。"
                    "（这块没找到 :hover / :focus / .is-* 变体，自己看它在什么状态下变）",
                ))

        # 100vh：移动端地址栏收起/展开会改变 vh，撑满的布局会差一截。
        # 首选 100dvh，紧邻一行写了 100dvh 就是渐进增强，放过。
        # 100svh **不算解法**：svh 是「地址栏展开时」的高度，收起之后页面比
        # 屏幕短一截；而且在 headless 里实测算成 800，侧边栏直接断在 800。
        if is_web_style and VH100_RE.search(prose) and not DVH100_RE.search(prose):
            prev_line = lines[lineno - 2] if lineno >= 2 else ""
            next_line = lines[lineno] if lineno < len(lines) else ""
            if not (DVH100_RE.search(prev_line) or DVH100_RE.search(next_line)):
                findings.append((
                    "WARN", lineno, "VIEWPORT_HEIGHT",
                    "100vh 在移动端会被地址栏挤掉一截：撑满整页用 100dvh，"
                    "或写成 `100vh; 100dvh` 两行。别用 100svh——那是地址栏展开时的"
                    "高度，收起时页面比屏幕短一截，headless 截图里会算成 800",
                ))

        # !important：优先级失控的信号
        if is_style and IMPORTANT_RE.search(prose) and not IMPORTANT_OK_RE.search(prose):
            where = f"「{selector_ctx.strip()}」里" if selector_ctx.strip() else "这里"
            findings.append((
                "WARN", lineno, "IMPORTANT",
                f"{where}的 !important：先在上面找同属性的声明，调顺序或提权，别直接压",
            ))

        # Spacing off the 4px grid (style files only). 1–2px are border-alignment
        # tweaks and deliberately exempt; every other size should land on 4.
        # Collect every offending value on the line: a shorthand like
        # `padding: var(--pad) 22px 46px` hides two bad numbers in one declaration.
        #
        # 临摹样本（assets/clone-*）例外：它的任务是和参考站逐像素对齐，
        # 参考站的间距本来就是 14 / 6 / 13 这些非 4 倍数。把这些值吸附到 4 的倍数，
        # 位置会累计偏出去几十像素，等于把唯一的验收指标改坏。所以豁免，且只豁免这一条。
        if is_style and not is_clone_sample:
            bad_vals = []
            # 用 prose 而不是 line：注释掉的旧声明不算数。
            # 一份 `/* .hero { padding: 6px } */` 的遗留注释会报出已经不存在的间距。
            decls = list(SPACING_DECL_RE.finditer(prose)) + list(SPACING_VAR_RE.finditer(prose))
            for decl in decls:
                for num_m in PX_VAL_RE.finditer(decl.group(decl.lastindex)):
                    val = abs(float(num_m.group(1)))
                    if val > 2 and val % 4:
                        # 带上建议值。「改成最近的 4 倍数」在 6px 上是不成立的：
                        # 4 和 8 一样近，用户还得自己算一遍，9 条告警就是 9 次犹豫。
                        bad_vals.append((num_m.group(0), grid_snap(val)))
            if bad_vals:
                uniq = list(dict.fromkeys(bad_vals))
                shown = "、".join(f"{raw}→{fix}px" for raw, fix in uniq[:3])
                more = f" 等 {len(uniq)} 处" if len(uniq) > 3 else ""
                findings.append((
                    "WARN", lineno, "SPACING",
                    # 能照抄改的就不解释。原来那句「（1–2px 的描边微调不查）」
                    # 每条都挂，10 条报告里 8 条结尾一模一样，读到第三行就没人看了。
                    # 规则缘由归文档，告警只留「改成什么」。
                    f"间距 {shown}{more}",
                ))

        # Lorem placeholder
        if LOREM_RE.search(prose):
            findings.append(("WARN", lineno, "PLACEHOLDER", "Lorem 占位文本未替换"))

        # Unfinished contact / demo placeholder (ERROR: page must not ship with it)
        if not allow_placeholders and DEMO_CONTACT_RE.search(prose):
            findings.append((
                "ERROR", lineno, "PLACEHOLDER",
                "占位联系方式（example / .example / your@ / xxx@）不得上线，换成真实邮箱或改为无邮箱文案",
            ))

        # Plain http:// link (exclude local / example hosts)
        for url in HTTP_URL_RE.findall(line):
            if not HTTP_HOST_EXCLUDE_RE.match(url):
                findings.append(("WARN", lineno, "INSECURE_HTTP", f"明文 http 链接，生产环境应使用 HTTPS: {url}"))

        # Advertising superlatives (manual review)
        sup = SUPERLATIVE_RE.search(prose)
        if sup:
            # 报出命中的那个词。只说「疑似绝对化用语」，用户得回头自己找是哪个词——
            # 而命中词就在手上，这是纯信息丢失。
            findings.append((
                "WARN", lineno, "SUPERLATIVE",
                f"「{sup.group(0)}」是广告法绝对化用语：拿得出依据就留，拿不出就删，"
                "别改成「更/较」了事（那也算比较级宣传）",
            ))

        # Half-width punctuation inside Chinese text: the most common AI tell in copy.
        if CJK_HALF_PUNCT_RE.search(prose):
            half_hits = [m.group(0)[1] for m in CJK_HALF_PUNCT_RE.finditer(prose)]
            uniq = list(dict.fromkeys(half_hits))
            shown = "、".join(f"「{c}」→「{HALF_TO_FULL.get(c, c)}」" for c in uniq[:3])
            if len(uniq) > 3:
                shown += f" 等 {len(uniq)} 种"
            findings.append((
                "WARN", lineno, "COPY",
                f"中文文案里混了半角标点：{shown}（这一行 {len(half_hits)} 处），替换即可",
            ))

        # --- 文案病：营销黑话 / 标题数数量 / 对偶成瘾 ---
        for wm in COPY_BUZZ_RE.finditer(prose):
            if not _in_quotes(prose, wm.start(), wm.end()):
                copy_buzz.append((lineno, wm.group(0)))

        if path.suffix in MARKUP_EXTS:
            for hm in HEADING_TEXT_RE.finditer(line):
                cm = COPY_COUNT_RE.search(hm.group(1))
                if cm:
                    clean = re.sub(r"<[^>]+>", "", hm.group(1)).strip()[:20]
                    copy_count.append((lineno, cm.group(0), clean))

        if not in_head:
            for pm in COPY_PARALLEL_RE.finditer(prose):
                copy_parallel.append((lineno, pm.group(0)))

        if path.suffix in MARKUP_EXTS:
            # 「这个引号是不是在标签里」不能用 rfind("<") > rfind(">") 判断：
            # 属性值里出现 `>`（`title="尺寸 1200 > 800"`）会让那个 `>` 比开头的 `<` 更靠后，
            # 于是 `alt="对比图"` 这种正常属性被当成"正文里的直引号"整片误报。
            # 先按「引号保护的属性块」切出标签区间，再判断。
            tag_spans = [(m.start(), m.end()) for m in TAG_SPAN_RE.finditer(prose)]
            for qm in ASCII_QUOTE_CJK_RE.finditer(prose):
                if any(a <= qm.start() < b for a, b in tag_spans):
                    continue
                findings.append((
                    "WARN", lineno, "COPY_QUOTE",
                    "中文正文用了直引号，换成中文引号 “ ”（模板里就踩过：`不写\"赋能\"` 应写作 `不写“赋能”`）",
                ))

        # Hard-coded personal numbers (manual review)
        # `tel:` 链接里的号是业务电话，本来就该是真号——小店页面放老板手机号是对的，
        # 报出来等于让正确做法看起来像错误。裸在正文里才可疑：可能是不该出现的号。
        # 全 0 结尾（13800000000）是模板占位，不报。
        bare_phones = [
            m for m in PHONE_RE.findall(prose)
            if m[-8:] != "00000000" and f"tel:{m}" not in prose
        ]
        if bare_phones:
            uniq = list(dict.fromkeys(bare_phones))
            shown = "、".join(uniq[:3])
            findings.append((
                "WARN", lineno, "PERSONAL_INFO",
                f"正文里裸露手机号 {shown}：是业务电话就做成 `<a href=\"tel:\">`（顾客能直接拨），"
                "不是业务号就别让它出现在页面里",
            ))
        if IDCARD_RE.search(prose):
            findings.append(("WARN", lineno, "PERSONAL_INFO", "身份证号不该出现在页面里：删掉，或只留后六位"))

        # Commented-out code guess
        if COMMENTED_CODE_RE.match(line):
            findings.append(("INFO", lineno, "COMMENTED_CODE", "注释掉的代码：删掉——git 里有历史，文件里不用留着"))

        # HTML 注释里的交接笔记。只查纯注释行——行内混着代码的由 TODO 规则兜。
        # 占位符模式（--allow-placeholders）下不查：模板里"上线前必须换成真的"正是
        # 给占位符配套的说明，占位符本身已经被 PLACEHOLDER 放过了。
        if (
            path.suffix in MARKUP_EXTS
            and not allow_placeholders
            and lineno <= len(comment_lines)
        ):
            orig = line.strip()
            cleaned = comment_lines[lineno - 1].strip()
            if orig and not cleaned and HANDOFF_COMMENT_RE.search(orig):
                findings.append((
                    "WARN", lineno, "HANDOFF",
                    "HTML 注释里留着待办（改号 / 待补）：交付时连注释一起给出去，"
                    "右键就能看见——现在处理掉，或挪进交付说明",
                ))

        # --- Anti-AI-slop checks ---
        if PURPLE_GRADIENT_RE.search(line):
            findings.append(("WARN", lineno, "AI_SLOP", "紫/靛蓝渐变是 AI 味头号信号，改为单色底 + 锐利强调色"))
        elif purple := PURPLE_HEX_RE.search(line):
            findings.append((
                "WARN", lineno, "AI_SLOP",
                f"{purple.group(0)} 是 AI 默认紫/靛蓝：是品牌色就留，不是就换单色底 + 锐利强调色",
            ))

        if GRADIENT_TEXT_RE.search(line):
            findings.append(("WARN", lineno, "AI_SLOP", "标题用渐变文字：background-clip 一旦不生效，color:transparent 就是全透明，整块标题直接消失（不是变淡，是没有）；同时也是最明显的 AI 味。改为实色"))

        if GLASS_RE.search(line):
            findings.append(("WARN", lineno, "AI_SLOP", "玻璃拟态（backdrop-blur），改为实色面板 + 描边"))

        font_hit = GENERIC_FONT_RE.search(line)
        if font_hit:
            # 「换一款有性格的字体」等于没说——用户不知道有哪些、也不知道挑哪个算对。
            # 按项目里有不有中文给一组候选，选择本身仍归人（字体是气质问题，不是对错）。
            name = font_hit.group(1)
            cjk = bool(CJK_ANY_RE.search(text))
            # 一张表不能被一行代表：5.1 里西文按调性分了四档，只推「编辑/文化」
            # 那一行，等于告诉做后台的人去用衬线编辑体。三档都报，让人对着调性挑。
            shelf = (
                "Noto Serif SC / 霞鹜文楷 / 得意黑（中文标题字，表在 anti-ai-slop 5.2）"
                if cjk
                else "编辑/文化档 Fraunces / Newsreader / Crimson Pro；"
                     "轻科技档 Clash Display / Satoshi；技术档 IBM Plex / JetBrains Mono"
                     "（表在 anti-ai-slop 5.1，按调性选一档，别混）"
            )
            findings.append((
                "WARN", lineno, "AI_SLOP",
                f"{name} 是默认字体：换成有主张的——{'中文挑' if cjk else '西文按调性挑'} {shelf}",
            ))

        for m in EMOJI_RE.finditer(line):
            ch = m.group(0)
            if ch in TYPO_SYMBOLS:
                continue
            # 光把上下文截出来、让用户自己看，等于把判断权丢回去还多占一行。
            # 能判：emoji 紧跟在 `>` 后面（上一个字符是标签结束符），
            # 说明它是元素内容的第一个字符 —— 那就是图标位。
            lo, hi = max(0, m.start() - 14), min(len(line), m.end() + 14)
            ctx = line[lo:hi].strip()
            is_icon = line[m.start() - 1: m.start()] == ">"
            if is_icon:
                findings.append((
                    "WARN", lineno, "AI_SLOP",
                    f"emoji {ch} 当图标用：`…{ctx}…` —— 换成统一线性图标，"
                    "同一套 stroke 宽度；emoji 靠系统字体渲染，截图和真机、"
                    "安卓和 iOS 长得都不一样",
                ))
            else:
                # 正文表情不拦：它不参与字体和基线，只是轻微偏一点，不值得改。
                findings.append((
                    "INFO", lineno, "AI_SLOP",
                    f"emoji {ch} 是正文表情：`…{ctx}…` —— 不用改；"
                    "它不参与你选的字体和基线，和汉字混排会略微偏",
                ))
            break

        # Progressive enhancement: entrance effect hiding content by default
        if is_style:
            sel_match = SELECTOR_OPEN_RE.match(stripped)
            if sel_match:
                selector_ctx = sel_match.group(1)
            if OPACITY_ZERO_RE.search(stripped) and REVEAL_SELECTOR_RE.search(selector_ctx):
                if not JS_SCOPE_RE.search(selector_ctx):
                    findings.append((
                        "WARN",
                        lineno,
                        "AI_SLOP",
                        f"进场元素 `{selector_ctx.strip()}` 默认 opacity:0，无 JS 时内容不可见；"
                        "改为 html.js 作用域并加超时兜底",
                    ))

    # Tag-level checks only meaningful for markup files. Comments are stripped
    # first: a comment explaining a rule would otherwise be scanned as code.
    if path.suffix in MARKUP_EXTS:
        markup = strip_script_comments(strip_html_comments(text))
        for match in IMG_NO_ALT_RE.finditer(markup):
            line_no = markup[: match.start()].count("\n") + 1
            findings.append(("WARN", line_no, "A11Y", "img 缺少 alt 属性（装饰图用 alt=\"\"）"))
        for match in BUTTON_NO_TYPE_RE.finditer(markup):
            line_no = markup[: match.start()].count("\n") + 1
            findings.append(("WARN", line_no, "A11Y", "button 缺少 type 属性（button/submit/reset）"))
        for match in BLANK_TARGET_RE.finditer(markup):
            line_no = markup[: match.start()].count("\n") + 1
            findings.append(("WARN", line_no, "LINK_REL", 'target="_blank" 缺少 rel="noopener noreferrer"'))
        # Missing lang: screen readers guess the language, and Chinese line
        # breaking and hyphenation fall back to the browser default.
        html_tag = HTML_TAG_RE.search(markup)
        if html_tag and not HTML_LANG_RE.search(markup):
            findings.append((
                "WARN",
                markup[: html_tag.start()].count("\n") + 1,
                "A11Y",
                "<html> 没有 lang：读屏软件会猜语言，中文断行和字体选择也走默认值；加 lang=\"zh-CN\"",
            ))
        # Links that go nowhere. They look finished in a screenshot and fail
        # the first time anyone clicks.
        for match in DEAD_HREF_RE.finditer(markup):
            findings.append((
                "WARN",
                markup[: match.start()].count("\n") + 1,
                "LINK",
                "空链接（href=\"#\" / javascript:）：要么给个真实地址，要么换成 button",
            ))
        findings.extend(check_reference_targets(markup))

    # --- File-level structural checks ---
    # 外部样式文件吃整份 text；markup 吃 `<style>` 块的镜像（行号对齐）。
    # 一个内联样式的单页交付物，这四条原来一条都跑不到。
    if style_view.strip():
        findings.extend(check_structural_lines(style_view))

        # outline:none without any replacement focus style kills keyboard users.
        outline_hit = OUTLINE_NONE_RE.search(style_view)
        # 同 MOTION：reset.css 去掉 outline、focus.css 补 :focus-visible 是标准拆法。
        if outline_hit and not (focus_style_seen or FOCUS_STYLE_RE.search(style_view)):
            findings.append((
                "WARN",
                style_view[: outline_hit.start()].count("\n") + 1,
                "A11Y",
                "去掉了 outline 但没给替代焦点样式：键盘用户按 Tab 时看不出焦点在哪。加这段即可\n"
                ":focus-visible {\n"
                "  outline: 2px solid currentColor;\n"
                "  outline-offset: 2px;\n"
                "}\n"
                "（currentColor 跟着文字色走，深浅底都看得见）",
            ))

        # @font-face without font-display: text stays invisible while loading.
        for face in FONT_FACE_RE.finditer(style_view):
            if FONT_DISPLAY_RE.search(face.group(1)):
                continue
            findings.append((
                "WARN",
                style_view[: face.start()].count("\n") + 1,
                "FONT",
                "@font-face 没写 font-display，字体加载期间文字会隐形（默认 block 有约 3 秒隐形期）；加 font-display: swap",
            ))

        # Motion without a reduce switch: can't be turned off, and headless
        # screenshots catch transitions mid-flight (whole page looks washed out).
        # `reduced_motion_seen` 是跨文件的结果：真实项目常把 reduce 开关集中写在
        # base.css 一处，其他文件只写 transition。逐文件判断会把它们全报一遍。
        motion_hit = MOTION_PROP_RE.search(style_view)
        if motion_hit and not (reduced_motion_seen or MOTION_REDUCED_RE.search(style_view)):
            findings.append((
                # 行号 0：这不是"第几行写错了"，是整份样式表缺一段。
                # 挂到第一条 transition 的行号上，会让人以为"第 2 行缺 reduce"。
                "WARN",
                0,
                "MOTION",
                "有 transition / animation 但没写 reduce 开关：系统设置关不掉动画，"
                "headless 截图还会截到过渡中间态（整页发灰）。样式表末尾加这段即可\n"
                "@media (prefers-reduced-motion: reduce) {\n"
                "  *, *::before, *::after {\n"
                "    animation-duration: .01ms !important;\n"
                "    animation-iteration-count: 1 !important;\n"
                "    transition-duration: .01ms !important;\n"
                "    scroll-behavior: auto !important;\n"
                "  }\n"
                "}\n"
                "（这里四个 !important 是唯一允许的例外，lint 不会报）",
            ))

    if inline_style_count > 3:
        findings.append(("WARN", 0, "INLINE_STYLE", f"内联 style 出现 {inline_style_count} 次：抽成 class"))

    # HTML 注释正文不能含连续 --。写注释解释 BEM 类名时会撞上，浏览器睁一只眼
    # 闭一只眼，但 `--` 挨着 `>` 就让注释提前结束，后面的字被当正文渲染出来。
    if path.suffix in MARKUP_EXTS:
        for m in HTML_COMMENT_RE.finditer(text):
            body = m.group(1)
            if "--" not in body:
                continue
            bad = next((l.strip() for l in body.splitlines() if "--" in l), "")
            findings.append((
                "WARN",
                text[: m.start()].count("\n") + 1,
                "COMMENT_INVALID",
                f"HTML 注释里出现连续 --（{bad[:36]}）：注释正文不允许 --，"
                "BEM 类名请拆开写或换成文字描述，否则紧邻 --> 时注释会提前结束",
            ))
            break

    # file:// 交付：双击能打开是演示页最常见的硬要求，本地服务器自测永远暴露不了。
    module_hit = FILE_MODULE_RE.search(text) if path.suffix in MARKUP_EXTS else None
    if module_hit:
        findings.append((
            "INFO",
            text[: module_hit.start()].count("\n") + 1,
            "FILE_PROTOCOL",
            "<script type=\"module\"> 在 file:// 下会被 CORS 拦掉，双击打开是空白页。"
            "演示页通常要求双击可开，改用普通 <script src>，或交付时写明必须起本地服务器",
        ))
    elif path.suffix in {".js", ".mjs"}:
        fetch_hit = FILE_FETCH_RE.search(text)
        if fetch_hit:
            findings.append((
                "INFO",
                text[: fetch_hit.start()].count("\n") + 1,
                "FILE_PROTOCOL",
                "fetch / XHR 读本地文件在 file:// 下会被拦，双击打开拿不到数据。"
                "演示页要么把数据内联成 JS 常量，要么交付时写明必须起本地服务器",
            ))

    # 字体家族清点。等宽单独算——标题衬线 + 正文无衬线 + 数字等宽是正经做法，
    # 不是"用了三个字体"。真正该拦的是三个非等宽家族混用。
    if style_view.strip():
        fams = listed_font_families(style_view)
        uniq = list(dict.fromkeys(fams))
        mono = [f for f in uniq if MONO_HINT_RE.search(f)]
        non_mono = [f for f in uniq if not MONO_HINT_RE.search(f)]
        if len(non_mono) > 2:
            findings.append((
                "INFO",
                0,
                "FONT_COUNT",
                f"非等宽字体有 {len(non_mono)} 个（{'、'.join(non_mono)}）"
                + (f"，另加等宽 {'、'.join(mono)}" if mono else "")
                + "：七轴第 3 轴要求非等宽 ≤2，多出来的要么合并，要么确认是有意为之",
            ))

    # --- 文案病汇总（跨行统计，所以放在行循环之后）---
    if copy_buzz:
        words = list(dict.fromkeys(w for _, w in copy_buzz))
        shown = "、".join(words[:4])
        more = f" 等 {len(words)} 个" if len(words) > 4 else ""
        findings.append((
            "WARN", copy_buzz[0][0], "COPY_BUZZ",
            f"营销黑话：{shown}{more}——真人不会这么说，换成具体做法"
            "（「赋能学员」→「教到他自己能拍」；「一站式」→说清到底包哪几步）",
        ))

    if copy_count:
        lineno, hit, ctx = copy_count[0]
        findings.append((
            "WARN", lineno, "COPY_COUNT",
            f"标题在数数量：「{ctx}」——标题该说内容或态度，不说这一块有几条。"
            "「先拍这四样」→「第一批」；「五个步骤」→「从量房到交工」",
        ))

    if len(copy_parallel) > 1:
        lines_hit = list(dict.fromkeys(l for l, _ in copy_parallel))
        where = "、".join(str(l) for l in lines_hit[:6])
        more = f" 等 {len(lines_hit)} 行" if len(lines_hit) > 6 else ""
        findings.append((
            "WARN", lines_hit[0], "COPY_PARALLEL",
            f"对偶句全文出现 {len(copy_parallel)} 处（第 {where} 行{more}）："
            "一次算修辞，两次以上就是模型在排比，拆掉只留最有力的一处",
        ))

    # 同一行同一条规则重复报，统计会虚高：一行三个 href="#" 刷出三条，
    # 汇总写 11 条里其实只有 8 种问题。合并成一条并注明处数。
    # **合并键必须带上消息**：MOTION 在同一行能挂两条不同的告警（`transition: all` 本身、
    # 以及整页没有 reduced-motion 开关），只按 (行, 规则) 合并会把它们揉成「同行共 2 处」，
    # 读起来像"一行写了两个 transition: all"。
    counts = {}
    ordered = []
    for level, lineno, rule, msg in findings:
        key = (level, lineno, rule, msg)
        counts[key] = counts.get(key, 0) + 1
        if counts[key] == 1:
            ordered.append(key)

    merged = []
    for level, lineno, rule, msg in ordered:
        n = counts[(level, lineno, rule, msg)]
        if n > 1:
            msg = f"{msg}（同行共 {n} 处）"
        merged.append((level, lineno, rule, msg))

    # 临摹样本的豁免只到这三类为止：文案类（照抄原文案）、手法类（照抄原站手法）、
    # 字体类（照抄原站字体）。它们正是「反 AI 味」要反的东西，但临摹的任务是像，
    # 不是好。安全、可访问、结构、间距规范这些照查不误。
    if is_clone_sample:
        merged = [f for f in merged if f[2] not in ("LINK", "COPY_BUZZ", "AI_SLOP")]
        # 广告法是法律，不是品味，所以 SUPERLATIVE 不无条件放过：
        # 只有当作者在文件里写明「文案照抄、上线前必须替换」时才豁免——
        # 那句话就是承诺，没有它，「最强」这种词会跟着样本一起被搬进交付物。
        if "文案照抄" in text:
            merged = [f for f in merged if f[2] != "SUPERLATIVE"]
    return merged


def collect_files(root: Path, exts):
    for path in root.rglob("*"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() in exts:
            yield path


HIDDEN_FIX_RE = re.compile(r"\[hidden\][^{]*\{[^}]*display\s*:\s*none", re.I | re.S)


def check_hidden_override(files):
    """Markup uses the `hidden` attribute but nothing restores its display.

    `hidden` is only a UA style (`display: none`). The moment any author rule
    sets `display: flex/grid/block` on that element, the UA style loses and the
    element shows anyway — a modal mask meant to be closed renders open on
    first paint, and JS toggling the attribute changes nothing. Only an
    explicit `[hidden] { display: none }` in the stylesheet can fix it, and
    no single-file rule can see this because the two halves live in different
    files.
    """
    hits = []
    for f in files:
        if f.suffix.lower() not in MARKUP_EXTS:
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in HIDDEN_ATTR_RE.finditer(text):
            hits.append((f, text[: m.start()].count("\n") + 1))
    if not hits:
        return []
    for f in files:
        suffix = f.suffix.lower()
        # `<style>` 块里的兜底同样算——单文件交付页就是这么写的。
        if suffix not in STYLEISH_EXTS and suffix not in MARKUP_EXTS:
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        view = text if suffix in STYLEISH_EXTS else style_view_of(text)
        if HIDDEN_FIX_RE.search(view):
            return []          # someone already closed the hole
    return [
        (f, "WARN", ln, "A11Y",
         "用了 hidden 属性，但样式表里没有 [hidden] { display: none }：hidden 只是浏览器默认样式，"
         "任何 display: flex/grid/block 都会盖掉它，元素会一直显示（弹窗一进页面就开着）")
        for f, ln in hits
    ]


def check_page_links(files):
    """页间链接指向的 .html 文件不存在。

    多页站在骨架方案的适用范围里（`skeleton-plan.md` 分流表第 2 行），
    但 `LINK` 只管 `href="#"` 和 `javascript:`，`<a href="about.html">`
    指向一个根本没写的文件时，单页内怎么查都发现不了——打开就是 404。
    """
    findings = []
    for f in files:
        if f.suffix.lower() not in MARKUP_EXTS:
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in HREF_ATTR_RE.finditer(text):
            target = (m.group(1) or m.group(2) or "").strip()
            if not target or target[0] in "#?":
                continue
            if re.match(r"(?:https?:)?//|mailto:|tel:|javascript:|data:", target, re.I):
                continue
            target = target.split("#", 1)[0].split("?", 1)[0]
            if not target.lower().endswith((".html", ".htm")):
                continue
            try:
                dest = (f.parent / target).resolve()
            except (OSError, ValueError):
                continue
            # 查文件系统而不是查 files 列表：目标页面可能被 --ext 排除在外，
            # 但它确实存在——那种情况下报错就是误报。
            if dest.is_file():
                continue
            findings.append((
                f, "WARN", text[: m.start()].count("\n") + 1, "PAGE_LINK",
                f"链接指向 {target}，但项目里没有这个文件：交付后点开就是 404",
            ))
    return findings


def detect_blind_spots(files):
    """这个项目用了什么，而我这套按行扫描的规则看不见它。

    `stack-guidance.md` 第 7 节那张能力边界表是人手写的。表在文档里，
    脚本并不知道自己走进了盲区——于是「Tailwind 项目扫出 0 条」和
    「真的没问题」长得一模一样。这里从文件内容反推一遍，把盲区说出来。

    只看前 200 个文件：特征几乎都出现在头部（`@tailwind`、`lang="scss"`、
    首屏的 utility class），没有必要把整个仓库读一遍。
    """
    sample = []
    for f in files[:200]:
        try:
            sample.append(f.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    blob = "\n".join(sample)
    if not blob:
        return []

    found = []
    # 原子化 CSS：间距是 class 名（p-4 / mt-2），没有 px 值可查
    if re.search(r"@tailwind\b|tailwind\.config", blob) or re.search(
        r'class\s*=\s*"[^"]*\b(?:p|px|py|pt|pb|pl|pr|m|mx|my|mt|mb|ml|mr|gap)-\d', blob
    ):
        found.append((
            "原子化 CSS（Tailwind / Bootstrap utilities）",
            "间距写在 class 名里（p-4 / mt-2），SPACING 一个 px 值都碰不到",
        ))
    # SCSS 属性嵌套：`margin: { top: 6px }` 里的值没有属性名
    if re.search(r"(?:margin|padding)\s*:\s*\{", blob):
        found.append((
            "SCSS 属性嵌套",
            "margin: { top: 6px } 里的值单独成行、没有属性名，SPACING 查不到",
        ))
    # 单文件组件里嵌预处理器：同样是属性嵌套那份盲区
    if re.search(r"""<style[^>]*lang\s*=\s*["'](?:scss|less|styl)""", blob, re.I):
        found.append((
            "单文件组件里的预处理器",
            '<style lang="scss"> 里的嵌套写法与 .scss 文件同样查不到',
        ))
    # JS 里拼 HTML：字符串和代码分不开，标记级规则（alt / type / rel）整块跳过
    if re.search(r"""(?:innerHTML|outerHTML|insertAdjacentHTML)\s*[=(]\s*[`'"]?[^;\n]*<""", blob):
        found.append((
            "JS 里拼的 HTML",
            "innerHTML = '<img …>' 这类模板不查 alt / type / rel——"
            "静态分不清哪段字符串会进 DOM",
        ))
    # SCSS 变量引用：引用处只有 $pad，没有字面值
    if re.search(r"(?:^|[{;\s])(?:margin|padding|gap)[a-z-]*\s*:[^;{}\n]*\$", blob, re.M):
        found.append((
            "SCSS 变量引用",
            "padding: $pad 引用处没有字面值，只看得到变量声明那一行——"
            "变量的定义过了检查，引用就不用管",
        ))
    # 小程序 rpx：相对单位，套 4px 网格没有意义
    if re.search(r"\d\s*rpx\b", blob):
        found.append((
            "小程序的 rpx",
            "rpx 是相对单位（750rpx 等于屏宽），不按 4px 网格判——间距这块等于没查",
        ))
    return found


def main():
    parser = argparse.ArgumentParser(description="Frontend static checker")
    parser.add_argument("project_dir", nargs="?", default=".")
    # 默认档曾经是 ERROR，只有两类问题，几乎永远不触发。
    # 结果文档里必须写一句「--level WARN 不能省」——一条命令必须加参数才有意义，
    # 说明选错的是默认值，不是用户的记性。交付前自检就是 WARN；CI 卡门禁显式传 ERROR。
    parser.add_argument(
        "--level",
        choices=["ERROR", "WARN", "INFO"],
        default="WARN",
        help="最低报告级别，默认 WARN（交付前自检就是这一档）。"
             "CI 卡门禁传 ERROR（只有密钥、占位联系方式两类）；"
             "想看待确认项传 INFO。",
    )
    parser.add_argument(
        "--ext",
        default=None,
        help="逗号分隔的扩展名，默认 " + ",".join(sorted(SCAN_EXTS)) +
             "。传了就只扫这些——传错一个字母会扫出 0 个文件，脚本会点名。",
    )
    parser.add_argument(
        "--allow-placeholders",
        action="store_true",
        help="Allow demo contact placeholders. Only for checking the skill's own "
             "template assets — a real deliverable must never be scanned with this flag.",
    )
    args = parser.parse_args()

    root = Path(args.project_dir).resolve()
    if not root.exists():
        print(f"❌ 路径不存在: {root}")
        sys.exit(2)
    if not root.is_dir():
        # 传了单个文件时，"目录不存在"是句假话——文件就在那儿。
        print(
            f"❌ 这是个文件，不是目录: {root}\n"
            "   命令行只接受目录；单个文件请传它所在的文件夹，或从 Python 里调 scan_file()。"
        )
        sys.exit(2)

    exts = ({e.strip() if e.strip().startswith(".") else "." + e.strip() for e in args.ext.split(",")}
            if args.ext else set(SCAN_EXTS))
    min_level = SEVERITY_ORDER[args.level]

    files = list(collect_files(root, exts))
    # 只看任意一个被扫文件里有没有，有就算全项目有：
    # reduce 开关常写在 base.css，:focus-visible 常写在 focus.css 或 reset 的尾部。
    # 逐文件判断会把「拆了文件的正确项目」全报一遍。
    reduced_motion_seen = False
    focus_style_seen = False
    style_block_seen = False
    for f in files:
        try:
            body = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        # markup 文件的 reduce / :focus-visible 可能写在 <style> 块里。
        # 只看整份 text 会找不到，然后把「已经写了 reduce」的页面误报一遍。
        view = body if f.suffix.lower() in STYLEISH_EXTS else style_view_of(body)
        if f.suffix.lower() not in STYLEISH_EXTS and view.strip():
            style_block_seen = True
        if not reduced_motion_seen and MOTION_REDUCED_RE.search(view):
            reduced_motion_seen = True
        if not focus_style_seen and FOCUS_STYLE_RE.search(view):
            focus_style_seen = True
        if reduced_motion_seen and focus_style_seen:
            break
    ext_counts = {}
    for f in files:
        ext_counts[f.suffix.lower()] = ext_counts.get(f.suffix.lower(), 0) + 1
    has_markup = any(e in MARKUP_EXTS for e in ext_counts)
    # 单文件交付页把样式写在 <style> 里，没有 .css 文件——但它确实查过样式。
    # 只按扩展名判，会对着一个刚查完间距的页面说「目录里没有样式文件」。
    has_style = any(e in STYLEISH_EXTS for e in ext_counts) or style_block_seen
    blind = detect_blind_spots(files)
    all_findings = []
    filtered = {"ERROR": 0, "WARN": 0, "INFO": 0}
    for file in files:
        for level, lineno, rule, message in scan_file(
            file, args.allow_placeholders, reduced_motion_seen, focus_style_seen
        ):
            if SEVERITY_ORDER[level] <= min_level:
                all_findings.append((file, level, lineno, rule, message))
            else:
                filtered[level] += 1

    for file, level, lineno, rule, message in check_hidden_override(files):
        if SEVERITY_ORDER[level] <= min_level:
            all_findings.append((file, level, lineno, rule, message))
        else:
            filtered[level] += 1

    for file, level, lineno, rule, message in check_page_links(files):
        if SEVERITY_ORDER[level] <= min_level:
            all_findings.append((file, level, lineno, rule, message))
        else:
            filtered[level] += 1

    if not all_findings:
        # 一个 ✅ 可能意味着三件完全不同的事：真没问题、规则在这类文件上不适用、
        # 或者根本没扫到文件。三种都印同一句话，人就会把沉默当成合格证。
        if not files:
            if args.ext:
                # 用户自己指定了扩展名，目录里的文件再多也一个都进不来。
                # 这时说"目录为空或被排除目录挡住"是错的：目录不空，是筛选条件没命中。
                print(
                    f"⚠  你指定了 --ext {args.ext}，这个目录里没有一个匹配的文件。\n"
                    f"   是不是拼错了？默认扫描：{', '.join(sorted(SCAN_EXTS))}"
                )
                sys.exit(0)
            print(
                f"⚠  没有扫描到任何文件（{root}）：目录为空，或被 .git / node_modules 等排除目录挡住了。\n"
                "   路径写错时也是这个样子——**这个结果不代表通过**。"
            )
            leftover = sorted(d for d in SKIP_DIRS if (root / d).exists())
            if leftover:
                print(f"   ↳ 这个目录下确实有 {'、'.join(leftover)}：产物如果在里面，直接指向那个子目录再扫。")
            sys.exit(0)
        kinds = " / ".join(f"{ext.lstrip('.')} {n}" for ext, n in sorted(ext_counts.items(), key=lambda kv: -kv[1]))
        # 只有 WARN / ERROR 被过滤才叫「不算数」。默认档就是 WARN，
        # 能过滤掉 WARN 的只有显式传 ERROR——所以这里出现就一定是用户自己收窄了档位。
        hidden = [f"{n} 条 {lv}" for lv, n in filtered.items() if n and lv != "INFO"]
        if hidden:
            # 有东西被过滤掉时不能打 ✅：同一段输出里 ✅ 和 ⚠ 并存，读者只会记住 ✅。
            print(f"⚠ 扫描完成（{root}）：{len(files)} 个文件（{kinds}），{args.level} 档 0 条。")
            print(f"   但另有 {'、'.join(hidden)} 被过滤掉了——你自己指定了 {args.level} 档，这份结果不算数。")
        else:
            # 括号里那串计数是给 CI 用的：0 问题时以前只打中文「无 WARN 及以上」，
            # CI 只能靠匹配中文，编码一乱就误红（第 67 次就是这么挂的）。
            print(f"✅ 扫描完成（{root}）：{len(files)} 个文件（{kinds}），无 {args.level} 及以上级别问题"
                  f"（ERROR 0 / WARN 0）。")
        # INFO 是待确认项、不阻塞通过，但也不能静默——FILE_PROTOCOL 在里面：
        # 双击交付的页面用了 type="module"，打开就是白页。这不该是「加参数才有的消息」。
        if filtered["INFO"] and args.level != "INFO":
            print(f"   ⓘ 另有 {filtered['INFO']} 条 INFO 未显示（待确认项）：加 --level INFO 看"
                  "——FILE_PROTOCOL（双击打开会白页）就在这一档。")
        uncovered = []
        if not has_style:
            uncovered.append("间距 / 动效 / 100vh / !important（目录里没有样式文件）")
        if not has_markup:
            uncovered.append("文案 / 链接 / 无障碍（目录里没有 HTML/Vue 等标记文件）")
        if uncovered:
            print("   ⚠ 这次没有检查：" + "；".join(uncovered))
            print("   「没查」不等于「查过没问题」。")
        if blind:
            print("   ⚠ 这个项目有几处按行扫描看不见：")
            for name, why in blind:
                print(f"      · {name}：{why}")
        sys.exit(0)

    counts = {"ERROR": 0, "WARN": 0, "INFO": 0}
    for file, level, lineno, rule, message in all_findings:
        counts[level] += 1
        rel = file.relative_to(root)
        loc = f"{rel}:{lineno}" if lineno else str(rel)
        prefix = f"[{level}] {loc}  {rule}  "
        # 告警里带代码块时（给的是「照抄这段」），后续行必须对齐到正文列，
        # 否则缩进全丢，`@media {...}` 看起来和告警不是一回事。
        head, *rest = message.split("\n")
        print(prefix + head)
        for extra in rest:
            print(" " * len(prefix) + extra)

    print(
        f"\n汇总: ERROR {counts['ERROR']} / WARN {counts['WARN']} / INFO {counts['INFO']}  "
        f"（扫描目录: {root}）"
    )

    # 有告警也得说清楚哪一类根本没查。否则「报了 9 条间距」会让人以为样式已全查，
    # 而实际上文案、链接一条都没过。
    if not has_style:
        print("   ⚠ 这次没有检查：间距 / 动效 / 100vh / !important（目录里没有样式文件）")
    if not has_markup:
        print("   ⚠ 这次没有检查：文案 / 链接 / 无障碍（目录里没有 HTML/Vue 等标记文件）")
    # dist / build 被排除是给源码项目设计的。产物真的放在那儿时，0 个文件就是这么来的。
    leftover = sorted(d for d in SKIP_DIRS if (root / d).exists())
    if leftover:
        print(f"   ⚠ 跳过了 {'、'.join(leftover)}：这是排除约定，若产物就在里面，直接指向那个子目录再扫")

    # 按规则分组。「9 条全是 SPACING」和「9 条来自 9 种规则」是两种完全不同的工作量，
    # 只看总数分不出来。少量问题时不显示，免得比问题本身还长。
    if len(all_findings) > 3:
        by_rule = {}
        for _, _, _, rule, _ in all_findings:
            by_rule[rule] = by_rule.get(rule, 0) + 1
        ranked = sorted(by_rule.items(), key=lambda kv: (-kv[1], kv[0]))
        head, tail = ranked[:6], ranked[6:]
        line = "  " + " · ".join(f"{r} ×{n}" for r, n in head)
        if tail:
            line += f" · 另 {len(tail)} 类共 {sum(n for _, n in tail)} 条"
        print(line)

    if blind:
        print("\n   ⚠ 这个项目有几处按行扫描看不见：")
        for name, why in blind:
            print(f"      · {name}：{why}")
        print("      上面这些位置需要人工核一遍。")

    # INFO 被档位过滤掉时也要说一声。它里面有一条 FILE_PROTOCOL：
    # 双击交付的页面用了 type="module"，打开就是白页——这不该是「加了参数才有的消息」。
    if filtered["INFO"] and args.level != "INFO":
        print(
            f"\n   ⓘ 另有 {filtered['INFO']} 条 INFO 未显示（待确认项，不是缺陷）："
            f"加 --level INFO 看——FILE_PROTOCOL（双击打开会白页）就在这一档。"
        )

    sys.exit(1 if counts["ERROR"] else 0)


if __name__ == "__main__":
    main()
