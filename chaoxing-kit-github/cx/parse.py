# -*- coding: utf-8 -*-
"""超星页面解析（纯标准库 DOM）。

为什么不直接用 BeautifulSoup：本工具目标是零第三方依赖，
所以用 html.parser 自建一棵极简 DOM，只实现本项目需要的选择能力。

覆盖的解析目标：
  * 课程列表        decode_course_list
  * 课程文件夹      decode_course_folder
  * 章节点列表      decode_course_point
  * 章节任务点卡片  decode_course_card  （mArg JSON）
  * 测验/作业页面   decode_questions_info
"""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple

__all__ = [
    "Node",
    "parse_html",
    "parse_course_list",
    "parse_course_folders",
    "parse_chapters",
    "parse_cards",
    "parse_work_page",
    "html_is_font_encrypted",
]

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link",
    "meta", "param", "source", "track", "wbr", "basefont", "isindex",
}

# 常见的不闭合标签：遇到同类开始标签时先把上一个关掉，避免 DOM 层级被拉平
AUTO_CLOSE = {
    "li": {"li"},
    "p": {"p"},
    "td": {"td", "th"},
    "th": {"td", "th"},
    "tr": {"tr"},
    "option": {"option"},
    "dt": {"dt", "dd"},
    "dd": {"dt", "dd"},
    "thead": {"tbody", "tfoot"},
    "tbody": {"tbody", "tfoot"},
}


class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "text")

    def __init__(self, tag: Optional[str], attrs: Optional[dict] = None,
                 text: str = "", parent: "Optional[Node]" = None):
        self.tag = tag
        self.attrs = attrs or {}
        self.children: List["Node"] = []
        self.parent = parent
        self.text = text

    # ---------------- 基础 ----------------
    def add(self, child: "Node"):
        child.parent = self
        self.children.append(child)

    def classes(self) -> List[str]:
        return (self.attrs.get("class") or "").split()

    def has_class(self, cls: str) -> bool:
        """大小写不敏感匹配（超星同一页面里 class 名大小写不统一，如 clazzId / knowledgeJobCount）。"""
        cls = cls.lower()
        return any(c.lower() == cls for c in self.classes())

    def get(self, name: str, default: str = "") -> str:
        return self.attrs.get(name, default)

    def get_text(self) -> str:
        """全部后代文本拼接（不含自身 if text 节点）。"""
        out = []
        for n in self.walk():
            if n.tag is None and n.text:
                out.append(n.text)
        return "".join(out)

    def walk(self):
        """包含自身的前序遍历。"""
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(reversed(node.children))

    def descendants(self):
        for n in self.walk():
            if n is not self:
                yield n

    # ---------------- 查询 ----------------
    def find_all(self, tag: Optional[str] = None, cls: Optional[str] = None) -> List["Node"]:
        res = []
        for n in self.descendants():
            if tag and n.tag != tag:
                continue
            if cls and not n.has_class(cls):
                continue
            res.append(n)
        return res

    def find(self, tag: Optional[str] = None, cls: Optional[str] = None) -> "Optional[Node]":
        for n in self.find_all(tag, cls):
            return n
        return None

    def find_attr(self, tag: str, attr: str) -> "Optional[Node]":
        for n in self.descendants():
            if n.tag == tag and attr in n.attrs:
                return n
        return None

    def __repr__(self):
        return "<%s class=%r>" % (self.tag or "#text", self.attrs.get("class"))


class _DOMBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document")
        self.stack: List[Node] = [self.root]
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("script", "style"):
            self._skip_depth += 1
            node = Node(tag, {k.lower(): (v or "") for k, v in attrs})
            self.stack[-1].add(node)
            self.stack.append(node)
            return
        if tag in AUTO_CLOSE:
            victims = AUTO_CLOSE[tag]
            while len(self.stack) > 1 and self.stack[-1].tag in victims:
                self.stack.pop()
        node = Node(tag, {k.lower(): (v or "") for k, v in attrs})
        self.stack[-1].add(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        self.stack[-1].add(Node(tag, {k.lower(): (v or "") for k, v in attrs}))

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("script", "style"):
            self._skip_depth = max(0, self._skip_depth - 1)
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self._skip_depth:
            return
        parent = self.stack[-1]
        if parent.children and parent.children[-1].tag is None:
            parent.children[-1].text += data
        else:
            parent.add(Node(None, None, data))


def parse_html(html_text: str) -> Node:
    builder = _DOMBuilder()
    try:
        builder.feed(html_text)
        builder.close()
    except Exception:
        pass
    return builder.root


def _clean(text: str) -> str:
    return re.sub(r"[\r\n\t\u00a0]+", "", (text or "")).strip()


# 题干的序号/题型前缀在题库匹配时必须剥掉，否则 "1.xxx" 与 "xxx" 归一化后不相等
_TITLE_NOISE = (
    re.compile(r"^[（(\[【]\s*(?:单选题|多选题|判断题|填空题|简答题|不定项选择题)\s*[)）\]】]\s*"),
    re.compile(r"^\s*第\s*\d+\s*题\s*[.、:：]?\s*"),
    re.compile(r"^\s*\d+\s*[.、)）:：．]\s*"),
)


def _clean_title(text: str) -> str:
    t = _clean(text)
    changed = True
    while changed:
        changed = False
        for pat in _TITLE_NOISE:
            new = pat.sub("", t, count=1)
            if new != t:
                t, changed = new, True
    return t.strip()


# ---------------------------------------------------------------------------
# 课程列表
# ---------------------------------------------------------------------------

def parse_course_list(html_text: str) -> List[Dict[str, Any]]:
    root = parse_html(html_text)
    courses: List[Dict[str, Any]] = []
    seen = set()
    for div in root.find_all("div", "course"):
        if div.find(cls="not-open-tip") is not None:
            continue
        clazz_input = None
        course_input = None
        for inp in div.find_all("input"):
            if clazz_input is None and inp.has_class("clazzId"):
                clazz_input = inp
            if course_input is None and inp.has_class("courseId"):
                course_input = inp
        if clazz_input is None or course_input is None:
            continue

        href = ""
        for a in div.find_all("a"):
            if "cpi=" in a.get("href"):
                href = a.get("href")
                break
        m = re.search(r"cpi=(.*?)&", href) or re.search(r"cpi=([^&]+)", href)
        cpi = m.group(1) if m else "0"

        name_span = div.find("span", "course-name")
        title = name_span.get("title") if name_span else ""
        if not title and name_span:
            title = _clean(name_span.get_text())

        desc_p = div.find("p", "margint10")
        teacher_p = div.find("p", "color3")

        key = (clazz_input.get("value"), course_input.get("value"))
        if key in seen:
            continue
        seen.add(key)
        courses.append({
            "id": div.get("id"),
            "info": div.get("info"),
            "roleid": div.get("roleid"),
            "clazzId": clazz_input.get("value"),
            "courseId": course_input.get("value"),
            "cpi": cpi,
            "title": title,
            "desc": desc_p.get("title") if desc_p else "",
            "teacher": teacher_p.get("title") if teacher_p else "",
        })
    return courses


def parse_course_folders(html_text: str) -> List[Dict[str, str]]:
    root = parse_html(html_text)
    folders = []
    for ul in root.find_all("ul", "file-list"):
        for li in ul.find_all("li"):
            fid = li.get("fileid")
            if not fid:
                continue
            real = None
            for inp in li.find_all("input"):
                if inp.has_class("rename-input"):
                    real = inp
                    break
            folders.append({"id": fid, "rename": real.get("value") if real else fid})
    return folders


# ---------------------------------------------------------------------------
# 章节
# ---------------------------------------------------------------------------

def parse_chapters(html_text: str) -> Dict[str, Any]:
    root = parse_html(html_text)
    result = {"hasLocked": False, "points": []}
    for unit in root.find_all("div", "chapter_unit"):
        for li in unit.find_all("li"):
            target = None
            for d in li.descendants():
                if d.tag == "div" and re.match(r"^cur\d{1,20}$", d.get("id")):
                    target = d
                    break
            if target is None:
                continue
            pid = re.findall(r"^cur(\d{1,20})$", target.get("id"))[0]
            title = ""
            for a in target.find_all("a"):
                if "clicktitle" in a.classes():
                    title = _clean(a.get_text())
                    break
            if not title:
                title = _clean(target.get_text())[:80]

            job_count = "1"
            need_unlock = False
            for inp in target.find_all("input"):
                if inp.has_class("knowledgeJobCount"):
                    job_count = inp.get("value") or "1"
            tips = []
            for sp in target.find_all("span"):
                if sp.has_class("bntHoverTips"):
                    tips.append(_clean(sp.get_text()))
            tip_text = " ".join(tips)
            if "解锁" in tip_text:
                need_unlock = True
            is_finished = "已完成" in tip_text

            if need_unlock:
                result["hasLocked"] = True
            result["points"].append({
                "id": pid,
                "title": title,
                "jobCount": job_count,
                "has_finished": is_finished,
                "need_unlock": need_unlock,
            })
    return result


# ---------------------------------------------------------------------------
# 任务点卡片（mArg）
# ---------------------------------------------------------------------------

_MARG_KEY = re.compile(r"mArg\s*=\s*")
_ANCHOR_KEY = re.compile(r"""["']?attachments["']?\s*:""")
_IDENT_START = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_$")
_IDENT_CHARS = _IDENT_START | set("0123456789")
_JS_CONST = {"undefined": "null", "NaN": "null", "Infinity": "null", "null": "null",
             "true": "true", "false": "false"}


def _scan_balanced(text: str, start: int, string_aware: bool = True) -> Tuple[str, bool]:
    """从 text[start] == '{' 开始做括号配平扫描。

    string_aware=True : 跳过字符串内容（标准 JSON 场景，最准）
    string_aware=False: 把每个 { } 都当结构字符（应对字符串里带未转义引号的脏数据）
    返回 (子串, 是否闭合)
    """
    depth = 0
    in_str = False
    esc = False
    quote = ""
    for j in range(start, len(text)):
        ch = text[j]
        if string_aware and in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                in_str = False
            continue
        if string_aware and ch in "\"'":
            in_str, quote = True, ch
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:j + 1], True
    return text[start:], False


def _relax_js(src: str) -> str:
    """把 JS 对象字面量尽量规范化成合法 JSON。

    处理：// 与 /* */ 注释、未加引号的 key、单引号字符串、尾随逗号、
    undefined/NaN/Infinity。已加引号的字符串内容原样保留（不做正则替换，
    避免把字符串里的 ", foo:" 误当成 key）。
    """
    out: List[str] = []
    i, n = 0, len(src)
    expect_key = False          # 当前位置是否可能是对象的 key
    last_comma: Optional[int] = None
    while i < n:
        ch = src[i]
        # ---- 注释
        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if ch == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        # ---- 字符串
        if ch in "\"'":
            q = ch
            j = i + 1
            buf = []
            while j < n:
                c = src[j]
                if c == "\\":
                    buf.append(src[j:j + 2])
                    j += 2
                    continue
                if c == q:
                    break
                buf.append(c)
                j += 1
            raw = "".join(buf)
            if q == "'":
                raw = raw.replace('\\"', '"').replace('"', '\\"')
            out.append('"' + raw + '"')
            i = j + 1
            expect_key = False
            continue
        # ---- 结构
        if ch == "{":
            out.append(ch)
            last_comma = None
            expect_key = True
            i += 1
            continue
        if ch == ",":
            out.append(ch)
            last_comma = len(out) - 1
            expect_key = True
            i += 1
            continue
        if ch in "}]":
            if last_comma is not None:
                # 只有当逗号之后全是空白时才算「尾随逗号」可以删；
                # 否则它分隔的是真实字段，删了就会变成 `"a":"1" "b":"2"` 而报错。
                if "".join(out[last_comma + 1:]).strip() == "":
                    out[last_comma] = ""
                last_comma = None
            out.append(ch)
            expect_key = False
            i += 1
            continue
        if ch == "[":
            out.append(ch)
            last_comma = None
            expect_key = False
            i += 1
            continue
        if ch == ":":
            out.append(ch)
            expect_key = False
            i += 1
            continue
        if ch.isspace():
            out.append(ch)
            i += 1
            continue
        # ---- 裸标识符
        if ch in _IDENT_START:
            j = i
            while j < n and src[j] in _IDENT_CHARS:
                j += 1
            ident = src[i:j]
            k = j
            while k < n and src[k].isspace():
                k += 1
            if expect_key and k < n and src[k] == ":":
                out.append('"%s"' % ident)   # 未加引号的 key → 补引号
            else:
                out.append(_JS_CONST.get(ident, ident))
                expect_key = False
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _candidate_starts(html_text: str, max_back: int = 4000, max_anchors: int = 40) -> List[int]:
    """列出所有「可能是 mArg 对象开头」的 '{' 下标，按可信度排序。

    ① mArg= 之后最近的 '{'
    ② 每个 attachments: 锚点之前、由近及远的若干 '{'（应对 mArg 里先出现代码块的情况）
    """
    order: List[int] = []

    def push(pos: int):
        if pos >= 0 and pos not in order:
            order.append(pos)

    for m in _MARG_KEY.finditer(html_text):
        push(html_text.find("{", m.end()))
        # mArg 之后一小段窗口内的其它 '{'（分号/换行隔开的多段拼接写法）
        window_end = min(len(html_text), m.end() + 400)
        for j in range(m.end(), window_end):
            if html_text[j] == "{":
                push(j)

    anchor_positions = [m.start() for m in _ANCHOR_KEY.finditer(html_text)]
    for a in anchor_positions:
        found = 0
        for j in range(a - 1, max(0, a - max_back) - 1, -1):
            if html_text[j] == "{":
                push(j)
                found += 1
                if found >= max_anchors:
                    break
    return order


def _try_parse(candidate: str) -> Optional[dict]:
    for text in (candidate, _relax_js(candidate)):
        try:
            obj = json.loads(text)
        except Exception:
            continue
        if isinstance(obj, dict) and ("attachments" in obj or "defaults" in obj):
            return obj
    return None


def _extract_marg(html_text: str,
                  on_error=None) -> Tuple[Optional[dict], Optional[str]]:
    """从 cards 页面里抠出 mArg 对象。

    返回 (对象或 None, 失败原因或 None)。

    为什么这么麻烦：
      * 不能 `re.search(r"mArg=\\{(.*?)\\};")` —— 任务点名里可能有空格/换行/花括号，
        非贪婪会截断；而且实际页面的 mArg 常常是「未加引号 key / 带注释 / 单引号 / 尾随逗号」
        的 JS 字面量，标准 json.loads 直接报
        `Expecting property name enclosed in double quotes`。
      * mArg= 后面第一个 '{' 也未必是目标对象（可能是 function 体、可能是空对象），
        所以对多个候选起点分别尝试，并且只用「含 attachments / defaults」来判定命中。
    """
    errors: List[str] = []
    fallback_span: Optional[str] = None

    for start in _candidate_starts(html_text):
        for aware in (True, False):
            span, closed = _scan_balanced(html_text, start, string_aware=aware)
            if len(span) < 8:
                continue
            if fallback_span is None and aware and closed:
                fallback_span = span
            obj = _try_parse(span)
            if obj is not None:
                return obj, None
            try:
                json.loads(span)
            except Exception as e:
                errors.append("aware=%s start=%d len=%d: %s" % (aware, start, len(span), e))
            # 注意：aware=True 未闭合时不要 break —— aware=False 的裸扫描在
            # 「字符串里带未转义引号」的脏数据下反而可能闭合，是唯一能救回来的路径。

    reason = "; ".join(errors[:6]) or "未找到任何形如 {…attachments…} 的对象"
    # 只有「页面里确实有 attachments 锚点却解析不出来」才算真失败，才值得落盘；
    # 没有锚点的空页面（num 翻到底 / 空章节）属于正常情况，静默返回即可。
    # 这个判据必须和 parse_cards 里设置 _parse_error 的判据完全一致。
    if on_error and _ANCHOR_KEY.search(html_text):
        try:
            on_error(reason, fallback_span)
        except Exception:
            pass
    return None, reason


def parse_cards(html_text: str, on_error=None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    if "章节未开放" in html_text:
        return [], {"notOpen": True}

    data, err = _extract_marg(html_text, on_error=on_error)
    if data is None:
        info: Dict[str, Any] = {}
        # 兜底：至少把 knowledgeid 抠出来，后面的章节访问逻辑还能用
        m = re.search(r"knowledgeid[\"']?\s*[:=]\s*[\"']?(\d+)", html_text)
        if m:
            info["knowledgeid"] = m.group(1)
        # 只有「页面里确实有 attachments 锚点、却一个都解析不出来」才算真失败。
        # 没有锚点的页面（num 翻到底的 "no more"、空章节、未开放章节）属于正常空结果，
        # 报成错误会导致整章被跳过 + 无意义的落盘风暴。
        if _ANCHOR_KEY.search(html_text):
            info["_parse_error"] = err
        return [], info

    defaults = data.get("defaults") or {}
    job_info: Dict[str, Any] = {}
    if defaults:
        job_info = {
            "ktoken": defaults.get("ktoken", ""),
            "mtEnc": defaults.get("mtEnc", ""),
            "reportTimeInterval": defaults.get("reportTimeInterval", 60),
            "defenc": defaults.get("defenc", ""),
            "cardid": defaults.get("cardid", ""),
            "cpi": defaults.get("cpi", ""),
            "qnenc": defaults.get("qnenc", ""),
            "knowledgeid": defaults.get("knowledgeid", ""),
        }
    if "chapterId" in html_text and not job_info.get("knowledgeid"):
        m = re.search(r"knowledgeid[\"']?\s*[:=]\s*[\"']?(\d+)", html_text)
        if m:
            job_info["knowledgeid"] = m.group(1)

    jobs = _process_attachments(data.get("attachments") or [])
    return jobs, job_info


def _process_attachments(cards: List[dict]) -> List[Dict[str, Any]]:
    jobs: List[Dict[str, Any]] = []
    for card in cards:
        if card.get("isPassed"):
            continue

        if "otherInfo" in card and isinstance(card["otherInfo"], str):
            card["otherInfo"] = card["otherInfo"].split("&")[0]

        if card.get("job") is None:
            read_job = _process_read_task(card)
            if read_job:
                jobs.append(read_job)
                continue
            # 没有 job 字段且不是阅读任务：继续按 type 分派，兼容 mArg 结构变化

        ctype = str(card.get("type", "")).lower()
        prop = card.get("property") or {}
        ptype = str(prop.get("type", "")).lower()
        rtype = str(prop.get("resourceType", "")).lower()

        is_live = (
            "live" in ctype or "live" in ptype or "live" in rtype
            or "livestream" in ctype
            or prop.get("liveId") is not None
            or prop.get("streamName") is not None
            or prop.get("vdoid") is not None
        )

        if is_live:
            job = {
                "type": "live",
                "jobid": str(card.get("jobid") or card.get("id") or ""),
                "name": prop.get("title") or prop.get("name") or "未知直播",
                "otherinfo": card.get("otherInfo", ""),
                "objectid": card.get("objectId", ""),
                "property": prop,
            }
        elif ctype == "video":
            job = _process_video_task(card)
        elif ctype == "document":
            job = _process_document_task(card)
        elif ctype == "workid":
            job = _process_work_task(card)
        else:
            job = None
            print("[parse] 未知任务点类型: %r jobid=%s" % (ctype, card.get("jobid")))

        if job and not job.get("name"):
            job["name"] = (card.get("property") or {}).get("name", "")
        if job:
            jobs.append(job)
    return jobs


def _process_read_task(card: dict) -> Optional[Dict[str, Any]]:
    if not (card.get("type") == "read" and not (card.get("property") or {}).get("read", False)):
        return None
    prop = card.get("property") or {}
    return {
        "type": "read",
        "title": prop.get("title", ""),
        "name": prop.get("title", ""),
        "id": prop.get("id", ""),
        "jobid": card.get("jobid", ""),
        "jtoken": card.get("jtoken", ""),
        "mid": card.get("mid", ""),
        "otherinfo": card.get("otherInfo", ""),
        "enc": card.get("enc", ""),
        "aid": card.get("aid", ""),
    }


def _process_video_task(card: dict) -> Optional[Dict[str, Any]]:
    if "mid" not in card:
        print("[parse] 转码失败视频，已跳过 jobid=%s" % card.get("objectId"))
        return None
    prop = card.get("property") or {}
    return {
        "type": "video",
        "jobid": card.get("jobid", ""),
        "name": prop.get("name", ""),
        "otherinfo": card.get("otherInfo", ""),
        "mid": card.get("mid"),
        "objectid": card.get("objectId", ""),
        "aid": card.get("aid", ""),
        "playTime": card.get("playTime", 0),
        "rt": prop.get("rt", ""),
        "attDuration": card.get("attDuration", ""),
        "attDurationEnc": card.get("attDurationEnc", ""),
        "videoFaceCaptureEnc": card.get("videoFaceCaptureEnc", ""),
    }


def _process_document_task(card: dict) -> Dict[str, Any]:
    prop = card.get("property") or {}
    return {
        "type": "document",
        "name": prop.get("name", "文档"),
        "jobid": card.get("jobid", ""),
        "otherinfo": card.get("otherInfo", ""),
        "jtoken": card.get("jtoken", ""),
        "mid": card.get("mid", ""),
        "enc": card.get("enc", ""),
        "aid": card.get("aid", ""),
        "objectid": prop.get("objectid", ""),
    }


def _process_work_task(card: dict) -> Dict[str, Any]:
    prop = card.get("property") or {}
    return {
        "type": "workid",
        "name": prop.get("name", "测验"),
        "jobid": card.get("jobid", ""),
        "otherinfo": card.get("otherInfo", ""),
        "mid": card.get("mid", ""),
        "enc": card.get("enc", ""),
        "aid": card.get("aid", ""),
    }


# ---------------------------------------------------------------------------
# 测验 / 作业页面
# ---------------------------------------------------------------------------

TYPE_MAP = {
    "0": "single",       # 单选
    "1": "multiple",     # 多选
    "2": "completion",   # 填空
    "3": "judgement",    # 判断
    "4": "shortanswer",  # 简答
}


def html_is_font_encrypted(html_text: str) -> bool:
    """超星会用自定义 woff 字体把题干/选项字符混淆（style#cxSecretStyle）。"""
    return ('id="cxSecretStyle"' in html_text) or ("cxSecretStyle" in html_text)


def parse_work_page(html_text: str) -> Dict[str, Any]:
    root = parse_html(html_text)
    form = root.find("form")
    if form is None:
        return {}

    form_data: Dict[str, Any] = {}
    for inp in form.find_all("input"):
        name = inp.get("name")
        if not name or "answer" in name:
            continue
        form_data[name] = inp.get("value", "")

    questions: List[Dict[str, Any]] = []
    for tag in form.find_all("div", "singleQuesId"):
        qid = tag.get("data", "")
        if not qid:
            continue
        m = re.search(r"\d+", qid)
        qid = m.group(0) if m else qid

        timu = tag.find("div", "TiMu")
        type_code = timu.get("data", "") if timu else ""
        q_type = TYPE_MAP.get(type_code, "unknown")

        title_tag = tag.find("div", "Zy_TItle")
        q_title = _clean_title(title_tag.get_text()) if title_tag else ""

        options = []
        for ul in tag.find_all("ul"):
            for li in ul.find_all("li"):
                label = li.get("aria-label") or li.get_text()
                label = _clean(label)
                if label.endswith("选择"):
                    label = label[:-2].rstrip()
                if label:
                    options.append(label)
            break
        options.sort()

        questions.append({
            "id": qid,
            "title": q_title,
            "options": "\n".join(options),
            "type": q_type,
            "type_code": type_code,
            "answerField": {
                "answer%s" % qid: "",
                "answertype%s" % qid: type_code,
            },
        })

    form_data["questions"] = questions
    form_data["answerwqbid"] = ",".join(q["id"] for q in questions) + ("", ",")[bool(questions)]
    form_data["_font_encrypted"] = html_is_font_encrypted(html_text)
    return form_data
