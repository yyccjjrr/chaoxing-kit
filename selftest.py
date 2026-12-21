# -*- coding: utf-8 -*-
"""解析层 + 加密层的离线自检（不需要联网、不需要账号）。

跑法：python selftest.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cx import parse                                     # noqa: E402
from cx.crypto import AES128_CBC, ChaoxingLoginCipher, video_report_enc  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print("%-4s %s %s" % ("[OK]" if cond else "[!!]", name, extra))


# --------------------------------------------------------------------- AES
key = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
pt = bytes.fromhex("00112233445566778899aabbccddeeff")
aes = AES128_CBC(key, key)
check("AES-128 FIPS197 加密", aes.encrypt_block(pt).hex() == "69c4e0d86a7b0430d8cdb78070b4c55a")
check("AES-128 FIPS197 解密", aes.decrypt_block(bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")) == pt)

c = ChaoxingLoginCipher()
ok = all(c.decrypt(c.encrypt(s)) == s for s in ["123456", "", "p" * 16, "a" * 17, "中文口令"])
check("登录口令 AES-CBC/PKCS7 往返", ok)
check("登录密钥长度", len(c.AES_KEY) == 16, repr(c.AES_KEY))

# enc 签名：与 §逆向 明文串逐字段对齐
e = video_report_enc("111", "222", "work-333", "abc", 900, 900)
import hashlib
want = hashlib.md5(b"[111][222][work-333][abc][900000][d_yHJ!$pdA~5][900000][0_900]").hexdigest()
check("video enc 明文串", e == want, e)

# --------------------------------------------------------------------- 课程列表
COURSE_HTML = """
<html><body>
<div class="course" id="course_1" info="A" roleid="3">
  <input class="clazzId" value="C1001"/>
  <input class="courseId" value="90001"/>
  <a href="/mycourse/studentcourse?courseid=90001&clazzid=C1001&cpi=77&ut=s">
     <span class="course-name" title="高等数学（上）">高等数学（上）</span>
  </a>
  <p class="margint10" title="2024秋季">2024秋季</p>
  <p class="color3" title="张老师">张老师</p>
</div>
<div class="course" id="course_2" info="B" roleid="3">
  <a class="not-open-tip" href="#">未开放</a>
  <input class="clazzId" value="C1002"/>
  <input class="courseId" value="90002"/>
</div>
</body></html>
"""
cs = parse.parse_course_list(COURSE_HTML)
check("课程列表数量(过滤未开放)", len(cs) == 1, str(cs))
check("课程字段", cs and cs[0]["title"] == "高等数学（上）" and cs[0]["cpi"] == "77"
      and cs[0]["clazzId"] == "C1001" and cs[0]["courseId"] == "90001", str(cs[:1]))

FOLDER_HTML = """
<ul class="file-list">
  <li fileid="555"><input class="rename-input" value="专业课"/></li>
  <li fileid="556"><input class="rename-input" value="通识课"/></li>
  <li><input value="无fileid应忽略"/></li>
</ul>
"""
fs = parse.parse_course_folders(FOLDER_HTML)
check("课程文件夹", len(fs) == 2 and fs[0]["rename"] == "专业课", str(fs))

# --------------------------------------------------------------------- 章节
CHAPTER_HTML = """
<div class="chapter_unit">
  <ul>
    <li><div id="cur1001">
        <a class="clicktitle" href="#">1.1 极限的定义
        </a>
        <input class="knowledgeJobCount" value="2"/>
        <span class="bntHoverTips">已完成</span>
    </div></li>
    <li><div id="cur1002">
        <a class="clicktitle" href="#">1.2 极限的运算</a>
        <input class="knowledgeJobCount" value="1"/>
        <span class="bntHoverTips">解锁</span>
    </div></li>
  </ul>
</div>
"""
cp = parse.parse_chapters(CHAPTER_HTML)
check("章节点数量", len(cp["points"]) == 2, str(cp))
check("章节点字段", cp["points"][0]["id"] == "1001" and cp["points"][0]["has_finished"]
      and cp["points"][0]["title"] == "1.1 极限的定义", str(cp["points"][0]))
check("章节锁定识别", cp["hasLocked"] and cp["points"][1]["need_unlock"])

# --------------------------------------------------------------------- 任务点
CARDS_HTML = """
<html><head><script>
  var mArg = {"defaults":{"ktoken":"KT","mtEnc":"","reportTimeInterval":60,"defenc":"DE",
     "cardid":"1","cpi":"77","qnenc":"QE","knowledgeid":"1002"},
   "attachments":[
     {"jobid":"job-aaa","type":"video","objectId":"OBJ1","mid":"m1","otherInfo":"nodeId_1002-rt_d&courseId=1",
      "playTime":0,"property":{"name":"视频1","rt":"0.9"}},
     {"jobid":"job-bbb","type":"document","otherInfo":"nodeId_1002-x","jtoken":"JT",
      "property":{"name":"文档1","objectid":"OBJ2"}},
     {"jobid":"work-ccc","type":"workid","otherInfo":"nodeId_1002-y","enc":"ENC","property":{"name":"测验1"}},
     {"jobid":"job-ddd","type":"video","objectId":"OBJ9","otherInfo":"nodeId_1002-z",
      "property":{"name":"已过的视频","rt":"1"},"isPassed":true}
   ]};
</script></head><body></body></html>
"""
CARDS_HTML = CARDS_HTML.replace("\\n", "\n")
jobs, info = parse.parse_cards(CARDS_HTML)
check("mArg 解析", info.get("knowledgeid") == "1002" and info.get("ktoken") == "KT", str(info))
check("任务点数量(跳过已通过)", len(jobs) == 3, str([j["type"] for j in jobs]))
v = jobs[0]
check("视频任务点字段", v["type"] == "video" and v["jobid"] == "job-aaa"
      and v["objectid"] == "OBJ1" and v["otherinfo"] == "nodeId_1002-rt_d"
      and v["rt"] == "0.9", str(v))
check("文档/测验任务点", jobs[1]["jtoken"] == "JT" and jobs[2]["enc"] == "ENC")
check("章节未开放", parse.parse_cards("<html>章节未开放</html>")[1] == {"notOpen": True})
check("转码失败视频跳过", len([j for j in parse.parse_cards(
    CARDS_HTML.replace('"mid":"m1",', ""))[0] if j["type"] == "video"]) == 0)

# mArg 里带花括号/换行/引号不炸
tricky = CARDS_HTML.replace('"视频1"', '"视频 {含} 花 号"')
check("mArg 括号配平容错", len(parse.parse_cards(tricky)[0]) == 3)

# ---------------------------------------------------------------- 脏 mArg 容错
# 真实页面里 mArg 常常是 JS 字面量而非合法 JSON，标准 json.loads 会直接抛
# JSONDecodeError: Expecting property name enclosed in double quotes
DIRTY_CASES = {
    "未加引号的 key": """
        <script>var mArg = {
            defaults: {ktoken:"KT", knowledgeid:"1002", cpi:"77"},
            attachments: [
                {jobid:"job-a1", type:"video", objectId:"OBJ1", mid:"m1",
                 otherInfo:"nodeId_1002-rt_d", property:{name:"视频A"}},
                {jobid:"job-a2", type:"document", otherInfo:"nodeId_1002-b",
                 jtoken:"JT", property:{name:"文档A"}}
            ]
        };</script>""",
    "单引号 + 尾随逗号": """
        <script>var mArg = {
            'defaults': {'ktoken':'KT','knowledgeid':'1002','cpi':'77',},
            'attachments': [
                {'jobid':'job-b1','type':'video','objectId':'OBJ1','mid':'m1',
                 'otherInfo':'nodeId_1002-rt_d','property':{'name':'视频B'},},
            ],
        };</script>""",
    "带 // 与 /* */ 注释": """
        <script>
        // 任务点配置
        var mArg = {
            /* 基础信息 */
            "defaults": {"ktoken":"KT","knowledgeid":"1002","cpi":"77"},
            "attachments": [   // 列表
                {"jobid":"job-c1","type":"video","objectId":"OBJ1","mid":"m1",
                 "otherInfo":"nodeId_1002-rt_d","property":{"name":"视频C"}}
            ]
        };</script>""",
    "mArg 前先出现 function 体": """
        <script>
        var helper = function(){
            return "nothing";
        };
        var mArg = {"defaults":{"ktoken":"KT","knowledgeid":"1002","cpi":"77"},
            "attachments":[{"jobid":"job-d1","type":"read","otherInfo":"nodeId_1002-e",
                            "jtoken":"JT","property":{"title":"阅读D","read":false}}]};
        </script>""",
    "undefined / NaN / 无多余空白": """
        <script>mArg={defaults:{ktoken:"KT",knowledgeid:"1002",cpi:"77"},
            attachments:[{jobid:"job-e1",type:"workid",otherInfo:"nodeId_1002-f",
                          enc:"ENC",property:{name:"测验E"},playTime:undefined}]};</script>""",
    "job 字段内嵌带引号的 HTML": """
        <script>var mArg = {"defaults":{"ktoken":"KT","knowledgeid":"1002","cpi":"77"},
            "attachments":[{"jobid":"job-f1","type":"video","objectId":"OBJ1","mid":"m1",
              "job":"<div class='x'>播放</div>","otherInfo":"nodeId_1002-rt_d",
              "property":{"name":"视频F"}}]};</script>""",
}
for _name, _html in DIRTY_CASES.items():
    _jobs, _info = parse.parse_cards(_html)
    check("脏 mArg · %s" % _name,
          _info.get("knowledgeid") == "1002" and len(_jobs) >= 1
          and not _info.get("_parse_error"),
          "jobs=%s err=%s" % ([j["type"] for j in _jobs], _info.get("_parse_error")))

# 彻底无法解析时必须报错而不是静默返回空（否则用户只看到「无待办任务点」）
_bad_jobs, _bad_info = parse.parse_cards("<script>var mArg = {{{{ </script>"
                                         "<script>attachments:</script>")
check("坏页面必须显式报 _parse_error", _bad_info.get("_parse_error") is not None,
      str(_bad_info))

# 断言 on_error 回调被触发并能拿到原始片段
_seen = {}
parse.parse_cards("<script>mArg={a:1,b:2};</script><script>\"attachments\":1</script>",
                  on_error=lambda r, s: _seen.update({"r": r, "s": s}))
check("on_error 回调可拿到失败原因", _seen.get("r") is not None, str(_seen.get("r"))[:90])

# --------------------------------------------------------------------- 测验页
WORK_HTML = """
<html><head><style id="cxSecretStyle"></style></head><body>
<form action="/work/addStudentWorkNew" method="post">
  <input name="pyFlag" value=""/>
  <input name="workId" value="800"/>
  <input name="knowledgeid" value="1002"/>
  <input name="ktoken" value="KT"/>
  <input name="cpi" value="77"/>
  <input name="clazzId" value="C1001"/>
  <input name="courseid" value="90001"/>
  <div class="singleQuesId" data="7001">
    <div class="TiMu" data="0">
      <div class="Zy_TItle"><div class="clearfix"><i>1.</i>函数在某点连续的定义是？</div></div>
      <ul><li aria-label="A.极限存在">A.极限存在</li><li aria-label="B.左右极限相等且等于函数值">B.左右极限相等且等于函数值</li></ul>
    </div>
  </div>
  <div class="singleQuesId" data="7002">
    <div class="TiMu" data="1">
      <div class="Zy_TItle"><div class="clearfix"><i>2.</i>下列哪些是连续函数的性质？</div></div>
      <ul><li aria-label="A.介值性">A.介值性</li><li aria-label="B.有界性">B.有界性</li></ul>
    </div>
  </div>
  <div class="singleQuesId" data="7003">
    <div class="TiMu" data="3">
      <div class="Zy_TItle"><div class="clearfix"><i>3.</i>连续函数一定可导。</div></div>
      <ul><li aria-label="A.正确">A.正确</li></ul>
    </div>
  </div>
</form></body></html>
"""
wp = parse.parse_work_page(WORK_HTML)
check("测验表单隐藏字段", wp.get("workId") == "800" and wp.get("ktoken") == "KT", str(
    {k: v for k, v in wp.items() if k != "questions"}))
check("题目数量", len(wp["questions"]) == 3)
check("题目类型映射", [q["type"] for q in wp["questions"]] == ["single", "multiple", "judgement"],
      str([q["type"] for q in wp["questions"]]))
check("选项切分", wp["questions"][0]["options"].split("\n") == ["A.极限存在", "B.左右极限相等且等于函数值"],
      repr(wp["questions"][0]["options"]))
check("answerField 初始化", wp["questions"][0]["answerField"]["answertype7001"] == "0")
check("answerwqbid", wp["answerwqbid"] == "7001,7002,7003,", repr(wp["answerwqbid"]))
check("字体加密识别", wp["_font_encrypted"] is True)

# --------------------------------------------------------------------- 汇总
print("\n%s\n通过 %d / 失败 %d" % ("-" * 46, len(PASS), len(FAIL)))
if FAIL:
    print("失败项: " + ", ".join(FAIL))
sys.exit(1 if FAIL else 0)
