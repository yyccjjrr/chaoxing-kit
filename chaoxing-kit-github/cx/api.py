# -*- coding: utf-8 -*-
"""超星/学习通 协议层。

所有接口路径与参数来自对 mooc1.chaoxing.com / mooc2-ans.chaoxing.com /
passport2.chaoxing.com / mobilelearn.chaoxing.com / detect.chaoxing.com 的抓包与
前端 JS 分析，字段语义见 README「接口速查」章节。

域名可通过 endpoints 覆盖（超星有 mooc1 / mooc1-1 / mooc1-2 等多套反代，
某些网络环境下其中一套不通；也方便接本地 mock 做回归测试）。

设计约定：
  * 每个方法只做一次「请求 + 解析」，不做重试编排（编排在 engine 层）
  * 任何 4xx 都不抛异常，通过返回值交给上层决策
"""
from __future__ import annotations

import json
import os
import random
import re
import string
import time
from typing import Any, Dict, List, Optional, Tuple

from . import parse
from .crypto import ChaoxingLoginCipher, video_report_enc
from .http import AUDIO_HEADERS, Session, VIDEO_HEADERS

DEFAULT_ENDPOINTS = {
    "mooc1": "https://mooc1.chaoxing.com",
    "mooc2": "https://mooc2-ans.chaoxing.com",
    "passport": "https://passport2.chaoxing.com",
    "mobile": "https://mobilelearn.chaoxing.com",
    "detect": "https://detect.chaoxing.com",
    "sso": "https://sso.chaoxing.com",
}

CARDS_VERSION = "2025-0424-1038-3"


def ts_ms() -> int:
    return int(time.time() * 1000)


def rand_jsonp() -> str:
    return "jsonp%d%d" % (random.randint(1, 9), random.randint(10 ** 18, 10 ** 19 - 1))


class ChaoxingError(RuntimeError):
    pass


class ChaoxingClient:
    def __init__(self, session: Optional[Session] = None, logger=None,
                 endpoints: Optional[Dict[str, str]] = None,
                 dump_dir: Optional[str] = None, dump_all: bool = False):
        self.s = session or Session()
        self.cipher = ChaoxingLoginCipher()
        self.log = logger or (lambda msg, level="INFO": None)
        self.EP = dict(DEFAULT_ENDPOINTS)
        if endpoints:
            self.EP.update(endpoints)
        self.dump_dir = dump_dir
        self.dump_all = dump_all
        self._uid: Optional[str] = None
        self._fid: Optional[str] = None
        self.realname: str = ""

    # ------------------------------------------------------------------ 落盘
    def dump(self, name: str, text: str) -> Optional[str]:
        """把原始响应写到 debug/ 目录，供排查页面结构变化。"""
        if not self.dump_dir:
            return None
        try:
            os.makedirs(self.dump_dir, exist_ok=True)
            path = os.path.join(self.dump_dir, "%s-%d.html" % (name, ts_ms()))
            with open(path, "w", encoding="utf-8") as f:
                f.write(text or "")
            self.log("原始响应已保存: %s" % path, "DEBUG")
            return path
        except Exception:
            return None

    # ================================================================= 登录
    def login(self, username: str = "", password: str = "",
              cookie_string: str = "") -> Dict[str, Any]:
        if cookie_string:
            self.s.load_cookie_string(cookie_string)
        if not self.validate_session():
            if not (username and password):
                return {"status": False, "msg": "cookie 失效且未提供账号密码"}
            res = self.login_with_password(username, password)
            if not res["status"]:
                return res
        self.realname = self.get_name()
        return {"status": True, "msg": "登录成功", "name": self.realname or "未知"}

    def login_with_password(self, username: str, password: str) -> Dict[str, Any]:
        """AES 加密后 POST /fanyalogin（与网页端登录报文完全一致）。"""
        try:
            self.s.get(self.EP["passport"] + "/login?fid=&refer=https%3A%2F%2Fi.chaoxing.com")
        except Exception:
            pass
        data = {
            "fid": "-1",
            "uname": self.cipher.encrypt(username),
            "password": self.cipher.encrypt(password),
            "refer": "https%3A%2F%2Fi.chaoxing.com",
            "t": "true",
            "forbidotherlogin": "0",
            "validate": "",
            "doubleFactorLogin": "0",
            "independentId": "0",
        }
        r = self.s.post(self.EP["passport"] + "/fanyalogin", data=data)
        try:
            j = r.json()
        except Exception:
            return {"status": False,
                    "msg": "登录响应无法解析（可能触发滑块验证）: %s" % r.text[:160]}
        if j.get("status") is True:
            self._uid = None
            self._fid = None
            return {"status": True, "msg": "登录成功"}
        return {"status": False, "msg": str(j.get("msg2") or j.get("msg") or j)}

    def validate_session(self) -> bool:
        try:
            r = self.s.get(self.EP["sso"] + "/apis/login/userLogin4Uname.do")
            return r.status_code == 200 and r.json().get("result") == 1
        except Exception:
            return False

    def get_name(self) -> str:
        try:
            r = self.s.get(self.EP["passport"] + "/mooc/accountManage")
            for pat in (r'id="messageName"\s+value="([^"]*)"',
                        r'name="messageName"[^>]*value="([^"]*)"'):
                m = re.search(pat, r.text)
                if m:
                    return m.group(1).strip()
        except Exception:
            pass
        return ""

    def get_uid(self) -> str:
        if self._uid:
            return self._uid
        ck = self.s.cookies_dict()
        for k in ("_uid", "UID", "uid"):
            if ck.get(k):
                self._uid = str(ck[k])
                return self._uid
        try:
            j = self.s.get(self.EP["sso"] + "/apis/login/userLogin4Uname.do").json()
            if j.get("result") == 1:
                self._uid = str(j["msg"]["puid"])
                return self._uid
        except Exception:
            pass
        raise ChaoxingError("无法获取 uid，请确认 cookie 含 _uid")

    def get_fid(self) -> str:
        if self._fid:
            return self._fid
        self._fid = str(self.s.cookies_dict().get("fid") or "1024")
        return self._fid

    # ================================================================= 课程
    def get_course_list(self, include_folders: bool = True) -> List[Dict[str, Any]]:
        url = self.EP["mooc2"] + "/mooc2-ans/visit/courselistdata"
        headers = {
            "Referer": self.EP["mooc2"] + "/mooc2-ans/visit/interaction"
                       "?moocDomain=" + self.EP["mooc1"] + "/mooc-ans",
            "X-Requested-With": "XMLHttpRequest",
        }
        courses: List[Dict[str, Any]] = []

        def fetch(folder_id: Any) -> List[Dict[str, Any]]:
            r = self.s.post(url, data={"courseType": 1, "courseFolderId": folder_id,
                                       "query": "", "superstarClass": 0}, headers=headers)
            return parse.parse_course_list(r.text)

        courses += fetch(0)
        if include_folders:
            folders = parse.parse_course_folders(
                self.s.get(self.EP["mooc2"] + "/mooc2-ans/visit/interaction").text)
            for f in folders:
                self.log("进入课程文件夹: %s" % f["rename"], "DEBUG")
                courses += fetch(f["id"])

        seen, uniq = set(), []
        for c in courses:
            k = (c["courseId"], c["clazzId"])
            if k in seen:
                continue
            seen.add(k)
            uniq.append(c)
        return uniq

    def get_chapters(self, course: Dict[str, Any]) -> Dict[str, Any]:
        url = ("%s/mooc2-ans/mycourse/studentcourse?courseid=%s&clazzid=%s&cpi=%s&ut=s"
               % (self.EP["mooc2"], course["courseId"], course["clazzId"], course["cpi"]))
        return parse.parse_chapters(self.s.get(url).text)

    def _marg_error_hook(self, tag: str, html: str):
        """返回 on_error 回调：解析失败时把完整原始页面落盘，并回报路径。"""
        def hook(reason: str, span: Optional[str]):
            path = self.dump(tag, html)
            if span:
                self.dump(tag + "-span", span[:20000])
            self.log("mArg 解析失败(%s)：%s" % (tag, reason), "WARN")
            self.log("原始页面已保存到 %s（把这个文件发给开发者即可定位）"
                     % (path or "（未开启落盘，设 network.dump_html=true）"), "WARN")
        return hook

    def get_jobs(self, course: Dict[str, Any], point: Dict[str, Any],
                 max_num: int = 6) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """拉取章节任务点。超星对同一章节可能按 num 分页，逐个试探并合并。"""
        url = self.EP["mooc1"] + "/mooc-ans/knowledge/cards"
        jobs: List[Dict[str, Any]] = []
        info: Dict[str, Any] = {}
        seen = set()
        dumped = False
        for num in range(max_num + 1):
            r = self.s.get(url, params={
                "clazzid": course["clazzId"], "courseid": course["courseId"],
                "knowledgeid": point["id"], "ut": "s", "cpi": course["cpi"],
                "v": CARDS_VERSION, "mooc2": 1, "num": num,
            })
            if r.status_code != 200:
                continue
            if self.dump_all:
                self.dump("cards-%s-%s-num%s" % (course["clazzId"], point["id"], num), r.text)
            tag = "cards-%s-%s-num%s" % (course["clazzId"], point["id"], num)
            # 同一章节只落盘一次，避免 6 个 num 刷出 6 份同样的文件
            hook = None if dumped else self._marg_error_hook(tag, r.text)
            jl, ji = parse.parse_cards(r.text, on_error=hook)
            if ji.get("notOpen"):
                return [], ji
            if ji.get("_parse_error"):
                info["_parse_error"] = ji["_parse_error"]
                dumped = True
                break
            for j in jl:
                jid = j.get("jobid")
                if jid and jid not in seen:
                    seen.add(jid)
                    jobs.append(j)
            info.update(ji)
            if num > 0 and not jl:
                break
        return jobs, info

    # ================================================================ 视频
    def video_status(self, object_id: str, kind: str = "Video") -> Dict[str, Any]:
        headers = VIDEO_HEADERS if kind == "Video" else AUDIO_HEADERS
        r = self.s.get("%s/ananas/status/%s?k=%s&flag=normal"
                       % (self.EP["mooc1"], object_id, self.get_fid()), headers=headers)
        try:
            return r.json()
        except Exception:
            return {}

    def video_log(self, course: Dict[str, Any], job: Dict[str, Any], dtoken: str,
                  duration: int, playing_time: int, kind: str = "Video",
                  isdrag: int = 3, extra: Optional[dict] = None) -> Tuple[bool, int, str]:
        """上报一次播放进度。返回 (isPassed, http_status, body)。"""
        headers = VIDEO_HEADERS if kind == "Video" else AUDIO_HEADERS
        if "courseId" in str(job.get("otherinfo", "")):
            return False, -1, "otherinfo 含 courseId（转码失败视频），跳过"
        enc = video_report_enc(course["clazzId"], self.get_uid(), job["jobid"],
                               job["objectid"], playing_time, duration)
        params = {
            "clazzId": course["clazzId"],
            "playingTime": int(playing_time),
            "duration": int(duration),
            "clipTime": "0_%d" % int(duration),
            "objectId": job["objectid"],
            "otherInfo": job.get("otherinfo", ""),
            "courseId": course["courseId"],
            "jobid": job["jobid"],
            "userid": self.get_uid(),
            "isdrag": isdrag,
            "view": "pc",
            "enc": enc,
            "dtype": kind,
            "rt": self._resolve_rt(job),
            "_t": ts_ms(),
        }
        for key in ("videoFaceCaptureEnc", "attDuration", "attDurationEnc"):
            val = job.get(key)
            if val:
                params[key] = val
        if extra:
            params.update(extra)
        url = "%s/mooc-ans/multimedia/log/a/%s/%s" % (self.EP["mooc1"], course["cpi"], dtoken)
        r = self.s.get(url, params=params, headers=headers)
        try:
            body = r.json()
            return bool(body.get("isPassed")), r.status_code, json.dumps(body, ensure_ascii=False)
        except Exception:
            return False, r.status_code, r.text[:300]

    @staticmethod
    def _resolve_rt(job: Dict[str, Any]) -> str:
        rt = job.get("rt")
        if rt:
            return str(rt)
        m = re.search(r"-rt_([1d])", str(job.get("otherinfo", "")))
        if m:
            job["rt"] = "0.9" if m.group(1) == "d" else "1"
            return job["rt"]
        return "0.9"

    # ================================================================ 文档/阅读
    def study_document(self, course: Dict[str, Any], job: Dict[str, Any],
                       knowledgeid: str = "") -> Tuple[bool, str]:
        m = re.search(r"nodeId_(.*?)-", str(job.get("otherinfo", "")))
        kid = m.group(1) if m else str(knowledgeid or "")
        if not kid:
            return False, "无法解析 knowledgeid"
        url = ("%s/ananas/job/document?jobid=%s&knowledgeid=%s&courseid=%s&clazzid=%s"
               "&jtoken=%s&_dc=%d" % (self.EP["mooc1"], job["jobid"], kid,
                                      course["courseId"], course["clazzId"],
                                      job.get("jtoken", ""), ts_ms()))
        r = self.s.get(url)
        return (r.status_code == 200 and "成功" in r.text), r.text[:200]

    def study_read(self, course: Dict[str, Any], job: Dict[str, Any],
                   knowledgeid: str = "") -> Tuple[bool, str]:
        r = self.s.get(self.EP["mooc1"] + "/ananas/job/readv2", params={
            "jobid": job.get("jobid", ""),
            "knowledgeid": str(knowledgeid or ""),
            "jtoken": job.get("jtoken", ""),
            "courseid": course["courseId"],
            "clazzid": course["clazzId"],
        })
        try:
            ok = bool(r.json().get("msg"))
        except Exception:
            ok = r.status_code == 200
        return ok, r.text[:200]

    # ================================================================ 测验/作业
    def fetch_work(self, course: Dict[str, Any], job: Dict[str, Any],
                   job_info: Dict[str, Any]) -> Dict[str, Any]:
        params = {
            "api": "1",
            "workId": str(job.get("jobid", "")).replace("work-", ""),
            "jobid": job.get("jobid", ""),
            "originJobId": job.get("jobid", ""),
            "needRedirect": "true",
            "skipHeader": "true",
            "knowledgeid": str(job_info.get("knowledgeid", "")),
            "ktoken": job_info.get("ktoken", ""),
            "cpi": job_info.get("cpi", ""),
            "ut": "s",
            "clazzId": course["clazzId"],
            "type": "",
            "enc": job.get("enc", ""),
            "mooc2": "1",
            "courseid": course["courseId"],
        }
        r = self.s.get(self.EP["mooc1"] + "/mooc-ans/api/work", params=params)
        if "教师未创建完成" in r.text:
            return {"_skip": True, "msg": "教师未创建完成该测验"}
        data = parse.parse_work_page(r.text)
        if not data or not data.get("questions"):
            return {"_error": "解析不到题目", "raw": r.text[:400]}
        data["_url"] = self.EP["mooc1"] + "/mooc-ans/work/addStudentWorkNew"
        return data

    def submit_work(self, form: Dict[str, Any], save_only: bool = False) -> Tuple[bool, str]:
        payload = {k: v for k, v in form.items()
                   if not k.startswith("_") and k != "questions"}
        payload["pyFlag"] = "1" if save_only else ""
        r = self.s.post(self.EP["mooc1"] + "/mooc-ans/work/addStudentWorkNew",
                        data=payload, headers={
                            "X-Requested-With": "XMLHttpRequest",
                            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                            "Origin": self.EP["mooc1"],
                            "Referer": form.get("_url", self.EP["mooc1"]),
                            "Accept": "application/json, text/javascript, */*; q=0.01",
                        })
        try:
            j = r.json()
            return bool(j.get("status")), json.dumps(j, ensure_ascii=False)[:300]
        except Exception:
            return False, "HTTP %s %s" % (r.status_code, r.text[:200])

    # ================================================================ 章节访问
    def touch_chapter(self, course: Dict[str, Any], point: Dict[str, Any]) -> bool:
        r = self.s.get(self.EP["mooc1"] + "/mooc-ans/mycourse/studentstudyAjax", params={
            "courseId": course["courseId"], "clazzid": course["clazzId"],
            "chapterId": point["id"], "cpi": course["cpi"],
            "verificationcode": "", "mooc2": 1, "microTopicId": 0, "editorPreview": 0,
        })
        return r.status_code == 200

    def monitor_heartbeat(self, course: Dict[str, Any], point: Dict[str, Any]) -> None:
        """detect.chaoxing.com 浏览打点（JSONP）。缺失不影响任务点完成。"""
        referer = ("%s/mycourse/studentstudy?chapterId=%s&courseId=%s&clazzid=%s&cpi=%s&mooc2=1"
                   % (self.EP["mooc1"], point["id"], course["courseId"],
                      course["clazzId"], course["cpi"]))
        try:
            self.s.get(self.EP["detect"] + "/api/monitor", params={
                "version": ts_ms(), "refer": "http://i.mooc.chaoxing.com", "from": "",
                "fid": self.get_fid(), "jsoncallback": rand_jsonp(), "t": ts_ms(),
            }, headers={"Referer": referer}, timeout=5)
        except Exception:
            pass

    # ================================================================ 签到
    def get_activities(self, course: Dict[str, Any]) -> List[Dict[str, Any]]:
        r = self.s.get(self.EP["mobile"] + "/v2/apis/active/student/activelist", params={
            "fid": self.get_fid(), "courseId": course["courseId"],
            "classId": course["clazzId"], "_": ts_ms(),
        }, headers={
            "Referer": "%s/mycourse/studentcourse?courseid=%s&clazzid=%s"
                       % (self.EP["mooc2"], course["courseId"], course["clazzId"]),
            "X-Requested-With": "XMLHttpRequest",
        })
        try:
            return (r.json().get("data") or {}).get("activeList") or []
        except Exception:
            return []

    def sign(self, course: Dict[str, Any], activity: Dict[str, Any],
             lat: float = -1.0, lon: float = -1.0, address: str = "",
             sign_code: str = "") -> Tuple[bool, str]:
        active_id = activity.get("id") or activity.get("activeId")
        other_id = activity.get("otherId") or ""
        sign_type = activity.get("signType")
        if sign_type is None:
            sign_type = 2 if other_id else 0
        if activity.get("ifphoto") == 1:
            sign_type = 2

        params = {
            "activeId": active_id, "uid": self.get_uid(), "clientip": "",
            "useragent": "", "latitude": lat, "longitude": lon,
            "appType": "15", "fid": self.get_fid(), "name": self.realname,
        }
        if int(sign_type) == 4:
            params["address"] = address
        if int(sign_type) in (2, 5):
            if sign_code:
                params["signCode"] = sign_code
            elif other_id:
                params["enc"] = other_id

        try:
            self.s.get(self.EP["mobile"] + "/newsign/preSign", params={
                "courseId": course["courseId"], "classId": course["clazzId"],
                "activePrimaryId": active_id, "general": 1, "sys": 0, "ls": 1,
                "appType": 15, "activeId": active_id, "uid": self.get_uid(),
                "clientip": "", "useragent": "", "latitude": lat, "longitude": lon,
                "fid": self.get_fid(),
            })
        except Exception:
            pass

        r = self.s.get(self.EP["mobile"] + "/pptSign/stuSignajax", params=params,
                       headers={"Referer": self.EP["mobile"] + "/newsign/preSign"})
        text = r.text.strip()
        ok = ("success" in text.lower()) or ("签到成功" in text)
        return ok, text[:200]

    # ================================================================ 工具
    @staticmethod
    def rand_id(n: int = 8) -> str:
        return "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(n))
