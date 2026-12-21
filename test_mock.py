# -*- coding: utf-8 -*-
"""端到端集成测试：本地 mock 掉超星全部端点，跑完整 Engine。

覆盖：
  * AES 登录报文 → mock 侧解密校验
  * 课程/文件夹/章节/任务点 解析 → 引擎遍历
  * 视频 enc 签名 → mock 侧按算法重算比对（不一致就返回 403）
  * 视频「快进试探」与「拟真播放」两条路径
  * 403（验证码拦截）连续出现时的放弃逻辑
  * 文档 / 阅读 / 测验（题库命中 + 覆盖率阈值 + 保存/提交分支）
  * 状态落盘与断点续跑

跑法：python test_mock.py
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from cx import parse                                            # noqa: E402
from cx.api import ChaoxingClient                               # noqa: E402
from cx.crypto import AES128_CBC                                # noqa: E402
from cx.engine import Engine, LocalJsonSource, Logger, State, StudyConfig  # noqa: E402
from cx.http import Session                                     # noqa: E402

PASS, FAIL = [], []
SERVER_STATE = {
    "video_calls": {},     # jobid -> 次数
    "enc_ok": True,
    "require_simulate": False,
    "always_403": False,
    "work_payload": None,
    "seen": [],
    "dirty_chapters": set(),    # 这些 knowledgeid 返回「未加引号 key」的 JS 字面量（应能解析）
    "unparseable_chapters": set(),  # 这些 knowledgeid 返回被截断的脏页面（应跳过本章）
    "extra_chapter": False,     # 是否追加一个 cur1003 章节
}


def check(name, cond, extra=""):
    (PASS if cond else FAIL).append(name)
    print("%-4s %s %s" % ("[OK]" if cond else "[!!]", name, extra))


# ---------------------------------------------------------------------------
# 静态页面
# ---------------------------------------------------------------------------
COURSE_LIST = """
<html><body>
<div class="course" id="c1" info="A" roleid="3">
  <input class="clazzId" value="CLZ1"/><input class="courseId" value="90001"/>
  <a href="/mycourse/studentcourse?courseid=90001&clazzid=CLZ1&cpi=77&ut=s">
    <span class="course-name" title="高等数学（上）">高等数学（上）</span></a>
  <p class="margint10" title="2024秋"/><p class="color3" title="张老师"/>
</div></body></html>
"""

INTERACTION = """
<ul class="file-list"><li fileid="555"><input class="rename-input" value="专业课"/></li></ul>
"""

CHAPTERS_HEAD = """
<div class="chapter_unit"><ul>
  <li><div id="cur1001">
      <a class="clicktitle" href="#">1.1 极限</a>
      <input class="knowledgeJobCount" value="4"/>
  </div></li>
  <li><div id="cur1002">
      <a class="clicktitle" href="#">1.2 已完成的章节</a>
      <input class="knowledgeJobCount" value="1"/>
      <span class="bntHoverTips">已完成</span>
  </div></li>
"""

CHAPTERS_TAIL = """</ul></div>"""

CHAPTER_1003 = """
  <li><div id="cur1003">
      <a class="clicktitle" href="#">1.3 脏数据章节</a>
      <input class="knowledgeJobCount" value="1"/>
  </div></li>
"""

# 场景 A：真实页面里 mArg 常是 JS 字面量（未加引号的 key）。
# 标准 json.loads 会直接抛 JSONDecodeError: Expecting property name enclosed in
# double quotes —— 这就是线上那次「课程处理异常，已跳过」的根因，现在必须能解析。
DIRTY_CARDS = """<html><head><script>
var mArg = {
    defaults: {ktoken:"KT", knowledgeid:"1003", cpi:"77"},
    attachments: [
        {jobid:"job-x1", type:"video", objectId:"OBJX", mid:"mx",
         otherInfo:"nodeId_1003-rt_d", property:{name:"脏页面视频"}}
    ]
};</script></head><body></body></html>"""

# 场景 B：页面被截断/结构彻底坏掉，任何容错都救不回来 —— 应显式报错、只跳过本章。
# 注意必须保留 attachments: 锚点，否则会被当成「正常空页面」。
UNPARSEABLE_CARDS = """<html><head><script>
var mArg = {"defaults":{"ktoken":"KT","knowledgeid":"1003","cpi":"77"},
  "attachments":[{"jobid":"job-bad","type":"video","objectId":"OBJZ","mid":"mz",
   "otherInfo":"nodeId_1003-rt_d","property":{"name":"截断","broken":</script>
</head><body></body></html>"""


def chapters_html():
    html = CHAPTERS_HEAD
    if SERVER_STATE["extra_chapter"]:
        html += CHAPTER_1003
    return html + CHAPTERS_TAIL


def cards_html(num, knowledgeid="1001"):
    if num != 0:
        return "<html><body>no more</body></html>"
    if knowledgeid in SERVER_STATE["unparseable_chapters"]:
        return UNPARSEABLE_CARDS
    if knowledgeid in SERVER_STATE["dirty_chapters"]:
        return DIRTY_CARDS
    return """<html><head><script>
var mArg = {"defaults":{"ktoken":"KT","cpi":"77","qnenc":"QE","knowledgeid":"1001",
            "reportTimeInterval":60},
 "attachments":[
  {"jobid":"job-v1","type":"video","objectId":"OBJ1","mid":"m1",
   "otherInfo":"nodeId_1001-rt_d","playTime":0,
   "property":{"name":"视频1","rt":"0.9"}},
  {"jobid":"job-d1","type":"document","otherInfo":"nodeId_1001-a","jtoken":"JT",
   "property":{"name":"文档1","objectid":"OBJ2"}},
  {"type":"read","otherInfo":"nodeId_1001-b","jobid":"job-r1","jtoken":"JT2",
   "property":{"title":"阅读1","read":false}},
  {"jobid":"work-w1","type":"workid","otherInfo":"nodeId_1001-c","enc":"ENCW",
   "property":{"name":"章节测验"}}
 ]};
</script></head><body></body></html>""".replace("\\n", "\n")


WORK_PAGE = """<html><body>
<form action="/mooc-ans/work/addStudentWorkNew" method="post">
  <input name="pyFlag" value=""/><input name="workId" value="w1"/>
  <input name="knowledgeid" value="1001"/><input name="ktoken" value="KT"/>
  <input name="cpi" value="77"/><input name="clazzId" value="CLZ1"/>
  <input name="courseid" value="90001"/>
  <div class="singleQuesId" data="7101">
    <div class="TiMu" data="0">
      <div class="Zy_TItle"><i>1.</i>函数在某点连续的定义是什么</div>
      <ul><li aria-label="A.极限存在">A.极限存在</li>
          <li aria-label="B.左右极限相等且等于函数值">B.左右极限相等且等于函数值</li></ul>
    </div>
  </div>
  <div class="singleQuesId" data="7102">
    <div class="TiMu" data="3">
      <div class="Zy_TItle"><i>2.</i>连续函数一定可导</div>
      <ul><li aria-label="A.正确">A.正确</li><li aria-label="B.错误">B.错误</li></ul>
    </div>
  </div>
</form></body></html>"""


# ---------------------------------------------------------------------------
# mock server
# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, body: str, status: int = 200, ctype: str = "text/html; charset=utf-8",
              cookies=()):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for c in cookies:
            self.send_header("Set-Cookie", c)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, status=200, cookies=()):
        self._send(json.dumps(obj, ensure_ascii=False), status,
                   "application/json; charset=utf-8", cookies)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n).decode("utf-8") if n else ""

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        p = u.path.rstrip("/") or "/"
        SERVER_STATE["seen"].append(("GET", p))

        # ---- passport / sso
        if p == "/apis/login/userLogin4Uname.do":
            return self._json({"result": 1, "msg": {"puid": 123456}})
        if p == "/mooc/accountManage":
            return self._send('<input id="messageName" value="测试同学"/>')
        if p == "/login":
            return self._send("<html>login</html>", cookies=["route=mock; Path=/"])

        # ---- mooc2
        if p == "/mooc2-ans/visit/interaction":
            return self._send(INTERACTION)
        if p == "/mooc2-ans/mycourse/studentcourse":
            return self._send(chapters_html())

        # ---- 视频
        if p.startswith("/ananas/status/"):
            return self._json({"status": "success", "dtoken": "DTOKEN1",
                               "duration": 30, "objectId": p.rsplit("/", 1)[-1]})
        if p.startswith("/mooc-ans/multimedia/log/a/"):
            return self._video_log(q)

        # ---- 文档 / 阅读
        if p == "/ananas/job/document":
            return self._send("任务点已完成，成功")
        if p == "/ananas/job/readv2":
            return self._json({"msg": "阅读任务学习成功"})

        # ---- 章节任务点
        if p == "/mooc-ans/knowledge/cards":
            return self._send(cards_html(int(q.get("num", 0)), q.get("knowledgeid", "1001")))

        # ---- 测验
        if p == "/mooc-ans/api/work":
            return self._send(WORK_PAGE)

        # ---- 其它
        if p == "/mooc-ans/mycourse/studentstudyAjax":
            return self._send("ok")
        if p == "/api/monitor":
            return self._send("jsonp1({});", ctype="application/javascript")
        if p == "/v2/apis/active/student/activelist":
            return self._json({"data": {"activeList": []}})
        return self._send("not found", 404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path.rstrip("/") or "/"
        SERVER_STATE["seen"].append(("POST", p))
        body = self._body()
        form = dict(urllib.parse.parse_qsl(body))

        if p == "/fanyalogin":
            # 服务端侧验证 AES 报文：解出来的必须是原始账号密码
            try:
                aes = AES128_CBC(b"u2oh6Vu^HWe4_AES", b"u2oh6Vu^HWe4_AES")
                uname = aes.decrypt(base64.b64decode(form["uname"])).decode()
                pwd = aes.decrypt(base64.b64decode(form["password"])).decode()
                ok = uname == "18800000000" and pwd == "Passw0rd!"
            except Exception as e:
                ok = False
            if not ok:
                return self._json({"status": False, "msg2": "AES 报文不合法"})
            return self._json({"status": True, "msg": "登录成功"},
                              cookies=["_uid=123456; Path=/", "fid=1024; Path=/"])

        if p == "/mooc2-ans/visit/courselistdata":
            return self._send(COURSE_LIST)

        if p == "/mooc-ans/work/addStudentWorkNew":
            SERVER_STATE["work_payload"] = form
            return self._json({"status": True, "msg": "保存成功"})

        return self._send("not found", 404)

    # ---------------- 视频上报：核心校验 ----------------
    def _video_log(self, q):
        jid = q.get("jobid", "")
        SERVER_STATE["video_calls"][jid] = SERVER_STATE["video_calls"].get(jid, 0) + 1
        if SERVER_STATE["always_403"]:
            return self._send("<html>验证码</html>", 403)

        # 用与客户端完全相同的算法重算 enc，不一致就当作非法请求
        try:
            expected = hashlib.md5((
                "[%s][%s][%s][%s][%d][d_yHJ!$pdA~5][%d][0_%s]"
                % (q["clazzId"], q["userid"], q["jobid"], q["objectId"],
                   int(q["playingTime"]) * 1000, int(q["duration"]) * 1000, q["duration"])
            ).encode()).hexdigest()
        except Exception:
            return self._send("bad params", 400)
        if expected != q.get("enc"):
            SERVER_STATE["enc_ok"] = False
            return self._send("<html>enc 校验失败</html>", 403)

        if SERVER_STATE["require_simulate"] and SERVER_STATE["video_calls"][jid] <= 2:
            return self._json({"isPassed": False, "msg": "进度不足"})

        passed = int(q["playingTime"]) >= int(q["duration"])
        if SERVER_STATE["require_simulate"] and SERVER_STATE["video_calls"][jid] < 4:
            passed = False
        return self._json({"isPassed": passed, "msg": "ok" if passed else "进度不足"})


def start_server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


# ---------------------------------------------------------------------------
def make_client(base, log, dump_dir=None):
    eps = {k: base for k in ("mooc1", "mooc2", "passport", "mobile", "detect", "sso")}
    return ChaoxingClient(Session(timeout=10, retries=1), log, endpoints=eps,
                          dump_dir=dump_dir)


def reset(require_simulate=False, always_403=False, extra_chapter=False,
          dirty=(), unparseable=()):
    SERVER_STATE.update({"video_calls": {}, "require_simulate": require_simulate,
                         "always_403": always_403, "enc_ok": True,
                         "work_payload": None, "seen": [],
                         "extra_chapter": extra_chapter,
                         "dirty_chapters": set(dirty),
                         "unparseable_chapters": set(unparseable)})


def make_engine(base, log, tmpdir, **over):
    cfg = StudyConfig(
        speed=200.0, video_mode="auto", fast_probe=True, report_interval=(0, 0),
        video_log_rate_limit=0.0, rate_limit=0.0, max_forbidden=2,
        course_include=[], course_exclude=[],
    )
    for k, v in over.items():
        setattr(cfg, k, v)
    state = State(os.path.join(tmpdir, "state.json"))
    answer = LocalJsonSource(os.path.join(HERE, "answers.json"), log)
    client = make_client(base, log, dump_dir=os.path.join(tmpdir, "debug"))
    res = client.login("18800000000", "Passw0rd!")
    check("登录成功（服务端解出 AES 明文）", res["status"] is True, str(res))
    engine = Engine(client, cfg, state, answer, log)
    return engine, state, client


def main():
    srv, base = start_server()
    tmpdir = os.path.join(HERE, ".testtmp")
    if os.path.isdir(tmpdir):
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)
    os.makedirs(tmpdir, exist_ok=True)
    log = Logger("WARN")
    try:
        # ================= 用例 1：完整刷一轮（快进路径） =================
        reset()
        engine, state, client = make_engine(base, log, tmpdir)
        stats = engine.run()
        check("enc 签名服务端校验通过", SERVER_STATE["enc_ok"])
        check("视频完成（快进）", stats["video"] == 1, str(stats))
        check("文档完成", stats["document"] == 1, str(stats))
        check("阅读完成", stats["read"] == 1, str(stats))
        check("测验完成", stats["work"] == 1, str(stats))
        check("已提交测验(未保存=提交，空值字段被 parse_qsl 丢弃)",
              SERVER_STATE["work_payload"] is not None
              and SERVER_STATE["work_payload"].get("pyFlag", "") != "1",
              str(SERVER_STATE["work_payload"] and
                  {k: v for k, v in SERVER_STATE["work_payload"].items()
                   if k == "pyFlag" or k.startswith("answer")}))
        check("题库命中单选答案为 B",
              (SERVER_STATE["work_payload"] or {}).get("answer7101") == "B",
              repr((SERVER_STATE["work_payload"] or {}).get("answer7101")))
        check("题库命中判断答案为 false",
              (SERVER_STATE["work_payload"] or {}).get("answer7102") == "false",
              repr((SERVER_STATE["work_payload"] or {}).get("answer7102")))
        check("章节访问计数已打点", ("GET", "/mooc-ans/mycourse/studentstudyAjax")
              in SERVER_STATE["seen"])
        check("detect 心跳已发送", ("GET", "/api/monitor") in SERVER_STATE["seen"])
        check("未触发无谓的二次上报", SERVER_STATE["video_calls"].get("job-v1", 0) <= 3,
              "calls=%s" % SERVER_STATE["video_calls"])

        # ================= 用例 2：断点续跑 =================
        reset()
        engine2, state2, _ = make_engine(base, log, tmpdir)
        stats2 = engine2.run()
        check("第二轮全部命中 state，不再重复提交",
              sum(stats2.get(k, 0) for k in ("video", "document", "read", "work")) == 0
              and SERVER_STATE["work_payload"] is None, str(stats2))

        # ================= 用例 3：拟真播放路径 =================
        reset(require_simulate=True)
        engine3, state3, _ = make_engine(base, log, tmpdir, video_mode="simulate")
        engine3.state.data["finished"] = {}
        stats3 = engine3.run()
        check("拟真模式视频完成", stats3["video"] == 1, str(stats3))
        check("拟真模式上报次数 > 快进", SERVER_STATE["video_calls"].get("job-v1", 0) >= 3,
              "calls=%s" % SERVER_STATE["video_calls"])

        # ================= 用例 4：403 放弃 =================
        reset(always_403=True)
        engine4, state4, _ = make_engine(base, log, tmpdir)
        engine4.state.data["finished"] = {}
        stats4 = engine4.run()
        check("连续 403 后放弃视频并计失败", stats4["video"] == 0 and stats4["failed"] >= 1,
              str(stats4))

        # ================= 用例 5：覆盖率不足只保存 =================
        reset()
        engine5, state5, _ = make_engine(base, log, tmpdir, work_submit_threshold=101.0)
        engine5.state.data["finished"] = {}
        engine5.run()
        check("覆盖率未达标 → pyFlag=1（仅保存）",
              (SERVER_STATE["work_payload"] or {}).get("pyFlag") == "1",
              repr((SERVER_STATE["work_payload"] or {}).get("pyFlag")))

        # ================= 用例 6：dry-run 零副作用 =================
        reset()
        engine6, state6, _ = make_engine(base, log, tmpdir, dry_run=True)
        engine6.state.data["finished"] = {}
        engine6.run()
        check("dry-run 不提交测验", SERVER_STATE["work_payload"] is None)
        check("dry-run 不上报视频", not SERVER_STATE["video_calls"])
        check("dry-run 不访问章节", ("GET", "/mooc-ans/mycourse/studentstudyAjax")
              not in SERVER_STATE["seen"])
        check("dry-run 不写 state（否则会把任务点伪装成已完成）",
              engine6.state.data["finished"] == {}, str(engine6.state.data["finished"]))

        # ================= 用例 6b：ignore_state 以平台为准重新核对 =================
        reset()
        engine6b, state6b, _ = make_engine(base, log, tmpdir, ignore_state=True)
        engine6b.state.data["finished"] = {}          # state 认为没做过
        engine6b.run()
        first_video_calls = SERVER_STATE["video_calls"].get("job-v1", 0)
        check("ignore_state 模式下会重新上报已记录的任务点",
              first_video_calls >= 1, "calls=%s" % first_video_calls)

        # ================= 用例 7：章节未开放 =================
        reset()
        orig_cards = globals()["cards_html"]
        globals()["cards_html"] = lambda num: "<html><body>章节未开放</body></html>"
        try:
            engine7, state7, _ = make_engine(base, log, tmpdir)
            engine7.state.data["finished"] = {}
            stats7 = engine7.run()
            check("章节未开放不炸且无产出",
                  stats7["video"] == 0 and stats7["document"] == 0, str(stats7))
        finally:
            globals()["cards_html"] = orig_cards

        # ===== 用例 8：线上故障回归 —— 未加引号 key 的 mArg 必须能解析 =====
        reset(extra_chapter=True, dirty={"1003"})
        engine8, state8, client8 = make_engine(base, log, tmpdir)
        engine8.state.data["finished"] = {}
        stats8 = engine8.run()
        check("脏 mArg 章节被正常刷掉（不再是「课程处理异常，已跳过」）",
              stats8["video"] == 2 and stats8["document"] == 1
              and stats8["read"] == 1 and stats8["work"] == 1 and stats8["failed"] == 0,
              str(stats8))
        check("脏章节的视频确实上报过",
              SERVER_STATE["video_calls"].get("job-x1", 0) >= 1,
              "calls=%s" % SERVER_STATE["video_calls"])
        check("脏章节已记入 state",
              "90001:CLZ1:1003:job-x1" in engine8.state.data["finished"],
              str([k for k in engine8.state.data["finished"] if ":1003:" in k]))

        # ===== 用例 9：真·无法解析的脏页面 → 只跳过本章，不拖垮整门课 =====
        reset(extra_chapter=True, unparseable={"1003"})
        engine9, state9, client9 = make_engine(base, log, tmpdir)
        engine9.state.data["finished"] = {}
        stats9 = engine9.run()
        check("截断页面只跳过本章，好章节照常完成",
              stats9["video"] == 1 and stats9["document"] == 1
              and stats9["read"] == 1 and stats9["work"] == 1 and stats9["failed"] == 1,
              str(stats9))
        dbg = os.path.join(tmpdir, "debug")
        dumped = sorted(n for n in (os.listdir(dbg) if os.path.isdir(dbg) else [])
                        if "-span-" not in n)
        check("无法解析的原始页面已落盘到 debug/（且每章只落一份）",
              len([n for n in dumped if "cards-CLZ1-1003" in n]) == 1,
              str([n for n in dumped if "cards-CLZ1-1003" in n]))
        check("无法解析的章节不写 state（下轮会重试）",
              not any(":1003:" in k for k in engine9.state.data["finished"]),
              str([k for k in engine9.state.data["finished"] if ":1003:" in k]))
        check("正常章节不会因为落盘而误报",
              not any("cards-CLZ1-1001" in n for n in dumped),
              str([n for n in dumped if "cards-CLZ1-1001" in n]))

    finally:
        srv.shutdown()
        log.close()

    print("\n%s\n通过 %d / 失败 %d" % ("-" * 46, len(PASS), len(FAIL)))
    if FAIL:
        print("失败项: " + ", ".join(FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
