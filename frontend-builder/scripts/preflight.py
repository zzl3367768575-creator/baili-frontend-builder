#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付前一条命令：把第 6 步里机器能判的四道门串起来跑完。

为什么要它
----------
`SKILL.md` 第 6 步是一串手工命令：跑 lint、量高度、截桌面、截移动、看溢出、
跑 delivery_check。每一步都带两三个必须记住的参数（`--force-prefers-reduced-motion`、
`--window-size` 高度要给足、移动端宽度用 500 不用 390、路径空格转 `%20`）。
少记一个，结果是**静默的**：截图发灰、漏掉下半页、截到上一轮的旧图。

真实发生过：tech-page 按 4200 高截了很多轮，量出来是 4450——底部 250px 从没进过画面。
人估高度必错，所以由脚本先量再截。

它查什么
--------
1. 静态扫描（`frontend_lint.py`，默认 WARN 档）
2. 横向溢出（量 `scrollWidth` 与目标宽度比，并指出越界元素）
3. 桌面 / 移动各一张整页截图（高度是量的，不是猜的）
4. 字号阶梯（`type_scale.py`：用了几级字、相邻拉不拉得开、卡上第 ③ 项的 px 在不在）
5. 明度阶梯（`ladder_check.py`：从上到下相邻区块的底色差，够不够分出一段）
6. 对齐（`align_check.py`：同一排卡片的底边、成组条目的同名元素，左右边缘在不在一条线上）
7. 间距节奏（`rhythm_check.py`：区块上下的留白，是不是来自同一套 3–5 档）
8. 极端值（`extreme_check.py`：跨度、峰孤立、大字占比、呼吸落差——「哪里够狠」）
9. 移动端复量（同一套字号与峰值，在 `--mobile-width` 下再量一次）
10. 内容压力（`stress_check.py`：标题乘两倍、条目复制一份、塞二十四个字的长公司名，
    看会不会撑破 / 裁字 / 互压）。**这一道量的不是现在，是「客户换了自己的文案以后」**
11. 打开速度（`perf_check.py`：整包多重、图多大、字体子集化没有、脚本阻不阻塞）
12. 键盘可达性（`a11y_check.py`：Tab 顺序 vs 视觉顺序、tabindex>0、h1 数量、标题跳级、
    可聚焦元素的名字）。**这一条量的东西只在元素之间出现——单看每个元素全合规**
13. 图片尺寸（`image_fit.py`：原图像素和它被放的框对不对得上）
14. 交付留痕（`delivery_check.py`：卡、对账表、两张截图）

`--gray` 另出抹平稿与去色稿（第 ②④ 道验收），`--nojs` 另出无 JS 稿（第 ⑤ 道），
都落 `docs/drafts/`。

它查不了什么
------------
整页缩略复核、视觉主张对账、手走核心旅程——这三件要眼睛，脚本不假装能做，
跑完会明确列出来。**机器全绿不等于能交付。**

用法
----
python preflight.py <产物目录>
python preflight.py <产物目录> --page about.html
python preflight.py <产物目录> --no-shot      # 已有截图，只重跑检查
python preflight.py <产物目录> --gray         # 另出灰度稿：build-order 第 ② 道验收
python preflight.py <产物目录> --nojs         # 另出无 JS 稿：第 ⑤ 道验收

`--gray` / `--nojs` 出的图落在 `docs/drafts/`，不是交付凭据——`docs/screens/` 那一份
才是 `delivery_check.py` 会查的，混进一张灰度稿，它会把"桌面截图"判成齐了。

退出码
------
0 机器门全过（可能带 ⚠）
1 有硬失败
2 前提不成立（目录/页面不存在、找不到浏览器）
"""

import argparse
import json
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

# 各平台常见位置。顺序即优先级：Chrome 与 Edge 渲染一致，
# 但用户机器上通常是 Edge 先装（Windows 自带），别去要求装 Chrome。
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
]

# 测量页。iframe 的高度给 900：接近真实桌面视口，
# 页面里若有 vh 单位也按这个高度算，跟人真正看见的一致。
# `--allow-file-access-from-files` 才能从 file:// 读 iframe 的 document，
# 不加会静默失败成 ERR SecurityError。
MEASURE_TPL = """<!doctype html><meta charset="utf-8">
<style>html,body{{margin:0;padding:0}}iframe{{width:{w}px;height:{h}px;border:0;display:block}}</style>
<iframe id="f" src="{src}"></iframe>
<div id="out">@@PF@@ PENDING</div>
<script>
document.getElementById('f').addEventListener('load', function () {{
  try {{
    var d = this.contentDocument, de = d.documentElement;
    var over = [];
    var all = d.querySelectorAll('body *');
    for (var i = 0; i < all.length && over.length < 6; i++) {{
      var el = all[i], r = el.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) continue;
      // 1px 容差：亚像素取整会把刚好贴边的元素算成溢出
      if (r.right > {w} + 1 || r.left < -1) {{
        var cn = (typeof el.className === 'string' ? el.className : '').trim().split(/\\s+/)[0];
        // f: 普通流元素 —— 出了界几乎一定是布局 bug
        // p: 定位元素 —— 光晕、装饰、视觉隐藏的跳转链接都在这儿，
        //    没撑开 scrollWidth 时基本是故意的，别一律当问题报
        var st = d.defaultView.getComputedStyle(el).position;
        over.push((st === 'absolute' || st === 'fixed' ? 'p:' : 'f:') +
                  el.tagName.toLowerCase() + (cn ? '.' + cn : ''));
      }}
    }}
    document.getElementById('out').textContent =
      '@@PF@@ W=' + de.scrollWidth + ' H=' + de.scrollHeight +
      ' OVER=' + over.length + ' ' + over.join(' ');
  }} catch (e) {{
    document.getElementById('out').textContent = '@@PF@@ ERR ' + e.name;
  }}
}});
</script>
"""

RESULT_RE = re.compile(r"@@PF@@ W=(\d+) H=(\d+) OVER=(\d+) ?([^<]*)")

# 灰度稿：把颜色、背景、边框、阴影全部抹掉，只留字的深浅。
# 这一张能验 `build-order.md` 第 ② 道（排版）——"把所有颜色设成一个灰，层级还在不在"。
# 手动做法是把 CSS 的 color 全改一遍再改回来，改坏了很麻烦；注入一层 !important 就不用碰产物。
#
# 为什么值得单独看：深色页的黑底会把区块之间的空隙吃掉，彩色又把层级差异交给色相去承担。
# 换成白底灰字，空隙变成成片的白、层级只剩字号和字重，撑不住的地方当场显形。
GRAY_CSS = ("html,body{background:#fff!important}"
            "*{color:#8a8a8a!important;background-color:transparent!important;"
            "background-image:none!important;border-color:transparent!important;"
            "box-shadow:none!important;text-shadow:none!important;"
            "fill:#8a8a8a!important;stroke:#8a8a8a!important;"
            "transition:none!important;animation:none!important;"
            "opacity:1!important;transform:none!important}")

# 抹平稿只留字，页面上一切靠 CSS 画的形状（色块、边框、示意图）都会消失。
# 深色页往往把"证据"全画在形状上——只出这一张，会看到成片空白，误判成大留白风格。
# 所以再配一张去色稿：只抽掉色相，明度和形状原样留着。
# 两张的分工：去色稿验"层级是不是只靠色相撑着"，抹平稿验"只剩字号字重还站不站得住"。
DECOLOR_CSS = "html{filter:grayscale(1)!important}"

# iframe 撑到整页高，注入的样式在 load 之后追加——页面的 JS 已经跑过一次，
# 所以再补一层 opacity:1 / transition:none，保证进场动画不会让字停在透明态。
GRAY_WRAP = """<!doctype html><meta charset="utf-8">
<style>html,body{margin:0;padding:0}iframe{width:__W__px;height:__H__px;border:0;display:block}</style>
<iframe id="f" src="__SRC__"></iframe>
<script>
document.getElementById('f').addEventListener('load', function () {
  var d = this.contentDocument;
  if (!d) return;
  var s = d.createElement('style');
  s.textContent = __CSS__;
  d.head.appendChild(s);
});
</script>
"""


# 无 JS 稿：`build-order.md` 第 ⑤ 道验收——"把 js 文件改名，内容还在吗"。
#
# 不用 `--blink-settings=scriptEnabled=false`：这个标志在 Edge 的 headless=new 下
# 直接让进程不落盘（试过，静默失败，比报错更难查）。
# `sandbox` 去掉 `allow-scripts` 是文档级的可靠做法：子文档的脚本一律不执行。
NOJS_WRAP = """<!doctype html><meta charset="utf-8">
<style>html,body{margin:0;padding:0}iframe{width:__W__px;height:__H__px;border:0;display:block}</style>
<iframe id="f" src="__SRC__" sandbox="allow-same-origin"></iframe>
"""


def png_height(path: Path):
    """只读 PNG 头 24 字节拿宽高。截图动辄几 MB，没理由为两个整数读整张。"""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def find_browser():
    for p in BROWSERS:
        if Path(p).exists():
            return p
    return None


def to_uri(p: Path) -> str:
    """file:// 地址。空格必须转 %20，否则 Edge 打不开——踩过。
    中文路径不用转义，Chromium 接受 UTF-8 原样。"""
    return "file:///" + str(p).replace("\\", "/").replace(" ", "%20")


def run_browser(browser, args, profile, timeout=90):
    cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
           "--force-prefers-reduced-motion", "--no-first-run", "--no-default-browser-check",
           f"--user-data-dir={profile}"] + args
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None


def measure(browser, page: Path, vw: int, vh: int, workdir: Path):
    """量页面在 vw 宽下的 scrollWidth / scrollHeight 和越界元素。"""
    html = MEASURE_TPL.format(w=vw, h=vh, src=to_uri(page))
    probe = workdir / f"measure-{vw}-{vh}.html"
    probe.write_text(html, encoding="utf-8")
    with tempfile.TemporaryDirectory() as prof:
        r = run_browser(browser, ["--allow-file-access-from-files",
                                  "--virtual-time-budget=6000",
                                  "--dump-dom", to_uri(probe)], prof)
    if r is None:
        return None
    out = (r.stdout or b"").decode("utf-8", "replace")
    m = RESULT_RE.search(out)
    if not m:
        return None
    return {
        "w": int(m.group(1)),
        "h": int(m.group(2)),
        "over": int(m.group(3)),
        "sel": [s for s in m.group(4).split() if s][:6],
    }


def shoot(browser, page: Path, w: int, h: int, out: Path, extra=None) -> bool:
    """截一张 w×h 的整页图。写完就返回，但 Edge 落盘是异步的——调用方要回读校验。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    with tempfile.TemporaryDirectory() as prof:
        run_browser(browser, ["--force-device-scale-factor=1",
                              f"--window-size={w},{h}",
                              "--virtual-time-budget=8000",
                              "--run-all-compositor-stages-before-draw",
                              f"--screenshot={out}"] + (extra or []) + [to_uri(page)], prof)
    return out.exists()


def shoot_gray(browser, page: Path, w: int, h: int, out: Path, workdir: Path,
               css: str = GRAY_CSS, tag: str = "gray") -> bool:
    """灰度稿：iframe 套一层，load 后注入样式（默认抹平所有颜色）。

    不改产物——手动改 CSS 再改回来，改坏一次就是一晚上。
    `css` 换成 `DECOLOR_CSS` 就是只去色的那张。
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    wrap = workdir / f"{tag}-{w}.html"
    wrap.write_text(
        GRAY_WRAP.replace("__W__", str(w)).replace("__H__", str(h))
                 .replace("__SRC__", to_uri(page))
                 .replace("__CSS__", json.dumps(css)),
        encoding="utf-8",
    )
    with tempfile.TemporaryDirectory() as prof:
        run_browser(browser, ["--allow-file-access-from-files",
                              "--force-device-scale-factor=1",
                              f"--window-size={w},{h}",
                              "--virtual-time-budget=8000",
                              "--run-all-compositor-stages-before-draw",
                              f"--screenshot={out}", to_uri(wrap)], prof)
    return out.exists()


def shoot_nojs(browser, page: Path, w: int, h: int, out: Path, workdir: Path) -> bool:
    """无 JS 稿：iframe 去掉 allow-scripts，脚本一律不执行。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    wrap = workdir / f"nojs-{w}.html"
    wrap.write_text(
        NOJS_WRAP.replace("__W__", str(w)).replace("__H__", str(h)).replace("__SRC__", to_uri(page)),
        encoding="utf-8",
    )
    with tempfile.TemporaryDirectory() as prof:
        run_browser(browser, ["--force-device-scale-factor=1",
                              f"--window-size={w},{h}",
                              "--virtual-time-budget=6000",
                              "--run-all-compositor-stages-before-draw",
                              f"--screenshot={out}", to_uri(wrap)], prof)
    return out.exists()


def run_script(name: str, args) -> tuple:
    """调同目录的兄弟脚本，把它的 stdout 原样透传（它已经写得比我们能重述的更清楚）。"""
    script = HERE / name
    if not script.exists():
        return None, f"找不到 {name}（脚本目录：{HERE}）"
    r = subprocess.run([sys.executable, str(script)] + args,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main(argv):
    ap = argparse.ArgumentParser(
        description="交付前一条命令跑完机器门。"
                    "退出码：0 全过 / 1 有硬失败 / 2 前提不成立（目录、入口页、浏览器）",
    )
    ap.add_argument("product", nargs="?", default=".")
    ap.add_argument("--page", default="index.html", help="入口页，默认 index.html")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--mobile-width", type=int, default=500,
                    help="默认 500：Windows 无头窗口最小约 492，用 390 会被撑大再裁切")
    ap.add_argument("--no-shot", action="store_true", help="跳过截图（已有图，只重跑检查）")
    ap.add_argument("--gray", action="store_true",
                    help="另出两张：抹平稿（只留字，看层级立不立得住，第 ② 道）"
                         "和去色稿（只抽色相、形状全留，看亮点是不是只靠色相撑着，第 ④ 道）")
    ap.add_argument("--nojs", action="store_true",
                    help="另出一张禁用 JS 的稿：内容完整可见才算过（第 ⑤ 道验收）")
    ap.add_argument("--no-mobile", action="store_true",
                    help="跳过第 ⑩ 道的移动端复量。只在明确「这页只交桌面版」时用——"
                         "跳过等于宣布手机不给量，别默认带这个开关")
    ap.add_argument("--no-stress", action="store_true",
                    help="跳过第 ⑫ 道内容压力。只在「这次一个字都不改」时用——"
                         "改过文案就跑，它抓的是「客户换成长文案以后崩」")
    ap.add_argument("--allow-placeholders", action="store_true",
                    help="只给 assets/ 自检用；真实产物别带")
    args = ap.parse_args(argv[1:])

    prod = Path(args.product).resolve()
    if not prod.is_dir():
        print(f"✗ 不是目录：{prod}")
        return 2
    page = prod / args.page
    if not page.exists():
        print(f"✗ 找不到入口页：{page}")
        print(f"  若是多页站，用 --page 指明要截的那一页。")
        return 2

    browser = find_browser()
    if not browser:
        print("✗ 找不到 Chrome / Edge，截图这步没法做。")
        print("  装一个，或用 --no-shot 跳过截图只跑静态检查。")
        return 2

    screens = prod / "docs" / "screens"
    hard, soft = [], []
    print(f"产物：{prod}")
    print(f"入口：{args.page}")
    print(f"浏览器：{Path(browser).name}")

    # ---- 1 静态扫描 ----
    print("\n── ① 静态扫描 ──────────────────────────────")
    lint_args = [str(prod)] + (["--allow-placeholders"] if args.allow_placeholders else [])
    code, out = run_script("frontend_lint.py", lint_args)
    if code is None:
        hard.append(out)
        print(f"✗ {out}")
    else:
        print(out.rstrip())
        # 汇总行 lint 自己会打，这里只负责把它翻译成 exit code 的结论。
        if code == 1:
            hard.append("静态扫描有 ERROR")
            print("  → ERROR 必须修，零容忍。WARN 逐条判断，保留的要写理由。")
        elif code == 2:
            hard.append("静态扫描跑不起来（退出码 2）")

    # ① 的后半：这个包能不能就这么交出去。
    # 躺在同一个编号里，因为它和静态扫描是同一类——不需要浏览器、秒级、
    # 判的是"文件之间对不对得上"。断链和大小写这两件最致命：图上是个裂图标、
    # 整站没样式，或者本地一切正常、一上 Linux 服务器全 404。
    # 它不属于"视觉"，漏了也不会被截图看出来，所以必须放在第一道。
    print("\n── ①b 交付包（这个包能不能就这么交出去）───────")
    code, out = run_script("bundle_check.py", [str(prod)])
    if code is None:
        soft.append(out)
        print(f"⚠ {out}")
    else:
        for line in out.rstrip().splitlines():
            print("  " + line)
        if code == 1:
            hard.append("交付包有断链 / 绝对路径 / 大小写不匹配——交出去就是坏的")
        elif code == 2:
            soft.append("交付包没查成（目录里没有页面）")

    # ① 的第三截：表单填得进去吗，填错了知道吗。
    # 同样是纯静态、秒级。没有表单的页会自己说"没有控件"退出 2——纯展示页
    # 没有表单是正常的，但做「留下联系方式」那类页没有表单等于没有入口。
    print("\n── ①c 表单（填得进去吗，填错了知道吗）───────")
    code, out = run_script("form_check.py", [str(prod), "--page", args.page])
    if code is None:
        soft.append(out)
        print(f"⚠ {out}")
    else:
        for line in out.rstrip().splitlines():
            print("  " + line)
        if code == 1:
            hard.append("表单不能用：控件没名字 / 提交不是按钮 / 关了校验没人接管")
        elif code == 2 and "没有表单控件" in out:
            print("  （这一页没有表单，跳过）")

    # ---- 2 量高 ----
    # 人估高度必错：tech-page 按 4200 截了很多轮，实测 4450。
    print(f"\n── ② 量高度（视口 {args.width}×900）──────────────")
    with tempfile.TemporaryDirectory() as wd:
        desk = measure(browser, page, args.width, 900, Path(wd))
        mob = measure(browser, page, args.mobile_width, 900, Path(wd))
    if not desk or not mob:
        hard.append("量高失败（浏览器没返回结果）")
        print("✗ 没量到，截图高度无从确定")
    else:
        print(f"✓ 桌面 {desk['w']}×{desk['h']}   移动 {mob['w']}×{mob['h']}")

        # ---- 3 溢出 ----
        # 用同一个测量结果顺带判，不必再起一次浏览器。
        # 它跟截图无关，--no-shot 时照样跑——横向溢出是代码问题，不是出图问题。
        print("\n── ③ 横向溢出 ──────────────────────────────")
        for label, m, vw in (("桌面", desk, args.width), ("移动", mob, args.mobile_width)):
            flow = [s[2:] for s in m["sel"] if s.startswith("f:")]
            pos = [s[2:] for s in m["sel"] if s.startswith("p:")]
            if m["w"] > vw:
                hard.append(f"{label}横向溢出 {m['w']} > {vw}")
                print(f"✗ {label} scrollW={m['w']} > {vw}")
                # 真溢出时两类都列：定位元素撑开滚动条也是 bug，只是少见。
                culprits = flow + [f"{s}（定位）" for s in pos]
                if culprits:
                    print(f"  越界元素：{'、'.join(culprits)}")
                    print("  只列前几个——修完再跑，看下一批。")
            else:
                print(f"✓ {label} scrollW={m['w']} ≤ {vw}")
                # 没撑开滚动条、出界的又全是定位元素：光晕、装饰、视觉隐藏的
                # 「跳到主内容」链接都长这样，报出来只会训练人忽略告警。
                if flow:
                    soft.append(f"{label} {len(flow)} 个常规流元素出界：{'、'.join(flow)}")
                    print(f"⚠ {label} 没撑开滚动条，但有元素出界：{'、'.join(flow)}")

        # ---- 4 截图 ----
        if args.no_shot:
            print("\n── ④ 整页截图 ── 跳过（--no-shot）")
            have = sorted(screens.glob("*.png")) if screens.is_dir() else []
            print(f"  沿用已有 {len(have)} 张：{'、'.join(p.name for p in have) or '（没有）'}")
        else:
            print("\n── ④ 整页截图 ──────────────────────────────")
            for label, m, vw, name in (("桌面", desk, args.width, "desktop.png"),
                                       ("移动", mob, args.mobile_width, "mobile.png")):
                target = screens / name
                ok = shoot(browser, page, vw, m["h"], target)
                if not ok:
                    hard.append(f"{label}截图没写出来（{name} 不存在）")
                    print(f"✗ {label} 截图没落盘：{target}")
                    continue
                wh = png_height(target)
                if not wh:
                    hard.append(f"{label}截图不是合法 PNG")
                    print(f"✗ {name} 读不出宽高")
                elif wh[1] < m["h"] * 0.9:
                    hard.append(f"{label}截图只有 {wh[1]}px，短于实测 {m['h']}px")
                    print(f"✗ {label} {wh[0]}×{wh[1]}，实测页高 {m['h']}——下半页没进画面")
                else:
                    print(f"✓ {label} {wh[0]}×{wh[1]}  {name}")

        # 页面用 vh 的话，窗口一拉高页面跟着长，量出来的高度就不作数了。
        # 这本身是个交付问题（同一页在不同屏幕上构图不同），值得单独说。
        with tempfile.TemporaryDirectory() as wd:
            again = measure(browser, page, args.width, desk["h"], Path(wd))
        if again and abs(again["h"] - desk["h"]) > max(80, desk["h"] * 0.03):
            soft.append(f"窗口从 900 拉到 {desk['h']} 高，页面从 {desk['h']} 变成 {again['h']}——有区块按视口高度定尺寸")
            print(f"⚠ 高度随视口变化（{desk['h']} → {again['h']}）：页面里有 vh 依赖，"
                  f"换个屏幕构图就不同")

        # ---- 5 字号阶梯 ----
        # `build-order.md` 第 ② 道写死「3–5 级、相邻差 ≥1.4 倍」，从没被验过。
        # 人眼分不清 15px 和 16px 是两级还是一级忘改了，浏览器分得清。
        # 顺手把卡上第 ③ 项的数值也兑现一遍——写了 128px，页面就得真有 128px。
        print("\n── ⑤ 字号阶梯 ──────────────────────────────")
        ts_args = [str(prod), "--page", str(page.relative_to(prod)),
                   "--width", str(args.width)]
        for cand in ("docs/vision-claim.md", "docs/requirements.md"):
            if (prod / cand).is_file():
                ts_args += ["--claim", str(prod / cand)]
                break
        if browser:
            ts_args += ["--browser", browser]
        code, out = run_script("type_scale.py", ts_args)
        if code is None:
            soft.append(out)
            print(f"⚠ {out}")
        else:
            for line in out.rstrip().splitlines():
                print("  " + line)
            if code == 1:
                soft.append("字号阶梯超标，或卡上第 ③ 项的数值没落地")
            elif code == 2:
                soft.append("字号阶梯没得测")

        # ---- 6 明度阶梯 ----
        # `skeleton-plan.md` 1.0 的第 ④ 项要求把整页写成一条明度序列，
        # 判据写死了"相邻两段差 8–10 级"。这条一直没人验：人眼对着两张图
        # 比不出"这块到底亮几个点"。tech-page 第 22 个提交补的"四块一个色"
        # 就是这么漏过去的。交给浏览器量，不靠眼看。
        print("\n── ⑥ 明度阶梯 ──────────────────────────────")
        code, out = run_script("ladder_check.py",
                               [str(prod), "--page", str(page.relative_to(prod)),
                                "--width", str(args.width)] +
                               (["--browser", browser] if browser else []))
        if code is None:
            soft.append(out)
            print(f"⚠ {out}")
        else:
            for line in out.rstrip().splitlines():
                print("  " + line)
            if code == 1:
                soft.append("相邻区块底色差不够——分不出段")
            elif code == 2:
                soft.append("明度阶梯没得测（区块不是 section，或者没有浏览器）")

        # ---- 7 对齐 ----
        # 前面六道全在判"有没有病"：写法违规、对比不够、级数超标。没有一道判
        # "排得整不整齐"。而"对不齐"是排版看起来廉价最直接的原因——读者说不出
        # 哪里错，只觉得没做完。quote-sheet 三条报价逐级缩进 4%/8%，左边缘
        # 各差 105px，扫到第三条时眼睛已经离开那一列了，人眼看不出来。
        print("\n── ⑦ 对齐 ──────────────────────────────")
        code, out = run_script("align_check.py",
                               [str(prod), "--page", str(page.relative_to(prod)),
                                "--width", str(args.width)] +
                               (["--browser", browser] if browser else []))
        if code is None:
            soft.append(out)
            print(f"⚠ {out}")
        else:
            for line in out.rstrip().splitlines():
                print("  " + line)
            if code == 1:
                soft.append("有卡片底边或条目边缘不齐——整排看起来是斜的")
            elif code == 2:
                soft.append("对齐没得测（没有横排容器，也没有成组条目）")

        # ---- 附：工序验收草稿 ----
        # 这几张不是交付物，是 `build-order.md` 第 ②④ 道和第 ⑤ 道的验收入口。
        # 所以放 docs/drafts，不进 docs/screens——那里是交付凭据，
        # 混进一张灰度稿，delivery_check 会把它当成"桌面截图齐了"。
        if args.gray or args.nojs:
            drafts = prod / "docs" / "drafts"
            drafts.mkdir(parents=True, exist_ok=True)
            print("\n── 附：工序验收草稿（不是交付截图，别塞进 docs/screens）──")
            if args.gray:
                g = drafts / "gray-desktop.png"
                d = drafts / "decolor-desktop.png"
                with tempfile.TemporaryDirectory() as wd:
                    ok = shoot_gray(browser, page, args.width, desk["h"], g, Path(wd))
                    ok2 = shoot_gray(browser, page, args.width, desk["h"], d, Path(wd),
                                     css=DECOLOR_CSS, tag="decolor")
                if ok and png_height(g):
                    print(f"✓ 抹平稿 {g.name}（{png_height(g)[0]}×{png_height(g)[1]}）")
                    print("  只剩字：颜色、背景、边框、阴影全抹掉了。看标题和正文还分不分得开。")
                    print("  分不开说明层级在靠颜色撑——回第 ② 道加字号差、字重差，别加颜色。")
                else:
                    print(f"⚠ 抹平稿没出来：{g}")
                if ok2 and png_height(d):
                    print(f"✓ 去色稿 {d.name}（{png_height(d)[0]}×{png_height(d)[1]}）")
                    print("  形状都在，只抽掉色相。看层级和空隙——抹平稿上成片的空白，"
                          "在这里多半是本来就有形状的，别拿它判断留白。")
                else:
                    print(f"⚠ 去色稿没出来：{d}")
            if args.nojs:
                j = drafts / "nojs-desktop.png"
                with tempfile.TemporaryDirectory() as wd:
                    ok = shoot_nojs(browser, page, args.width, desk["h"], j, Path(wd))
                if ok and png_height(j):
                    print(f"✓ 禁用 JS 稿 {j.name}（{png_height(j)[0]}×{png_height(j)[1]}）")
                    print("  内容都在吗？缺一块说明那块默认是 opacity:0，靠 JS 才显形——"
                          "`.js .reveal` 作用域没写对。")
                else:
                    print(f"⚠ 禁用 JS 稿没出来：{j}")

        # ---- 8 间距节奏 ----
        # 字号有阶梯、明度有序列、对齐有基线，留白什么都没有。linter 只查
        # 「是不是 4 的倍数」——104 / 120 / 140 全是 4 的倍数，摆在一起就是
        # 三个各写各的数。读者读长页的感觉一半来自字、一半来自呼吸。
        print("\n── ⑧ 间距节奏 ──────────────────────────────")
        code, out = run_script("rhythm_check.py",
                               [str(prod), "--page", str(page.relative_to(prod)),
                                "--width", str(args.width)] +
                               (["--browser", browser] if browser else []))
        if code is None:
            soft.append(out)
            print(f"⚠ {out}")
        else:
            for line in out.rstrip().splitlines():
                print("  " + line)
            if code == 1:
                soft.append("留白不成一套——每段气口都不一样长")
            elif code == 2:
                soft.append("间距节奏没得测（区块少于 3 个，或者没有浏览器）")

    # ---- 9 极端值 ----
    # 前面八道全在判「有没有病」。它们保证一页不难看，保证不了一页好看。
    # 这一道问的是：「哪里够狠」。没有一处过分的页，通常是「正确、平淡、像模板」。
    print("\n── ⑨ 极端值 ──────────────────────────────")
    code, out = run_script("extreme_check.py",
                           [str(prod), "--page", str(page.relative_to(prod)),
                            "--width", str(args.width)] +
                           (["--browser", browser] if browser else []))
    if code is None:
        soft.append(out)
        print(f"⚠ {out}")
    else:
        for line in out.rstrip().splitlines():
            print("  " + line)
        if code == 1:
            soft.append("整页是平的——九道门都过了也只说明「不难看」")
        elif code == 2:
            soft.append("极端值没得测（短页 / 没有浏览器）")

    # ---- 10 移动端复量 ----
    # 手机不是「桌面缩小」。字号阶梯在窄屏会重新洗一遍：每一级都是
    # clamp(下限, vw, 上限)，窄屏时全部落到各自的下限，而各下限之间没人按
    # 1.4 倍重算过——桌面 128/72/48/26 的四级，到 500 宽可能变成六个挤在
    # 30–56 之间的数，42 和 40 只差 1.05 倍。这一步拿同一把尺在窄屏再量一次。
    #
    # 判据不跟着放宽，除了跨度：手机一屏只放得下 8 个汉字宽的大字，要求
    # 5.5 倍等于要求正文掉到 11px。extreme_check 自己按屏宽降到 3.0，
    # 峰孤立 / 大字占比 / 留白峰值三条不降。
    if not args.no_mobile:
        print(f"\n── ⑩ 移动端复量（{args.mobile_width} 宽）────────────")
        mw = str(args.mobile_width)
        rel = str(page.relative_to(prod))

        code, out = run_script("type_scale.py",
                               [str(prod), "--page", rel, "--width", mw] +
                               (["--browser", browser] if browser else []))
        if code is None:
            soft.append(out)
            print(f"⚠ {out}")
        else:
            for line in out.rstrip().splitlines():
                print("  " + line)
            if code == 1:
                hard.append(f"手机宽度下字号阶梯塌了（{args.mobile_width} 宽）"
                            "——断点里要重新定三到四级，不是把 clamp 下限整体调小")
            elif code == 2:
                soft.append("移动端字号阶梯没得测")

        code, out = run_script("extreme_check.py",
                               [str(prod), "--page", rel, "--width", mw] +
                               (["--browser", browser] if browser else []))
        if code is None:
            soft.append(out)
            print(f"⚠ {out}")
        else:
            for line in out.rstrip().splitlines():
                print("  " + line)
            if code == 1:
                hard.append("手机宽度下整页是平的——降级把峰值压没了"
                            "（桌面 128 的标题落到 30，跨度就只剩 1.9）")
            elif code == 2:
                soft.append("移动端极端值没得测（短页 / 后台这类本就不适用）")

        print("  提醒：断点里还要关掉只在宽屏成立的排版手法——"
              "标题第二行靠右在桌上叫错落，在手机上读成排版事故。")
    else:
        print("\n── ⑩ 移动端复量 ── 已用 --no-mobile 跳过：这页只交桌面版")

    # ---- 11 内容压力 ----
    # 前十一道量的都是「这一版现在的样子」。真实交付的失败十次有八次不在
    # 现在——是客户换了自己的文案以后：标题从四字变十二字、产品从三条拖到八条、
    # 公司全称二十个字不带空格。短文案能过的页，长文案不一定过得去。
    if args.no_stress:
        print("\n── ⑪ 内容压力 ── 已用 --no-stress 跳过：这次不改文案")
    else:
        print("\n── ⑪ 内容压力（标题加长、条目加多）──────────")
        stress_args = [str(prod), "--page", args.page, "--width", str(args.width)]
        if args.no_mobile:
            stress_args.append("--no-mobile")
        else:
            stress_args += ["--mobile-width", str(args.mobile_width)]
        if args.allow_placeholders:
            pass
        code, out = run_script("stress_check.py", stress_args)
        if code is None:
            soft.append(out)
            print(f"⚠ {out}")
        else:
            for line in out.rstrip().splitlines():
                print("  " + line)
            if code == 1:
                hard.append("加长之后破了——真实文案比模板长，客户不会替你缩字")
            elif code == 2:
                soft.append("内容压力没测成（浏览器或页面没起来），不等于通过")

    # ---- 12 打开速度 ----
    # 前面十一道量「好不好看」。没有一道量「打不打得开」。
    # 而看的那一步排在打开之后：老安卓机 4G 下刷三秒还没内容，人就退出了，
    # 排版再贵也没人看见。
    print("\n── ⑫ 打开速度（这一页送到手机上要多久）─────")
    code, out = run_script("perf_check.py", [str(prod), "--page", args.page])
    if code is None:
        soft.append(out)
        print(f"⚠ {out}")
    else:
        for line in out.rstrip().splitlines():
            print("  " + line)
        if code == 1:
            hard.append("体积超线：图太大、字体没子集化，或脚本阻塞解析")
        elif code == 2:
            soft.append("打开速度没测成（找不到入口页）")

    # ---- 13 键盘可达性 ----
    # 有一类病只在「元素之间」才出现，元素本身全合规：视觉上 A 在 B 上面，
    # DOM 里 A 在 B 后面——Tab 从 A 跳到 B 时往上跑。截图里一切正常，
    # 键盘用户走两步就迷路。lint 查不到，因为它要布局。
    print("\n── ⑬ 键盘可达性（Tab 一路按下去）──────────")
    a11y_args = [str(prod), "--page", args.page, "--width", str(args.width)]
    if args.no_mobile:
        a11y_args.append("--no-mobile")
    else:
        a11y_args += ["--mobile-width", str(args.mobile_width)]
    code, out = run_script("a11y_check.py", a11y_args)
    if code is None:
        soft.append(out)
        print(f"⚠ {out}")
    else:
        for line in out.rstrip().splitlines():
            print("  " + line)
        if code == 1:
            hard.append("键盘走不通：焦点回跳 / tabindex 插队 / h1 缺失或重复 / 标题跳级 / 按钮没名字")
        elif code == 2:
            soft.append("键盘可达性没测成（浏览器或页面没起来）")

    # ---- 14 图片尺寸 ----
    # perf_check 只看文件多大。一张 2400px 的图压到 280KB 它合格，
    # 可这图塞在 320px 的卡片里——用户白下七倍像素。反过来 600px 的图
    # 拉成整幅 hero，2x 屏上放大四倍，糊得能看见格子。两种都是"尺寸对不上"，
    # 只有把 DOM 的框和图片的真实像素摆在一起才看得见。
    print("\n── ⑭ 图片尺寸（原图的像素 vs 它被放的框）─────")
    code, out = run_script("image_fit.py", [str(prod), "--page", args.page,
                                            "--width", str(args.width)])
    if code is None:
        soft.append(out)
        print(f"⚠ {out}")
    else:
        for line in out.rstrip().splitlines():
            print("  " + line)
        if code == 1:
            hard.append("图片尺寸对不上：大图塞小框白烧流量 / 小图拉大糊 / 比例拉伸 / 没写尺寸会抖")
        elif code == 2 and "没有 <img>" in out:
            print("  （这一页没有位图，跳过——不是通过，是不需要检查）")
        elif code == 2:
            soft.append("图片尺寸没测成（浏览器没起来）")

    # ---- 15 动效 ----
    # 前面十四道门量的都是「静止的那一帧」。可页面是动的，而动效有三类硬伤
    # 截图永远看不出来：transition: all 把布局属性一起挂上过渡（掉帧）、
    # 进场先把内容藏起来却没挂 .js（脚本一失败整页空白）、
    # 没有 prefers-reduced-motion（前庭功能障碍的人会眩晕，WCAG 2.3.3）。
    print("\n── ⑮ 动效（时长档 / 掉帧属性 / 减弱兜底）────")
    code, out = run_script("motion_check.py", [str(prod)])
    if code is None:
        soft.append(out)
        print(f"⚠ {out}")
    else:
        for line in out.rstrip().splitlines():
            print("  " + line)
        if code == 1:
            hard.append("动效有硬伤：transition: all / 进场没挂 .js（无脚本时内容消失）/ 没有减弱兜底")
        elif code == 2:
            print("  （这一页没有样式文件，跳过——不是通过，是不需要检查）")

    # ---- 16 交付留痕 ----
    print("\n── ⑯ 交付留痕 ──────────────────────────────")
    code, out = run_script("delivery_check.py", [str(prod)])
    if code is None:
        hard.append(out)
        print(f"⚠ {out}")
    else:
        print(out.rstrip())
        if code == 1:
            hard.append("交付留痕有缺失")
        elif code == 2:
            hard.append("delivery_check 退出码 2（没有 docs/，不当作通过）")

    # ---- 结论 ----
    print("\n" + "─" * 46)
    if hard:
        print(f"✗ {len(hard)} 项没过：")
        for h in hard:
            print(f"  · {h}")
    else:
        print("✓ 机器门全过。")
    if soft:
        print(f"⚠ {len(soft)} 条要人看：")
        for s in soft:
            print(f"  · {s}")

    print("\n机器判不了、还得你做的五件：")
    print("  1. 整页缩到一半宽再看一次（贴图接缝、区块雷同、材质抢戏——明度差机器已经量了，")
    print("     这一眼要看的是量不出来的：两块明明差够、但摆在一起就是像同一块）")
    print("  2. 视觉主张对账：卡上四项逐行对截图，每行跟证据（verification-gates 5.6）")
    print("  3. 一致性核验：从上到下每个区块的主语是不是同一个（5.7）——")
    print("     主语分裂不会被任何机器检查抓到，但读者那一瞬间的走神就是「像模板」的来源")
    print("  4. 手走核心旅程：按第 1 步七要素定下的那条路径点一遍")

    # 这一条只在多页站时才有用；单页跑一遍会立刻说「不是多页站」，不吵
    multi = [p for p in prod.rglob("*.html")
             if "docs" not in p.relative_to(prod).parts and "node_modules" not in p.parts]
    if len(multi) > 1:
        print("  5. 这是个多页站（%d 个 html）：每页的 preflight 要各跑一次，"
              "再跑一次 site_check.py 看这几页像不像一个人做的——" % len(multi))
        print("     每一页单独合格，凑起来也可能是拼的。")
    return 1 if hard else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    sys.exit(main(sys.argv))
