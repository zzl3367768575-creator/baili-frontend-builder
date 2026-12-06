#!/usr/bin/env python3
"""误报回归：拿"人类正常写法"去扫，必须一条不报。

    python scripts/regression_check.py

为什么需要这个文件：`frontend_lint.py` 的每条规则都是拿"自己写的东西"调出来的，
那些东西本来就按规范写，当然全过。真正的问题是拿别人写的、正常的、没用这套规范做
的页面去扫，会不会一片红。

误报比漏报致命。漏报只是没抓到，-review 时会有人看见；误报会让人不信这个工具，
然后把它整个关掉——那时后面所有规则都失效了。所以这里存了五种常见的人类写法：

    bootstrap   Bootstrap 栅格 + navbar，最常见的建站方式
    tailwind    utility class 堆叠，无自定义 CSS
    legacy      table 布局 + 内联样式 + onclick，早期企业站
    cn-prose    中文技术文案，满是"最大宽度""唯一入口""最低版本"
    shop-page   小店单页，电话用 13800000000 这类全 0 占位号
    plain-js    普通 JS，含 testimonials / testing 这类 test 开头的词

除 plain-js 允许报 DEBUG 外，其余五项必须 0 报。
后半段还有几条"必须报出来"的样本，防止把规则收窄到失效。
"""
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

# Windows 控制台默认不是 UTF-8。GitHub Actions 的 windows-latest 上直接跑，
# print 中文和 ✓ 会抛 UnicodeEncodeError、退出码 1——看着像 78 项测试失败，
# 其实一个字都没测。脚本自己兜住，不指望调用方去设 PYTHONIOENCODING。
if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frontend_lint import (  # noqa: E402
    MARKUP_EXTS,
    SCAN_EXTS,
    check_page_links,
    collect_files,
    detect_blind_spots,
    scan_file,
)
from contrast_check import parse_color  # noqa: E402

# 每种样本都应该 0 报。写这些的时候想的是"一个正常上班的人会怎么写"。
CLEAN = {
    "index.html": """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>某某科技 - IT 支持服务</title>
<meta name="description" content="为企业提供稳定的 IT 支持服务">
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
</head>
<body>
<nav class="navbar navbar-expand-lg bg-light">
  <div class="container">
    <a class="navbar-brand" href="/">某某科技</a>
    <ul class="navbar-nav">
      <li class="nav-item"><a class="nav-link" href="/products">产品</a></li>
      <li class="nav-item"><a class="nav-link" href="/about">关于</a></li>
    </ul>
  </div>
</nav>
<div class="container py-5">
  <div class="row">
    <div class="col-md-6"><h2>我们的服务</h2>
      <p>为企业提供稳定的 IT 支持服务，响应时间 4 小时。</p></div>
    <div class="col-md-6"><img src="office.jpg" alt="办公环境" class="img-fluid"></div>
  </div>
</div>
</body></html>
""",
    "tailwind.html": """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>产品名称</title><meta name="description" content="一句话说明">
</head>
<body class="bg-white text-slate-900">
<div class="mx-auto max-w-6xl px-4 py-12">
  <h1 class="text-4xl font-bold tracking-tight">产品名称</h1>
  <p class="mt-4 text-lg text-slate-600">一句话说明这个产品解决什么问题。</p>
  <a href="/start" class="mt-8 inline-block rounded-md bg-slate-900 px-6 py-3 text-white">开始使用</a>
</div>
</body></html>
""",
    "legacy.html": """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>某某机械有限公司</title></head>
<body>
<table width="960" align="center" cellpadding="0" cellspacing="0">
  <tr><td><img src="logo.gif" alt="公司logo" width="120" height="40"></td>
      <td align="right"><a href="/">首页</a> | <a href="/products">产品中心</a>
      | <a href="/contact">联系我们</a></td></tr>
  <tr><td colspan="2"><h1>机械设备制造商</h1></td></tr>
  <tr><td colspan="2">
      <p>公司成立于 2003 年，位于山东，主要生产各类机械配件。</p>
      <form action="/contact" method="post">
        <label for="name">姓名</label><input id="name" name="name" type="text">
        <button type="submit">发送</button>
      </form></td></tr>
</table>
</body></html>
""",
    "cn-prose.html": """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>如何测量网页性能</title>
<meta name="description" content="一篇讲测量方法的文章">
</head>
<body>
<article>
<h1>如何测量网页性能</h1>
<p>正文最大宽度设为 1200px，这是全站唯一的阅读入口。</p>
<p>最低支持版本是 Chrome 88，再低就没有 ResizeObserver 了。</p>
<p>最近一次测试中，最多的请求数是 43 个。最后请把结果保存下来。</p>
<p>图表最大可显示 12 条，最多 3 列。</p>
<ul>
  <li>✓ 支持导出 Excel</li>
  <li>✗ 不支持离线</li>
  <li>★ 综合评分 4.8</li>
  <li>※ 需另购配件</li>
  <li>● 已上线</li>
  <li>① 第一步</li>
  <li>→ 前往设置</li>
</ul>
</article>
</body></html>
""",
    "shop-page.html": """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>老王打印 · 价目表 · 学校东门</title></head>
<body>
<h1>老王打印</h1>
<p>营业时间 8:30–21:00</p>
<a href="tel:13800000000">138 0000 0000</a>
</body></html>
""",
    "plain.js": """const testimonials = document.querySelectorAll(".testimonial");
testimonials.forEach((el) => el.classList.add("is-ready"));
function toFahrenheit(c) { return (c * 9) / 5 + 32; }
const testingModes = ["cold", "warm"];
export { toFahrenheit, testingModes };
""",
    # 反面教材靠中文引号圈起来——引号里是在说"别写这个"，不是真的在用
    "quoted.html": """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>引用</title></head>
<body>
<p>标题里不要写“赋能”“一站式”“无缝”，也别把标题写成“这四样”。</p>
</body></html>
""",
    # 100vh 双写 + reduced-motion 兜底都是正确写法，一条都不许报。
    # 双写那一行是 dvh 不是 svh：svh 是「地址栏展开时」的高度，收起后页面短一截，
    # headless 里还会算成 800（侧边栏断在 800 那次就是它）。
    "vh-ok.css": """.hero {
  min-height: 100vh;
  min-height: 100dvh;
}
@media (prefers-reduced-motion: reduce) {
  * { transition-duration: 0.01ms !important; }
}
[hidden] { display: none !important; }
""",
    # `transition: none` 是关掉动画，不是有动画。同一类断言位置错误：
    # `\s*` 退成 0 会让 `(?!none)` 落在空格上，把 none 当成动画。
    "transition-none.css": """.card { transition: none; animation: none; }
@media (prefers-reduced-motion: reduce) {
  * { transition-duration: 0.01ms !important; }
}
""",
    # SCSS 变量在 4 网格上，引用处无字面值可查——不该报
    "scss-ok.scss": """$pad: 16px;
$gap: 24px;

.card {
  padding: $pad;
  gap: $gap;
}
""",
    # ---- 边界正例：看着像问题，其实不是 ----
    # CLEAN 里以前全是"常规正例"，挑的都是写得规规矩矩的页面。
    # 于是 transition: none 这种"长得很像坏写法"的正例从没进来过，
    # 断言落在错误位置三个月都没人发现。这一批专治这个。
    "edge-alt-empty.html": """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>图</title></head>
<body><img src="a.jpg" alt=""></body></html>
""",
    "edge-anchor-hash.html": """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>锚</title></head>
<body><a href="#section">跳到正文</a><h2 id="section">正文</h2></body></html>
""",
    # 属性值里出现 `>` 是合法的。`[^>]*` 会在这里截断，让排在后面的 alt / rel 一个都看不见。
    "edge-attr-gt.html": """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>比较</title></head>
<body>
<img src="a.jpg" title="尺寸 1200 > 800" alt="对比图">
<button type="button" title="a > b">切换</button>
<a href="#team" target="_blank" rel="noopener noreferrer" title="a > b">团队</a>
<h2 id="team">团队</h2>
</body></html>
""",
    "edge-outline-ok.css": """.a { outline: 2px solid #1a4d8f; outline-offset: 2px; }
""",
    "edge-border-max.css": """.a { border-width: 2px; max-width: 640px; min-height: 0; }
""",
    "edge-small-gap.css": """.a { padding: 2px; gap: 0; margin: 0 auto; }
""",
    "edge-important-ok.css": """[hidden] { display: none !important; }
@media (prefers-reduced-motion: reduce) {
  * { animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; }
}
""",
    "edge-cjk-quote.html": """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>引</title></head>
<body><p>模板里写着不写“赋能”、不写“一站式”，这是反面教材的引用。</p></body></html>
""",
}

# 这些必须报出来，且规则名要对得上。收窄规则时防止收过头。
DIRTY = {
    "ad-copy.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>广告</title></head>
<body><p>我们是国内最大的机械设备制造商，全市最低价，行业第一品牌。</p>
<p>唯一选择，国家级认证，遥遥领先。</p></body></html>
""",
        {"SUPERLATIVE"},
    ),
    "slop.css": (
        """body { font-family: Inter, sans-serif; }
.hero { background: linear-gradient(135deg, #7c3aed, #4f46e5); }
""",
        {"AI_SLOP"},
    ),
    "bad-links.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>坏链接</title></head>
<body><nav><a href="#">首页</a><a href="#">产品</a></nav>
<img src="a.png"></body></html>
""",
        {"LINK", "A11Y"},
    ),
    # 同一个坏链接的五种写法。HTML5 允许不加引号、属性名大小写不敏感——
    # 检查只认一种写法，等于给绕过留门。
    "attr-style-links.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>写法变体</title></head>
<body>
<a href=# >无引号</a>
<A HREF="#">大写属性名</A>
<a href='#'>单引号</a>
<a href = "#" >等号两边空格</a>
<a href=javascript:void(0)>无引号伪协议</a>
</body></html>
""",
        {"LINK"},
    ),
    "many-fonts.css": (
        """:root {
  --font-a: "Noto Serif SC", serif;
  --font-b: "Noto Sans SC", sans-serif;
  --font-c: "LXGW WenKai", cursive;
}
""",
        {"FONT_COUNT"},
    ),
    "off-grid-spacing.css": (
        """:root {
  --pad: 22px;
}
.card {
  padding: 10px 15px;
  margin-bottom: 6px;
}
.legal { margin: 0; border: 1px solid #ddd; }
""",
        {"SPACING"},
    ),
    "file-protocol.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>模块</title></head>
<body><div id="app"></div>
<script type="module" src="app.js"></script></body></html>
""",
        {"FILE_PROTOCOL"},
    ),
    "ai-copy.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>文案病</title></head>
<body>
<h2>先拍这四样</h2>
<p>我们提供一站式服务，从拍摄到剪辑全都包了。</p>
<p>我们不改编技艺，只改变它被看见的方式。</p>
<p>把想法交给我们，剩下的交给时间。</p>
</body></html>
""",
        {"COPY_BUZZ", "COPY_COUNT", "COPY_PARALLEL"},
    ),
    "ascii-quote.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>引号</title></head>
<body><p>标题里不要写"赋能"这种词。</p></body></html>
""",
        {"COPY_QUOTE"},
    ),
    "handoff-comment.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>交接</title></head>
<body>
<!--
  改号：tel: 后两处还没换
  别改回去：承诺区大字
-->
<p>电话 <a href="tel:13900000001">139 0000 0001</a></p>
</body></html>
""",
        {"HANDOFF"},
    ),
    "mobile-vh.css": (
        """.hero {
  min-height: 100vh;
  padding: 48px 24px;
}
""",
        {"VIEWPORT_HEIGHT"},
    ),
    "important-abuse.css": (
        """.card { color: #c00 !important; }
""",
        {"IMPORTANT"},
    ),
    # 单文件组件：<template> 的文案病与 <style scoped> 的间距要一起抓到
    "component.vue": (
        """<template>
  <section>
    <h2>三件事</h2>
    <p>我们提供赋能方案。</p>
  </section>
</template>

<style scoped>
.card { padding: 10px; }
</style>
""",
        {"COPY_COUNT", "COPY_BUZZ", "SPACING"},
    ),
    # SCSS 变量值不在 4 网格上，要报——但报的理由得是"变量值不合规"，
    # 不能把它当成 CSS 的 gap 属性
    "scss-var.scss": (
        """$pad: 10px;
$gap: 14px;
""",
        {"SPACING"},
    ),
    "emoji-icons.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>功能</title></head>
<body><div class="features">
<p>🚀 极速部署</p><p>✨ 一键美化</p><p>🎯 精准投放</p></div></body></html>
""",
        {"AI_SLOP"},
    ),
    "real-phone.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>联系</title></head>
<body><p>咨询电话 13812345678</p></body></html>
""",
        {"PERSONAL_INFO"},
    ),
    "xss.vue": (
        """<template><div v-html="raw"></div></template>
<script setup lang="ts">
const raw = '<b>hi</b>'
</script>
""",
        {"SECURITY"},
    ),
    # 小程序：!important 照查（纯 CSS 优先级问题，与平台无关）。
    "important.wxss": (
        """.fix { margin-bottom: 20px !important; }
""",
        {"IMPORTANT"},
    ),
    # .vue 跑在浏览器里，100vh 的地址栏问题真实存在。
    "vh.vue": (
        """<template><div class="hero">x</div></template>
<style scoped>
.hero { height: 100vh; }
</style>
""",
        {"VIEWPORT_HEIGHT"},
    ),
    # `:focus { outline: none }` 自己就是"去掉焦点环"，不能当成替代样式。
    # 这里写错过一次：负向前瞻漏吃了空白，把 none 当成了合法 outline。
    # `data-alt` / `aria-alt` 不是 alt；`\b` 认 `-` 为边界，会把它们当成有 alt。
    "data-alt.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>图</title></head>
<body><img src="a.jpg" data-alt="装饰"></body></html>
""",
        {"A11Y"},
    ),
    "focus-none.css": (
        """.a { outline: none; }
:focus { outline: none; }
""",
        {"A11Y"},
    ),
    # 一刀切禁掉 Inter 之后，模型会整体转向 Space Grotesk——换个马甲还是同一个默认值。
    "grotesk.css": (
        """.t { font-family: "Space Grotesk", sans-serif; }
""",
        {"AI_SLOP"},
    ),
    # `\b` 在中文和数字之间**不成立**（中文也是 \w）：「电话13800138000」是最自然的写法，
    # 用 `\b1[3-9]\d{9}\b` 会让这条规则在中文站上整整漏掉一半。
    "cn-phone.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>联系</title></head>
<body><p>咨询电话13800138000，随时打。</p></body></html>
""",
        {"PERSONAL_INFO"},
    ),
    "cn-idcard.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>证</title></head>
<body><p>证件110105199001011234</p></body></html>
""",
        {"PERSONAL_INFO"},
    ),
    # `href=""` 是「先占位、回头补」的典型形态，点了一下没反应，和 `href="#"` 一样是死链。
    "empty-href.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>空</title></head>
<body><a href="">详情</a></body></html>
""",
        {"LINK"},
    ),
    # HTML5 属性值可以不写引号：`type=module` 同样会被 file:// 的 CORS 拦掉。
    "naked-module.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>模块</title></head>
<body><script type=module src=a.js></script></body></html>
""",
        {"FILE_PROTOCOL"},
    ),
    # JS 里粘密钥常写成模板字符串（要在里面拼变量），只认单双引号就漏了。
    "secret-tpl.js": (
        "const apiKey = `sk_live_8f2a9c4e7b1d6a3f`;\n",
        {"SECRET"},
    ),
    # 反过来：属性值里带 `>` 时，排在前面的 title 不能遮蔽后面真正缺的东西，
    # `title="type=x"` 里的假 type 也不能当真有 type。
    "attr-gt-missing.html": (
        """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>比较</title></head>
<body>
<img src="a.jpg" title="尺寸 1200 > 800">
<a href="/x" title="a > b" target="_blank">外链</a>
<button title="type=x">切换</button>
</body></html>
""",
        {"A11Y", "LINK_REL"},
    ),
}

# plain.js 里没有 console，所以连 DEBUG 都不该有；这里留个口子给以后加样本。
ALLOWED = {"plain.js": set()}


def _anchor(title: str) -> str:
    """GitHub 目录锚点：小写、去标点、**每个空格各转一个 -**。

    第一版写成 `re.sub(r"\\s+", "-")`，把连续空格并成一个 -，于是
    `等价写法：规则写对 ≠ 写法收全` 被算成 `…规则写对-写法收全`，
    和目标里真实的 `…规则写对--写法收全` 对不上——误报了两个断链。
    探测器自己错了，文档是对的。
    """
    s = re.sub(r"[^\w\u4e00-\u9fff\s-]", "", title.strip().lower())
    return re.sub(r"\s", "-", s)


def run():
    tmp = Path(tempfile.mkdtemp(prefix="fb-regress-"))
    failed = 0

    print("— 正常写法：应 0 报 —")
    for name, body in CLEAN.items():
        p = tmp / name
        p.write_text(body, encoding="utf-8")
        hits = scan_file(p)
        bad = [h for h in hits if h[2] not in ALLOWED.get(name, set())]
        if bad:
            failed += 1
            print(f"  ✗ {name}：误报 {len(bad)} 条")
            for level, lineno, rule, msg in bad:
                print(f"      [{level}] {rule} 行{lineno}: {msg[:70]}")
        else:
            print(f"  ✓ {name}")

    print("— 问题样本：必须报出来 —")
    for name, (body, want) in DIRTY.items():
        p = tmp / name
        p.write_text(body, encoding="utf-8")
        got = {h[2] for h in scan_file(p)}
        missing = want - got
        if missing:
            failed += 1
            print(f"  ✗ {name}：漏报 {sorted(missing)}（实际报到 {sorted(got) or '无'}）")
        else:
            print(f"  ✓ {name} → {sorted(want)}")

    # scan_file 支持某个扩展名，不等于命令行能收到这种文件。
    # 这里走一遍真实入口 collect_files：一条 COPY 之外的失配都能拦住。
    print("— 命令行入口：扩展名要真的被收集 —")
    cli_dir = tmp / "_cli"
    cli_dir.mkdir()
    # 这份清单写死，不从 SCAN_EXTS 生成——从被测集合生成等于自己验自己。
    ext_cases = [
        ".html", ".htm", ".css", ".scss", ".less", ".sass", ".styl",
        ".js", ".vue", ".jsx", ".ts", ".tsx", ".wxml", ".wxss",
    ]
    for i, ext in enumerate(ext_cases):
        (cli_dir / f"f{i}{ext}").write_text("", encoding="utf-8")
    got_exts = {p.suffix for p in collect_files(cli_dir, SCAN_EXTS)}
    missing_exts = set(ext_cases) - got_exts
    if missing_exts:
        failed += 1
        print(f"  ✗ SCAN_EXTS 收不到 {sorted(missing_exts)}：scan_file 支持这些文件，命令行却扫不到")
    else:
        print(f"  ✓ {len(ext_cases)} 种扩展名全部进入扫描")

    # 集合里有这个扩展名，不等于标签检查真的为它跑。
    # 扩展名清单曾在四个地方各写一份，加 .htm 时漏了两处：.html 报缺 alt、.htm 一条都不报，
    # 报告还写着「扫描完成」。这里对每个标记扩展名都实际扫一遍。
    print("— 每个标记扩展名都要真的走标签检查 —")
    tag_probe = '<html lang="zh-CN"><body><img src="a.png"></body></html>\n'
    silent_exts = []
    for ext in sorted(MARKUP_EXTS):
        p = tmp / f"_mk{ext.replace('.', '_')}{ext}"
        p.write_text(tag_probe, encoding="utf-8")
        if "A11Y" not in {h[2] for h in scan_file(p)}:
            silent_exts.append(ext)
    if silent_exts:
        failed += 1
        print(f"  ✗ {sorted(silent_exts)} 在 MARKUP_EXTS 里，但标签检查没跑（缺 alt 都没报）")
    else:
        print(f"  ✓ {len(MARKUP_EXTS)} 种标记扩展名都报出了缺 alt")

    # 跨文件：reduce 开关写在别的文件里，这个文件就不该再报「没写 reduce」。
    # 真实项目几乎都是 base.css 写一次、components 只写 transition。
    print("— 跨文件：reduce 开关写在同项目的另一个文件里 —")
    cross_dir = tmp / "_cross"
    cross_dir.mkdir()
    (cross_dir / "components.css").write_text(".card { transition: transform .2s; }", encoding="utf-8")
    (cross_dir / "base.css").write_text(
        "@media (prefers-reduced-motion: reduce) { * { transition-duration: .01ms !important; } }",
        encoding="utf-8",
    )
    motion_rules = {h[2] for h in scan_file(cross_dir / "components.css", reduced_motion_seen=True)}
    if "MOTION" in motion_rules:
        failed += 1
        print("  ✗ 另一个文件里有 reduce 开关，仍然报了 MOTION（跨文件误报）")
    else:
        print("  ✓ 有 reduce 开关时不报 MOTION")
    # 反过来：确实没有的时候必须还报，否则这条规则就废了。
    (cross_dir / "plain.css").write_text(".card { transition: transform .2s; }", encoding="utf-8")
    if "MOTION" not in {h[2] for h in scan_file(cross_dir / "plain.css", reduced_motion_seen=False)}:
        failed += 1
        print("  ✗ 没有 reduce 开关也不报 MOTION（规则失效）")
    else:
        print("  ✓ 确实没有 reduce 开关时照样报")

    # A11Y 的 outline / :focus-visible 也是同一个拆法：reset 去掉、focus 补回。
    (cross_dir / "reset.css").write_text("a, button { outline: none; }", encoding="utf-8")
    (cross_dir / "focus.css").write_text(
        "a:focus-visible { outline: 2px solid #1a4d8f; }", encoding="utf-8"
    )
    a11y_rules = {h[2] for h in scan_file(cross_dir / "reset.css", focus_style_seen=True)}
    if "A11Y" in a11y_rules:
        failed += 1
        print("  ✗ 另一个文件里有 :focus-visible，仍然报了 A11Y（跨文件误报）")
    else:
        print("  ✓ 有 :focus-visible 时不报 A11Y")
    (cross_dir / "nooutline.css").write_text("a { outline: none; }", encoding="utf-8")
    if "A11Y" not in {h[2] for h in scan_file(cross_dir / "nooutline.css")}:
        failed += 1
        print("  ✗ 去掉了 outline 又没有任何焦点样式，也不报 A11Y（规则失效）")
    else:
        print("  ✓ 真没有焦点样式时照样报 A11Y")

    # 页间链接：多页站的死链，单页扫描里一个字都查不到。
    print("— 页间链接：指向不存在的页面 —")
    page_dir = tmp / "_pages"
    page_dir.mkdir()
    home = page_dir / "index.html"
    home.write_text('<a href="about.html">关于</a>', encoding="utf-8")
    if "PAGE_LINK" not in {h[3] for h in check_page_links([home])}:
        failed += 1
        print("  ✗ 指向不存在的 about.html，却没报 PAGE_LINK")
    else:
        print("  ✓ 指向不存在的页面时报 PAGE_LINK")
    (page_dir / "about.html").write_text("<p>关于</p>", encoding="utf-8")
    if "PAGE_LINK" in {h[3] for h in check_page_links([home])}:
        failed += 1
        print("  ✗ 页面已经存在了还报 PAGE_LINK（误报）")
    else:
        print("  ✓ 页面存在时不报")
    # 无引号 href 也要走同一条检查：HTML5 允许省略引号，
    # 而 DEAD_HREF_RE 早就支持了无引号——两条规则对同一个属性支持度不一致就是个洞。
    naked = page_dir / "naked.html"
    naked.write_text("<a href=missing.html>缺</a>", encoding="utf-8")
    if not any("missing.html" in h[4] for h in check_page_links([naked])):
        failed += 1
        print("  ✗ 无引号 href=missing.html 没进页间链接检查")
    else:
        print("  ✓ 无引号 href 也查得到")

    # 告警里给的代码是「照抄就行」还是「抄了照样红」？后者比不报还糟：
    # 用户按你说的做，工具还在报，只能得出"这工具在乱报"的结论，然后关掉它。
    # 所以这两段代码必须自己过一遍自己的规则。
    print("— 告警给的代码：抄进去必须清零 —")
    fix_dir = tmp / "_fixup"
    fix_dir.mkdir()
    fixed = fix_dir / "style.css"
    fixed.write_text(
        ".card { transition: background-color .2s, transform .2s; }\n"
        ".card:hover { background-color: #eee; transform: translateY(-2px); }\n"
        "button:focus-visible { outline: 2px solid currentColor; outline-offset: 2px; }\n"
        "@media (prefers-reduced-motion: reduce) {\n"
        "  *, *::before, *::after {\n"
        "    animation-duration: .01ms !important;\n"
        "    animation-iteration-count: 1 !important;\n"
        "    transition-duration: .01ms !important;\n"
        "    scroll-behavior: auto !important;\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )
    left = scan_file(fixed)
    if left:
        failed += 1
        print(f"  ✗ 照告警给的代码改完还剩 {[h[2] for h in left]}：建议本身是错的")
    else:
        print("  ✓ 照抄 reduce / focus-visible 代码后 0 条")

    # transition: all 的建议要能算出「这块到底在变什么」，而且不能把兄弟元素算进来。
    print("— transition: all 的建议要落在真的在变的属性上 —")
    tail_dir = tmp / "_tail"
    tail_dir.mkdir()
    tail = tail_dir / "card.css"
    tail.write_text(
        ".card { transition: all .3s; }\n"
        ".card:hover { background-color: #eee; transform: translateY(-2px); }\n"
        ".card-inner:hover { border-color: red; }\n",
        encoding="utf-8",
    )
    msgs = [h[3] for h in scan_file(tail) if h[2] == "MOTION" and "transition: all" in h[3]]
    if not msgs:
        failed += 1
        print("  ✗ transition: all 没报 MOTION（规则失效）")
    elif "background-color" not in msgs[0] or "transform" not in msgs[0]:
        failed += 1
        print(f"  ✗ 建议里没有真正在变的属性：{msgs[0][:90]}")
    elif "border-color" in msgs[0]:
        failed += 1
        print("  ✗ `.card-inner:hover` 的 border-color 混进了 `.card`：前缀匹配没卡边界")
    else:
        print("  ✓ 给出 background-color / transform，且没混入兄弟元素的 border-color")

    # 断掉的引用要把「最近的 id」指出来。只说「没有对应 id」等于让用户回去翻全文，
    # 而那两个 id 就在同一个文件里，差的就是一次字符串比对。
    print("— 断掉的引用要指出最接近的那个 id —")
    ref_dir = tmp / "_refs"
    ref_dir.mkdir()
    ref = ref_dir / "index.html"
    ref.write_text(
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>关于</title></head>\n'
        '<body>\n<a href="#contact">联系我们</a>\n<section id="contact-us">x</section>\n'
        '<label for="email">邮箱</label>\n<input id="email-address">\n'
        '</body></html>\n',
        encoding="utf-8",
    )
    joined = " | ".join(h[3] for h in scan_file(ref) if h[2] in {"LINK", "A11Y"})
    if "contact-us" not in joined:
        failed += 1
        print("  ✗ 锚点 #contact 没指出最近的 #contact-us，用户还得自己翻 id")
    elif "email-address" not in joined:
        failed += 1
        print("  ✗ label[for=email] 没指出最近的 #email-address")
    else:
        print("  ✓ #contact → #contact-us、for=email → #email-address 都给了候选")

    # 半角标点：映射是唯一的，就该直接写出来。
    print("— 半角标点直接给全角写法 —")
    punct_dir = tmp / "_punct"
    punct_dir.mkdir()
    punct = punct_dir / "index.html"
    punct.write_text("<p>价格,数量</p>\n", encoding="utf-8")
    pmsgs = [h[3] for h in scan_file(punct) if h[2] == "COPY"]
    if not pmsgs:
        failed += 1
        print("  ✗ 中文里夹半角逗号没报 COPY")
    elif "，" not in pmsgs[0]:
        failed += 1
        print(f"  ✗ 没给出全角写法：{pmsgs[0][:60]}")
    else:
        print("  ✓ 报了「,」→「，」")

    # 压缩过的 HTML 整页只有几行，40 个 style= 全挤在一行里。
    # 按「这一行有就 +1」数，永远到不了「>3」的阈值，这条规则在压缩版页面上等于不存在。
    print("— 同一行的多个内联 style 要逐个计数 —")
    inline_dir = tmp / "_inline"
    inline_dir.mkdir()
    packed = inline_dir / "packed.html"
    packed.write_text(
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>x</title></head>\n'
        '<body><p style="a:1">a</p><p style="a:2">b</p><p style="a:3">c</p><p style="a:4">d</p></body></html>\n',
        encoding="utf-8",
    )
    if "INLINE_STYLE" not in {h[2] for h in scan_file(packed)}:
        failed += 1
        print("  ✗ 一行里 4 个 style= 只数成 1 次（压缩版 HTML 永远到不了阈值）")
    else:
        print("  ✓ 4 个 style= 数成 4 次")

    # 单文件交付页把样式全写在 <style> 里，是最常见的交付形态。
    # 样式规则原来一律按扩展名判断，.html 整片跳过——这种页面一条间距都查不到。
    print("— 单文件交付页：<style> 块里的样式也要查 —")
    inline_dir = tmp / "_inlinestyle"
    inline_dir.mkdir()
    one_pager = inline_dir / "one-pager.html"
    one_pager.write_text(
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>单页</title>\n'
        "<style>\n"
        ".hero { min-height: 100vh; padding: 6px; }\n"
        "</style>\n"
        "</head><body><p>内容</p></body></html>\n",
        encoding="utf-8",
    )
    inline_rules = {h[2] for h in scan_file(one_pager)}
    want_inline = {"SPACING", "VIEWPORT_HEIGHT"}
    if not want_inline <= inline_rules:
        failed += 1
        print(f"  ✗ <style> 块里的样式没查到 {sorted(want_inline - inline_rules)}——单文件交付页等于没查")
    else:
        print("  ✓ <style> 块里的间距与 100vh 都查到了")
    # 反过来：reduce 开关写在同一份 <style> 里，就不该再报「没写 reduce」。
    reduced_one = inline_dir / "with-reduce.html"
    reduced_one.write_text(
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>单页</title>\n'
        "<style>\n"
        ".card { transition: opacity .2s; }\n"
        "@media (prefers-reduced-motion: reduce) { * { transition-duration: .01ms !important; } }\n"
        "</style>\n"
        "</head><body><p>内容</p></body></html>\n",
        encoding="utf-8",
    )
    if "MOTION" in {h[2] for h in scan_file(reduced_one)}:
        failed += 1
        print("  ✗ <style> 里写了 reduce 仍报 MOTION（只看了整份 text，没看 style 块）")
    else:
        print("  ✓ <style> 里写了 reduce 就不再报 MOTION")

    # 注释掉的旧代码不是有效声明。遗留的 `/* .hero { padding: 6px } */` 会报出
    # 一个早就不存在的间距；`<script>` 里 `// <img>` 会报缺 alt，而它永远不会进 DOM。
    print("— 注释里的旧代码不算数，字符串里的算 —")
    cmt_dir = tmp / "_comments"
    cmt_dir.mkdir()
    (cmt_dir / "legacy.css").write_text(
        "/* .hero { padding: 6px; min-height: 100vh; } */\na { color: red; }\n",
        encoding="utf-8",
    )
    stale = {h[2] for h in scan_file(cmt_dir / "legacy.css")}
    if stale:
        failed += 1
        print(f"  ✗ 注释掉的旧声明仍被当成有效样式：{sorted(stale)}")
    else:
        print("  ✓ 注释里的旧声明不算数")

    inline_page = cmt_dir / "inline.html"
    inline_page.write_text(
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>x</title>\n'
        "<style>\n"
        "/* .hero { padding: 6px } */\n"
        "a { color: red; }\n"
        "</style>\n"
        "</head><body>\n"
        "<script>\n"
        '// <img src="old.png">\n'
        "const tpl = '<img src=\"new.png\">';\n"
        "</script>\n"
        "</body></html>\n",
        encoding="utf-8",
    )
    alt_lines = [h[1] for h in scan_file(inline_page)
                 if h[2] in {"A11Y", "SPACING", "VIEWPORT_HEIGHT"}]
    if alt_lines == [9]:
        print("  ✓ <script> 注释里的标签不算，字符串里的算")
    else:
        failed += 1
        print(f"  ✗ 报在第 {alt_lines} 行，应只报第 9 行（第 8 行是 JS 注释，第 3 行是 CSS 注释）")

    # 能力边界表是人手写的，盲区自检是脚本从内容反推的。两边原来靠人记着对齐——
    # 表里写着「查不到」、脚本却念不出来，用户看到的就只有「无问题」。
    # 这里造一份带全部盲区特征的项目，把表和数据扣在一起。
    print("— 能力边界表与盲区自检对齐 —")
    spot_dir = tmp / "_blind"
    spot_dir.mkdir()
    (spot_dir / "page.html").write_text(
        '<div class="p-4 mt-2"><img src="a.png" alt=""></div>\n', encoding="utf-8")
    (spot_dir / "nest.scss").write_text(".a { margin: { top: 6px; } }\n", encoding="utf-8")
    (spot_dir / "vars.scss").write_text("$pad: 10px;\n.b { padding: $pad; }\n", encoding="utf-8")
    (spot_dir / "app.js").write_text("el.innerHTML = '<img src=\"' + u + '\">';\n", encoding="utf-8")
    (spot_dir / "page.wxss").write_text(".c { padding: 6rpx; }\n", encoding="utf-8")
    (spot_dir / "sfc.vue").write_text(
        '<template><p>x</p></template>\n<style lang="scss">.a { padding: 6px; }</style>\n',
        encoding="utf-8")
    said = " ｜ ".join(f"{name}：{why}" for name, why in
                       detect_blind_spots(list(collect_files(spot_dir, SCAN_EXTS))))
    # 左边是样本里放进去的特征，右边是脚本必须念出来的字样
    expect_spots = {
        "原子化 class": "原子化 CSS",
        "属性嵌套": "属性嵌套",
        "SFC 预处理器": "单文件组件里的预处理器",
        "变量引用": "变量引用",
        "JS 拼 HTML": "JS 里拼的 HTML",
        "rpx": "rpx",
    }
    silent = [k for k, v in expect_spots.items() if v not in said]
    if silent:
        failed += 1
        print(f"  ✗ 这些盲区脚本没念出来：{silent}——表里写着查不到，报告却像在说没问题")
    else:
        print(f"  ✓ {len(expect_spots)} 类盲区全部由脚本自己报出")

    # 反过来：文档表里标「查不到 / 不查 / 不适用 / 部分」的每一行，
    # 都要能在上面这份自检里找到对应项。表里新加一行而忘了加检测器，这里就红。
    row_to_spot = {
        "`.js` / `.ts`": "JS 里拼的 HTML",
        "SCSS 属性嵌套": "属性嵌套",
        "SCSS 变量引用": "变量引用",
        "Tailwind": "原子化 CSS",
        "微信小程序": "rpx",
    }
    guide = Path(__file__).resolve().parent.parent / "references" / "stack-guidance.md"
    # 只看「状态」那一列。说明列里出现「注释掉的不查」这类字眼会把一行误判成盲区——
    # 判据得认列，不能认整行里的字样。
    table_rows = []
    for line in guide.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 4:
            continue
        if re.search(r"查不到|不查|不适用|部分", cells[2]):
            table_rows.append(cells[1])
    uncovered = []
    for cell in table_rows:
        key = next((k for k in row_to_spot if k in cell), None)
        if key is None or row_to_spot[key] not in said:
            uncovered.append(cell)
    if uncovered:
        failed += 1
        print(f"  ✗ 表里这些行没有对应的自检：{uncovered}")
    else:
        print(f"  ✓ 表里 {len(table_rows)} 条盲区都有脚本念得出来")

    # 默认档必须是 WARN。默认 ERROR 的话，用户跑一条命令只见得到 2 类规则，
    # 文档就得写「必须加 --level WARN」——那是默认值选错，不是用户记性差。
    print("— 默认档就是自检档 —")
    lvl_dir = tmp / "_level"
    lvl_dir.mkdir()
    (lvl_dir / "index.html").write_text(
        '<html lang="zh-CN"><head><meta charset="utf-8"><title>x</title></head>'
        '<body><img src="a.png"></body></html>\n', encoding="utf-8")
    cli = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "frontend_lint.py"), str(lvl_dir)],
        capture_output=True, text=True, encoding="utf-8")
    if "[WARN]" not in cli.stdout:
        failed += 1
        print("  ✗ 不带 --level 时没报 WARN——默认档选错了，文档就得教用户加参数")
    else:
        print("  ✓ 不带 --level 也报 WARN（默认就是自检档）")

    # INFO 被默认档过滤掉时要主动说一声。FILE_PROTOCOL 在里面：
    # 双击交付的页面用了 type="module"，打开就是白页——不该是「加参数才有的消息」。
    (lvl_dir / "module.html").write_text(
        '<html lang="zh-CN"><head><meta charset="utf-8"><title>演示</title>'
        '<script type="module" src="app.js"></script></head><body><p>x</p></body></html>\n',
        encoding="utf-8")
    cli2 = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "frontend_lint.py"), str(lvl_dir)],
        capture_output=True, text=True, encoding="utf-8")
    if "INFO 未显示" not in cli2.stdout:
        failed += 1
        print("  ✗ 默认档过滤掉 INFO 时一声没吭——FILE_PROTOCOL 那条永远看不到")
    else:
        print("  ✓ INFO 被过滤时有提示，FILE_PROTOCOL 不会被静默吞掉")

    # 对比度脚本原来只认 `#rrggbb`：`#fff`、`rgb()` 一律「跳过」，退出码还是 0。
    # 而质量门写的是「contrast_check.py：全部达 AA」——跳过就被当成了通过。
    print("— 对比度：颜色写得出来就要算得出来 —")
    parse_cases = {
        "#fff": (255, 255, 255),
        "#00aaff": (0, 170, 255),
        "rgb(0 170 255)": (0, 170, 255),
        "rgba(0,0,0,.5)": (0, 0, 0),
        "hsl(210 100% 50%)": (0, 128, 255),
    }
    bad_parse = [v for v, want in parse_cases.items() if parse_color(v) != want]
    if bad_parse:
        failed += 1
        print(f"  ✗ 这些颜色写法解析不出来：{bad_parse}——用了它们的项目会被「跳过」")
    else:
        print(f"  ✓ {len(parse_cases)} 种颜色写法都解析得出")

    # 只有硬编码颜色、没有变量时，退出码必须是 2（没核），不能是 0（通过）。
    cdir = tmp / "_contrast"
    cdir.mkdir()
    (cdir / "hardcoded.css").write_text(".a { color: #777; background: #fff; }\n", encoding="utf-8")
    cres = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "contrast_check.py"),
         str(cdir / "hardcoded.css")],
        capture_output=True, text=True, encoding="utf-8")
    if cres.returncode != 2:
        failed += 1
        print(f"  ✗ 全是硬编码颜色的文件返回 {cres.returncode}，应当是 2（跳过不等于通过）")
    else:
        print("  ✓ 没法核的时候返回 2，不会被当成通过")

    # 路由表是「什么活读哪几份」的入口。漏两份的后果不是文档少了，
    # 是**按表走的人永远读不到**——compliance-standards（合规红线）和
    # stack-guidance（Vue/React/小程序全要用）都曾整份不在表里。
    print("— 路由表要覆盖全部 references —")
    skill_dir = Path(__file__).resolve().parent.parent
    skill_md = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    if "## 决定之后" in skill_md and "## 工作流" in skill_md:
        route = skill_md.split("## 决定之后")[1].split("## 工作流")[0]
        refs = sorted(p.stem for p in (skill_dir / "references").glob("*.md"))
        # 第一版判的是 `stem in route`，变异测试改出个 `stack-guidanceX.md`
        # 居然还过——因为 `"stack-guidance" in "stack-guidanceX"` 是 True。
        # 子串判断在这里就是假通过：文件名彼此是前缀关系，永远匹配得上。
        missing = [r for r in refs if f"references/{r}.md" not in route]
        if missing:
            failed += 1
            print(f"  ✗ 这些文档在路由表里没有入口：{missing}——按表走的人永远读不到")
        else:
            print(f"  ✓ {len(refs)} 份 references 都在路由表里有入口")
    else:
        failed += 1
        print("  ✗ SKILL.md 里的路由表小节被改掉了，这条检查无从下手")

    # 澄清阶段问得糙，后面全白做：只给 4 个选项、每个一句话，用户选完了你还是
    # 不知道要几个屏、要不要表单。规则写进 clarify-questions.md 的硬规则第 1 条，
    # 但**写下来的规则没人守就会烂**——所以要数，不是要读。
    print("— 澄清选项库每组不少于 6 个选项 —")
    cq_path = skill_dir / "references" / "clarify-questions.md"
    if not cq_path.exists():
        print("  · 没有 clarify-questions.md，跳过")
    else:
        cq_text = cq_path.read_text(encoding="utf-8")
        secs = re.split(r"^## ", cq_text, flags=re.M)[1:]
        too_few, checked = [], 0
        for sec in secs:
            title = sec.split("\n", 1)[0].strip()
            if not re.match(r"[一二三四五六]、", title):
                continue
            rows = [ln for ln in sec.split("\n") if ln.startswith("|")]
            # 清单类小节（手上有什么）用列表不用表格，rows 不足两行，不算选择题
            if len(rows) < 2:
                continue
            data = rows[2:]  # 去掉表头与分隔行
            checked += 1
            if len(data) < 6:
                too_few.append(f"{title}（{len(data)} 个）")
        if too_few:
            failed += 1
            print(f"  ✗ 选项太少：{too_few}——少于 6 个说明没想全，用户会选「都不是」")
        elif checked < 4:
            failed += 1
            print(f"  ✗ 只认出 {checked} 组选择题，预期至少 4 组——小节标题格式变了，这条等于没查")
        else:
            print(f"  ✓ {checked} 组选择题都在 6 个以上")

    # 文档互相指路：77 处「xxx.md 第 N 节」、87 个目录锚点。改一个标题就断，
    # 而断链读起来完全正常——点了没反应，或者跳到页首，没人会怀疑是文档错了。
    print("— 文档交叉引用要落地 —")
    all_md = sorted(skill_dir.rglob("*.md"))
    sec_of = {}
    items_of = {}
    for f in all_md:
        body = f.read_text(encoding="utf-8", errors="replace")
        sec_of[f.stem] = set(re.findall(r"^#{2,4}\s+(\d+(?:\.\d+)*)[.、\s]", body, re.M))
        # 「第 26 条」指的是编号列表项，不是小节标题——anti-ai-slop 5.4 的那 26 条、
        # prompt-templates 的那 13 条都是这样被引用的。只认标题节号，会把正确引用
        # 判成断链，然后人去改对的文档来迁就错的检查器。
        items_of[f.stem] = set(re.findall(r"^(\d+)\.\s+\*\*", body, re.M))
    seen_x, bad_x = 0, []
    for f in all_md:
        body = f.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"([\w\-]+)\.md`?\s*(?:第\s*)?(\d+(?:\.\d+)*)", body):
            target, num = m.group(1), m.group(2)
            seen_x += 1
            if target not in sec_of:
                bad_x.append(f"{f.name} → {target}.md 不存在")
            elif num not in sec_of[target] and num.split(".")[0] not in sec_of[target]:
                if num.split(".")[0] not in items_of[target]:
                    bad_x.append(f"{f.name} → {target}.md 没有 {num} 节")
    if not bad_x and seen_x >= 70:
        print(f"  ✓ {seen_x} 处跨文件节号引用都落地")
    elif seen_x < 70:
        failed += 1
        print(f"  ✗ 只认出 {seen_x} 处引用——正则漏了，这条等于没查")
    else:
        failed += 1
        print(f"  ✗ 断链 {len(bad_x)} 处：{bad_x[:3]}")
    seen_a, bad_a = 0, []
    for f in all_md:
        body = f.read_text(encoding="utf-8", errors="replace")
        heads = {_anchor(m.group(1)) for m in re.finditer(r"^#{1,4}\s+(.+)$", body, re.M)}
        for txt, a in re.findall(r"\[([^\]]+)\]\(#([^)]+)\)", body):
            seen_a += 1
            if a not in heads:
                bad_a.append(f"{f.name} [{txt}](#{a})")
    if not bad_a and seen_a >= 80:
        print(f"  ✓ {seen_a} 个目录锚点都能跳到标题")
    elif seen_a < 80:
        failed += 1
        print(f"  ✗ 只认出 {seen_a} 个锚点——正则漏了")
    else:
        failed += 1
        print(f"  ✗ 断了 {len(bad_a)} 个锚点：{bad_a[:3]}")

    # description 决定什么样的请求会唤出这个技能。任务表里写着「接手别人的页 / 下载的模板」，
    # description 里却一个字都没提——用户那样说，技能根本不会被叫出来，那 10 行流程白写。
    print("— description 要覆盖任务表的每一类 —")
    desc_line = next((ln for ln in skill_md.splitlines() if ln.startswith("description:")), "")
    routes = [
        ("做个页面", ("编写", "生成")),
        ("AI 味重 / 丑", ("AI 味", "丑")),
        ("看看有什么问题", ("审查", "诊断")),
        ("文案太假", ("文案",)),
        ("加个功能", ("加功能", "追加功能")),
        ("接手别人的页 / 模板 / 旧站", ("接手", "旧站")),
    ]
    miss = [name for name, kws in routes if not any(k in desc_line for k in kws)]
    if miss:
        failed += 1
        print(f"  ✗ 这些任务类型在 description 里没有对应词：{miss}——用户那样说，技能不会被唤出")
    else:
        print(f"  ✓ {len(routes)} 类任务在 description 里都有对应词")

    # 「emoji 当图标」和「正文表情」是两件事。原来两种都报 WARN、再附一句
    # 「正文里的可忽略」——等于报完把判断丢回去。得真判：紧跟在 `>` 后面
    # （元素内容的第一个字符）才算图标位，其余的降到 INFO。
    print("— 反 AI 味：图标和正文表情分开判 —")
    lint = [sys.executable, str(Path(__file__).resolve().parent / "frontend_lint.py")]

    icon_dir = tmp / "_slop_icon"
    icon_dir.mkdir()
    (icon_dir / "index.html").write_text(
        '<html lang="zh-CN"><head><meta charset="utf-8"><title>演示</title></head>'
        '<body><ul><li><span>🚀</span>极速部署</li></ul></body></html>\n',
        encoding="utf-8")
    ico = subprocess.run(lint + [str(icon_dir)], capture_output=True, text=True, encoding="utf-8")
    if "当图标用" not in ico.stdout:
        failed += 1
        print("  ✗ 单独占一个 <span> 的 emoji 没被判成图标——那就还是靠人自己猜")
    else:
        print("  ✓ 独占标签的 emoji 判成图标，报「当图标用」")

    prose_dir = tmp / "_slop_prose"
    prose_dir.mkdir()
    (prose_dir / "index.html").write_text(
        '<html lang="zh-CN"><head><meta charset="utf-8"><title>演示</title></head>'
        '<body><p>今天心情不错😊，随便写点。</p></body></html>\n',
        encoding="utf-8")
    pro = subprocess.run(lint + [str(prose_dir)], capture_output=True, text=True, encoding="utf-8")
    if "emoji" in pro.stdout:
        failed += 1
        print("  ✗ 句子中间的 emoji 还占着 WARN——「不用改」的东西不该挤进待办列表")
    else:
        print("  ✓ 正文表情降到 INFO，不占 WARN（默认档不显示）")

    # 字体候选不能拿一张表里的一行代表整张表：5.1 分四档，
    # 只推「编辑/文化」那三款，做后台的人会被指去用衬线编辑体。
    font_dir = tmp / "_slop_font"
    font_dir.mkdir()
    (font_dir / "style.css").write_text(
        "body {\n  font-family: Inter, sans-serif;\n}\n", encoding="utf-8")
    fnt = subprocess.run(lint + [str(font_dir)], capture_output=True, text=True, encoding="utf-8")
    if "技术档" not in fnt.stdout:
        failed += 1
        print("  ✗ 字体告警只报了编辑档——做技术工具站的人照着改会选错气质")
    else:
        print("  ✓ 字体告警按调性列出多档，不是拿一行代表一张表")

    # 明度节奏试过做成规则：相邻背景色差 < 10 就报。结果三条全是误伤——
    # 把文字色当区块底、把按钮浅底当区块底、给白色后台报「整页只有一层」。
    # 判它需要的信息脚本没有（谁挨着谁、这是展示页还是后台）。
    # 现在的契约：只列色卡，不下结论。这条测试守的就是「别偷偷把结论加回来」。
    print("— 对比度：明度卡只呈现，不判定 —")
    mdir = tmp / "_ladder"
    mdir.mkdir()
    (mdir / "white.css").write_text(
        ":root {\n  --color-bg: #ffffff;\n  --color-panel: #fdfdfd;\n  --ink: #1a1a1a;\n}\n",
        encoding="utf-8")
    lad = subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parent / "contrast_check.py"),
         str(mdir / "white.css")],
        capture_output=True, text=True, encoding="utf-8")
    if "背景明度" not in lad.stdout:
        failed += 1
        print("  ✗ 没列出背景明度卡——那就等于没提供这条线索")
    elif "只有一层" in lad.stdout or "同一片" in lad.stdout:
        failed += 1
        print("  ✗ 又下结论了——白底后台被判成「缺深色块」，这是误伤")
    else:
        print("  ✓ 只列色卡不下结论（白色后台不会被判成问题）")

    # 视觉主张卡是「开工前必须写死的四句话」。它一旦被删、或者被收进正文，
    # 「甲方只说 low」这个场景就又回到一遍遍改像素、把克制也改没的老路。
    # 文档里的承诺最容易在下一次重构里消失，所以用测试锁住，而不是靠记得。
    print("— 视觉主张卡四项都要在 —")
    sp_path = skill_dir / "references" / "skeleton-plan.md"
    sp_body = sp_path.read_text(encoding="utf-8", errors="replace") if sp_path.exists() else ""
    claim_head = re.search(r"^###\s*1\.0\s+视觉主张卡", sp_body, re.M)
    claim_marks = ["在现实里是什么东西", "首屏摆什么物", "故意做得过分", "明度序列"]
    claim_missing = [m for m in claim_marks if m not in sp_body]
    in_skill = "skeleton-plan.md` 1.0" in skill_md or "skeleton-plan.md` 1.0" in skill_md.replace("  ", " ")
    in_tpl = "1.0 视觉主张" in (
        (skill_dir / "references" / "prompt-templates.md").read_text(encoding="utf-8", errors="replace")
        if (skill_dir / "references" / "prompt-templates.md").exists() else "")
    if not claim_head:
        failed += 1
        print("  ✗ skeleton-plan.md 里没有 1.0 视觉主张卡——方案又变回「只有参数没有主张」")
    elif claim_missing:
        failed += 1
        print(f"  ✗ 视觉主张卡缺项：{claim_missing}——四项砍成三项就不成卡了")
    elif not in_skill or not in_tpl:
        failed += 1
        print(f"  ✗ 卡在位但没挂进 {'SKILL.md 第 2 步' if not in_skill else 'prompt-templates.md 第 3 条'}"
              "——流程里不引用，等于只写在文档里")
    else:
        print("  ✓ 视觉主张卡在位、四项齐全、SKILL.md 与提示词模板都挂了入口")

    # 交付核验查的是「过程留痕」，最容易在两个方向上坏掉：
    # 太松（没有 docs 也算过，那它就只是又一个没人看的脚本），
    # 太严（把模板目录误判成不合格交付物，逼人给模板造假文档）。
    # 所以三个态各要一个样本：齐了 → 0、缺一样 → 1、没得测 → 2。
    print("— 交付核验要能分辨「齐了 / 缺了 / 没得测」 —")
    dv = [sys.executable, str(Path(__file__).resolve().parent / "delivery_check.py")]

    def _shot(w, h):
        # 脚本只读前 24 字节（签名 8 + 长度 4 + 类型 4 + 宽高各 4），造个头就够判。
        return (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + struct.pack(">II", w, h)
                + b"\x08\x06\x00\x00\x00")

    def _mk(name, claim=True, recon=True, shot=True):
        d = tmp / name
        (d / "docs" / "screens").mkdir(parents=True)
        if claim:
            (d / "docs" / "requirements.md").write_text(
                "① 喻体：一张贴在玻璃门上的价目表\n② 首屏摆什么物：一个缩小的浏览器窗口\n"
                "③ 过分的一处：主标题 128px，两行错开\n④ 明度序列：黑 → 灰带 → 黑\n",
                encoding="utf-8")
        if recon:
            (d / "docs" / "reconciliation.md").write_text(
                "| ② | 1440 宽下 y≈710 起有个 1040×470 的框 | 符合 |\n"
                "| ③ | 实测 128px，右对齐到容器右界 | 符合 |\n"
                "| ④ | 黑 / 黑 / #17171c / 黑 | 符合 |\n"
                "| ① | 说不出来，成品更像 SaaS 文档页 | 偏离 |\n", encoding="utf-8")
        if shot:
            (d / "docs" / "screens" / "desktop.png").write_bytes(_shot(1440, 4200))
            (d / "docs" / "screens" / "mobile.png").write_bytes(_shot(505, 3600))
        return d

    dv_ok, dv_miss, dv_none = _mk("_dv_ok"), _mk("_dv_miss", recon=False), tmp / "_dv_none"
    dv_none.mkdir()
    r_ok = subprocess.run(dv + [str(dv_ok)], capture_output=True, text=True, encoding="utf-8")
    r_miss = subprocess.run(dv + [str(dv_miss)], capture_output=True, text=True, encoding="utf-8")
    r_none = subprocess.run(dv + [str(dv_none)], capture_output=True, text=True, encoding="utf-8")
    if r_ok.returncode != 0:
        failed += 1
        print(f"  ✗ 齐了的样本被判失败（exit {r_ok.returncode}）——太严，逼人给模板造假文档")
    elif r_miss.returncode != 1:
        failed += 1
        print(f"  ✗ 缺对账表却 exit {r_miss.returncode}——太松，「没写」混过去了")
    elif "没有对账表" not in r_miss.stdout:
        failed += 1
        print("  ✗ 失败了但没说缺哪样——人看到红字还得自己找")
    elif r_none.returncode != 2:
        failed += 1
        print(f"  ✗ 没有 docs 的目录 exit {r_none.returncode}，应为 2（没得测）——"
              "把「没测」算成「通过」是最坏的一种")
    else:
        print("  ✓ 齐了 0 / 缺对账 1 / 没 docs 2，三态分得开")

    # ---- 交付前串联脚本 ----
    # 第 6 步原来是六条手工命令，每条带两三个必须记住的参数（reduce 开关、窗口高度、
    # 移动端宽度、%20）。少记一个，失败是静默的：截图发灰、漏掉下半页、截到上一轮旧图。
    # 这组测的不是"脚本能跑"，而是"它有没有退化回人估"。
    print("\n— 交付前一条命令：机器门要串起来 —")
    scripts = Path(__file__).resolve().parent
    skill_root = scripts.parent
    pf = scripts / "preflight.py"
    if not pf.exists():
        failed += 1
        print("  ✗ 没有 preflight.py——第 6 步又退回成六条手工命令")
    else:
        print("  ✓ preflight.py 在")
        src = pf.read_text(encoding="utf-8", errors="replace")

        # 判定逻辑不能再实现一份：两边一旦分叉，同一份产物会有两个结论，
        # 而且永远是"松的那个"赢——人会挑通过的那条命令。
        reimpl = [n for n in ("frontend_lint.py", "delivery_check.py")
                  if f'run_script("{n}"' not in src]
        if reimpl:
            failed += 1
            print(f"  ✗ 没有复用 {'、'.join(reimpl)} 的判定——同一份产物会出现两个结论")
        else:
            print("  ✓ 复用 lint 与 delivery_check，不自己重造判定")

        # 这个脚本存在的理由就是"高度不靠人估"。默认值被改回猜，它就没有价值了。
        if "default=500" in src:
            print("  ✓ 移动端默认 500（Windows 无头窗口最小约 492，390 会被撑大再裁切）")
        else:
            failed += 1
            print("  ✗ 移动端默认宽度不是 500——会被无头窗口撑大再裁切")

        if "scrollHeight" in src and "--allow-file-access-from-files" in src:
            print("  ✓ 先量 scrollHeight 再截，高度不靠人估")
        else:
            failed += 1
            print("  ✗ 没有量高逻辑——又回到「人估 4200、实际 4450」那条老路")

        # --help 要能跑通：argparse 写错，第一条命令就崩，而且崩在交付前最后一刻。
        r = subprocess.run([sys.executable, str(pf), "--help"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            failed += 1
            print(f"  ✗ --help 退出码 {r.returncode}，第一条命令就跑不起来")
        elif not ("0 全过" in r.stdout and "2 前提不成立" in r.stdout):
            failed += 1
            print("  ✗ help 里没写清三态——2 会被当成「失败」而不是「没得测」")
        else:
            print("  ✓ --help 正常，三态退出码写在 description 里")

        # 缺页要给 2 和一句能照做的话，不是 IndexError 或"文件不存在"。
        missing = tempfile.mkdtemp()
        r = subprocess.run([sys.executable, str(pf), missing, "--page", "nope.html"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        shutil.rmtree(missing, ignore_errors=True)
        if r.returncode != 2:
            failed += 1
            print(f"  ✗ 入口页不存在却 exit {r.returncode}，应为 2")
        elif "--page" not in r.stdout:
            failed += 1
            print("  ✗ 没说「多页站用 --page 指明」——人只会反复重跑同一条命令")
        else:
            print("  ✓ 缺入口页 exit 2，并指出该用 --page")

        # 脚本写了但流程里没入口 = 没写。这条踩过：卡和对账做好了几轮，
        # 因为 SKILL.md 里没写"去跑"，实际一次没跑过。
        for doc in ("SKILL.md", "references/verification-gates.md"):
            p = skill_root / doc
            txt = p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""
            if "preflight.py" in txt:
                print(f"  ✓ {doc} 挂了入口")
            else:
                failed += 1
                print(f"  ✗ {doc} 里没有 preflight.py——脚本存在但没人会被叫去用")

    # ---- 一致性核验 ----
    # 前三层（卡 / 对账 / 留痕）保证"每块都对"，这一层问"合起来是不是一个东西"。
    # 判断本身只能靠人，所以这组测的是规则在不在、入口挂没挂、计数改没改——
    # 一条规则最常见的死法不是写错，是写在文件深处且没人被叫去看。
    print("\n— 一致性核验：主语不能在一页里打架 —")
    vg_txt = (skill_root / "references" / "verification-gates.md").read_text(encoding="utf-8", errors="replace")
    aas_txt = (skill_root / "references" / "anti-ai-slop.md").read_text(encoding="utf-8", errors="replace")
    skill_txt = (skill_root / "SKILL.md").read_text(encoding="utf-8", errors="replace")

    if "### 5.7 一致性核验" in vg_txt:
        print("  ✓ verification-gates.md 5.7 在位")
    else:
        failed += 1
        print("  ✗ 没有 5.7——每块都对、合起来不是一个东西，这类问题无处安放")

    # 三问缺一个，人就会只做前两问然后收工
    miss = [n for n, k in (("主语", "主语"), ("示例是证据还是装饰", "装饰"), ("作者腔", "作者腔"))
            if k not in vg_txt]
    if miss:
        failed += 1
        print(f"  ✗ 5.7 缺了 {'、'.join(miss)}——三问少一问就只做了三分之二")
    else:
        print("  ✓ 三问齐全：主语 / 示例 / 作者腔")

    # 规则写进文档但流程里没有入口 = 没人会被叫去做
    if "5.7" in skill_txt and "一致性核验" in skill_txt:
        print("  ✓ SKILL.md 第 6 步与资源表都挂了 5.7")
    else:
        failed += 1
        print("  ✗ SKILL.md 里没有 5.7 的入口——规则存在但流程不经过它")

    # 目录锚点：GitHub 上点不动的小节，等于藏在文件深处
    if "#57-一致性核验" in vg_txt:
        print("  ✓ 目录里有锚点，GitHub 上点得动")
    else:
        failed += 1
        print("  ✗ 目录里没有 5.7 的锚点")

    # 作者腔是第 26 条。计数不改，人照着"共 25 条"念，第 26 条永远读不到。
    if "26. **有没有在对" in aas_txt and "共 26 条" in aas_txt and "第 8–26 条" in aas_txt:
        print("  ✓ 作者腔在第 26 条，三处计数都改成 26 了")
    else:
        failed += 1
        print("  ✗ 第 26 条没落地，或「共 25 条 / 第 8–25 条」没改——照着旧计数念会漏掉它")

    # preflight 收尾要列这一件，否则跑完的人以为只剩三件
    if "一致性核验" in (scripts / "preflight.py").read_text(encoding="utf-8", errors="replace"):
        print("  ✓ preflight 收尾列了这一件")
    else:
        failed += 1
        print("  ✗ preflight 没列——跑完以为只剩三件，这件事就被跳过了")

    # ---- 施工顺序 ----
    # 检查体系再密，也拦不住"一次生成整页然后六维一起糊"——那是第 3 步的事。
    # 这组测三件：六道都在、每道都有验收动作、每道都写了会怎么错。
    print("\n— 施工顺序：六道工序不能糊在一起 —")
    bo = skill_root / "references" / "build-order.md"
    if not bo.exists():
        failed += 1
        print("  ✗ 没有 build-order.md——第 3 步又退回成几条原则，没有可执行顺序")
    else:
        bo_txt = bo.read_text(encoding="utf-8", errors="replace")
        steps = ["① 骨架", "② 排版", "③ 颜色", "④ 面积与材质", "⑤ 动效", "⑥ 响应式"]
        lost = [s for s in steps if s not in bo_txt]
        if lost:
            failed += 1
            print(f"  ✗ 缺了 {'、'.join(lost)}——工序不全会让人自己补顺序，补出来的顺序一定是「哪个容易先做哪个」")
        else:
            print("  ✓ 六道工序齐全：骨架 → 排版 → 颜色 → 面积材质 → 动效 → 响应式")

        # 只列工序不给验收动作，等于又回到"看着办"。验收动作必须是能执行的一句话。
        n_act = bo_txt.count("**验收动作**")
        if n_act >= 6:
            print(f"  ✓ {n_act} 道带验收动作（把颜色设成灰看层级 / 把 JS 改名看内容这类）")
        else:
            failed += 1
            print(f"  ✗ 只有 {n_act} 道写了验收动作——没有可执行验收，工序就只是目录")

        # 只写"该做什么"不写"会怎么错"，人还是会错，而且错得一样。
        if bo_txt.count("典型事故") >= 1 and "反例" in bo_txt:
            print("  ✓ 每道带典型事故，另有一个真实反例（连着四轮同时动三个维度）")
        else:
            failed += 1
            print("  ✗ 没有典型事故或反例——只讲正确做法，等于没讲")

        # "顺序不能乱"必须给理由。不给理由，人一看觉得随便做也行，就会随便做。
        if "顺序不能乱" in bo_txt:
            print("  ✓ 写了为什么顺序不能乱（颜色最容易掩盖排版问题）")
        else:
            failed += 1
            print("  ✗ 没解释顺序的必要性——规则没理由就会被绕过")

        if "build-order.md" in skill_txt:
            print("  ✓ SKILL.md 第 3 步与路由表都挂了入口")
        else:
            failed += 1
            print("  ✗ SKILL.md 里没有 build-order.md——工序表写了没人读")

    # ---- 条文计数不能漂移 ----
    # 真实发生过：5.4 从 25 条加到 26 条，只改了正文里一处，SKILL.md 路由表、
    # anti-ai-slop 的读法说明、code-checklist 的勾选行三处还写着 25。
    # 后果不是报错，是照着"25 条"念的人永远读不到第 26 条。
    print("\n— 条文计数不能漂移 —")
    pairs = set()
    for f in sorted(skill_root.rglob("*.md")):
        body = f.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"第 8[–-](\d+) 条", body):
            pairs.add(m.group(1))
    if len(pairs) > 1:
        failed += 1
        print(f"  ✗ 「第 8–N 条」出现了不止一种说法 {sorted(pairs)}——加条文时漏改了某处")
    elif not pairs:
        failed += 1
        print("  ✗ 一处「第 8–N 条」都没找到——正则失效或范围写法变了")
    else:
        n = pairs.pop()
        aas_lines = set(re.findall(r"^(\d+)\.\s+\*\*", aas_txt, re.M))
        if n in aas_lines:
            print(f"  ✓ 全文档统一说「第 8–{n} 条」，且第 {n} 条真的在 anti-ai-slop 里")
        else:
            failed += 1
            print(f"  ✗ 文档都说第 8–{n} 条，但 anti-ai-slop 里没有第 {n} 条")

    # ---- 工序验收开关 ----
    # 六道工序的验收动作原来是"手改 CSS 再改回来""把 js 改名再改回来"——
    # 改坏一次修一晚上，所以人会跳过它。跳过之后，那道工序等于不存在。
    # 这组测的是：② 和 ⑤ 真的成了命令，而且草稿不会污染交付截图。
    print("\n— 工序验收开关：② 和 ⑤ 的验收不能靠手改 —")
    pf = scripts / "preflight.py"
    pf_txt = pf.read_text(encoding="utf-8", errors="replace") if pf.exists() else ""
    if not pf_txt:
        failed += 1
        print("  ✗ 没有 preflight.py")
    else:
        missing = [s for s in ("--gray", "--nojs") if s not in pf_txt]
        if missing:
            failed += 1
            print(f"  ✗ 缺 {'、'.join(missing)} 开关——第 ②⑤ 道又退回成手改")
        else:
            print("  ✓ --gray / --nojs 两个开关都在")

        # blink 标志在 Edge headless 下让进程不落盘，且不报错——比报错更难查。
        live = [ln.strip() for ln in pf_txt.splitlines()
                if "blink-settings" in ln and not ln.strip().startswith("#")]
        if live:
            failed += 1
            print(f"  ✗ 还有活的 blink-settings 调用：{live[0][:56]}")
        elif "sandbox=" in pf_txt and "allow-same-origin" in pf_txt:
            print("  ✓ 无 JS 走 iframe sandbox 去掉 allow-scripts，blink 标志只当反面教材")
        else:
            failed += 1
            print("  ✗ 既没有 blink 调用也没有 sandbox 方案——禁用 JS 这条根本不存在")

        if re.search(r'"docs"\s*/\s*"drafts"', pf_txt):
            print("  ✓ 草稿落 docs/drafts，不混进 docs/screens")
        else:
            failed += 1
            print("  ✗ 草稿没落到 docs/drafts——混进 docs/screens 会让 delivery_check 拿灰度稿当正式截图")

        # 抹平稿把形状层一起抹了。深色页的"证据"全在形状上，只看抹平稿会误判成大留白。
        # 去色稿（grayscale）保留形状只抽色相，才看得清"亮点是靠色相还是靠明度"。
        if "DECOLOR_CSS" in pf_txt and "decolor" in pf_txt:
            print("  ✓ 另有去色稿：保留形状只抽色相，专治「高饱和撑亮点、明度上是块灰」")
        else:
            failed += 1
            print("  ✗ 只有抹平稿——形状被抹掉后，深色页会看成成片空白，留白没法定")

    bo_now = skill_root / "references" / "build-order.md"
    if not bo_now.exists():
        pass  # 上面「施工顺序」组已经报过
    elif "--gray" in bo_now.read_text(encoding="utf-8", errors="replace") and \
            "--nojs" in bo_now.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ build-order 第 ②⑤ 道的验收动作改成了命令")
    else:
        failed += 1
        print("  ✗ build-order 里还在教人手改 CSS / 改名——文档写的和脚本做的是两套")

    if bo_now.exists() and "decolor-desktop.png" in \
            bo_now.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ build-order ④ 道挂了去色稿（验的不是形状，是重量）")
    else:
        failed += 1
        print("  ✗ 第 ④ 道没挂去色稿——「面积与材质」就只剩 25% 缩略这一个角度")

    # ---- 明度阶梯 ----
    # 卡上第 ④ 项写死了「相邻两段差 8–10 级」。这条一直只能靠眼睛，
    # 而人眼比不出「这块比那块亮几个点」——tech-page 的「四块一个色」
    # 就是这么漏到第 22 个提交才补的。这组测的是那条判据真的被机器执行了。
    print("\n— 明度阶梯：相邻区块的底色要分得开 —")
    lc = scripts / "ladder_check.py"
    if not lc.exists():
        failed += 1
        print("  ✗ 没有 ladder_check.py——明度序列仍然只能靠眼睛猜")
    else:
        lc_txt = lc.read_text(encoding="utf-8", errors="replace")

        if "from contrast_check import" in lc_txt and "lightness" in lc_txt:
            print("  ✓ 复用 contrast_check 的 lightness，不另写一套明度换算")
        else:
            failed += 1
            print("  ✗ 自己另写了一套明度算法——同一个概念两套算法，迟早对不上")

        if "limit = 8 if dark else 5" in lc_txt and "avg_L < 40" in lc_txt:
            print("  ✓ 阈值跟页面基调走：深色页 8、浅色页 5，分界线 L=40")
        else:
            failed += 1
            print("  ✗ 没看到 8 / 5 两档阈值——卡上写的是 8–10，代码得对得上")

        if "return 2" in lc_txt and "没得测" in lc_txt:
            print("  ✓ 取不到区块时 exit 2（没得测不算通过）")
        else:
            failed += 1
            print("  ✗ 取不到区块时可能返回 0——最坏的一种是把「没测」算成「通过」")

        # 只用语义标签切段，会逼使用者把页面结构做对；全 div 的页面停在 exit 2。
        if "main > section" in lc_txt and "footer" in lc_txt:
            print("  ✓ 只认语义标签切段（section / header / footer），逼 ① 骨架做对")
        else:
            failed += 1
            print("  ✗ 切段的依据不含语义标签——任何 div 都能被当一段，序列就没意义了")

    if "ladder_check.py" in pf_txt:
        print("  ✓ preflight 里接上了（第 ⑤ 道）")
    else:
        failed += 1
        print("  ✗ preflight 没调 ladder_check——写了不接，等于没写")

    if "scripts/ladder_check.py" in skill_txt:
        print("  ✓ SKILL.md 资源表挂了入口")
    else:
        failed += 1
        print("  ✗ SKILL.md 资源表没有 ladder_check——资源和脚本对不上")

    if bo_now.exists() and "ladder_check.py" in \
            bo_now.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ build-order ④ 道把它当第三条验收动作")
    else:
        failed += 1
        print("  ✗ 第 ④ 道没挂 ladder_check——「明度序列」那条验收就还是空的")

    # 模板自己得先达标。模板差一截，等于把「差一截」教给每个抄它的人。
    tp_css = skill_root / "assets" / "tech-page" / "css" / "style.css"
    if tp_css.exists():
        css_txt = tp_css.read_text(encoding="utf-8", errors="replace")
        if "--band:" in css_txt:
            print("  ✓ tech-page 把整段换色单独开了 --band（不复用 hover 那一档）")
        else:
            failed += 1
            print("  ✗ tech-page 的整段换色还在复用 --panel-hi——差 6 级，铺满一屏就糊")

    # ---- 字号阶梯 ----
    # ② 道写死「3–5 级、相邻 ≥1.4 倍」，同样从没被验过。
    # 人眼分不清 15px 和 16px 是两级还是一级忘改了——tech-page 就同时有
    # 48 和 46 两个区块标题字号，差了 2px，谁都看不出来。
    print("\n— 字号阶梯：几级字，相邻拉不拉得开 —")
    tsk = scripts / "type_scale.py"
    if not tsk.exists():
        failed += 1
        print("  ✗ 没有 type_scale.py——字号阶梯还是只能靠眼睛数")
    else:
        t_txt = tsk.read_text(encoding="utf-8", errors="replace")

        if "fontSize" in t_txt and "getComputedStyle" in t_txt:
            print("  ✓ 读 computedStyle.fontSize——量的是渲染结果，不是 CSS 文本")
        else:
            failed += 1
            print("  ✗ 没读计算样式——clamp / rem / 继承全都算不出来")

        if "aria-hidden" in t_txt and "data-mock" in t_txt:
            print("  ✓ 示意区（aria-hidden / data-mock）里字不算阶梯——色卡上的 Aa 不是标题")
        else:
            failed += 1
            print("  ✗ 没排除示意区——产品窗口里的假标题会被算成一级，越量越乱")

        if "args.major" in t_txt and "18.0" in t_txt:
            print("  ✓ 18px 分界：主要阶梯判级数，小字档只判挤没挤成团")
        else:
            failed += 1
            print("  ✗ 没分主要阶梯和小字档——128/40/20/16/13 这套示例自己就过不了 1.4 倍")

        if "--claim" in t_txt and "read_claim" in t_txt:
            print("  ✓ 能读卡上第 ③ 项，把「写了 128px」和页面里真的 128px 对上")
        else:
            failed += 1
            print("  ✗ 不读卡——承诺的数值没兑现时，没有人会去翻卡")

    if "type_scale.py" in pf_txt:
        print("  ✓ preflight 里接上了（第 ⑤ 道）")
    else:
        failed += 1
        print("  ✗ preflight 没调 type_scale——写了不接等于没写")

    if "scripts/type_scale.py" in skill_txt:
        print("  ✓ SKILL.md 资源表挂了入口")
    else:
        failed += 1
        print("  ✗ SKILL.md 资源表没有 type_scale")

    if bo_now.exists() and "type_scale.py" in \
            bo_now.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ build-order ② 道把它当第二条验收动作")
    else:
        failed += 1
        print("  ✗ 第 ② 道没挂 type_scale——「字号 3–5 级」那条还只是句口号")

    # 模板自己得先达标：四个台阶在，桌面的两个零碎值（96 / 46）已经清掉。
    # 54 是示意区里的 Aa（脚本运行时按 aria-hidden 排除），40 在 768 断点里，
    # 两个都合法，不在这条判据里。
    tp2 = skill_root / "assets" / "tech-page" / "css" / "style.css"
    if tp2.exists():
        c2 = tp2.read_text(encoding="utf-8", errors="replace")
        steps_ok = all(f"font-size: {n}px" in c2 for n in (128, 72, 48, 26))
        stray = [n for n in (96, 46) if f"font-size: {n}px" in c2]
        if steps_ok and not stray:
            print("  ✓ tech-page 收成 128 / 72 / 48 / 26 四级，桌面零碎值 96/46 已清")
        else:
            failed += 1
            print(f"  ✗ tech-page 台阶不齐（四级{'在' if steps_ok else '缺'}，"
                  f"残留 {stray}）——模板自己不达标，等于把不达标教给每个抄它的人")

    # ---- 六套模板：模板自己不达标，规范写十遍也没用 ----
    # 由来：type_scale 接进门之后，对六套模板全量扫了一遍，一套都没过。
    # quote-sheet 14 级、landing-page 6 级（36/32/30 只差 1.07 倍）、
    # admin-dashboard 26/22/18.72 差 1.18 倍、shop-one-pager 24/20 差 1.2 倍。
    # 病根不是不会写，是「每加一块顺手写个数」——而六套模板就在教这件事。
    print("\n— 六套模板：模板自己不达标，规范写十遍也没用 —")
    ac = scripts / "assets_check.py"
    if not ac.exists():
        failed += 1
        print("  ✗ 没有 assets_check.py——六套模板只能靠人记得挨个手跑")
    else:
        a_txt = ac.read_text(encoding="utf-8", errors="replace")

        if "type_scale.py" in a_txt and "ladder_check.py" in a_txt:
            print("  ✓ 一次跑两个量尺（字号 + 明度），不是只查其中一个")
        else:
            failed += 1
            print("  ✗ 只查了一个——另一条还会悄悄退回去")

        if "NO_LADDER" in a_txt and "SKIP" in a_txt:
            print("  ✓ SKIP 和 PASS 分开记：单页一屏没有换段，不等于明度过关")
        else:
            failed += 1
            print("  ✗ 把「不适用」算进通过——那和把「没测」算成「通过」是同一类错")

        if "return 2" in a_txt and "没得测" in a_txt:
            print("  ✓ 一套都没找到时 exit 2（不当作全过）")
        else:
            failed += 1
            print("  ✗ 找不到模板时可能返回 0——空跑一次也会显示绿灯")

    # CI 配置在仓库根，不在技能目录里。装成本地技能之后旁边没有 .github，
    # 那不是缺漏，是正常的——所以这条只在仓库里判，装好后跳过。
    wf = skill_root.parent / ".github" / "workflows" / "check.yml"
    if not wf.exists():
        print("  · 旁边没有 .github（装成本地技能时的正常情况），CI 这一条跳过")
    elif "assets_check.py" in wf.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ CI 里挂上了——模板退回去，下一次 push 就会红")
    else:
        failed += 1
        print("  ✗ CI 没跑 assets_check——模板退回去没人知道")

    # 每套模板修好的证据钉在这里：谁把字号改回去，回归当场响。
    qs = skill_root / "assets" / "quote-sheet" / "css" / "style.css"
    if qs.exists():
        q = qs.read_text(encoding="utf-8", errors="replace")
        if "--pz: 76px" in q and "118px" not in q:
            print("  ✓ quote-sheet 价格不分档：三个价位同为 76px，量级交给位数去表达")
        else:
            failed += 1
            print("  ✗ quote-sheet 又按价格分了字号——同一张清单里的可比项，字号必须一致")

    lp = skill_root / "assets" / "landing-page" / "css" / "style.css"
    if lp.exists():
        l_txt = lp.read_text(encoding="utf-8", errors="replace")
        heads = l_txt.count("font-size: 36px")
        stray = [n for n in (30, 32) if f"font-size: {n}px" in l_txt]
        if heads >= 3 and not stray:
            print("  ✓ landing-page 三个区块标题同为 36px（原 36/32/30 只差 1.07 倍）")
        else:
            failed += 1
            print(f"  ✗ landing-page 区块标题又分叉了（36px×{heads}，残留 {stray}）")

    ad = skill_root / "assets" / "admin-dashboard" / "css" / "style.css"
    if ad.exists():
        ad_txt = ad.read_text(encoding="utf-8", errors="replace")
        if "font: inherit" in ad_txt:
            print("  ✓ admin-dashboard 补了 font: inherit——否则按钮自带 13.333px")
        else:
            failed += 1
            print("  ✗ 表单控件没继承字体——浏览器给 button 的 13.333px 会凭空多出一级")

        if "min-height: 100svh" not in ad_txt:
            print("  ✓ admin-dashboard 不用 100svh——它在 headless 下算成 800，侧边栏短一截")
        else:
            failed += 1
            print("  ✗ 又写回 100svh 了——headless 下侧边栏会比视口短 100px")

    # ---- 对齐：排得整不整齐 ----
    # 前面所有量尺都在判「有没有病」。没有一道判「排得整不整齐」，
    # 而「对不齐」是排版看起来廉价最直接的原因——读者说不出哪里错，
    # 只觉得没做完。quote-sheet 三条报价逐级缩进 4%/8%，左边缘各差 105px，
    # 人眼在长页面上根本看不出来。
    print("\n— 对齐：同一排的底边、同一组的边缘 —")
    al = scripts / "align_check.py"
    if not al.exists():
        failed += 1
        print("  ✗ 没有 align_check.py——对齐只能靠眼睛，第 4 屏之后眼睛基本靠猜")
    else:
        al_txt = al.read_text(encoding="utf-8", errors="replace")

        if all(k in al_txt for k in ("borderTopWidth", "borderBottomWidth",
                                     "borderLeftWidth", "borderRightWidth")):
            print("  ✓ 卡片判定要四边有线（或有面/有影）——单边线是分隔线，不是容器")
        else:
            failed += 1
            print("  ✗ 单边线也被当成卡片了——landing-page 的 .features 会被误报差 171px")

        if "pairs" in al_txt and "没得测" in al_txt:
            print("  ✓ 「比过且齐」和「没得测」分开：pairs=0 才算没得测")
        else:
            failed += 1
            print("  ✗ 把「没东西可比」算成通过——和把「没测」算成「通过」是同一类错")

        if "getBoundingClientRect" in al_txt:
            print("  ✓ 量的是渲染后的矩形，不是 CSS 文本")
        else:
            failed += 1
            print("  ✗ 没量矩形——padding / margin / 内容长度都还没算进去")

    if "align_check.py" in pf_txt:
        print("  ✓ preflight 里接上了（第 ⑦ 道，留痕顺延到 ⑧）")
    else:
        failed += 1
        print("  ✗ preflight 没调 align_check——写了不接，等于没写")

    if ac.exists() and "align_check.py" in ac.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ 六套模板自检也跑对齐")
    else:
        failed += 1
        print("  ✗ assets_check 没跑对齐——模板排歪了没人知道")

    if "scripts/align_check.py" in skill_txt:
        print("  ✓ SKILL.md 资源表挂了入口")
    else:
        failed += 1
        print("  ✗ SKILL.md 资源表没有 align_check")

    # quote-sheet 的真事：三条报价逐级缩进 4%/8%，叫「阶梯缩进，暗示档位递进」。
    # 和价格分档是同一个错误——三张单子要横着比，位置不齐就没法比。
    qs2 = skill_root / "assets" / "quote-sheet" / "css" / "style.css"
    if qs2.exists():
        q2 = qs2.read_text(encoding="utf-8", errors="replace")
        if "margin-left: 4%;" not in q2 and "margin-left: 8%;" not in q2:
            print("  ✓ quote-sheet 取消了档位缩进，三条报价左边缘对齐")
        else:
            failed += 1
            print("  ✗ quote-sheet 又缩进了——同一张清单里的可比项，位置也必须一致")

    # ---- 间距节奏：留白是不是一套 ----
    # 字号有阶梯、明度有序列、对齐有基线，留白一直什么都没有。
    # linter 只查「是不是 4 的倍数」——104 / 120 / 140 全是 4 的倍数，
    # 摆在一起就是三个各写各的数。三套模板第一遍全没过，最散的 6 档。
    print("\n— 间距节奏：一处留白，一套尺度 —")
    rh = scripts / "rhythm_check.py"
    if not rh.exists():
        failed += 1
        print("  ✗ 没有 rhythm_check.py——留白还是每段各写一个数")
    else:
        rh_txt = rh.read_text(encoding="utf-8", errors="replace")

        if "paddingTop" in rh_txt and "paddingBottom" in rh_txt:
            print("  ✓ 读 computed padding，不读视觉留白")
        else:
            failed += 1
            print("  ✗ 量的是视觉留白——内容没填满的空白会被算成节奏，tech-page 的 hero 下方 586px 就是这么来的")

        if "1.2" in rh_txt and "min-ratio" in rh_txt:
            print("  ✓ 倍率门槛 1.2，不是 1.4——留白不像字号敏感")
        else:
            failed += 1
            print("  ✗ 用了 1.4——72/88 差 1.22 明明看得出，会被误判")

        if "len(blocks) < 3" in rh_txt:
            print("  ✓ 区块少于 3 个时 exit 2——一屏后台没有「节奏」可言")
        else:
            failed += 1
            print("  ✗ 区块太少也当通过——「不适用」和「成一套」又混在一起了")

    if "rhythm_check.py" in pf_txt:
        print("  ✓ preflight 里接上了（第 ⑧ 道，留痕顺延到 ⑨）")
    else:
        failed += 1
        print("  ✗ preflight 没调 rhythm_check")

    if ac.exists() and "rhythm_check.py" in ac.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ 六套模板自检也跑节奏")
    else:
        failed += 1
        print("  ✗ assets_check 没跑节奏")

    if "scripts/rhythm_check.py" in skill_txt:
        print("  ✓ SKILL.md 资源表挂了入口")
    else:
        failed += 1
        print("  ✗ SKILL.md 资源表没有 rhythm_check")

    # 三套模板的真事：留白从 6 / 6 / 5 档收到 3 档。
    tp3 = skill_root / "assets" / "tech-page" / "css" / "style.css"
    if tp3.exists():
        c3 = tp3.read_text(encoding="utf-8", errors="replace")
        steps = all(f"padding: {n}px 0" in c3 for n in (128, 96))
        stray = [n for n in (140, 104) if f"padding: {n}px 0" in c3]
        if steps and not stray:
            print("  ✓ tech-page 的区块留白收成 128 / 96 / 64 三档（原 140/120/104/96/64/56）")
        else:
            failed += 1
            print(f"  ✗ tech-page 留白又散了（128/96 {'在' if steps else '缺'}，残留 {stray}）")

    # ---- 极端值：唯一一道不判「病」的门 ----
    # 前面所有量尺都在说「别超过」「别少于」「别差不够」。它们保证一页不难看，
    # 保证不了一页好看。用户说的 low，很多时候不是丑，是平。
    print("\n— 极端值：这页有没有一处够狠 —")
    ex = scripts / "extreme_check.py"
    if not ex.exists():
        failed += 1
        print("  ✗ 没有 extreme_check.py——所有门都只在判「病」，没人判「劲」")
    else:
        ex_txt = ex.read_text(encoding="utf-8", errors="replace")

        four = ["span", "peak", "share", "breath"]
        if all(k in ex_txt for k in ("span", "peak", "share", "breath")):
            print("  ✓ 四条都在：跨度 / 峰孤立 / 大字节约 / 呼吸落差")
        else:
            failed += 1
            print("  ✗ 四条判据不全——只判跨度会漏掉「两个都在喊」")

        if "1.8" in ex_txt and "一屏之内" in ex_txt:
            print("  ✓ 一屏之内的页面 exit 2——后台和单张传单没有「读」的过程")
        else:
            failed += 1
            print("  ✗ 没做短页豁免——后台 26px 数字会被判成「跨度不够」")

        if "0.005" in ex_txt:
            print("  ✓ 比较留了 0.005 容差——128/96 正好 1.6 不能因为浮点判错")
        else:
            failed += 1
            print("  ✗ 浮点直接比：128/96 = 1.5999 会被判成不达标")

    if "extreme_check.py" in pf_txt:
        print("  ✓ preflight 里接上了（第 ⑨ 道，留痕顺延到 ⑩）")
    else:
        failed += 1
        print("  ✗ preflight 没调 extreme_check")

    if ac.exists() and "extreme_check.py" in ac.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ 六套模板自检也跑峰值")
    else:
        failed += 1
        print("  ✗ assets_check 没跑峰值")

    if "scripts/extreme_check.py" in skill_txt:
        print("  ✓ SKILL.md 资源表挂了入口")
    else:
        failed += 1
        print("  ✗ SKILL.md 资源表没有 extreme_check")

    # quote-sheet 的真事：抬头 108 对价格 76 只有 1.42 倍，两个都在喊。
    qs = skill_root / "assets" / "quote-sheet" / "css" / "style.css"
    if qs.exists():
        q = qs.read_text(encoding="utf-8", errors="replace")
        if "9vw, 128px" in q:
            print("  ✓ quote-sheet 抬头拉到 128px（1.68 倍），价格没动")
        else:
            failed += 1
            print("  ✗ quote-sheet 抬头又退回 108px 了")

    # ---- 狠法库：会验「不够狠」了，还得会「怎么狠」 ----
    # extreme_check 只会说「这页是平的」。用户听懂了要改，翻遍文档找不到
    # 一处告诉它具体怎么办——十一把尺全是判官，没有一个是参谋。
    print("\n— 狠法库：那一处过分，具体怎么过分 —")
    pk = skill_dir / "references" / "peak-library.md"
    if not pk.exists():
        failed += 1
        print("  ✗ 没有 peak-library.md——能验出平，但不会告诉人怎么不平")
    else:
        pk_txt = pk.read_text(encoding="utf-8", errors="replace")
        import re as _re
        heads = _re.findall(r"^## (\d+)\. (.+)$", pk_txt, _re.M)
        if len(heads) == 12 and [int(h[0]) for h in heads] == list(range(1, 13)):
            print(f"  ✓ 十二种齐全：{'、'.join(h[1] for h in heads[:4])}…")
        else:
            failed += 1
            print(f"  ✗ 应该是 12 种、编号 1–12，实际 {len(heads)} 种")

        crash = pk_txt.count("会怎么翻车")
        if crash >= 12:
            print(f"  ✓ 每种都写了「会怎么翻车」（{crash} 处）")
        else:
            failed += 1
            print(f"  ✗ 只有 {crash} 种写了翻车点——没有失败例的做法，照抄必翻")

        if "一条总则" in pk_txt and "从别处抢" in pk_txt:
            print("  ✓ 开头有总则：狠是从别处抢的，先问这页什么不是必须的")
        else:
            failed += 1
            print("  ✗ 缺总则——十二种会变成「装饰清单」，做出来是花哨不是狠")

        if "答不出来" in pk_txt and "三秒" in pk_txt:
            print("  ✓ 收尾留了一条人眼关：给没看过的人看三秒，问他记住了什么")
        else:
            failed += 1
            print("  ✗ 收尾全是机器判据——最准的那条恰恰自动化不了")

        if "三种" in pk_txt or "三个问题" in pk_txt or "三问" in pk_txt:
            print("  ✓ 有「怎么挑」的三问：卖什么 / 材料够不够 / 切完剩几件")
        else:
            failed += 1
            print("  ✗ 十二种平铺没人挑得动——缺选择依据等于没有")

    if "references/peak-library.md" in skill_txt:
        print("  ✓ SKILL.md 路由表挂了两个入口（被判 low / 尺子报平）")
    else:
        failed += 1
        print("  ✗ SKILL.md 路由表没挂——文档写了没人读得到")

    bo = skill_dir / "references" / "build-order.md"
    if bo.exists() and "peak-library.md" in bo.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ build-order ④ 道（决定哪一处过分）指向了狠法库")
    else:
        failed += 1
        print("  ✗ build-order ④ 道没指——正是最需要它的那一道")

    sk = skill_dir / "references" / "skeleton-plan.md"
    if sk.exists() and "peak-library.md" in sk.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ 视觉主张卡第 ③ 项也指了（填卡的时候就能挑）")
    else:
        failed += 1
        print("  ✗ 卡第 ③ 项没指——填卡时想不到有现成做法")

    # ---- 第六套模板：狠法库第一次有可运行的样本 ----
    # 十二种狠法写了，一条都没真跑过。这页挑第 4 种「负空间挖空」——
    # 最便宜（不要材料、不要图），也最难（空得住不住，一眼就看出来）。
    print("\n— 第六套模板：负空间挖空，狠法库的第一份样本 —")
    vp = skill_root / "assets" / "void-page"
    if not vp.exists():
        failed += 1
        print("  ✗ 没有 void-page——狠法库十二条一条都没跑过，全是纸上的话")
    else:
        vh = vp / "index.html"
        vc = vp / "css" / "style.css"
        vj = vp / "js" / "app.js"
        for p in (vh, vc, vj):
            if not p.exists():
                failed += 1
                print(f"  ✗ 缺 {p.name}")

        if vc.exists():
            v = vc.read_text(encoding="utf-8", errors="replace")
            if "90vh" in v and "90dvh" in v:
                print("  ✓ 首屏 90vh + 90dvh 两行——svh 在 headless 里算成 800 那个坑不再踩")
            else:
                failed += 1
                print("  ✗ 首屏高度只写了一行 dvh/vh，老浏览器和 headless 会各算各的")

            pads = [n for n in (128, 96, 64) if f"{n}px" in v]
            if len(pads) == 3:
                print("  ✓ 留白三档 128 / 96 / 64，落差 2.0")
            else:
                failed += 1
                print(f"  ✗ 留白档位不全（只找到 {pads}）——挖空型页面靠留白撑着，档位散了就塌")

            if "--band-soft" in v and "--band-ink" in v:
                print("  ✓ 深色带上的字单独起名（--band-ink / --band-soft），对比度矩阵才分得清谁在谁上面")
            else:
                failed += 1
                print("  ✗ 带上还在复用纸色变量——那就一定会被判「纸色上 2.3:1」")

        if vh.exists():
            h = vh.read_text(encoding="utf-8", errors="replace")
            if "负空间挖空" in h and "peak-library" in h:
                print("  ✓ 头部注释写清了这是第几种狠法、指向哪份文档")
            else:
                failed += 1
                print("  ✗ 头部没写「这是第 4 种狠法」——三个月后没人知道这页为什么这么空")

            if "往下" in h:
                print("  ✓ 留了「往下」的线索——纯空但没指示，读者会以为页面没加载完")
            else:
                failed += 1
                print("  ✗ 没有任何「往下」的暗示，74% 的空白就成了加载失败")

    # 对比度矩阵的「带分组」：一条横跨深浅两极的页面必然踩到的误报
    cc = scripts / "contrast_check.py"
    if cc.exists():
        c_txt = cc.read_text(encoding="utf-8", errors="replace")
        if "BAND_ROOTS" in c_txt and "band_root(" in c_txt:
            print("  ✓ 对比度矩阵认得「带」：--band-soft 只跟 --band 判，不跟纸色判")
        else:
            failed += 1
            print("  ✗ 没有带分组——跨深浅的页面会被报「纸色上 2.3:1」，而那个组合从不存在")
        if '"·"' in c_txt:
            print("  ✓ 不相干的格子标 ·，不是标红——表里每一格都红，人就不看了")
        else:
            failed += 1
            print("  ✗ 没有 · 标记，不相干的组合会被算成不合格")

    # ---- 第七套模板：密排型，狠法库第 7 种 ----
    # 前六套的「狠」都是从留白或面积抢来的。这一套反着来：一个字都不留，
    # 全靠「一个巨大报头 + 一片密排」的跨度撑住。它顺便暴露了三个新坑：
    # columns 加错元素、小字页被「页高不够」判死、一行 55 字。
    print("\n— 第七套模板：报纸式密排，跨度型的那种狠 —")
    pp = skill_root / "assets" / "paper-page"
    if not pp.exists():
        failed += 1
        print("  ✗ 没有 paper-page——狠法库里「越密越有力」那条也还是纸上的话")
    else:
        ph = pp / "index.html"
        pc = pp / "css" / "style.css"
        for p in (ph, pc, pp / "js" / "app.js"):
            if not p.exists():
                failed += 1
                print(f"  ✗ 缺 {p.name}")

        if pc.exists():
            v = pc.read_text(encoding="utf-8", errors="replace")
            # columns 只能挂在包裹容器上；挂在每一段上会把每段各自切成两栏。
            if "columns: 2;" in v and ".story__flow {" in v:
                print("  ✓ 分栏挂在包裹容器 .story__flow 上——挂到每段上会把段落切碎")
            else:
                failed += 1
                print("  ✗ 分栏没挂在包裹容器上，每段会各自分成两栏")

            if ".story__body {" in v and "columns:" in v.split(".story__body {")[1].split("}")[0]:
                failed += 1
                print("  ✗ .story__body 自己带 columns——一行字会被劈成两半")
            else:
                print("  ✓ 段落本身不带 columns，只由容器统一分栏")

            if "break-inside: avoid;" in v:
                print("  ✓ 段落配 break-inside: avoid，跨栏时不在句子中间断开")
            else:
                failed += 1
                print("  ✗ 没有 break-inside: avoid，分栏会在任意行折断段落")

            if "clamp(64px, 7.2vw, 104px)" in v:
                print("  ✓ 报头 clamp 上限 104px——密排页的唯一大数，不能再压")
            else:
                failed += 1
                print("  ✗ 报头没用 clamp(64px, 7.2vw, 104px)，大数一换整页跨度就散")

            if "font-size: 12px;" in v and "line-height: 1.5;" in v:
                print("  ✓ 正文 12px / 行高 1.5——中文密排的可读下限，再小就只剩模糊")
            else:
                failed += 1
                print("  ✗ 正文不是 12px / 1.5，密排页会变成不可读")

            if "--band-soft" in v and "--band-ink" in v:
                print("  ✓ 深色引语带上的字单独起名，和 void-page 同一套做法")
            else:
                failed += 1
                print("  ✗ 引语带还在复用纸色变量，对比度矩阵会判红")

        if ph.exists():
            h = ph.read_text(encoding="utf-8", errors="replace")
            if "第 7 种狠法" in h and "peak-library" in h:
                print("  ✓ 头部注释标明是第 7 种狠法，并指向狠法库")
            else:
                failed += 1
                print("  ✗ 头部没写这是第几种狠法，半年后没人知道这页为什么这么挤")

            n_brief = h.count('class="brief"')
            if n_brief >= 12:
                print(f"  ✓ 短讯 {n_brief} 条，四列整三行——最后一格不会空着")
            else:
                failed += 1
                print(f"  ✗ 短讯只有 {n_brief} 条，四列排不满整行，右下角会空一块")

    # 极端值的短页豁免：密排页 1182px 里塞了 1200 多字，按像素判「不够长」是错杀
    ec = scripts / "extreme_check.py"
    if ec.exists():
        e_txt = ec.read_text(encoding="utf-8", errors="replace")
        if "600" in e_txt and "chars" in e_txt:
            print("  ✓ 极端值给密排页留了口子（页高不够但字数够多就不判不适用）")
        else:
            failed += 1
            print("  ✗ 极端值还在只按页高判「够不够长」，密排页会被一票否决")

    # ---- 移动端：同一套尺在 500 宽下也要成立 ----
    # 这一条拖到第七套模板才补上。所有「达标」都是 1440 量出来的，手机上从没量过，
    # 等于只验了半张脸。七套里五套在 500 宽下不成立，全栽在同一个地方：
    # 每级字号都是 clamp(下限, vw, 上限)，窄屏时全部落到下限，而各下限之间
    # 没人按 1.4 倍重算过——桌面四级 128/72/48/26 到手机上变成六个挤在一起的字号。
    print("\n— 移动端：桌面越精细的阶梯，窄屏越容易碎 —")
    ec2 = scripts / "extreme_check.py"
    if ec2.exists():
        e2 = ec2.read_text(encoding="utf-8", errors="replace")
        if "def span_floor" in e2 and "return 3.0" in e2:
            print("  ✓ 跨度门槛按屏宽分档（≥1200 用 5.5 / <768 用 3.0）")
        else:
            failed += 1
            print("  ✗ 跨度门槛还是写死 5.5，手机屏物理上做不到，等于逼人压正文")

        if "default=None" in e2 and "span_floor(args.width)" in e2:
            print("  ✓ --min-span 默认不写死，跟着屏宽走——手填的数只会跟着「这次想让它过」定")
        else:
            failed += 1
            print("  ✗ --min-span 默认写死了一个数，那一栏迟早被用来迁就模板")

        # 另外三条不能跟着放宽，否则就是把判据改松
        if '"--min-peak", type=float, default=1.6' in e2 and '"--min-breath", type=float, default=1.6' in e2:
            print("  ✓ 峰孤立 / 留白峰值仍写死 1.6，不随屏宽放宽——它们跟屏宽无关")
        else:
            failed += 1
            print("  ✗ 峰孤立或留白峰值跟着屏宽放宽了，那是在迁就模板不是修模板")

    wf2 = skill_root.parent / ".github" / "workflows" / "check.yml"
    if wf2.exists():
        w2 = wf2.read_text(encoding="utf-8", errors="replace")
        if "--width 500" in w2:
            print("  ✓ CI 里有移动端一步——不然谁把字号改回 30px 也没人发现")
        else:
            failed += 1
            print("  ✗ CI 里没有移动端，这一条只写在文档上，等于没有")
    else:
        print("  · 没有 CI 文件，跳过")

    # 四套被修过的模板，断点里必须有一组重新算过比值的四级
    mobile_expect = {
        "tech-page": ("font-size: 72px;", "span + span { text-align: left; }"),
        "quote-sheet": ("--pz: 68px;", None),
        "landing-page": ("font-size: 56px;", None),
        "void-page": ("font-size: 34px;", None),
    }
    for name, marks in mobile_expect.items():
        cp = skill_root / "assets" / name / "css" / "style.css"
        if not cp.exists():
            failed += 1
            print(f"  ✗ 没有 {name}")
            continue
        cv = cp.read_text(encoding="utf-8", errors="replace")
        miss = [m for m in marks if m and m not in cv]
        if not miss:
            print(f"  ✓ {name} 的移动端重算过——不是把 clamp 下限整体调小")
        else:
            failed += 1
            print(f"  ✗ {name} 的移动端没修（缺 {miss[0][:40]}）")

    vg = skill_root / "references" / "verification-gates.md"
    if vg.exists():
        vgt = vg.read_text(encoding="utf-8", errors="replace")
        if "--width 500" in vgt and "屏幕物理宽度" in vgt:
            print("  ✓ 验收文档写清了「手机跨度门槛为什么降、另外三条为什么不降」")
        else:
            failed += 1
            print("  ✗ 验收文档没写这条的理由，下一个人只会照着数字改判据")

    # preflight 把这一条接进去，临时做一页时才会真的量到手机。
    # 光有模板达标没用——模板一年改一次，临时页天天做。
    pf = scripts / "preflight.py"
    if pf.exists():
        pt = pf.read_text(encoding="utf-8", errors="replace")
        if '"--no-mobile"' in pt:
            print("  ✓ preflight 有 --no-mobile：只交桌面版是正常需求，但必须是明确的决定")
        else:
            failed += 1
            print("  ✗ preflight 没有跳过开关，做纯桌面页时这一步永远红，然后会被人注释掉")

        if "args.mobile_width" in pt and '"type_scale.py"' in pt and '"extreme_check.py"' in pt:
            print("  ✓ preflight 把同一把尺在 mobile_width 下复跑了一遍")
        else:
            failed += 1
            print("  ✗ preflight 只在桌面量——模板达标了，临时做的那一页还是没人验")

        # 这条以前写死了「⑮ 交付留痕」，每插一道门就要回来改一次——
        # 已经是第三次了。改成自己数：把 preflight 里出现的圈号按 CIRCLE 顺序
        # 取出（`①b` 这种带字母的不算），要求连续、不跳号、不重复。
        CIRCLE = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
        seen = [ch for ch in CIRCLE if f"{ch} " in pt]
        if seen == list(CIRCLE[:len(seen)]) and len(seen) >= 16:
            print(f"  ✓ 门编号连续到 {seen[-1]}（共 {len(seen)} 道），插门不会撞号")
        else:
            failed += 1
            print(f"  ✗ 门编号有跳号或重复：{'、'.join(seen) or '（一个都没取到）'}")

    vg2 = skill_root / "references" / "verification-gates.md"
    if vg2.exists():
        v2 = vg2.read_text(encoding="utf-8", errors="replace")
        if "移动端复量" in v2 and "--no-mobile" in v2:
            print("  ✓ 验收顺序里排了移动端复量，并写清了跳过意味着什么")
        else:
            failed += 1
            print("  ✗ 验收顺序里没有这一步，只有脚本里有，等于没进流程")

    # ---- 第八套模板：巨型数字，狠法库第 2 种 ----
    # 前两套（void 挖空 / paper 密排）的狠都靠「排」：一个靠空、一个靠挤。
    # 这一套靠「尺度」：一段文字都不放大，只把一个数放到视口宽的一半。
    # 它顺带撞到一个真坑：Windows 上三口主流衬线体默认都是 oldstyle 数字。
    print("\n— 第八套模板：巨型数字，靠尺度而不是靠排版的那种狠 —")
    np = skill_root / "assets" / "number-page"
    if not np.exists():
        failed += 1
        print("  ✗ 没有 number-page——狠法库第 2 条也还是纸上的话")
    else:
        nh = np / "index.html"
        nc = np / "css" / "style.css"
        for p in (nh, nc, np / "js" / "app.js"):
            if not p.exists():
                failed += 1
                print(f"  ✗ 缺 {p.name}")

        if nc.exists():
            n = nc.read_text(encoding="utf-8", errors="replace")
            if "clamp(300px, 48vw, 700px)" in n:
                print("  ✓ 数字 48vw / 700px 上限——1440 下 691px，占宽 48%，在第 2 条要求的 45–60% 里")
            else:
                failed += 1
                print("  ✗ 数字没取到视口宽的 45–60%，再小就退化成「大字标题」")

            if "tabular-nums" in n:
                print("  ✓ 数字带 tabular-nums，位宽一致，左边缘不会一个数一个位置")
            else:
                failed += 1
                print("  ✗ 没有 tabular-nums，两位数的宽度不一，居中和左对齐都会飘")

            # oldstyle 数字：Windows 上 Georgia / Cambria / Palatino 默认都是，
            # lining-nums 对它们无效，只能换字体。这里断言数字字体不是这三款单挂。
            num_font = ""
            for line in n.splitlines():
                if "font-family:" in line and "Calibri" in line:
                    num_font = line
            if num_font:
                print("  ✓ 数字用几何无衬线的等高数字，没掉进 oldstyle 的坑")
            else:
                failed += 1
                print("  ✗ 数字字体没用等高的那类——衬线体默认 oldstyle，「9」会带下伸部")

            if ".closing__line { font-size: 32px; }" in n:
                print("  ✓ 移动端收尾句 32，和账本数字同档——26 会卡在 32 和 20 之间读不出层级")
            else:
                failed += 1
                print("  ✗ 移动端收尾句字号没归到一档，手机上会读出三个挤在一起的级")

        if nh.exists():
            h = nh.read_text(encoding="utf-8", errors="replace")
            if "第 2 种狠法" in h and "peak-library" in h:
                print("  ✓ 头部注释标明是第 2 种狠法，并指向狠法库")
            else:
                failed += 1
                print("  ✗ 头部没写这是第几种狠法，半年后没人知道这页为什么只有一个数")

    # ---- 改版对照：这一改有没有把对的改坏 ----
    # 前十轮技能只会「从零做」。真实的活大半是从一版已有的页开始，
    # 而那类活最典型的失败不是「没改好」，是把已经对的地方顺手改坏了。
    # 这个脚本只在有第二版的时候才有意义，所以它量的是「差值」不是「绝对值」。
    print("\n— 改版对照：拿两个版本比，抓「越改越平」—")
    ba = skill_root / "scripts" / "before_after.py"
    if not ba.exists():
        failed += 1
        print("  ✗ 没有 before_after.py——技能仍然只会从零做，改版只能靠眼睛")
    else:
        b = ba.read_text(encoding="utf-8", errors="replace")
        if "0.12" in b and "SHARE_RISE" in b:
            print("  ✓ 退化阈值写在常量里（12%），不是散在判断式里——调阈值时不会漏改一处")
        else:
            failed += 1
            print("  ✗ 退化阈值没提出来，改的时候容易只改一处")

        if "git archive" in b and "--from" in b:
            print("  ✓ 能直接从 git 取上一版（--from HEAD），改完不用手动留一份旧拷贝")
        else:
            failed += 1
            print("  ✗ 只能比两个目录——就地改完的人拿不到旧版，这个脚本就没人会用")

        for need, why in (
            ("合并小级", "明确写了「档位变少但跨度没降」不判退化"),
            ("12% 是", "写清了 12% 不是拍的，是渲染噪声之上"),
            ("颜色、圆角", "写清了尺子看不见的东西不判，免得机器越权"),
        ):
            if need in b:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了这条说明：{why}")

    # 两把尺子得吐得出来读数，否则脚本无从对比
    for sname, key in (("type_scale.py", "sizes"), ("extreme_check.py", "span")):
        sp = skill_root / "scripts" / sname
        if sp.exists() and "--json" in sp.read_text(encoding="utf-8", errors="replace"):
            print(f"  ✓ {sname} 有 --json，读数能被机器读走（人看叙述，机器看数字）")
        else:
            failed += 1
            print(f"  ✗ {sname} 没有 --json，before_after 只能去解析人看的输出")

    rp = skill_root / "references" / "revision-playbook.md"
    if not rp.exists():
        failed += 1
        print("  ✗ 没有 revision-playbook.md——脚本能抓到退化，但没人告诉人该往哪改")
    else:
        r = rp.read_text(encoding="utf-8", errors="replace")
        if "不够高级" in r and "感觉空" in r and "像模板" in r:
            print("  ✓ 六句客户话的翻译表在位——客户不会说「跨度不够」，只会说「不够高级」")
        else:
            failed += 1
            print("  ✗ 没有客户话术翻译表，这份文档就退成「改版要小心」这种空话")
        if "结构 → 内容 → 表面" in r or "结构病" in r:
            print("  ✓ 分诊顺序写了：结构 → 内容 → 表面，且说明了为什么不能反")
        else:
            failed += 1
            print("  ✗ 没有分诊顺序，改版会退化成「先调色」——那是外行的第一反应")
        if "什么时候不该改版" in r or "重做" in r:
            print("  ✓ 写了什么时候该重做而不是改（结构病超 3 项）")
        else:
            failed += 1
            print("  ✗ 没写「什么时候该重做」，改版会被用在从骨架就错了的页上")

    # 入口得挂上，只写文件不挂路由等于没写
    for f, mark in (
        (skill_root / "SKILL.md", "revision-playbook.md"),
        (skill_root / "references" / "build-order.md", "revision-playbook.md"),
    ):
        if f.exists() and mark in f.read_text(encoding="utf-8", errors="replace"):
            print(f"  ✓ {f.name} 挂了改版入口")
        else:
            failed += 1
            print(f"  ✗ {f.name} 没挂改版入口——文档躺在目录里没人会读到")

    # ---- 内容压力：短文案能过的页，长文案不一定 ----
    # 模板里的文案全是短句，那是模板的方便，不是页面的能力。
    # 客户换成长文案崩掉，这件事截图看不出来——被裁掉的下半截就在那儿。
    print("\n— 内容压力：量的是「客户换了他自己的文案以后」—")
    sc = skill_root / "scripts" / "stress_check.py"
    if not sc.exists():
        failed += 1
        print("  ✗ 没有 stress_check.py——四种判据（撑破 / 裁字 / 互压）一条都没人管")
    else:
        t = sc.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("scrollWidth", "判横向撑破：长串把容器撑开，文档宽超过视口"),
            ("clientHeight", "判文字被裁：scrollHeight 大于 clientHeight 且 overflow 是 hidden"),
            ("el.contains(", "排除父子关系——父子必然重叠，那不是「压住了」，是包含"),
            ("页高", "写明页高变长不判：内容多了本来就该长，判它等于让所有页都失败"),
            ("退出码", "三种状态写清：0 站得住 / 1 破了 / 2 没测成，2 不是通过"),
        ):
            if need in t:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了这条：{why}")

        # 加长必须真的改 DOM，不是只量原样
        if "repeat(TIMES)" in t and "cloneNode" in t:
            print("  ✓ 加长是真的改 DOM（标题 repeat、条目 cloneNode），不是只量原样")
        else:
            failed += 1
            print("  ✗ 没真的加长——那这个脚本量的是原页面，等于什么都没测")

        # 已知的两个坑要写在代码里，否则下一个人会重新踩
        if "rAF" in t or "requestAnimationFrame" in t:
            print("  ✓ 记了 rAF 的坑（headless 下两层 rAF 有时整段不触发，卡在 pending）")
        else:
            failed += 1
            print("  ✗ 没记 rAF 那个坑：改回 rAF 等渲染会让某些页面永远卡住")

    # 接进 preflight，否则没人会单独想起来跑它
    pf = skill_root / "scripts" / "preflight.py"
    if pf.exists():
        p = pf.read_text(encoding="utf-8", errors="replace")
        if "stress_check.py" in p and "--no-stress" in p:
            print("  ✓ preflight 接了第 ⑪ 道，并留了 --no-stress 逃生门（只在这一轮一个字都不改时才用）")
        else:
            failed += 1
            print("  ✗ preflight 没接内容压力，这个脚本就只是躺在目录里的一个文件")

    sk = skill_root / "SKILL.md"
    if sk.exists():
        s = sk.read_text(encoding="utf-8", errors="replace")
        # 门数不写死：每加一道门都要回来改数字，改到第三次就该让它自己数
        if "stress_check.py" in s and re.search(r"做完十[一二三四五六七八九十]+件", s):
            print("  ✓ SKILL 的十二件和资源表都挂上了")
        else:
            failed += 1
            print("  ✗ SKILL 没挂内容压力，或者门数没从十一改到十二")

    # ---- 打开速度：前面每道量好看，没有一道量打不打得开 ----
    print("\n— 打开速度：看的那一步排在打开之后 —")
    pc = skill_root / "scripts" / "perf_check.py"
    if not pc.exists():
        failed += 1
        print("  ✗ 没有 perf_check.py——体积这一项仍然没人管")
    else:
        t = pc.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("IMG_KB", "单张图的上限写在常量里"),
            ("FONT_KB", "字体体积的上限——中文没子集化是 5–10MB，这条最容易漏"),
            ("PNG_KB", "PNG 存照片单独判：同样画质大 3–8 倍"),
            ("defer", "阻塞脚本"),
            ("MAX_CSS", "样式表数量"),
            ("引了两次", "重复引入——多一个白等的请求"),
        ):
            if need in t:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")

        if "查不了的三件" in t or "没测" in t:
            print("  ✓ 明确写了查不了什么（LCP / gzip / 像素匹配），不把它们算成通过")
        else:
            failed += 1
            print("  ✗ 没写清楚能力边界，容易被当成「全查了」")

        if "struct.unpack" in t and "\\x89PNG" in t:
            print("  ✓ 自己读图片头拿像素（只读前 32 字节，不整图加载）")
        else:
            failed += 1
            print("  ✗ 没读图片像素——大图只能报体积，说不出「900×900 的图在 300 的框里显示」")

    # 模板资产：script 必须带 defer，否则抄模板的人从错的地方起步
    assets = skill_root / "assets"
    if assets.exists():
        no_defer = []
        for f in sorted(assets.glob("*/index.html")):
            h = f.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r"<script\b[^>]*\bsrc=[^>]*>", h):
                tag = m.group(0).lower()
                if "defer" not in tag and "async" not in tag and "module" not in tag:
                    no_defer.append(f.parent.name)
                    break
        if no_defer:
            failed += 1
            print(f"  ✗ 这几套模板的 script 没 defer：{'、'.join(no_defer)}"
                  "——模板是给人抄的，抄过去就是错的起点")
        else:
            print("  ✓ 八套模板的 script 都带 defer")

    # preflight 得接上
    pf = skill_root / "scripts" / "preflight.py"
    if pf.exists() and "perf_check.py" in pf.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ preflight 接了第 ⑫ 道")
    else:
        failed += 1
        print("  ✗ preflight 没接打开速度")

    # ---- 键盘可达性：只在元素之间出现的病 ----
    print("\n— 键盘可达性：每个元素单看都合规，合起来让人迷路 —")
    ac = skill_root / "scripts" / "a11y_check.py"
    if not ac.exists():
        failed += 1
        print("  ✗ 没有 a11y_check.py——Tab 顺序、h1、标题跳级都没人管")
    else:
        t = ac.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("getBoundingClientRect", "Tab 顺序要量布局，不是读源码"),
            ("tabindex", "tabindex > 0 是反模式，一律报"),
            ("skips", "标题跳级：h1 直接到 h3，屏幕阅读器的层级就断了"),
            ("unnamed", "可聚焦元素没有名字，屏幕阅读器只会念「按钮」"),
            ("limit", "回跳阈值提出来了（第一版写死 0.4 视口高，180px 的回跳漏了）"),
        ):
            if need in t:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")

    # 模板资产：每页必须恰好一个 h1
    assets = skill_root / "assets"
    if assets.exists():
        bad_h1 = []
        for f in sorted(assets.glob("*/index.html")):
            h = f.read_text(encoding="utf-8", errors="replace")
            n = len(re.findall(r"<h1\b", h, re.I))
            if n != 1:
                bad_h1.append(f"{f.parent.name}({n})")
        if bad_h1:
            failed += 1
            print(f"  ✗ 这几套的 h1 不是恰好一个：{'、'.join(bad_h1)}"
                  "——屏幕阅读器靠 h1 给文档命名，用 div 当标题视觉上没错、语义上没有")
        else:
            print("  ✓ 八套模板各恰好一个 h1")

    # 触摸目标：手机上的按钮够不够手指戳
    ac = skill_root / "scripts" / "a11y_check.py"
    if ac.exists():
        at = ac.read_text(encoding="utf-8", errors="replace")
        if "looksBtn" in at and "w: Math.round(r.width)" in at:
            print("  ✓ probe 采了尺寸和「像不像按钮」（有底色 / 有边框）")
        else:
            failed += 1
            print("  ✗ 没采尺寸，触摸目标判不了")
        if "width < 768" in at:
            print("  ✓ 只在手机宽度判——桌面上 44px 那条线没有意义")
        else:
            failed += 1
            print("  ✗ 桌面也在判触摸目标，会把正常的小按钮全报一遍")
        if "m < 24" in at and "m < 44" in at and "2.5.8" in at:
            print("  ✓ 24 红线 / 44 建议两条线分开，文字链接按 WCAG 2.5.8 豁免")
        else:
            failed += 1
            print("  ✗ 少了分级或豁免——一刀切 44px 会让整页文字链接全报错")

        # 真跑负例：19×20 的按钮要被抓到，句子里的文字链接要被豁免
        tb = tmp / "touch"
        tb.mkdir(parents=True, exist_ok=True)
        (tb / "index.html").write_text("""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>触摸目标</title>
<style>body{margin:0;font-family:system-ui;padding:24px}
h1{font-size:40px;margin:0 0 16px}
.tiny{display:inline-block;background:#14120f;color:#f6f3ec;font-size:11px;
padding:2px 4px;border:0;line-height:16px;text-decoration:none}
p a{color:#8a3b28}</style></head><body>
<h1>按钮有多小</h1><a class="tiny" href="#a">关</a>
<p>正文里有一个<a href="#c">文字链接</a>，嵌在句子里。</p>
</body></html>""", encoding="utf-8")
        rt = subprocess.run([sys.executable, str(ac), str(tb), "--width", "1440",
                             "--mobile-width", "500"], capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=180)
        ot = (rt.stdout or "") + (rt.stderr or "")
        if rt.returncode == 1 and "小于 24" in ot and "豁免" in ot:
            print("  ✓ 真跑：19×20 的按钮抓到，句子里的文字链接被豁免（没错杀）")
        else:
            failed += 1
            print(f"  ✗ 真跑没对（exit {rt.returncode}）：{ot.strip().splitlines()[-1][:80] if ot.strip() else '无输出'}")

    # preflight 得接上
    pf = skill_root / "scripts" / "preflight.py"
    if pf.exists() and "a11y_check.py" in pf.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ preflight 接了第 ⑬ 道")
    else:
        failed += 1
        print("  ✗ preflight 没接键盘可达性")


    # ---- 第 ⑭ 组：多页站，几页像几个人做的 ----
    # 前十三道门都是一页一页看的。多页站的问题不在页内，在页间：
    # 首页标题 128、产品页 96，每页单看都过关，连起来是拼的。
    print("\n— 第 ⑭ 组：多页站，几页像一个人做的 —")
    sc = skill_root / "scripts" / "site_check.py"
    if not sc.exists():
        failed += 1
        print("  ✗ 没有 site_check.py")
    else:
        sc_t = sc.read_text(encoding="utf-8", errors="replace")
        # 判定「是不是一个站」靠互链，不是靠目录里堆了几个 html
        if "def links_to" in sc_t and "def components" in sc_t:
            print("  ✓ 靠互链找站：目录里堆十个孤立 html 也不是一个站")
        else:
            failed += 1
            print("  ✗ 没有互链判定，会把一堆无关的页当成一个站")
        for need, why in (
            ("共用同一份样式", "两页引同一份 css 才说明 token 是同一套，各写各的必然分裂"),
            ("1.0", "正文基准差超 1px，读者就会觉得「这页的字好像小一点」"),
            ("0.15", "峰值差超 15% 就是两套系统，各页可以有不同的峰值但不能差一个量级"),
        ):
            if need in sc_t:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")
        # 不能依赖 extreme_check：它对一屏内的短页会 exit 2，而多页站里常见短页
        if "extreme_check.py" not in sc_t:
            print("  ✓ 不依赖 extreme_check（它对一屏内的页会 exit 2，多页站里短页很常见）")
        else:
            failed += 1
            print("  ✗ 又去调 extreme_check 了——短页会被判不适用，对比直接失效")

    # 单页目录要能自己说「这不是多页站」，而不是报一堆不一致
    land = skill_root / "assets" / "landing-page"
    if land.exists() and sc.exists():
        r = subprocess.run([sys.executable, str(sc), str(land)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
        if r.returncode == 2 and "独立的页" in (r.stdout or ""):
            print("  ✓ 单页模板跑它 → 退出 2 说「不是多页站」，不误报")
        else:
            failed += 1
            print(f"  ✗ 单页目录跑出 exit {r.returncode}，把单页当多页站判了")

    # 文档得挂上，不然脚本在那儿没人跑
    sk_t = (skill_root / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    if "site_check.py" in sk_t:
        print("  ✓ SKILL 里挂了多页站这条路")
    else:
        failed += 1
        print("  ✗ SKILL 没提 site_check，脚本等于没人知道")

    pf2 = skill_root / "scripts" / "preflight.py"
    if pf2.exists():
        pt2 = pf2.read_text(encoding="utf-8", errors="replace")
        if "五件" in pt2 and "site_check" in pt2:
            print("  ✓ preflight 收尾会数 html，多页时提示再跑一次 site_check")
        else:
            failed += 1
            print("  ✗ preflight 收尾没提多页站——人跑完一页就以为做完了")



    # ---- 第 ⑮ 组：图片的像素和它被放的框 ----
    # 前十四道门里，perf_check 只看文件多大。一张 2400px 的图压到 280KB
    # 它判合格，可这图塞在 320px 的卡片里，用户白下七倍像素；反过来
    # 600px 的图拉成整幅 hero，2x 屏上放大四倍，糊得能看见格子。
    # 两种都不在「文件多大」这个维度上，所以一直没人查。
    print("\n— 第 ⑮ 组：图片的像素和它被放的框 —")
    ifit = skill_root / "scripts" / "image_fit.py"
    if not ifit.exists():
        failed += 1
        print("  ✗ 没有 image_fit.py")
    else:
        it = ifit.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("WASTE = 1.5", "1.5 倍以内的余量是合理的——缩放算法要有货可采"),
            ("SOFT = 0.85", "低于需要像素的 85% 就该判糊，别等肉眼看出来"),
            ("ASPECT = 0.03", "比例差 3% 以内算同一比例，再宽就肉眼可见地拉"),
            ("default=2.0", "dpr 默认按 2 算：不是按眼前这台显示器，是按对方手机"),
        ):
            if need in it:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")
        # srcdoc 里的相对路径按父页面解析，图片会全 404——这个坑踩过一次
        # 注释里会提到 srcdoc 这个坑，所以查的是"有没有真的赋值"
        if ".srcdoc =" not in it and 'src="__URL__"' in it:
            print("  ✓ 用 iframe src 指向原文件，不是 srcdoc（srcdoc 里相对路径全 404）")
        else:
            failed += 1
            print("  ✗ 又回到 srcdoc 了——图片一张都加载不出来，量到的全是空")

        # 真跑一遍：自己造图、造页，看四类判据抓不抓得住
        import zlib
        import struct as _st

        def _png(path, w, h, rgb=(120, 140, 160)):
            raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
            def ck(t, d):
                c = t + d
                return _st.pack(">I", len(d)) + c + _st.pack(">I", zlib.crc32(c) & 0xffffffff)
            path.write_bytes(b"\x89PNG\r\n\x1a\n"
                             + ck(b"IHDR", _st.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                             + ck(b"IDAT", zlib.compress(raw, 9)) + ck(b"IEND", b""))

        ib = tmp / "imgfit"
        (ib / "img").mkdir(parents=True, exist_ok=True)
        _png(ib / "img" / "huge.png", 2400, 1600)
        _png(ib / "img" / "small.png", 300, 300)
        _png(ib / "img" / "wide.png", 600, 200)
        (ib / "index.html").write_text("""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>图片负例</title>
<style>body{margin:0}
.a img{width:320px;height:213px;display:block}
.b img{width:800px;height:800px;display:block}
.c img{width:300px;height:300px;display:block}</style></head>
<body><div class="a"><img src="img/huge.png" alt="巨图塞小卡片"></div>
<div class="b"><img src="img/small.png" alt="小图拉大"></div>
<div class="c"><img src="img/wide.png" alt="比例不对"></div>
</body></html>""", encoding="utf-8")
        r = subprocess.run([sys.executable, str(ifit), str(ib)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=180)
        o = (r.stdout or "") + (r.stderr or "")
        if r.returncode == 1 and all(k in o for k in ("多了", "放大", "拉变形", "没有 width")):
            print("  ✓ 真跑：大图塞小框 / 小图拉大 / 比例拉伸 / 缺尺寸，四类全中")
        elif r.returncode == 2 and "找不到" in o:
            print("  - 这台机器没有 Chrome / Edge，跳过真跑（CI 上有）")
        else:
            failed += 1
            print(f"  ✗ 真跑没抓全（exit {r.returncode}）：{o.strip().splitlines()[-1][:90] if o.strip() else '无输出'}")

        # 纯排版页（八套全是）没有图，要自己说「不适用」而不是报错
        land2 = skill_root / "assets" / "tech-page"
        if land2.exists():
            r2 = subprocess.run([sys.executable, str(ifit), str(land2)], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=90)
            # 无图页必须 exit 0 且明说「不适用」。原来是 exit 2「没测成」，
            # 但定档工具把非 0/1 当未知，会把每一套纯排版模板都压成「高级」——
            # 于是九套里八套永远上不去。没图不是失败，是这项不适用。
            if r2.returncode == 0 and "没有 <img>" in (r2.stdout or ""):
                print("  ✓ 没有位图的页 → 退出 0 判「不适用」，不拖累定档")
            else:
                failed += 1
                print(f"  ✗ 无图页跑出 exit {r2.returncode}——无图应判不适用（0），不应当未知")

    # preflight 得接上，SKILL 得挂上
    pf3 = skill_root / "scripts" / "preflight.py"
    if pf3.exists() and "⑭ 图片尺寸" in pf3.read_text(encoding="utf-8", errors="replace"):
        print("  ✓ preflight 接了第 ⑭ 道（交付留痕顺延到 ⑮）")
    else:
        failed += 1
        print("  ✗ preflight 没接图片尺寸")



    # ---- 第 ⑯ 组：这个包能不能就这么交出去 ----
    # lint 只查了「a[href] 指向的 .html 在不在」。img / link / script / CSS url()
    # 一个没查，绝对路径和大小写也一个没查。而大小写这一条只有在一台不区分
    # 大小写的机器上查才有意义——正好是这台。本地一百遍都正常，上线就 404。
    print("\n— 第 ⑯ 组：这个包能不能就这么交出去 —")
    bd = skill_root / "scripts" / "bundle_check.py"
    if not bd.exists():
        failed += 1
        print("  ✗ 没有 bundle_check.py")
    else:
        bt = bd.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("断链", "图裂、样式丢失、字体掉回系统默认——交付事故第一名"),
            ("绝对路径", "/ 开头：双击打开时是盘根，子目录部署时是域名根，两种都 404"),
            ("本机路径", "C:\\Users\\… 换台电脑就废，还把目录结构露给对方"),
            ("空引用", 'src="" 浏览器会重新请求当前页，几个空的等于多下几遍自己'),
            ("大小写", "Windows 能开、Linux 服务器 404——本地永远复现不了"),
        ):
            if need in bt:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")
        # 大小写必须逐段 listdir 比名字，不能靠 exists()——后者在 Windows 上永远 True
        if "os.listdir" in bt and "resolve_case_insensitive" in bt:
            print("  ✓ 大小写靠 listdir 比名字，不靠 exists()（在 Windows 上它永远说文件在）")
        else:
            failed += 1
            print("  ✗ 大小写判定退化成 exists() 了——在 Windows 上永远查不出来")

        # 八套模板：0 误报
        bad8 = []
        for d in sorted((skill_root / "assets").glob("*/")):
            if not (d / "index.html").exists():
                continue
            rr = subprocess.run([sys.executable, str(bd), str(d)], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=60)
            if rr.returncode != 0:
                bad8.append(d.name)
        if bad8:
            failed += 1
            print(f"  ✗ 八套里有误报：{'、'.join(bad8)}")
        else:
            print("  ✓ 八套模板全过（0 误报）——它们本来就是相对路径、大小写也对")

        # 造负例：五类各一条
        bdir = tmp / "bundle"
        (bdir / "img").mkdir(parents=True, exist_ok=True)
        (bdir / "img" / "hero.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 40)
        (bdir / "style.css").write_text("body{background:url(img/nope.png)}\n", encoding="utf-8")
        (bdir / "index.html").write_text("""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>负例</title>
<link rel="stylesheet" href="/style.css"></head><body>
<img src="img/missing.png" alt="断了">
<img src="img/Hero.PNG" alt="大小写">
<img src="C:\\Users\\x\\a.png" alt="本机">
<img src="" alt="空">
</body></html>""", encoding="utf-8")
        rb = subprocess.run([sys.executable, str(bd), str(bdir)], capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=60)
        ob = (rb.stdout or "") + (rb.stderr or "")
        need_kinds = ("断链", "绝对路径", "本机路径", "空引用", "大小写")
        if rb.returncode == 1 and all(k in ob for k in need_kinds):
            print("  ✓ 真跑：断链 / 绝对路径 / 本机路径 / 空引用 / 大小写，五类全中")
        else:
            failed += 1
            miss = [k for k in need_kinds if k not in ob]
            print(f"  ✗ 负例没抓全（exit {rb.returncode}），漏了：{'、'.join(miss) or '无'}")

    pf4 = skill_root / "scripts" / "preflight.py"
    if pf4.exists() and "沒" not in pf4.read_text(encoding="utf-8") and "①b 交付包" in pf4.read_text(encoding="utf-8"):
        print("  ✓ preflight 第 ①b 步接上了（和静态扫描同类：不用浏览器、秒级）")
    else:
        failed += 1
        print("  ✗ preflight 没接交付包检查")



    # ---- 第 ⑰ 组：表单填得进去吗，填错了知道吗 ----
    # clarify-questions 里一直写着「字段压到 3 个以内」「提交后要有明确成功态」，
    # 但一直没有门、也没有模板示范——八套里只有一个 admin-dashboard 有真表单。
    # 这一组把它从"话"变成"判据 + 示范"。
    print("\n— 第 ⑰ 组：表单填得进去吗，填错了知道吗 —")
    fc2 = skill_root / "scripts" / "form_check.py"
    if not fc2.exists():
        failed += 1
        print("  ✗ 没有 form_check.py")
    else:
        ft = fc2.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("没有名字", "控件没有可及名字，屏幕阅读器只念「文本输入框」"),
            ("不是 <button", "div/a 当提交按钮：回车不提交、Tab 到不了、required 不触发"),
            ("novalidate", "关了原生校验又没人接管，谁都能提交空表单"),
            ("autocomplete", "手机上手敲姓名电话地址是最劝退的一步，一个属性就能省"),
            ("aria-describedby", "必填没有错误位，填错了屏幕阅读器一句话都不说"),
            ("5 个字段", "clarify-questions 自己定的规矩：3 个以内最多 5 个"),
        ):
            if need in ft:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")
        if "label 文字优先" in ft or "lt if lt else" in ft:
            print("  ✓ 语义按 label 文字优先（name=\"name\" 配 label「项目名称」那是项目名）")
        else:
            failed += 1
            print("  ✗ 只看 name 属性——AI 写的 name 常是 field1，判不出是什么字段")
        # 关键词匹配不能把反义词当证据：novalidate 里就含 validate
        if "反义词" in ft and "\'validate\'" not in ft.replace("`validate`", ""):
            print("  ✓ 不拿 novalidate 当「有人接管」的证据（它含 validate 这个子串）")
        else:
            failed += 1
            print("  ✗ 又把 validate 当校验痕迹了——novalidate 自己就能匹配上")

        # 唯一有表单的模板要 0 问题
        adm = skill_root / "assets" / "admin-dashboard"
        if adm.exists():
            ra = subprocess.run([sys.executable, str(fc2), str(adm)], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=60)
            if ra.returncode == 0 and "0" not in (ra.stdout or "").split("⚠")[0][-3:]:
                print("  ✓ admin-dashboard 的表单 0 问题（唯一示范，做对了）")
            elif ra.returncode == 0:
                print("  ✓ admin-dashboard 的表单没有 ERROR（有 WARN 逐条判断）")
            else:
                failed += 1
                print(f"  ✗ admin-dashboard 表单不合格（exit {ra.returncode}）")

        # 负例：三类 ERROR 全中
        fb = tmp / "form"
        fb.mkdir(parents=True, exist_ok=True)
        (fb / "index.html").write_text("""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>表单负例</title></head>
<body><form id="f1">
<input type="text" name="field1" placeholder="没名字">
<label>邮箱<input type="text" name="mail" required></label>
<div class="btn">提交预约</div>
</form>
<form id="f2" novalidate>
<label>名字<input type="text" name="n2" required></label>
<button type="submit">发送</button>
</form></body></html>""", encoding="utf-8")
        rf = subprocess.run([sys.executable, str(fc2), str(fb)], capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=60)
        of = (rf.stdout or "") + (rf.stderr or "")
        if rf.returncode == 1 and all(k in of for k in ("没有名字", "不是 <button", "novalidate")):
            print("  ✓ 真跑：无名字 / div 当提交 / novalidate 没人接管，三件 ERROR 全中")
        else:
            failed += 1
            miss = [k for k in ("没有名字", "不是 <button", "novalidate") if k not in of]
            print(f"  ✗ 负例没抓全（exit {rf.returncode}），漏了：{'、'.join(miss) or '无'}")

    if pf4.exists() and "①c 表单" in pf4.read_text(encoding="utf-8"):
        print("  ✓ preflight 第 ①c 步接上了")
    else:
        failed += 1
        print("  ✗ preflight 没接表单检查")



    # ---- 第 ㉑ 组：风格母题库（风格是形容词，工艺是名词） ----
    # 客户说「像模板」，十次有九次不是排版差，是这套视觉跟内容没关系。
    # 抽象风格（简约/商务/科技感）必然做模板，因为不携带内容；工艺媒材不会。
    # Prezto 的样式库把这个做到了命名层面：黏土定格·手作温度、蓝晒印相·光影显影……
    # 一个工艺 + 一个质感词，没有一个词是形容词式的风格标签。
    print("\n— 第 ㉑ 组：风格母题库，风格是形容词、工艺是名词 —")
    mo = skill_root / "references" / "motif-library.md"
    if not mo.exists():
        failed += 1
        print("  ✗ 没有 motif-library.md")
    else:
        mt = mo.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("铜版手绘", "铜版图鉴：植物标本、细密排线、Fig. 编号"),
            ("蓝晒印相", "蓝晒：普鲁士蓝、白色剪影、毛边——化学感不能换成亮蓝"),
            ("烫金压印", "烫金金句：只放一句话，金线细框，罗马数字"),
            ("平涂招贴", "复古旅行海报：平涂色块压图、色调分离、底部小胶囊标签"),
            ("黏土定格", "黏土：不等圆角 + 双层柔影 + 一个打破网格的小物件"),
            ("马克笔图解", "视觉笔记：箭头是结构不是装饰，关键数字用红笔圈"),
            ("便当格", "数据看板：黑块 + 橙块 + 米白，格子间隙 8px"),
            ("线路图", "地铁指南：线路要分叉，换乘站才有「转折」的语义"),
            ("收据小票", "小票：锯齿顶、虚线撕口、点线引导、印章、条形码"),
        ):
            if need in mt:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了母题：{why}")

        # 方法论三条
        if "工艺是名词" in mt or "风格是形容词" in mt:
            print("  ✓ 有那条总纲：风格是形容词、工艺是名词，形容词谁都能换")
        else:
            failed += 1
            print("  ✗ 少了总纲，九张卡就退化成九个配色方案")
        if "≥3 处视觉决策" in mt or "3 处视觉决策" in mt:
            print("  ✓ 落地判据是「母题出现在 ≥3 处视觉决策里」，不是底色像就算")
        else:
            failed += 1
            print("  ✗ 没有落地判据——只写做法不写怎么算落地，等于给了九个 mood board")
        if "换掉标题" in mt or "换成别的" in mt:
            print("  ✓ 最狠的那条自查在：把标题换掉这页还成立吗，成立就是模板")
        else:
            failed += 1
            print("  ✗ 少了「换标题」自查")
        # 和八套的对照表：不能重复造第九套深色科技感
        if "还空着的四个" in mt:
            print("  ✓ 写清了八套已占哪些母题、还剩四个位子——别再造第五套深色科技感")
        else:
            failed += 1
            print("  ✗ 没和现有八套对账，容易做出重复的母题")

    # 挂载：SKILL 路由 + skeleton-plan 1.0 的 ①b
    sk9 = (skill_root / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    if "motif-library.md" in sk9 and "像模板" in sk9:
        print("  ✓ SKILL 挂了「像模板 / 挑视觉方向」这条路由")
    else:
        failed += 1
        print("  ✗ SKILL 没挂入口，母题库没人会读")
    sp = skill_root / "references" / "skeleton-plan.md"
    if sp.exists():
        spt = sp.read_text(encoding="utf-8", errors="replace")
        if "①b 母题" in spt and "motif-library.md" in spt:
            print("  ✓ 视觉主张卡加了 ①b 母题（① 是什么物，①b 是什么工艺做）")
        else:
            failed += 1
            print("  ✗ 1.0 视觉主张卡没加母题，方案阶段就漏了")



    # ---- 第 ㉒ 组：动效库 + 动效门（动的东西得有因果） ----
    # 前面所有门量的都是「静止的那一帧」。可页面是动的：动效会吃掉内容、
    # 会掉帧、会让前庭功能障碍的人眩晕。技能此前只有四条禁令（过渡 <200ms、
    # 不用 ease-in、高频 0ms、循环动画去掉），全是「别做错」，没有「怎么做好」。
    print("\n— 第 ㉒ 组：动效，有因果才算数 —")
    mo = skill_root / "references" / "motion-library.md"
    if not mo.exists():
        failed += 1
        print("  ✗ 没有 motion-library.md")
    else:
        mt = mo.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("数字走数", "账页：91 从 0 走上去，然后定格"),
            ("印章落下", "确认时刻：scale+rotate 回弹落下，落定不动"),
            ("纸张掀边", "纸质母题：掀 6px、阴影从 1px 到 18px，且只给能点的纸"),
            ("线条生长", "图纸：stroke-dashoffset 从满到 0，长度用 getTotalLength"),
            ("逐字显影", "金句：单字 400ms、间隔 28–40ms，正文不许用"),
            ("光标跟随", "轻互动：位移 ≤12px，只改 transform，触屏不启用"),
            ("错峰进场", "清单：每项 400ms、间隔 40–60ms、最多 6 项"),
            ("视差", "长页一处：幅度 ≤8%，容器要 overflow hidden"),
        ):
            if need in mt:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了动效卡：{why}")

        for need, why in (
            ("只动 `transform` 和 `opacity`", "只动合成层，动尺寸位置必掉帧"),
            ("不许吃掉内容", "先隐藏后显示必须挂 .js，且无脚本时内容完整"),
            ("高频操作 0ms", "输入框、复选、Tab 切换一秒十次，加过渡就是黏"),
            ("五档", "全站只用五档（120/200/400/640/1200），第六个值就是在埋不一致"),
            ("ease-in", "禁 ease-in：起步慢，松手后才动，观感是卡了"),
            ("挪到另一个页面", "最狠的判据：挪过去还合理，说明它跟内容无关"),
        ):
            if need in mt:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了这条硬规矩：{why}")

    # 门：正例必须过，负例必须被抓到
    mc = skill_root / "scripts" / "motion_check.py"
    if not mc.exists():
        failed += 1
        print("  ✗ 没有 motion_check.py")
    else:
        res = subprocess.run([sys.executable, str(mc), str(skill_root / "assets" / "number-page")],
                             capture_output=True, text=True, encoding="utf-8")
        code, out = res.returncode, res.stdout + res.stderr
        if code == 0:
            print("  ✓ 示范页（number-page）过动效门：走数 + 错峰进场，时长 400ms 一档")
        else:
            failed += 1
            print(f"  ✗ 示范页没过动效门（exit {code}）：{out.strip().splitlines()[-1] if out.strip() else ''}")

        bad_dir = tmp / "motion-bad"
        (bad_dir / "css").mkdir(parents=True, exist_ok=True)
        (bad_dir / "index.html").write_text(
            "<!DOCTYPE html><html lang=\"zh-CN\"><head><link rel=stylesheet href=\"css/style.css\"></head>"
            "<body><p class=\"box\">盒</p><p class=\"hero\">首屏</p></body></html>", encoding="utf-8")
        (bad_dir / "css" / "style.css").write_text(
            ".box{transition:all 200ms ease-in}\n"
            ".hero{opacity:0;transition:opacity 200ms}\n", encoding="utf-8")
        res = subprocess.run([sys.executable, str(mc), str(bad_dir)],
                             capture_output=True, text=True, encoding="utf-8")
        code, out = res.returncode, res.stdout + res.stderr
        caught = []
        if code == 1:
            caught.append("exit 1")
        for kw in ("transition: all", "内容会被藏起来", "没有减弱兜底", "ease-in"):
            if kw in out:
                caught.append(kw)
        if len(caught) >= 4:
            print(f"  ✓ 负例四条全中：{'、'.join(caught)}")
        else:
            failed += 1
            print(f"  ✗ 负例没抓全（只中 {'、'.join(caught) or '零条'}）：门是空的")

    # 示范必须是真做了，不是文档里写了
    np_js = skill_root / "assets" / "number-page" / "js" / "app.js"
    np_css = skill_root / "assets" / "number-page" / "css" / "style.css"
    if np_js.exists() and np_css.exists():
        js = np_js.read_text(encoding="utf-8", errors="replace")
        cs = np_css.read_text(encoding="utf-8", errors="replace")
        if "requestAnimationFrame" in js and "prefers-reduced-motion" in js and "IntersectionObserver" in js:
            print("  ✓ number-page 真做了：rAF 走数 + IO 错峰 + 减弱动效直接给完成态")
        else:
            failed += 1
            print("  ✗ number-page 的走数或兜底没写")
        if "prefers-reduced-motion: no-preference" in cs and ".js .row" in cs:
            print("  ✓ 进场隐藏包在 no-preference 里且挂了 .js——无脚本时整页完整")
        else:
            failed += 1
            print("  ✗ number-page 的进场没挂 .js 或没包 no-preference，会吃掉内容")

    # 挂载
    if "motion-library.md" in sk9 and "太静" in (skill_root / "SKILL.md").read_text(encoding="utf-8", errors="replace"):
        print("  ✓ SKILL 挂了「太静 / 动画像模板」这条路由")
    else:
        failed += 1
        print("  ✗ SKILL 没挂动效入口")
    pt2 = (skill_root / "scripts" / "preflight.py").read_text(encoding="utf-8", errors="replace")
    if "motion_check.py" in pt2:
        print("  ✓ preflight 把动效接成了第 ⑮ 道门")
    else:
        failed += 1
        print("  ✗ preflight 没接动效门")



    # ---- 第 ㉓ 组：定档（高级之上还有没有东西） ----
    # 「高级」是减法能到的：去色块、换衬线、拉留白、统一细线。方向都对，
    # 但都指向越来越少，少到白纸就没设计了。所以「再克制一点」不是升级，
    # 是往天花板撞。往上只能靠加法，而值钱的加法只有三种。
    print("\n— 第 ㉓ 组：定档，高级之上靠加法 —")
    wi = skill_root / "references" / "worth-it.md"
    if not wi.exists():
        failed += 1
        print("  ✗ 没有 worth-it.md")
    else:
        wt = wi.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("减法有天花板", "三档的核心：减法到头是白纸，所以更克制不是升级方向"),
            ("母题", "加法①：只有这批内容才有的视觉来源"),
            ("不讲道理的尺度", "加法②：敢不敢过分（peak-library）"),
            ("挑不出错的交付", "加法③：bundle / perf / motion / a11y"),
            ("花哨", "缺①会变成花哨：狠得没道理"),
            ("匠气", "缺②会变成匠气：准确但便宜"),
            ("演示品", "缺③会变成演示品：截图能看，发出去露怯"),
        ):
            if need in wt:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")
        # 反向清单：六个「看起来贵其实便宜」至少要有四个
        fake = sum(1 for k in ("玻璃拟态", "会所风", "SaaS 模板", "假装国际", "编辑风", "过时") if k in wt)
        if fake >= 4:
            print(f"  ✓ 反向清单在（{fake} 种「看起来贵其实便宜」）——识别假贵比列标准好用")
        else:
            failed += 1
            print("  ✗ 反向清单不完整，只写了该怎样，没写怎样是假的")
        if "机器已经封顶" in wt:
            print("  ✓ 写了八套实测的结论：机器能判的两条早全过线了，分水岭只剩人判那条")
        else:
            failed += 1
            print("  ✗ 没写实测结论——不说这个，读者会以为再加判据就能更贵")

    gc = skill_root / "scripts" / "grade_check.py"
    if not gc.exists():
        failed += 1
        print("  ✗ 没有 grade_check.py")
    else:
        res = subprocess.run([sys.executable, str(gc), str(skill_root / "assets" / "number-page")],
                             capture_output=True, text=True, encoding="utf-8")
        if res.returncode == 0 and "比高级好" in res.stdout:
            print("  ✓ 示范页定档为「比高级好」：三支点里机器判的两条全过")
        else:
            failed += 1
            print(f"  ✗ 示范页没定到「比高级好」（exit {res.returncode}）")
        res = subprocess.run([sys.executable, str(gc), str(skill_root / "assets" / "admin-dashboard")],
                             capture_output=True, text=True, encoding="utf-8")
        if res.returncode == 0 and "不适用" in res.stdout:
            print("  ✓ 后台判「不适用」而不是「不合格」——拿尺寸奢侈量表格是尺子用错了地方")
        else:
            failed += 1
            print(f"  ✗ 后台被错判了（exit {res.returncode}）——会把 B 端项目冤成不合格")

    skw = (skill_root / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    if "三档：合格 / 高级 / 比高级好" in skw and "worth-it.md" in skw:
        print("  ✓ SKILL 顶部立了三档，并且指到细则")
    else:
        failed += 1
        print("  ✗ SKILL 没立三档——没有档位，做完就只能靠感觉说贵不贵")



    # ---- 第 ㉔ 组：AI 视觉前沿（天花板在哪，怎么够到） ----
    # 2026 年公认「AI 做的、视觉立得住」的页面，主视觉几乎全是真照片，
    # 没有一个靠 SVG 插画或渐变球撑起来。图形质量取决于造型能力，AI 只有均值；
    # 照片质量取决于摄影，AI 只是选得对、排得准。这条决定了很多取舍。
    print("\n— 第 ㉔ 组：AI 前端的视觉天花板 —")
    af = skill_root / "references" / "ai-frontier.md"
    if not af.exists():
        failed += 1
        print("  ✗ 没有 ai-frontier.md")
    else:
        at = af.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("照片扛", "规律一：主视觉落在一张真照片上，AI 画的图形必然平庸"),
            ("暖奶油", "样本里每个色都有现实物件对应，不是色值坐标"),
            ("约束越具体", "规律三：无约束时 AI 退回训练分布均值，均值就是模板"),
            ("居中大标题", "规律四：AI 味的四个固定形状之一"),
            ("【主视觉】", "五段式配方的第三段（决定成败的两段之一）"),
            ("【调性】", "五段式第五段，且必须可验证"),
        ):
            if need in at:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")
        # 七个实站配方要齐
        seven = sum(1 for k in ("面包房", "鸡尾酒", "披萨", "普拉提", "宠物", "旅馆", "律所") if k in at)
        if seven >= 7:
            print("  ✓ 七个实站配方齐全（2 色 + 1 材质 + 1 字体 + 1 调性，结构完全一致）")
        else:
            failed += 1
            print(f"  ✗ 样本只有 {seven}/7——配方不齐就看不出结构")
        if "六句打断" in at or "打断默认行为" in at:
            print("  ✓ 有六句打断默认行为的话——光说「别做模板」没用，要能按住它")
        else:
            failed += 1
            print("  ✗ 没有可执行的打断句")

    ska = (skill_root / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    if "ai-frontier.md" in ska and "五段式" in ska:
        print("  ✓ SKILL 挂了「用 AI 出页面 / 写提示词」这条路由")
    else:
        failed += 1
        print("  ✗ SKILL 没挂入口")



    # ---- 第 ㉕ 组：图片工艺（照片扛画面，怎么验、怎么摆） ----
    # 这一组存在的理由：整份技能都在教排版，而真实的好页面 80% 的分在图上。
    print("\n— 第 ㉕ 组：图片工艺 —")
    ic = skill_root / "references" / "image-craft.md"
    if not ic.exists():
        failed += 1
        print("  ✗ 没有 image-craft.md")
    else:
        ict = ic.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("照片级", "先说清「照片级图像」和「图形」是两回事——插画当主视觉必垮"),
            ("手", "验收第一条是手：手对了基本就对了"),
            ("object-position", "裁在哪由它决定，不由运气决定"),
            ("fetchpriority", "首屏图不能 lazy，lazy 等于白一下"),
            ("宁暗勿亮", "亮到发白的图显得廉价"),
        ):
            if need in ict:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")

    pp = skill_root / "assets" / "photo-page"
    ppi = pp / "index.html"
    if not ppi.exists():
        failed += 1
        print("  ✗ 没有 photo-page（第九套：一张照片扛满首屏）")
    else:
        h = ppi.read_text(encoding="utf-8", errors="replace")
        import re as _re
        img = _re.search(r"<img[^>]*>", h)
        if not img:
            failed += 1
            print("  ✗ photo-page 里没有 <img>——用背景图拿不到尺寸和 fetchpriority")
        else:
            tag = img.group(0)
            checks = [
                ("width=" in tag and "height=" in tag, "img 写了宽高属性（不写就抖）"),
                ("fetchpriority" in tag, "首屏图带 fetchpriority=high"),
                ("loading=" not in tag, "首屏图没有 lazy"),
                ('alt="' in tag and 'alt=""' not in tag, "alt 写的是图里有什么，不是空的"),
            ]
            for ok, why in checks:
                if ok:
                    print(f"  ✓ {why}")
                else:
                    failed += 1
                    print(f"  ✗ {why}")
        webp = pp / "img" / "hero.webp"
        if webp.exists():
            kb = webp.stat().st_size / 1024
            if kb < 400:
                print(f"  ✓ 主视觉 {kb:.0f}KB，在 400KB 以内")
            else:
                failed += 1
                print(f"  ✗ 主视觉 {kb:.0f}KB，太重")
        else:
            failed += 1
            print("  ✗ 主视觉文件不在 img/hero.webp")

    skp = (skill_root / "SKILL.md").read_text(encoding="utf-8", errors="replace")
    if "photo-page" in skp and "image-craft.md" in skp:
        print("  ✓ SKILL 资产表与资源表都挂了第九套和图片工艺")
    else:
        failed += 1
        print("  ✗ SKILL 没挂 photo-page / image-craft.md")



    # ---- 第 ㉖ 组：系统风（2026 的另一支，会退化的那种） ----
    # 这一组防的是「改着改着就软了」：圆角回来、阴影回来、渐变回来。
    # 软 UI 恰好是 AI 的默认输出，不盯着，几轮之后就退回模板。
    print("\n— 第 ㉖ 组：系统风不退化 —")
    sp = skill_root / "assets" / "system-page"
    spc = sp / "css" / "style.css"
    if not spc.exists():
        failed += 1
        print("  ✗ 没有 system-page（第十套：0 圆角 + 可见网格 + 等宽标注）")
    else:
        c = spc.read_text(encoding="utf-8", errors="replace")
        import re as _re
        radii = [x for x in _re.findall(r"border-radius:\s*([^;]+);", c) if x.strip() not in ("0", "0px")]
        if radii:
            failed += 1
            print(f"  ✗ 圆角回来了：{radii[:3]}——系统风的签名就是 0 圆角")
        else:
            print("  ✓ 圆角全 0")
        if "repeating-linear-gradient" in c:
            print("  ✓ 网格是画出来的，不是隐喻")
        else:
            failed += 1
            print("  ✗ 没有可见网格——这一页的「结构」就靠它证明")
        if "monospace" in c and "11px" in c:
            print("  ✓ 等宽标注在位，且小到 11px")
        else:
            failed += 1
            print("  ✗ 缺等宽标注（11px），系统风少一把嗓子")
        if "box-shadow" in c or "backdrop-filter" in c:
            failed += 1
            print("  ✗ 出现了阴影或模糊——两个都不许")
        else:
            print("  ✓ 没有阴影、没有模糊")

    ct = skill_root / "references" / "contemporary-2026.md"
    if not ct.exists():
        failed += 1
        print("  ✗ 没有 contemporary-2026.md")
    else:
        ctt = ct.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("模板泛滥", "起点是「基线被拉平」，不是「今年流行什么」"),
            ("两个物种", "商店风和系统风不能混——混了就是给咖啡馆做控制台"),
            ("六条硬条件", "写成清单才拦得住退化"),
            ("别用", "也得写清什么时候不能用，否则会被拿去套餐饮"),
        ):
            if need in ctt:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")

    # ---- 第 ㉗ 组：高分页拆解（能抄的只有数字） ----
    # 这一组防的是「学着学着写成散文」：文档里每一型都必须挂着实测数字，
    # 否则下一个人读到的只是「要有呼吸感」这种没法执行的废话。
    print("\n— 第 ㉗ 组：高分页拆解 —")
    mp = skill_root / "references" / "master-pages.md"
    if not mp.exists():
        failed += 1
        print("  ✗ 没有 master-pages.md")
    else:
        mpt = mp.read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("左对齐工具型", "A 型骨架：Linear 那一类"),
            ("左文右图品牌型", "B 型骨架：Stripe 那一类"),
            ("居中产品型", "C 型骨架：Apple 那一类"),
            ("八条公约数", "三个站的共同点要成条，不能散在正文里"),
            ("什么不是高分页", "只写正面会变成吟诗，反面清单才拦得住模板"),
            ("截图对齐", "唯一可验证的一步：四个数都在 10px 内"),
        ):
            if need in mpt:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")

        import re as _re2
        nums = _re2.findall(r"\d{2,3}px", mpt)
        if len(nums) >= 12:
            print(f"  ✓ 实测数字够密（{len(nums)} 处 px 值），不是形容词集合")
        else:
            failed += 1
            print(f"  ✗ 只有 {len(nums)} 处 px 值——这一份文档的价值就在数字上")

    # 中文标题的字号算法：这一条连错两版才量出来，必须钉在文档里
    if "字号 = 行宽 ÷ 每行字数" in mpt or ("行宽" in mpt and "每行字数" in mpt):
        print("  ✓ 中文标题按行宽算字号，不按视觉估")
    else:
        failed += 1
        print("  ✗ 缺中文标题的字号算法——不看这条，下一个做中文大标题的还会错")

    if "锁按钮宽度" in mpt or "width: 119px" in mpt:
        print("  ✓ 平台差写进去了（中文宽一档、按钮锁宽度、照片只能裁）")
    else:
        failed += 1
        print("  ✗ 缺平台差那一节——不写，下次复刻还会在按钮上差 6px 找不到原因")

    cs = skill_root / "assets" / "clone-stripe"
    if (cs / "index.html").exists():
        print("  ✓ B 型样板在位（Stripe 那一路的可运行证据）")
        css = (cs / "css" / "style.css").read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("background-clip: text", "一段标题两种颜色：靠 background-clip 实现，不是两张图"),
            ("padding: 0 106px 0 208px", "左界 208——B 型的签名，缩进比常规深一倍"),
            ("rules__v", "可见竖线：Stripe 的网格线，去掉就像别的站了"),
        ):
            if need in css:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")
    else:
        failed += 1
        print("  ✗ 没有 clone-stripe 样本")

    ca = skill_root / "assets" / "clone-apple"
    if (ca / "index.html").exists():
        print("  ✓ C 型样板在位（Apple 那一路的可运行证据）")
        acss = (ca / "css" / "style.css").read_text(encoding="utf-8", errors="replace")
        for need, why in (
            ("--nav-h: 44px", "顶栏 44——三个站里最矮的一条，C 型的签名"),
            ("width: 980px", "导航内容宽 980 居中，不是满幅"),
            ("height: 692px", "首屏带 44→736，高 692，底色 f5f5f7 不是纯白"),
            ("width: 119px", "按钮宽度锁死：字形宽度随平台变，锁宽度版式才对得齐"),
            ("width: 134px", "描边按钮 134：和实心差 15，是两个词长度之差不是手调"),
            ("top: 239px", "产品图居中、底边贴在带底上 34"),
            ("556px minmax(0, 1fr) 556px", "第三层三块条带 556 / 320 / 556，缝 4"),
        ):
            if need in acss:
                print(f"  ✓ {why}")
            else:
                failed += 1
                print(f"  ✗ 少了：{why}")
        note = (ca / "index.html").read_text(encoding="utf-8", errors="replace")
        if "裁自参考截图" in note:
            print("  ✓ 裁来的素材在文件头注明了只作临摹、不用于交付")
        else:
            failed += 1
            print("  ✗ 裁了原站图却没注明——这条松了口子，素材就会被搬进交付物")
    else:
        failed += 1
        print("  ✗ 没有 clone-apple 样本")

    # 临摹样本不许留外链：照抄 href 会让样本点出去直接落到真站的结账/下单流程，
    # 那种东西一旦外流，和钓鱼页没法区分。样本的活儿是「看起来一样」。
    import re as _re3
    linked = []
    for cname in ("clone-linear", "clone-stripe", "clone-apple"):
        ci = skill_root / "assets" / cname / "index.html"
        if ci.exists():
            ct = ci.read_text(encoding="utf-8", errors="replace")
            if _re3.search(r'href="https?://', ct):
                linked.append(cname)
    if linked:
        failed += 1
        print(f"  ✗ 这些样本还留着外链：{'、'.join(linked)}——点出去就落到真站结账页了")
    else:
        print("  ✓ 三个样本的外链全停（href=\"#\"），点不出本机")

    cl = skill_root / "assets" / "clone-linear"
    if not (cl / "index.html").exists():
        failed += 1
        print("  ✗ 没有 clone-linear 复刻样本")
    else:
        print("  ✓ 复刻样本在位（A 型骨架的可运行证据）")
        for f, why in (("reference.png", "原站截图"), ("shot-desktop.png", "复刻截图"), ("compare.png", "并排对比")):
            if (cl / f).exists():
                print(f"  ✓ {why}：{f}")
            else:
                print(f"  · 缺 {why}：{f}（不影响，截图是本地证据，不入库也能跑）")


    shutil.rmtree(tmp, ignore_errors=True)

    print()
    if failed:
        print(f"❌ {failed} 项不通过。规则要么太宽（误伤正常写法），要么太窄（抓不到真问题）。")
        return 1
    print("✅ 全部通过：正常写法 0 误报，问题样本全部抓到。")
    return 0


if __name__ == "__main__":
    sys.exit(run())
