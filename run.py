#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""学习通自动刷课 —— 命令行入口。

用法：
  python run.py login                    # 账号密码登录，把 cookie 落盘
  python run.py courses [关键词]          # 列出课程 / 章节 / 未完成任务点统计
  python run.py study                    # 刷一轮（推荐先 --dry-run）
  python run.py study --course 高等数学 --limit 5 --only-video
  python run.py daemon --interval 30      # 后台常驻：每 30 分钟扫一轮
  python run.py sign                     # 只做签到
  python run.py selftest                 # 离线自检（不联网）
  python run.py test                     # 自检 + 本地 mock 端到端测试

配置文件默认 ./config.json，见 config.example.json。
命令行参数优先级高于配置文件。
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# 让 Windows 控制台也能输出中文
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from cx.api import ChaoxingClient                      # noqa: E402
from cx.engine import (AnswerSource, Engine, HttpBankSource, LocalJsonSource,  # noqa: E402
                       Logger, State, StudyConfig, load_config)
from cx.http import Session                            # noqa: E402

DEFAULT_CONFIG = {
    "account": {"username": "", "password": "", "cookies": ""},
    "study": {},
    "answer_source": {"type": "local-json", "path": "answers.json"},
    "network": {"timeout": 20, "retries": 3, "verify": True, "proxy": "", "dump_html": True},
    "log": {"level": "INFO", "dir": "logs"},
    "daemon": {"interval_minutes": 30, "max_rounds": 0, "idle_rounds_to_exit": 0},
    "state_file": "state.json",
    "cookie_file": "cookies.json",
    "pid_file": "daemon.pid",
    "daemon_log": "logs/daemon.out.log",
}


def deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_cfg(path: str) -> dict:
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            user = json.load(f)
    else:
        user = {}
    return deep_merge(DEFAULT_CONFIG, user)


def resolve_paths(cfg: dict, cfg_path: str) -> dict:
    """把配置里的相对路径统一按「配置文件所在目录」解析。

    这样从任意目录启动（命令行、后台进程等）读写都是同一份状态与日志。
    """
    base = os.path.dirname(os.path.abspath(cfg_path)) if cfg_path else HERE
    for key in ("state_file", "cookie_file", "pid_file", "daemon_log"):
        v = cfg.get(key)
        if v and not os.path.isabs(v):
            cfg[key] = os.path.join(base, v)
    logdir = (cfg.get("log") or {}).get("dir")
    if logdir and not os.path.isabs(logdir):
        cfg["log"]["dir"] = os.path.join(base, logdir)
    ap = (cfg.get("answer_source") or {}).get("path")
    if ap and not os.path.isabs(ap):
        cfg["answer_source"]["path"] = os.path.join(base, ap)
    dd = (cfg.get("network") or {}).get("dump_dir")
    if not dd:
        cfg.setdefault("network", {})["dump_dir"] = os.path.join(base, "debug")
    elif not os.path.isabs(dd):
        cfg["network"]["dump_dir"] = os.path.join(base, dd)
    return cfg


def make_logger(cfg: dict) -> Logger:
    ldir = cfg["log"].get("dir") or "logs"
    os.makedirs(ldir, exist_ok=True)
    path = os.path.join(ldir, "chaoxing-%s.log" % time.strftime("%Y%m%d"))
    return Logger(cfg["log"].get("level", "INFO"), path)


def _tty() -> bool:
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except Exception:
        return False


def build_client(cfg: dict, log: Logger, interactive_login: bool = False) -> ChaoxingClient:
    net = cfg["network"]
    dump_dir = net.get("dump_dir")
    if dump_dir:
        os.makedirs(dump_dir, exist_ok=True)
        mark = os.path.join(dump_dir, ".gitignore")
        if not os.path.exists(mark):
            try:
                with open(mark, "w", encoding="utf-8") as f:
                    f.write("# 页面结构排查用的原始响应，可随时删除\n*\n")
            except Exception:
                pass
    session = Session(timeout=float(net.get("timeout", 20)),
                      retries=int(net.get("retries", 3)),
                      verify=bool(net.get("verify", True)),
                      proxy=net.get("proxy") or None)
    client = ChaoxingClient(session, log,
                            dump_dir=net.get("dump_dir"),
                            dump_all=bool(net.get("dump_all")))

    acc = cfg["account"]
    cookie_path = cfg.get("cookie_file") or "cookies.json"
    cookies = acc.get("cookies") or ""
    if not cookies and os.path.exists(cookie_path):
        with open(cookie_path, "r", encoding="utf-8") as f:
            cookies = f.read()

    res = client.login(acc.get("username", ""), acc.get("password", ""), cookies)
    if not res["status"] and interactive_login:
        log("登录失败：%s" % res["msg"], "WARN")
        try:
            uname = input("学习通手机号/账号: ").strip()
            upass = input("密码: ").strip()
        except EOFError:
            raise SystemExit("无法交互输入账号密码")
        res = client.login(uname, upass, "")
        if res["status"]:
            acc["username"], acc["password"] = uname, upass
    if not res["status"]:
        raise SystemExit("登录失败：%s" % res["msg"])

    log("登录成功，当前用户：%s" % res.get("name", "?"), "OK")
    try:
        client.s.save_cookies(cookie_path)
    except Exception:
        pass
    return client


def build_answer_source(cfg: dict, log: Logger):
    a = cfg.get("answer_source") or {}
    t = (a.get("type") or "none").lower()
    if t in ("none", "random", ""):
        return None
    if t == "local-json":
        src = LocalJsonSource(a.get("path") or "answers.json", log)
        log("题库：本地 JSON（%d 条）" % len(src.map))
        return src
    if t in ("http", "http-bank", "api"):
        if not a.get("url"):
            log("题库：未配置 url，退化随机答题", "WARN")
            return None
        log("题库：HTTP %s" % a["url"])
        return HttpBankSource(a["url"], a.get("method", "POST"), a.get("token", ""),
                              a.get("body_template", ""), a.get("answer_field", "data"), log)
    log("题库：未知类型 %s，退化随机答题" % t, "WARN")
    return None


# ---------------------------------------------------------------------------
def cmd_login(args, cfg, log):
    cfg["account"]["cookies"] = ""
    client = build_client(cfg, log, interactive_login=True)
    path = cfg.get("cookie_file") or "cookies.json"
    client.s.save_cookies(path)
    log("cookie 已写入 %s" % os.path.abspath(path), "OK")
    return 0


def cmd_courses(args, cfg, log):
    client = build_client(cfg, log, interactive_login=_tty())
    courses = client.get_course_list()
    if args.keyword:
        courses = [c for c in courses if args.keyword in (c.get("title") or "")]
    print()
    for i, c in enumerate(courses, 1):
        print("%2d. %-38s | 教师 %-8s | clazz %s course %s"
              % (i, (c["title"] or "")[:38], (c["teacher"] or "")[:8], c["clazzId"], c["courseId"]))
        if not args.detail:
            continue
        try:
            data = client.get_chapters(c)
        except Exception as e:
            print("     章节读取失败: %s" % e)
            continue
        points = data.get("points", [])
        todo = [p for p in points if not p.get("has_finished")]
        print("     章节 %d 个，未完成 %d 个%s"
              % (len(points), len(todo), "（含需解锁章节）" if data.get("hasLocked") else ""))
        for p in todo[: args.max_chapter_show]:
            jobs, info = client.get_jobs(c, p)
            types = {}
            for j in jobs:
                types[j["type"]] = types.get(j["type"], 0) + 1
            print("       - %-32s %s%s" % (p["title"][:32],
                                           types or "无任务点",
                                           "  [锁定]" if p.get("need_unlock") else ""))
            time.sleep(0.3)
    print("\n共 %d 门课程" % len(courses))
    return 0


def apply_only_video(cfg: dict, on: bool = True):
    """只刷视频：关掉文档/阅读/测验/签到，只完成视频任务点。"""
    if not on:
        return
    s = cfg.setdefault("study", {})
    s["do_video"] = True
    s["do_document"] = False
    s["do_read"] = False
    s["do_work"] = False
    s["do_sign"] = False


def cmd_study(args, cfg, log):
    if args.only_video:
        apply_only_video(cfg)
    if getattr(args, "only", ""):
        kinds = [k.strip() for k in args.only.split(",") if k.strip()]
        for key in ("video", "document", "read", "work", "sign"):
            cfg["study"]["do_" + key] = key in kinds
    if args.course:
        inc = cfg["study"].get("course_include") or []
        cfg["study"]["course_include"] = inc + [str(args.course)]
    if args.exclude:
        exc = cfg["study"].get("course_exclude") or []
        cfg["study"]["course_exclude"] = exc + [str(args.exclude)]
    if args.speed:
        cfg["study"]["speed"] = float(args.speed)
    if args.mode:
        cfg["study"]["video_mode"] = args.mode
    if args.dry_run:
        cfg["study"]["dry_run"] = True
    if args.ignore_state:
        cfg["study"]["ignore_state"] = True
    if args.limit:
        cfg["study"]["max_jobs_per_run"] = int(args.limit)
    if args.no_work:
        cfg["study"]["do_work"] = False

    client = build_client(cfg, log, interactive_login=_tty())
    cfg_obj: StudyConfig = load_config(cfg["study"])
    state = State(cfg.get("state_file") or "state.json")
    engine = Engine(client, cfg_obj, state, build_answer_source(cfg, log), log)
    stats = engine.run()
    state.flush()
    return 0


def cmd_daemon(args, cfg, log):
    if args.only_video:
        apply_only_video(cfg)
    cfg["study"]["dry_run"] = bool(args.dry_run)
    if args.speed:
        cfg["study"]["speed"] = float(args.speed)
    interval = int(args.interval or cfg["daemon"].get("interval_minutes", 30))
    max_rounds = int(args.rounds or cfg["daemon"].get("max_rounds", 0))
    idle_exit = int(cfg["daemon"].get("idle_rounds_to_exit", 0))

    client = build_client(cfg, log, interactive_login=_tty())
    cfg_obj: StudyConfig = load_config(cfg["study"])
    state = State(cfg.get("state_file") or "state.json")
    engine = Engine(client, cfg_obj, state, build_answer_source(cfg, log), log)

    log("后台模式启动：每 %s 分钟一轮，Ctrl+C 退出" % interval, "OK")
    idle = 0
    rounds = 0
    while True:
        rounds += 1
        log("───── 第 %d 轮 @ %s ─────" % (rounds, time.strftime("%Y-%m-%d %H:%M:%S")))
        try:
            stats = engine.run()
        except KeyboardInterrupt:
            raise
        except Exception:
            log("本轮异常：\n%s" % traceback.format_exc(), "ERROR")
            stats = {}

        if cfg_obj.do_sign:
            try:
                engine.run_sign_once()
            except Exception as e:
                log("签到异常：%s" % e, "WARN")

        productive = sum(int(stats.get(k, 0)) for k in ("video", "document", "read", "work"))
        idle = 0 if productive else idle + 1
        if idle_exit and idle >= idle_exit:
            log("连续 %d 轮无新增可做任务，退出后台模式" % idle, "OK")
            break
        if max_rounds and rounds >= max_rounds:
            log("已达轮次上限 %d，退出" % max_rounds, "OK")
            break
        log("本轮完成 %d 个任务点，%d 分钟后继续" % (productive, interval))
        for _ in range(interval * 60):
            time.sleep(1)
    state.flush()
    return 0


def cmd_sign(args, cfg, log):
    client = build_client(cfg, log, interactive_login=_tty())
    cfg_obj = load_config(cfg["study"])
    cfg_obj.do_sign = True
    state = State(cfg.get("state_file") or "state.json")
    engine = Engine(client, cfg_obj, state, None, log)
    n = engine.run_sign_once()
    log("签到完成 %d 个" % n, "OK")
    return 0


def _run_test(script: str) -> int:
    import subprocess
    return subprocess.call([sys.executable, os.path.join(HERE, script)], cwd=HERE)


def cmd_reset_state(args, cfg, log):
    import shutil
    path = cfg.get("state_file") or "state.json"
    if not os.path.exists(path):
        log("没有 %s，无需清理" % path, "OK")
        return 0
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    kinds = {}
    for k, v in (data.get("finished") or {}).items():
        note = (v or {}).get("note", "?") if isinstance(v, dict) else "?"
        kinds[note] = kinds.get(note, 0) + 1
    log("当前 %s 里记录：%s" % (os.path.basename(path),
                              "、".join("%s=%d" % (k, v) for k, v in sorted(kinds.items())) or "空"))
    if not args.yes:
        try:
            ans = input("确认清空这些本地记录？（平台上的真实进度不受影响）[y/N]: ").strip().lower()
        except EOFError:
            ans = "n"
        if not ans.startswith("y"):
            log("已取消", "WARN")
            return 0
    if not args.keep_backup:
        shutil.copyfile(path, path + ".bak")
        log("已备份到 %s.bak" % path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"finished": {}, "video_progress": {}, "visited": {}}, f,
                  ensure_ascii=False, indent=1)
    log("已清空本地进度记录，下次运行会以平台为准重新核对", "OK")
    return 0


def _pid_alive(pid: int) -> bool:
    """判断 pid 是否是我们自己的 python 进程（避免 PID 复用误杀）。"""
    try:
        out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"],
                             capture_output=True, text=True, timeout=10).stdout.lower()
    except Exception:
        return False
    return "python" in out


def _read_pid(path: str) -> int:
    try:
        with open(path, "r", encoding="ascii") as f:
            return int((f.read().strip() or "0"))
    except Exception:
        return 0


def cmd_bg_start(args, cfg, log):
    """在后台（无窗口）启动 daemon。纯 Python 实现，不依赖 PowerShell。"""
    pidfile = cfg.get("pid_file") or "daemon.pid"
    old = _read_pid(pidfile)
    if old and _pid_alive(old):
        log("后台已在运行，PID=%d（先在菜单选 10) 停止后台，或运行 python run.py bg-stop）" % old, "WARN")
        return 1

    interval = int(args.interval or cfg["daemon"].get("interval_minutes", 30))
    cmd = [sys.executable, os.path.join(HERE, "run.py"),
           "-c", os.path.abspath(args.config), "daemon", "--interval", str(interval)]
    if args.only_video:
        cmd.append("--only-video")
    if args.dry_run:
        cmd.append("--dry-run")

    outpath = cfg.get("daemon_log") or "logs/daemon.out.log"
    os.makedirs(os.path.dirname(outpath) or ".", exist_ok=True)
    flags = (0x00000008 | 0x08000000) if os.name == "nt" else 0   # DETACHED|NO_WINDOW
    # 子进程没有控制台，stdout 编码会跟着系统区域设置走；显式钉成 UTF-8，
    # 免得日志文件变成 GBK（同时在 PS 5.1 里被当 ANSI 读成乱码）。
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    with open(outpath, "ab") as out:
        proc = subprocess.Popen(cmd, cwd=HERE, stdout=out, stderr=out, env=env,
                                stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)
    with open(pidfile, "w", encoding="ascii") as f:
        f.write(str(proc.pid))
    log("已后台启动 PID=%d（每 %d 分钟一轮%s）"
        % (proc.pid, interval, "，只刷视频" if args.only_video else ""), "OK")
    log("  日志：%s" % os.path.abspath(outpath))
    log("  停止：python run.py bg-stop")
    return 0


def cmd_bg_stop(args, cfg, log):
    pidfile = cfg.get("pid_file") or "daemon.pid"
    pid = _read_pid(pidfile)
    if not pid:
        log("没有 daemon.pid，后台未在运行", "WARN")
        return 0
    if not _pid_alive(pid):
        log("PID=%d 不是我们的进程（可能已退出），清理 pid 文件" % pid, "WARN")
        try:
            os.remove(pidfile)
        except Exception:
            pass
        return 0
    try:
        os.kill(pid, signal.SIGTERM)
        time.sleep(0.6)
        log("已停止后台 PID=%d" % pid, "OK")
    except Exception as e:
        log("停止失败：%s" % e, "ERROR")
        return 1
    try:
        os.remove(pidfile)
    except Exception:
        pass
    return 0


def cmd_selftest(args, cfg, log):
    return _run_test("selftest.py")


def cmd_test(args, cfg, log):
    rc1 = _run_test("selftest.py")
    print()
    rc2 = _run_test("test_mock.py")
    return rc1 or rc2


# ---------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(
        prog="run.py",
        description="学习通自动刷课（协议实现，纯标准库）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__)
    p.add_argument("-c", "--config", default=os.path.join(HERE, "config.json"),
                   help="配置文件路径（默认 ./config.json）")
    sub = p.add_subparsers(dest="cmd")

    sp = sub.add_parser("login", help="账号密码登录并保存 cookie")
    sp.set_defaults(func=cmd_login)

    sp = sub.add_parser("courses", help="列出课程 / 章节 / 任务点")
    sp.add_argument("keyword", nargs="?", default="", help="只显示标题包含该关键词的课程")
    sp.add_argument("-d", "--detail", action="store_true", help="展开章节与任务点")
    sp.add_argument("--max-chapter-show", type=int, default=20)
    sp.set_defaults(func=cmd_courses)

    sp = sub.add_parser("study", help="刷一轮")
    sp.add_argument("--only-video", action="store_true",
                    help="只完成视频任务点，跳过文档/阅读/测验/签到")
    sp.add_argument("--only", default="",
                    help="自定义要刷的类型，逗号分隔：video,document,read,work,sign")
    sp.add_argument("--course", default="", help="只刷标题匹配该正则的课程")
    sp.add_argument("--exclude", default="", help="排除标题匹配该正则的课程")
    sp.add_argument("--speed", type=float, default=0, help="视频推进倍速，默认 1.0（不建议超过 1.5）")
    sp.add_argument("--mode", choices=["auto", "fast", "simulate"], default="",
                    help="视频模式：fast=只快进试探 / simulate=拟真播放 / auto=先快进再拟真")
    sp.add_argument("--limit", type=int, default=0, help="本轮最多处理多少个任务点")
    sp.add_argument("--no-work", action="store_true", help="不碰测验/作业")
    sp.add_argument("--dry-run", action="store_true", help="只扫描不提交，验证配置")
    sp.add_argument("--ignore-state", action="store_true",
                    help="忽略本地 state.json 的进度，以平台标记为准重新核对一遍")
    sp.set_defaults(func=cmd_study)

    sp = sub.add_parser("daemon", help="后台常驻，定时循环")
    sp.add_argument("--only-video", action="store_true",
                    help="只完成视频任务点，跳过文档/阅读/测验/签到")
    sp.add_argument("--interval", type=int, default=0, help="轮询间隔（分钟）")
    sp.add_argument("--rounds", type=int, default=0, help="最多跑多少轮，0=不限")
    sp.add_argument("--speed", type=float, default=0)
    sp.add_argument("--dry-run", action="store_true")
    sp.set_defaults(func=cmd_daemon)

    sp = sub.add_parser("sign", help="只做签到")
    sp.set_defaults(func=cmd_sign)

    sp = sub.add_parser("reset-state", help="清空本地进度记录，以平台为准重新核对")
    sp.add_argument("-y", "--yes", action="store_true", help="不询问直接清空")
    sp.add_argument("--keep-backup", action="store_true", help="不生成 .bak 备份")
    sp.set_defaults(func=cmd_reset_state)

    sp = sub.add_parser("bg-start", help="后台无窗口启动（不依赖 PowerShell）")
    sp.add_argument("--interval", type=int, default=0, help="轮询间隔（分钟）")
    sp.add_argument("--only-video", action="store_true", help="只刷视频")
    sp.add_argument("--dry-run", action="store_true")
    sp.set_defaults(func=cmd_bg_start)

    sp = sub.add_parser("bg-stop", help="停止后台进程")
    sp.set_defaults(func=cmd_bg_stop)

    sp = sub.add_parser("selftest", help="离线自检（解析/加密，不联网）")
    sp.set_defaults(func=cmd_selftest)

    sp = sub.add_parser("test", help="离线自检 + 本地 mock 端到端测试")
    sp.set_defaults(func=cmd_test)

    args = p.parse_args()
    if not args.cmd:
        p.print_help()
        return 1

    cfg = load_cfg(args.config)
    cfg = resolve_paths(cfg, args.config)
    log = make_logger(cfg)
    try:
        return args.func(args, cfg, log) or 0
    except KeyboardInterrupt:
        log("已中断", "WARN")
        return 130
    except SystemExit as e:
        log(str(e), "ERROR")
        return 2
    except Exception:
        log("运行异常：\n%s" % traceback.format_exc(), "ERROR")
        return 1
    finally:
        log.close()


if __name__ == "__main__":
    sys.exit(main())
