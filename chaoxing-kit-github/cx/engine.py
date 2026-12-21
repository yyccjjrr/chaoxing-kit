# -*- coding: utf-8 -*-
"""刷课引擎：课程→章节→任务点 的遍历、视频进度编排、答题、状态续跑、后台常驻。"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .api import ChaoxingClient
from .http import Session
from . import parse

# ---------------------------------------------------------------------------
# 日志
# ---------------------------------------------------------------------------

LEVELS = {"DEBUG": 10, "INFO": 20, "OK": 25, "WARN": 30, "ERROR": 40}


class Logger:
    def __init__(self, level: str = "INFO", path: Optional[str] = None):
        self.min = LEVELS.get(level.upper(), 20)
        self.fh = open(path, "a", encoding="utf-8") if path else None
        self.lock = threading.Lock()

    def __call__(self, msg: str, level: str = "INFO"):
        lv = LEVELS.get(level.upper(), 20)
        if lv < self.min:
            return
        line = "[%s][%-5s] %s" % (time.strftime("%m-%d %H:%M:%S"), level.upper(), msg)
        with self.lock:
            stream = sys.stdout
            try:
                stream.write(line + "\n")
                stream.flush()
            except Exception:
                try:
                    stream.write(line.encode("utf-8", "replace").decode("utf-8") + "\n")
                except Exception:
                    pass
            if self.fh:
                self.fh.write(line + "\n")
                self.fh.flush()

    def close(self):
        if self.fh:
            self.fh.close()
            self.fh = None


# ---------------------------------------------------------------------------
# 状态（断点续跑）
# ---------------------------------------------------------------------------

class State:
    def __init__(self, path: Optional[str]):
        self.path = path
        self.data: Dict[str, Any] = {"finished": {}, "video_progress": {}, "visited": {}}
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    self.data.update(json.load(f))
            except Exception:
                pass
        self._dirty = 0

    def is_finished(self, key: str) -> bool:
        return bool(self.data["finished"].get(key))

    def mark_finished(self, key: str, note: str = ""):
        self.data["finished"][key] = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "note": note}
        self._dirty += 1
        self.flush()

    def get_video_progress(self, key: str) -> int:
        return int(self.data["video_progress"].get(key, 0))

    def set_video_progress(self, key: str, seconds: int):
        self.data["video_progress"][key] = int(seconds)
        self._dirty += 1
        if self._dirty % 5 == 0:
            self.flush()

    def mark_visited(self, key: str):
        self.data["visited"][key] = True
        self._dirty += 1

    def was_visited(self, key: str) -> bool:
        return bool(self.data["visited"].get(key))

    def flush(self):
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 答案源
# ---------------------------------------------------------------------------

class AnswerSource:
    """题库接口基类：query(题干, 选项文本, 题型) -> 答案字符串 或 None。"""

    name = "base"

    def __init__(self, log=None):
        self.log = log or (lambda *a, **k: None)

    def query(self, title: str, options: str, qtype: str) -> Optional[str]:
        return None


class HttpBankSource(AnswerSource):
    """通用题库 HTTP 适配器。

    默认约定（可用模板改）：
        POST {url}  JSON: {"question": 题干, "options": 选项, "type": 题型}
        响应 JSON 中任取 data/answer/result 字段作为答案
    支持 {q} 占位符的自定义 url / body 模板。
    """

    name = "http-bank"

    def __init__(self, url: str, method: str = "POST", token: str = "",
                 body_template: str = "", answer_field: str = "data", log=None, retry: int = 2):
        super().__init__(log)
        self.url = url
        self.method = method.upper()
        self.token = token
        self.body_template = body_template
        self.answer_field = answer_field
        self.retry = retry
        self.session = Session(timeout=8, retries=1)

    def query(self, title: str, options: str, qtype: str) -> Optional[str]:
        import urllib.parse
        for _ in range(max(1, self.retry)):
            try:
                if self.method == "GET":
                    url = self.url.replace("{q}", urllib.parse.quote(title))
                    r = self.session.get(url, headers={"Authorization": self.token} if self.token else None)
                else:
                    payload = {"question": title, "options": options, "type": qtype}
                    if self.body_template:
                        try:
                            payload = json.loads(self.body_template.replace("\\n", "\n"))
                            for k, v in list(payload.items()):
                                if isinstance(v, str):
                                    payload[k] = v.replace("{q}", title).replace("{o}", options).replace("{t}", qtype)
                        except Exception:
                            pass
                    r = self.session.post(self.url, data=payload,
                                          headers={"Authorization": self.token} if self.token else None)
                j = r.json()
                node = j
                for part in self.answer_field.split("."):
                    node = node.get(part) if isinstance(node, dict) else None
                if isinstance(node, str) and node.strip():
                    return node.strip()
                for k in ("answer", "data", "result", "msg"):
                    v = j.get(k) if isinstance(j, dict) else None
                    if isinstance(v, str) and v.strip():
                        return v.strip()
            except Exception:
                time.sleep(1)
        return None


class LocalJsonSource(AnswerSource):
    """本地题库：answers.json = {"题干(归一化)": "答案", ...}。"""

    name = "local-json"

    def __init__(self, path: str, log=None):
        super().__init__(log)
        self.map: Dict[str, str] = {}
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    self.map = {self._norm(k): str(v) for k, v in raw.items()}
                elif isinstance(raw, list):
                    for item in raw:
                        q = item.get("question") or item.get("title")
                        a = item.get("answer")
                        if q and a:
                            self.map[self._norm(q)] = str(a)
            except Exception as e:
                self.log("本地题库加载失败: %s" % e, "WARN")

    @staticmethod
    def _norm(s: str) -> str:
        return re.sub(r"[\s\u3000，。？！；：、,.?!;:\"'（）()【】\[\]]+", "", s or "").lower()

    def query(self, title: str, options: str, qtype: str) -> Optional[str]:
        return self.map.get(self._norm(title))


# ---------------------------------------------------------------------------
# 随机答题（无题库时的兜底）
# ---------------------------------------------------------------------------

def random_answer(options: str, qtype: str) -> str:
    lines = [o.strip() for o in re.split(r"[\r\n]+", options or "") if o.strip()]
    if not lines:
        return ""
    if qtype == "multiple":
        k = min(len(lines), random.choice([1, 2, 2, 3]))
        picked = sorted(random.sample(lines, k))
        return "".join(o[0] for o in picked if o)
    if qtype == "single":
        return random.choice(lines)[0]
    if qtype == "judgement":
        return random.choice(["true", "false"])
    return random.choice(lines)[1:].strip()


def match_answer(raw: str, options: str, qtype: str) -> str:
    """把题库返回的答案文本映射成超星要求的答案串。

    单选 -> 'A'；多选 -> 'ABD'（按字母序）；判断 -> 'true'/'false'；
    填空/简答 -> 原文。
    """
    if not raw:
        return ""
    lines = [o.strip() for o in re.split(r"[\r\n]+", options or "") if o.strip()]
    raw = raw.strip()

    if qtype == "judgement":
        low = raw.lower()
        if any(k in raw for k in ("对", "正确", "是", "√", "T")) and not any(k in raw for k in ("错", "错误", "否", "×", "F")):
            return "true"
        if any(k in raw for k in ("错", "错误", "否", "×", "F")):
            return "false"
        return "true" if raw in ("true", "1") else "false"

    if qtype in ("single", "multiple"):
        # 1) 答案本身就是 option letter
        letters = re.findall(r"[A-Za-z]", raw)
        joined = "".join(sorted(set(l.upper() for l in letters)))
        if raw.replace(" ", "").isalpha() and len(joined) <= len(lines) and joined:
            return joined
        # 2) 答案形如 "A.内容" 或完整选项文本
        picked = []
        for seg in re.split(r"[\r\n,，;；、]+", raw):
            seg = re.sub(r"^[A-Za-z][.、)）:：]\s*", "", seg).strip()
            if not seg:
                continue
            key = _norm_text(seg)
            hit = False
            for o in lines:
                body = _norm_text(re.sub(r"^[A-Za-z][.、)）:：]\s*", "", o))
                if key and (key == body or key in body or body in key):
                    picked.append(o[0].upper())
                    hit = True
                    break
            if not hit and re.fullmatch(r"[A-Za-z]", seg):
                picked.append(seg.upper())
        if picked:
            return "".join(sorted(set(picked)))
        # 3) 兜底：字母集合
        if letters:
            return "".join(sorted(set(l.upper() for l in letters)))
        return ""

    return raw


def _norm_text(s: str) -> str:
    return re.sub(r"[\s\u3000，。？！；：、,.?!;:\"'（）()【】\[\]]+", "", (s or "").lower())


# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------

@dataclass
class StudyConfig:
    speed: float = 1.0                     # 视频推进倍速。实测 >1.5 会被服务端识别并硬回滚清零
    video_mode: str = "auto"
    fast_probe: bool = False               # 单次跳到末尾：实测被静默丢弃，默认关
    report_interval: Tuple[int, int] = (30, 60)   # 两次上报的墙钟间隔（秒），对齐真实播放器节奏
    max_step: int = 75                     # 单次上报最多推进多少秒
    tail_attempts: int = 6                 # 满进度后的补报次数
    tail_interval: float = 5.0             # 满进度补报间隔
    verify_card: bool = True               # 结束后回读 mArg 的 isPassed 作为最终判定
    isdrag: int = 3
    max_forbidden: int = 2                 # 连续 403 次数上限
    do_video: bool = True
    do_document: bool = True
    do_read: bool = True
    do_work: bool = True
    do_sign: bool = False
    do_monitor: bool = True
    touch_chapter: bool = True
    work_submit_threshold: float = 60.0    # 题库覆盖率达标才提交，否则只保存
    course_include: List[str] = field(default_factory=list)
    course_exclude: List[str] = field(default_factory=list)
    chapter_skip_locked: bool = True
    dry_run: bool = False
    ignore_state: bool = False             # true = 不信本地进度，以平台为准重新核对
    rate_limit: float = 0.5
    video_log_rate_limit: float = 1.2
    max_jobs_per_run: int = 0              # 0 = 不限


def load_config(obj: Dict[str, Any]) -> StudyConfig:
    cfg = StudyConfig()
    for k, v in (obj or {}).items():
        if hasattr(cfg, k):
            if k == "report_interval" and isinstance(v, (list, tuple)) and len(v) == 2:
                v = (int(v[0]), int(v[1]))
            setattr(cfg, k, v)
    return cfg


# ---------------------------------------------------------------------------
# 引擎
# ---------------------------------------------------------------------------

class Engine:
    def __init__(self, client: ChaoxingClient, cfg: StudyConfig, state: State,
                 answer_source: Optional[AnswerSource], log: Logger):
        self.c = client
        self.cfg = cfg
        self.state = state
        self.answer = answer_source
        self.log = log
        self.stop_flag = threading.Event()
        self.stats = {"video": 0, "document": 0, "read": 0, "work": 0, "skipped": 0, "failed": 0}

    # ------------------------------------------------------------- 主流程
    def stop(self):
        self.stop_flag.set()

    # ------------------------------------------------------------- 任务点开关
    def _job_enabled(self, job: Dict[str, Any]) -> bool:
        t = job.get("type")
        if t == "video":
            return self.cfg.do_video
        if t == "document":
            return self.cfg.do_document
        if t == "read":
            return self.cfg.do_read
        if t == "workid":
            return self.cfg.do_work
        if t == "live":
            return True          # 交给 _handle_job 提示「需人工」，不算失败
        return False

    def enabled_summary(self) -> str:
        pair = [("视频", self.cfg.do_video), ("文档", self.cfg.do_document),
                ("阅读", self.cfg.do_read), ("测验", self.cfg.do_work),
                ("签到", self.cfg.do_sign)]
        on = [n for n, v in pair if v]
        off = [n for n, v in pair if not v]
        return "开启 [%s]%s" % ("/".join(on) or "无",
                               ("  关闭 [%s]" % "/".join(off)) if off else "")

    def run(self) -> Dict[str, Any]:
        cfg = self.cfg
        self.log("=" * 62)
        self.log("任务类型：%s" % self.enabled_summary())
        self.log("开始扫描课程 | 用户=%s uid=%s" % (self.c.realname or "?", safe(self.c.get_uid)))
        courses = self.c.get_course_list()
        courses = [c for c in courses if self._course_wanted(c)]
        self.log("共 %d 门课程待处理" % len(courses))

        for idx, course in enumerate(courses, 1):
            if self.stop_flag.is_set():
                break
            self.log("─" * 58)
            self.log("[%d/%d] 课程：%s（%s / %s）" % (idx, len(courses), course["title"],
                                                     course["teacher"], course["clazzId"]))
            try:
                self._process_course(course)
            except KeyboardInterrupt:
                raise
            except Exception as e:
                self.log("课程处理异常，已跳过：%s: %s" % (type(e).__name__, e), "ERROR")
        self.state.flush()
        self.log("=" * 62)
        self.log("本轮结束 → 视频 %d / 文档 %d / 阅读 %d / 测验 %d / 跳过 %d / 失败 %d"
                 % (self.stats["video"], self.stats["document"], self.stats["read"],
                    self.stats["work"], self.stats["skipped"], self.stats["failed"]), "OK")
        return dict(self.stats)

    def _course_wanted(self, course: Dict[str, Any]) -> bool:
        title = course.get("title") or ""
        for pat in self.cfg.course_include:
            if not re.search(pat, title):
                return False
        for pat in self.cfg.course_exclude:
            if re.search(pat, title):
                return False
        return True

    def _process_course(self, course: Dict[str, Any]):
        data = self.c.get_chapters(course)
        points = data.get("points", [])
        if data.get("hasLocked"):
            self.log("该课程存在「需解锁」章节（通常要先完成前置章节/测验）", "WARN")
        self.log("章节数：%d" % len(points))
        total_jobs = 0

        for pi, point in enumerate(points, 1):
            if self.stop_flag.is_set():
                return
            if point.get("need_unlock") and self.cfg.chapter_skip_locked:
                self.log("[%d/%d] %s → 未解锁，跳过" % (pi, len(points), point["title"]), "WARN")
                self.stats["skipped"] += 1
                continue

            ckey = "%s:%s:%s" % (course["courseId"], course["clazzId"], point["id"])
            if self.cfg.touch_chapter and not self.cfg.dry_run and not self.state.was_visited(ckey):
                try:
                    self.c.touch_chapter(course, point)
                    self.state.mark_visited(ckey)
                    if self.cfg.do_monitor:
                        self.c.monitor_heartbeat(course, point)
                except Exception:
                    pass

            if point.get("has_finished"):
                self.log("[%d/%d] %s → 平台标记已完成，跳过" % (pi, len(points), point["title"]), "DEBUG")
                continue

            try:
                jobs, job_info = self.c.get_jobs(course, point)
            except Exception as e:
                # 单个章节解析/请求失败绝不该拖垮整门课
                self.log("[%d/%d] %s → 任务点拉取失败，跳过本章：%s: %s"
                         % (pi, len(points), point["title"], type(e).__name__, e), "ERROR")
                self.stats["failed"] += 1
                continue

            if job_info.get("notOpen"):
                self.log("[%d/%d] %s → 章节未开放" % (pi, len(points), point["title"]), "WARN")
                continue
            if job_info.get("_parse_error"):
                self.log("[%d/%d] %s → 任务点数据解析失败，跳过本章：%s"
                         % (pi, len(points), point["title"], job_info["_parse_error"]), "WARN")
                self.stats["failed"] += 1
                continue
            if not jobs:
                self.log("[%d/%d] %s → 无待办任务点" % (pi, len(points), point["title"]))
                continue

            enabled = [j for j in jobs if self._job_enabled(j)]
            if not enabled:
                self.log("[%d/%d] %s → %d 个任务点但均为已关闭类型（%s），跳过"
                         % (pi, len(points), point["title"], len(jobs),
                            "/".join(sorted({str(j.get("type")) for j in jobs}))), "DEBUG")
                continue

            self.log("[%d/%d] %s → 待刷 %d 个%s"
                     % (pi, len(points), point["title"], len(enabled),
                        ("（本章共 %d 个任务点，其余类型已关闭）" % len(jobs))
                        if len(jobs) != len(enabled) else ""))
            for job in enabled:
                if self.stop_flag.is_set():
                    return
                if self.cfg.max_jobs_per_run and total_jobs >= self.cfg.max_jobs_per_run:
                    self.log("已达单轮任务点上限 %d，本轮提前结束" % self.cfg.max_jobs_per_run, "WARN")
                    self.stop_flag.set()
                    return
                total_jobs += 1
                self._handle_job(course, point, job, job_info)
                time.sleep(self.cfg.rate_limit * random.uniform(0.6, 1.4))

    # ------------------------------------------------------------- 任务点分发
    def _handle_job(self, course, point, job, job_info):
        jtype = job.get("type")
        key = "%s:%s:%s:%s" % (course["courseId"], course["clazzId"], point["id"],
                               job.get("jobid") or job.get("id") or job.get("objectid"))
        if not self.cfg.ignore_state and self.state.is_finished(key):
            self.log("    · 已完成过（state 命中），跳过 %s" % key, "DEBUG")
            return

        name = job.get("name") or job.get("title") or jtype
        try:
            if jtype == "video" and self.cfg.do_video:
                ok = self._do_video(course, point, job)
            elif jtype == "document" and self.cfg.do_document:
                ok = self._do_document(course, point, job, job_info)
            elif jtype == "read" and self.cfg.do_read:
                ok = self._do_read(course, point, job, job_info)
            elif jtype == "workid" and self.cfg.do_work:
                ok = self._do_work(course, job, job_info)
            elif jtype == "live":
                self.log("    · 直播任务需按时进入直播间，自动跳过：%s" % name, "WARN")
                self.stats["skipped"] += 1
                return
            else:
                self.log("    · 类型 [%s] 未启用或未知，跳过：%s" % (jtype, name), "DEBUG")
                return
        except Exception as e:
            self.log("    · 任务异常 %s: %s" % (type(e).__name__, e), "ERROR")
            self.stats["failed"] += 1
            return

        if ok:
            if self.cfg.dry_run:
                return          # 干跑绝不能落 state，否则会把任务点伪装成已完成
            self.state.mark_finished(key, jtype)
            self.state.flush()
            slot = "work" if jtype == "workid" else jtype
            self.stats[slot] = self.stats.get(slot, 0) + 1
        else:
            self.stats["failed"] += 1

    # ------------------------------------------------------------- 视频
    def _card_passed(self, course, point, job) -> bool:
        """以服务端卡片为准判断任务点是否通过。

        parse_cards 本来就会跳过 isPassed=true 的卡片，所以「该 jobid 不再出现」
        等价于「服务端已认为它通过」。这比只看上报接口返回的 isPassed 更可靠。
        """
        try:
            jobs, _ = self.c.get_jobs(course, point)
        except Exception:
            return False
        return all(j.get("jobid") != job.get("jobid") for j in jobs)

    def _report(self, course, job, dtoken, duration, play, kind="Video", extra=None):
        passed, code, body = self.c.video_log(course, job, dtoken, duration, play,
                                              kind=kind, isdrag=self.cfg.isdrag,
                                              extra=extra)
        return passed, code, body

    def _do_video(self, course, point, job) -> bool:
        """视频任务点。

        实测结论（2026-10 版超星，详见 README「视频进度上报」）：
          * 单次把 playingTime 跳到 duration 会被服务端**静默丢弃**：HTTP 200，
            但服务端记录的 playTime 一动不动。所以「快进秒过」不可用。
          * 单调递增的上报会被记账，但服务端**按墙钟时间封顶并异步回算**：
            实测用 35s/2s 的爆发节奏把 playTime 推到 1306s（100%）后，
            2 分钟内被服务端**硬回滚到 0**。加速上报 = 触发反作弊 = 清零。
          * 因此本实现按真实播放节奏上报（增量 ≈ 墙钟流逝），speed 默认 1.0。
            1306s 的视频就是 22 分钟——这就是「后台刷课」的真实成本。
        """
        name = job.get("name") or job.get("objectid")
        status = self.c.video_status(job["objectid"], "Video")
        kind = "Video"
        if status.get("status") != "success":
            self.log("    · 视频元信息获取失败，尝试音频模式：%s" % name, "WARN")
            kind = "Audio"
            status = self.c.video_status(job["objectid"], "Audio")
            if status.get("status") != "success":
                self.log("    · 音频模式同样取不到元信息：%s" % name, "WARN")
                return False

        duration = int(float(status.get("duration") or 0))
        dtoken = status.get("dtoken", "")
        if duration <= 0 or not dtoken:
            self.log("    · 时长/dtoken 异常，跳过：%s" % name, "WARN")
            return False

        if self.cfg.dry_run:
            self.log("    · [dry-run] 视频 %s 时长 %ds" % (name, duration))
            return True

        extra = {k: job.get(k) for k in ("attDuration", "attDurationEnc", "videoFaceCaptureEnc")
                 if job.get(k)}
        vkey = "%s:%s" % (course["courseId"], job["jobid"])
        # 起点一律以**服务端记录**为准：本地 state 只做展示。
        # 若拿本地值当起点而上报超过服务端记录，会触发风控并把进度清零。
        srv_base = int(float(job.get("playTime") or 0)) // 1000
        local = self.state.get_video_progress(vkey)
        base = srv_base if srv_base >= 0 else local
        if local > srv_base + 30:
            self.log("    ! 本地记录 %ss 高于服务端 %ss（可能已被回滚），本次从服务端值重跑"
                     % (local, srv_base), "WARN")
        self.log("    ▶ 视频 %s | 时长 %s | 服务端起点 %ss" % (name, fmt_time(duration), base))

        lo, hi = self.cfg.report_interval
        gap = max(0.5, random.uniform(lo, max(lo, hi)))
        step = max(5.0, min(float(self.cfg.max_step), self.cfg.speed * gap))
        play = float(base)
        forbidden = 0
        t0 = time.time()
        next_report = time.time()

        # ① 单调递增上报
        while play < duration or play == duration:
            if self.stop_flag.is_set():
                self.state.set_video_progress(vkey, int(play))
                self.log("    · 收到停止信号，已保存进度 %ss / %ss" % (int(play), duration), "WARN")
                return False

            now = time.time()
            if now < next_report:
                time.sleep(min(0.5, next_report - now))
                continue
            next_report = now + gap

            play = min(float(duration), play + step)
            passed, code, body = self._report(course, job, dtoken, duration, int(play),
                                              kind, extra)
            if passed:
                self.log("    ✔ 视频通过：%s（%s，用时 %ds）"
                         % (name, fmt_time(duration), int(time.time() - t0)), "OK")
                self.state.set_video_progress(vkey, duration)
                return True
            if code == 403:
                forbidden += 1
                self.log("    ! 进度上报被拦截(403，通常需要过验证码) 第 %d 次" % forbidden, "WARN")
                if forbidden >= self.cfg.max_forbidden:
                    self.log("    ! 连续 403，放弃该任务点；去浏览器过一次验证码后重跑即可续上", "ERROR")
                    self.state.set_video_progress(vkey, int(play))
                    return False
                st = self.c.video_status(job["objectid"], kind)
                if st.get("dtoken"):
                    dtoken = st["dtoken"]
                time.sleep(random.uniform(3, 6))
                continue
            if code != 200:
                self.log("    ! 上报异常 HTTP %s: %s" % (code, body[:120]), "WARN")
                return False
            forbidden = 0
            self.state.set_video_progress(vkey, int(play))
            if int(play) % max(1, int(duration // 8)) < step:
                self.log("    … %s %s/%s (%.0f%%)"
                         % (name, fmt_time(int(play)), fmt_time(duration),
                            100.0 * play / duration), "DEBUG")
            if play >= duration:
                break

        # ② 满进度补报：服务端会异步回算，多给几次机会
        self.log("    … 已报满 %s，进入补报/复查阶段" % fmt_time(duration), "INFO")
        for i in range(max(0, self.cfg.tail_attempts)):
            if self.stop_flag.is_set():
                return False
            passed, code, _ = self._report(course, job, dtoken, duration, duration, kind, extra)
            if passed:
                self.log("    ✔ 视频通过（补报第 %d 次）：%s" % (i + 1, name), "OK")
                self.state.set_video_progress(vkey, duration)
                return True
            time.sleep(max(0.5, self.cfg.tail_interval))
            if i % 5 == 4:
                if self.cfg.verify_card and self._card_passed(course, point, job):
                    self.log("    ✔ 视频通过（服务端卡片复查）：%s" % name, "OK")
                    self.state.set_video_progress(vkey, duration)
                    return True
                st = self.c.video_status(job["objectid"], kind)
                if st.get("dtoken"):
                    dtoken = st["dtoken"]

        if self.cfg.verify_card and self._card_passed(course, point, job):
            self.log("    ✔ 视频通过（服务端卡片复查）：%s" % name, "OK")
            self.state.set_video_progress(vkey, duration)
            return True

        self.log("    ✗ 进度已报满但服务端未判定通过：%s" % name, "ERROR")
        return False

    # 兼容旧调用名
    def _play(self, course, job, kind, duration=None, dtoken=None, start=0) -> bool:
        return False

    # ------------------------------------------------------------- 文档/阅读
    def _do_document(self, course, point, job, job_info) -> bool:
        name = job.get("name", "文档")
        if self.cfg.dry_run:
            self.log("    · [dry-run] 文档 %s" % name)
            return True
        ok, info = self.c.study_document(course, job, job_info.get("knowledgeid", ""))
        self.log("    %s 文档 %s %s" % ("✔" if ok else "✗", name, info[:80] if not ok else ""),
                 "OK" if ok else "WARN")
        return ok

    def _do_read(self, course, point, job, job_info) -> bool:
        name = job.get("name") or job.get("title") or "阅读"
        if self.cfg.dry_run:
            self.log("    · [dry-run] 阅读 %s" % name)
            return True
        ok, info = self.c.study_read(course, job, job_info.get("knowledgeid", ""))
        self.log("    %s 阅读 %s %s" % ("✔" if ok else "✗", name, info[:80] if not ok else ""),
                 "OK" if ok else "WARN")
        return ok

    # ------------------------------------------------------------- 测验
    def _do_work(self, course, job, job_info) -> bool:
        name = job.get("name", "测验")
        form = self.c.fetch_work(course, job, job_info)
        if form.get("_skip"):
            self.log("    · %s：%s" % (name, form["msg"]))
            return True
        if form.get("_error"):
            self.log("    ✗ %s 拉题失败：%s" % (name, form["_error"]), "WARN")
            return False

        questions = form["questions"]
        if form.get("_font_encrypted"):
            self.log("    ! %s 题干使用了自定义字体混淆，题库匹配可能失准" % name, "WARN")

        found = 0
        for q in questions:
            raw = None
            if self.answer is not None:
                try:
                    raw = self.answer.query(q["title"], q["options"], q["type"])
                except Exception as e:
                    self.log("      题库查询异常：%s" % e, "DEBUG")
            if raw:
                ans = match_answer(raw, q["options"], q["type"])
            else:
                ans = ""
            if not ans:
                ans = random_answer(q["options"], q["type"])
                q["_src"] = "random"
            else:
                found += 1
                q["_src"] = "bank"
            q["answerField"]["answer%s" % q["id"]] = ans
            self.log("      %s [%s] → %s (%s)" % (q["id"], q["type"], ans or "—", q["_src"]), "DEBUG")

        coverage = 100.0 * found / len(questions) if questions else 0.0
        submit = coverage >= self.cfg.work_submit_threshold

        if self.cfg.dry_run:
            self.log("    · [dry-run] %s 共 %d 题，题库覆盖 %.0f%% → 将%s"
                     % (name, len(questions), coverage, "提交" if submit else "保存"))
            return True

        for q in questions:
            if submit or q.get("_src") == "bank":
                form["answer%s" % q["id"]] = q["answerField"]["answer%s" % q["id"]]
            else:
                form["answer%s" % q["id"]] = ""
            form["answertype%s" % q["id"]] = q["answerField"]["answertype%s" % q["id"]]

        ok, info = self.c.submit_work(form, save_only=not submit)
        self.log("    %s %s 共 %d 题，覆盖 %.0f%% → %s %s"
                 % ("✔" if ok else "✗", name, len(questions), coverage,
                    "提交" if submit else "仅保存", info[:120] if not ok else ""),
                 "OK" if ok else "WARN")
        return ok

    # ------------------------------------------------------------- 签到
    def run_sign_once(self) -> int:
        done = 0
        for course in self.c.get_course_list():
            try:
                for act in self.c.get_activities(course):
                    if act.get("status") == 1:
                        continue
                    key = "sign:%s:%s" % (course["courseId"], act.get("id"))
                    if self.state.is_finished(key):
                        continue
                    ok, msg = self.c.sign(course, act)
                    self.log("    %s 签到 [%s] %s %s" % ("✔" if ok else "✗",
                                                        course["title"], act.get("nameOne", ""), msg),
                             "OK" if ok else "WARN")
                    if ok:
                        self.state.mark_finished(key, "sign")
                        done += 1
            except Exception as e:
                self.log("签到扫描异常：%s" % e, "WARN")
        return done


# ---------------------------------------------------------------------------
def fmt_time(sec: int) -> str:
    sec = max(0, int(sec))
    return "%02d:%02d" % (sec // 60, sec % 60)


def safe(fn, default="?"):
    try:
        return fn()
    except Exception:
        return default
