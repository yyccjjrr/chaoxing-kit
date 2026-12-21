#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""学习通刷课 · 交互式启动菜单（给不想敲命令的人用）。

双击 启动.bat 即可。也可以在终端里 python menu.py。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.join(HERE, "run.py")
CONFIG = os.path.join(HERE, "config.json")
EXAMPLE = os.path.join(HERE, "config.example.json")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BANNER = r"""
  ┌────────────────────────────────────────────────────────┐
  │   学习通（超星）自动刷课 · 控制台                       │
  └────────────────────────────────────────────────────────┘
"""


def cls():
    os.system("cls" if os.name == "nt" else "clear")


def ensure_config() -> bool:
    if not os.path.exists(CONFIG):
        if os.path.exists(EXAMPLE):
            shutil.copyfile(EXAMPLE, CONFIG)
            print("  已从模板生成 config.json")
            return True
        print("  找不到 config.example.json")
        return False
    return True


def config_summary() -> str:
    if not os.path.exists(CONFIG):
        return "  ⚠ config.json 不存在"
    try:
        with open(CONFIG, "r", encoding="utf-8") as f:
            c = json.load(f)
    except Exception as e:
        return "  ⚠ config.json 解析失败: %s" % e
    acc = c.get("account") or {}
    has_pwd = bool(acc.get("username") and acc.get("password"))
    has_cookie = bool(acc.get("cookies")) or os.path.exists(
        (c.get("cookie_file") or "cookies.json") if os.path.isabs(c.get("cookie_file") or "")
        else os.path.join(HERE, "cookies.json"))
    st = c.get("study") or {}
    on = [n for n, k in (("视频", "do_video"), ("文档", "do_document"),
                         ("阅读", "do_read"), ("测验", "do_work"), ("签到", "do_sign"))
          if st.get(k)]
    lines = [
        "  账号密码 : %s" % ("已填写" if has_pwd else "未填写"),
        "  cookie   : %s" % ("已有" if has_cookie else "无（首次用账号密码登录即可）"),
        "  刷课范围 : %s" % ("/".join(on) if on else "⚠ 全部关闭（去「8) 打开配置文件」里打开）"),
        "  倍速     : %s    视频模式: %s" % (st.get("speed", 2.0), st.get("video_mode", "auto")),
        "  题库     : %s" % ((c.get("answer_source") or {}).get("type", "none")),
    ]
    return "\n".join(lines)


def call(args, pause=True) -> int:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    cmd = [sys.executable, RUN] + args
    print("\n  $ python run.py %s\n" % " ".join(args))
    rc = subprocess.call(cmd, cwd=HERE, env=env)
    if pause:
        print("\n  ── 结束 (退出码 %d)，按回车返回菜单 ──" % rc)
        try:
            input()
        except EOFError:
            pass
    return rc


def ask(prompt, default=""):
    try:
        v = input("  %s%s: " % (prompt, (" [%s]" % default) if default else "")).strip()
    except EOFError:
        return default
    return v or default


def open_config():
    path = CONFIG
    if not ensure_config():
        return
    if os.name == "nt":
        subprocess.Popen(["notepad.exe", path])
        print("  已用记事本打开 %s，填好 account 后保存，再回来选「2 登录」。" % path)
    else:
        print("  配置文件：%s" % path)
    time.sleep(1.2)


def menu():
    ensure_config()
    while True:
        cls()
        print(BANNER)
        print("  当前状态：")
        print(config_summary())
        print()
        print("  1) 环境自检        不联网，验证加密/解析是否正常（第一件事先跑这个）")
        print("  2) 登录            账号密码 AES 加密登录，cookie 存到 cookies.json")
        print("  3) 查看课程        列出课程 / 章节 / 未完成任务点")
        print("  4) 干跑一遍        只扫描不出手，确认要刷什么（推荐先跑）")
        print("  5) 只刷视频        ★ 只完成视频任务点，跳过文档/阅读/测验")
        print("  6) 按配置刷一轮    按 config.json 里的开关来")
        print("  7) 后台常驻        隐藏窗口，每 N 分钟自动扫一轮")
        print("  8) 签到")
        print("  9) 打开配置文件    记事本编辑 config.json")
        print(" 10) 停止后台")
        print(" 11) 清空本地进度    以平台为准重新核对（本地记录不可信时用）")
        print("  0) 退出")
        print()
        c = ask("请选择")

        if c == "1":
            call(["test"])
        elif c == "2":
            call(["login"])
        elif c == "3":
            kw = ask("课程名关键词（回车=全部，留空再回车）", "")
            args = ["courses", "-d", "--max-chapter-show", "30"]
            if kw:
                args.insert(1, kw)
            call(args)
        elif c == "4":
            only = ask("只刷视频？(y/N)", "n").lower().startswith("y")
            args = ["study", "--dry-run"]
            if only:
                args.append("--only-video")
            call(args)
        elif c in ("5", "6"):
            args = ["study"]
            if c == "5":
                args.append("--only-video")
            speed = ask("视频倍速（回车默认 1，别乱调大）", "1")
            kw = ask("只刷标题含该关键词的课（回车=全部）", "")
            limit = ask("本轮最多处理几个任务点（回车=不限）", "")
            recheck = ask("忽略本地进度、以平台为准重新核对？(y/N)", "n").lower().startswith("y")
            args += ["--speed", speed]
            if kw:
                args += ["--course", kw]
            if limit:
                args += ["--limit", limit]
            if recheck:
                args += ["--ignore-state"]
            call(args)
        elif c == "7":
            interval = ask("轮询间隔（分钟，回车默认 30）", "30")
            only = ask("只刷视频？(Y/n)", "y").lower()[:1] != "n"
            args = ["bg-start", "--interval", interval]
            if only:
                args.append("--only-video")
            call(args)
        elif c == "8":
            call(["sign"])
        elif c == "9":
            open_config()
        elif c == "10":
            call(["bg-stop"])
        elif c == "11":
            call(["reset-state"])
        elif c == "0" or c == "":
            print("  拜拜～")
            return 0
        else:
            print("  没这个选项")
            time.sleep(0.8)


if __name__ == "__main__":
    try:
        sys.exit(menu())
    except KeyboardInterrupt:
        print("\n  已退出")
