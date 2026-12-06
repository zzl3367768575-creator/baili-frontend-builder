#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""表单：填得进去吗，填错了知道吗。

clarify-questions 里写着「字段压到 3 个以内」「提交后要有明确成功态」
「需要校验、成功/失败态」——这些一直是话，没有一道门管，也没有一套模板示范。
八套模板里只有 admin-dashboard 有一个真表单。所以这一条最容易「说了不做」。

表单和别的东西不一样：它坏了不会显得丑。页面照样好看，截图照样过关，
只是没人能提交成功——或者提交了，但填错哪一格没人告诉他。

它判三档：

  ERROR（真坏，交出去不能用）
    1. 控件没有名字    没有 <label> 包裹、没有 label[for]、没有 aria-label /
                        aria-labelledby / title。屏幕阅读器只会念「文本输入框」，
                       视力障碍的人不知道这格该填什么。
    2. 提交不是按钮    <div class="btn"> 或 <a> 当提交。回车不提交、Tab 到不了、
                        表单的 required 校验根本不会触发。
    3. 关了校验没人接管  <form novalidate> 但又找不到任何 JS 校验痕迹。
                        原生校验被关掉，自己也没写，等于谁都能提交空表单。

  WARN（能用，但明显能更好）
    4. type 用错       name="email" 却 type="text"。手机上弹出来的是全键盘，
                       不是邮箱键盘；自动填充也不认。
    5. 缺 autocomplete  name / email / tel / address 这类字段。手机上手动敲一遍
                       姓名电话地址，是最劝退的一步。一个属性就能省掉。
    6. 必填但没有错误位 required 却没有任何 aria-describedby。填错了只变个红边框，
                       屏幕阅读器一句话都不说。
    7. 字段太多       一个表单超过 5 个字段。多一个少一截转化，这条是
                       clarify-questions 自己定的。

  INFO
    8. 缺 inputmode    电话、邮编、数量这类。有了它手机直接弹数字键盘。

不查什么：
    · 提交到哪、接口通不通（要跑起来，还得有后端）
    · 校验规则写得对不对（「手机号 11 位」这类业务规则机器判不了）
    · 视觉上错误态好不好看

用法：
    python form_check.py <目录>
    python form_check.py <目录> --page contact.html --json

退出码：0 没有 ERROR（WARN 自己判断）/ 1 有 ERROR / 2 页面里没有表单
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SKIP_TYPES = {"hidden", "submit", "button", "reset", "image"}

CTRL_RE = re.compile(r"<(input|select|textarea)\b([^>]*)>", re.I)
ATTR_RE = re.compile(r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""")
FORM_OPEN = re.compile(r"<form\b([^>]*)>", re.I)
FORM_CLOSE = re.compile(r"</form>", re.I)
LABEL_FOR_RE = re.compile(r"""<label\b[^>]*\bfor\s*=\s*["']([^"']+)["']""", re.I)
LABEL_OPEN_RE = re.compile(r"<label\b", re.I)
LABEL_CLOSE_RE = re.compile(r"</label>", re.I)

# name/id 看起来像什么，就该是什么 type
SEMANTIC = [
    (re.compile(r"e-?mail|邮箱", re.I), "email", "邮箱"),
    (re.compile(r"(phone|tel|mobile|手机|电话)", re.I), "tel", "电话"),
    (re.compile(r"(url|website|网址)", re.I), "url", "网址"),
    (re.compile(r"pass(word|wd)?|密码", re.I), "password", "密码"),
]
# 这些字段名值得有 autocomplete
AUTOFILL = [
    (re.compile(r"(^|[\s_-])(name|fullname|username)($|[\s_-])|姓名|称呼", re.I), "name", "姓名"),
    (re.compile(r"e-?mail|邮箱", re.I), "email", "邮箱"),
    (re.compile(r"(phone|tel|mobile)|手机|电话", re.I), "tel", "电话"),
    (re.compile(r"address|地址", re.I), "street-address", "地址"),
    (re.compile(r"(company|org)|公司|单位", re.I), "organization", "公司名"),
]
# 值得有 inputmode
NUMERIC = [
    (re.compile(r"(phone|tel|mobile)|手机|电话", re.I), "tel"),
    (re.compile(r"(zip|postcode|邮编|数量|人数|qty|count)", re.I), "numeric"),
]


def attrs_of(raw: str):
    out = {}
    for m in ATTR_RE.finditer(raw or ""):
        k = m.group(1).lower()
        v = m.group(2)
        if v[:1] in "\"'":
            v = v[1:-1]
        out[k] = v
    return out


def enclosing_label(text: str, pos: int):
    """这个位置是不是在一个还没闭合的 <label> 里面。

    没有 HTML parser，用「往前找最近的 <label，数它后面 <label 和 </label>
    谁多」来判断。够用，因为 label 不会嵌 label。
    """
    head = text[:pos]
    last_open = None
    for m in LABEL_OPEN_RE.finditer(head):
        last_open = m
    if last_open is None:
        return False
    tail = head[last_open.end():]
    return len(LABEL_CLOSE_RE.findall(tail)) == 0


def label_text(text: str, pos: int):
    """如果这个控件在一个 <label> 里，把这层 label 的文字取出来。

    为什么重要：AI 生成的表单 name 常是 a / b / field1，只有 label 上的
    「邮箱」「手机号」才说明这一格是什么。只看 name 属性会漏判一半。
    """
    head = text[:pos]
    last = None
    for m in LABEL_OPEN_RE.finditer(head):
        last = m
    if last is None:
        return ""
    # 只看「从这个 <label 到控件之间」有没有闭合——不是看它后面整段。
    # 第一版取的是 label 之后的全部文本，后面那些 </label> 让每一格都返回空。
    seg = text[last.end():pos]
    if LABEL_CLOSE_RE.search(seg):
        return ""
    return re.sub(r"<[^>]+>", " ", seg)


def forms_in(text: str):
    """把每个 form 和它里面的控件切出来。form 外的控件也算一组。"""
    bounds = []
    for m in FORM_OPEN.finditer(text):
        close = FORM_CLOSE.search(text, m.end())
        if close:
            bounds.append((m.start(), close.end(), attrs_of(m.group(1)),
                           m.group(1) or "", True))
    blocks = []
    covered = [(a, b) for a, b, _, _, _ in bounds]
    for a, b, at, rawattrs, _ in bounds:
        blocks.append((a, b, at, text[a:b], rawattrs))
    # form 外的控件
    outside = text
    for a, b in covered:
        outside = outside[:a] + " " * (b - a) + outside[b:]
    if CTRL_RE.search(outside):
        blocks.append((0, len(text), {}, outside, ""))
    return blocks


def check_text(text: str, where: str):
    errors, warns, infos = [], [], []
    blocks = forms_in(text)
    total = 0

    for _, _, fat, chunk, fra in blocks:
        # 3 关了校验没人接管
        # novalidate 是布尔属性：attrs_of 只认 key=value，抓不到它，得看原文。
        if re.search(r"(?<![-\w])novalidate(?=[\s/>]|$)", fra or "", re.I) or \
                fat.get("novalidate") is not None:
            # 只认真正的校验写法。第一版把 `validate` 也列进去了——
            # 可 `novalidate` 这个字符串里就含 `validate`，等于拿否定词当证据，
            # 每一条 novalidate 都会自己证明自己"有接管"。查关键词时要想到它会不会匹配到反义词。
            has_js = bool(re.search(r"(checkValidity|setCustomValidity|reportValidity|"
                                    r"aria-invalid|:invalid|['\"]invalid)", text, re.I))
            if not has_js:
                errors.append(f"{where}：<form novalidate> 把原生校验关了，"
                              "又找不到任何校验痕迹——谁都能提交空表单")

        n_fields = 0
        labels_for = set(LABEL_FOR_RE.findall(text))

        for m in CTRL_RE.finditer(chunk):
            tag, raw = m.group(1).lower(), m.group(2)
            at = attrs_of(raw)
            typ = (at.get("type") or ("text" if tag == "input" else "")).lower()
            if typ in SKIP_TYPES:
                continue
            n_fields += 1
            total += 1
            key = at.get("name") or at.get("id") or ""
            # 语义来源三个：name / id / label 文字。缺了 label 文字，
            # name="field1" 这种 AI 命名就一个都判不出来。
            # label 文字优先：人工写的 label 才是这一格的真实语义。
            # name="name" 配 label「项目名称」，那是项目名不是姓名——
            # 只看属性名会把这种字段判成该填 autocomplete="name"。
            lt = label_text(chunk, m.start()).strip()
            name_id = lt if lt else " ".join([at.get("name", ""), at.get("id", "")])
            has_required = bool(re.search(r"(?<![-:\w])required(?=[\s/>]|$)", raw, re.I))
            show = key or f"(第 {n_fields} 个控件)"

            # 1 有没有名字
            named = (
                bool(at.get("aria-label") or at.get("aria-labelledby") or at.get("title"))
                or (at.get("id") and at.get("id") in labels_for)
                or enclosing_label(chunk, m.start())
            )
            if not named:
                errors.append(f"{where}：<{tag} name=\"{key}\"> 没有名字——"
                              "没有 label 包裹、没有 label[for]、没有 aria-label。"
                              "屏幕阅读器只会念「文本输入框」")

            # 2 提交不是按钮（只看 form 内，且看整体）
            # 4 type 用错
            for rx, should, cn in SEMANTIC:
                if rx.search(name_id) and typ not in (should, ""):
                    warns.append(f"{where}：{show} 看起来是{cn}，却是 type=\"{typ}\"。"
                                 f"改成 type=\"{should}\"——手机上会弹对应的键盘，"
                                 "浏览器也才知道怎么自动填充")
                    break

            # 5 autocomplete
            if not at.get("autocomplete") and typ != "password":
                for rx, ac, cn in AUTOFILL:
                    if rx.search(name_id):
                        warns.append(f"{where}：{show} 是{cn}字段，没有 autocomplete=\"{ac}\"——"
                                     "手机上手动敲一遍姓名电话地址，是最劝退的一步")
                        break

            # 6 必填没有错误位
            if has_required and not at.get("aria-describedby"):
                warns.append(f"{where}：{show} 是必填，但没有 aria-describedby 指向错误提示——"
                             "填错了只变个红边框，屏幕阅读器一句话都不说")

            # 8 inputmode
            if tag == "input" and typ == "text" and not at.get("inputmode"):
                for rx, mode in NUMERIC:
                    if rx.search(name_id):
                        infos.append(f"{where}：{show} 建议加 inputmode=\"{mode}\"，"
                                     "手机直接弹数字键盘")
                        break

        if n_fields > 5:
            warns.append(f"{where}：这个表单有 {n_fields} 个字段——"
                         "clarify-questions 里自己定的规矩是 3 个以内、最多 5 个。"
                         "多一个少一截转化")

    # 2 提交不是按钮：找「看起来是提交」的非按钮元素
    for m in re.finditer(r'<(div|a|span)\b[^>]*class\s*=\s*["\'][^"\']*'
                         r'(?:btn|button|submit)[^"\']*["\'][^>]*>(.*?)</\1>',
                         text, re.I | re.S):
        inner = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        if re.search(r"(提交|发送|保存|确定|预约|报名|submit)", inner, re.I):
            errors.append(f"{where}：「{inner[:10]}」是个 <{m.group(1)}>，不是 <button type=\"submit\">。"
                          "回车不会提交，Tab 到不了它，required 校验也不会被触发")

    return errors, warns, infos, total


FIELD_ERR_RE = re.compile(r"""class\s*=\s*["'][^"']*(?:err|invalid|hint|msg)[^"']*["']""", re.I)


def main(argv):
    ap = argparse.ArgumentParser(description="表单：填得进去吗，填错了知道吗")
    ap.add_argument("target", nargs="?", default=".")
    ap.add_argument("--page")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv[1:])

    root = Path(args.target).resolve()
    if not root.is_dir():
        print(f"✗ 不是目录：{root}")
        return 2

    if args.page:
        files = [root / args.page]
    else:
        files = sorted(p for p in root.rglob("*.html")
                       if not any(d in ("node_modules", ".git", "docs") for d in p.parts))
    files = [f for f in files if f.exists()]
    if not files:
        print(f"✗ 没有 html：{root}")
        return 2

    all_e, all_w, all_i, total = [], [], [], 0
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        e, w, i, n = check_text(text, f.name)
        all_e += e
        all_w += w
        all_i += i
        total += n

    print(f"表单检查：{root.name}　{len(files)} 个页面")

    if total == 0:
        print()
        print("  这些页面里没有表单控件。")
        print("  纯展示页没有表单是正常的——但如果你做的是「留下联系方式」")
        print("  这类以收询单为目的的页面，没有表单等于没有入口。")
        return 2

    print(f"  {total} 个控件")
    print()
    if args.json:
        print(json.dumps({"controls": total, "errors": all_e, "warns": all_w,
                          "infos": all_i}, ensure_ascii=False))

    if all_e:
        print(f"✗ {len(all_e)} 处会让表单不能用：")
        for e in all_e:
            print(f"  · {e}")
        print()
    if all_w:
        print(f"⚠ {len(all_w)} 处能更好：")
        for w in all_w:
            print(f"  · {w}")
        print()
    if all_i:
        print(f"ℹ {len(all_i)} 处建议：")
        for i in all_i[:6]:
            print(f"  · {i}")
        print()

    if all_e:
        print("表单坏了不会显得丑——页面照样好看，只是没人能提交成功，")
        print("或者填错了没人告诉他哪一格错了。")
        return 1

    if all_w:
        print("✓ 没有硬问题（填得进去、填错了说得出话）。上面那些 WARN 逐条判断，")
        print("  留下的写清理由。")
        return 0

    print("✓ 每个控件都有名字、提交是真按钮、必填有错误位、type 和 autocomplete 都对得上。")
    print("  接口通不通、业务校验规则对不对，机器判不了——那要真的提交一次。")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    sys.exit(main(sys.argv))
