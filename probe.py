# -*- coding: utf-8 -*-
"""联网探针：用真实端点验证 HTTP 层与解析层（不需要账号）。"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cx.http import Session          # noqa: E402
from cx import parse                 # noqa: E402

s = Session(timeout=25, retries=2)

r = s.post(
    "https://mooc2-ans.chaoxing.com/mooc2-ans/visit/courselistdata",
    data={"courseType": 1, "courseFolderId": 0, "query": "", "superstarClass": 0},
    headers={"Referer": "https://mooc2-ans.chaoxing.com/mooc2-ans/visit/interaction"
                        "?moocDomain=https://mooc1-1.chaoxing.com/mooc-ans"},
)
html = r.text
with open("fixtures-courselist.html", "w", encoding="utf-8") as f:
    f.write(html)

title = re.search(r"<title>(.*?)</title>", html, re.S)
print("HTTP         :", r.status_code, len(html), "bytes")
print("title        :", (title.group(1).strip()[:80] if title else "(none)"))
print("redirect到登录:", "passport2" in html or "fanyalogin" in html)
print("DOM 节点数   :", sum(1 for _ in parse.parse_html(html).walk()))
print("class=course :", len(re.findall(r'class="course"', html)))
print("clazzId出现  :", html.count("clazzId"))
print("parse_course_list ->", len(parse.parse_course_list(html)))
print("parse_course_folders ->", len(parse.parse_course_folders(html)))

r2 = s.get("https://mooc2-ans.chaoxing.com/mooc2-ans/visit/interaction")
with open("fixtures-interaction.html", "w", encoding="utf-8") as f:
    f.write(r2.text)
print("interaction  :", r2.status_code, len(r2.text),
      "| file-list:", len(re.findall(r'class="file-list"', r2.text)))

r3 = s.get("https://mooc1.chaoxing.com/ananas/status/00000000000000000000000000000000?k=1024&flag=normal")
print("ananas/status:", r3.status_code, r3.text[:120].replace("\n", " "))
