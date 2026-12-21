#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成两个「无窗口启动器」，并统一处理编码。

Windows 上的编码陷阱（都踩过了）：
  * PowerShell 5.1 用 ANSI 读 .ps1   → 必须存成 UTF-8 **带 BOM**
  * wscript.exe 用 ANSI 读 .vbs     → 必须存成 UTF-16LE 带 BOM
  * cmd.exe 读 .bat                 → 内容保持纯 ASCII 最稳，中文只放文件名

所以本脚本：
  1. 把目录里所有 .ps1 补上 UTF-8 BOM
  2. 写出 bg-start.vbs（UTF-16LE，中文可读）与 bg-start.bat / bg-stop.bat（纯 ASCII）
"""
from __future__ import annotations

import glob
import os

HERE = os.path.dirname(os.path.abspath(__file__))

VBS = """' bg-start.vbs -- 无窗口启动刷课守护进程
' 编码必须是 UTF-16LE（wscript 用 ANSI 读 UTF-8 会乱码）
' 注意：下面用 Chr(34) 代替双引号，避免出现三个连续双引号
Option Explicit

Dim fso, sh, here, q, cmd, rc
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh  = CreateObject("WScript.Shell")

here = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = here
q = Chr(34)

cmd = "cmd /c python " & q & here & "\\run.py" & q & " bg-start --interval 60 --only-video"
rc = sh.Run(cmd, 0, True)

If rc = 0 Then
    MsgBox "后台刷课已启动。" & vbCrLf & vbCrLf & _
           "· 隐藏窗口运行，每 60 分钟扫一轮，只刷视频" & vbCrLf & _
           "· 日志目录：" & here & "\\logs" & vbCrLf & _
           "· 想停就双击桌面「学习通停止后台」", _
           64, "学习通刷课"
Else
    MsgBox "启动失败（退出码 " & rc & "）。" & vbCrLf & vbCrLf & _
           "多半是已经在运行了 —— 先双击「学习通停止后台」，再试一次。", _
           48, "学习通刷课"
End If
"""

BAT_START = """@echo off
rem ASCII-only. Hidden (no window) launcher for the daemon.
cd /d "%~dp0"
wscript.exe //nologo "%~dp0bg-start.vbs"
exit /b 0
"""

BAT_STOP = """@echo off
rem ASCII-only. Stop the background daemon and show the result.
chcp 65001 >nul 2>&1
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
python "run.py" bg-stop
echo.
pause
"""


def write_bat(name: str, text: str):
    path = os.path.join(HERE, name)
    with open(path, "wb") as f:
        f.write(text.replace("\n", "\r\n").encode("ascii"))
    print("  写出 %-16s %5d bytes  (ASCII)" % (name, os.path.getsize(path)))


def write_vbs(name: str, text: str):
    path = os.path.join(HERE, name)
    with open(path, "wb") as f:
        f.write(text.replace("\n", "\r\n").encode("utf-16-le"))
        # 前置 BOM
    data = open(path, "rb").read()
    with open(path, "wb") as f:
        f.write(b"\xff\xfe" + data)
    print("  写出 %-16s %5d bytes  (UTF-16LE+BOM)" % (name, os.path.getsize(path)))


def add_bom_to_ps1():
    for p in sorted(glob.glob(os.path.join(HERE, "*.ps1"))):
        with open(p, "rb") as f:
            d = f.read()
        if d.startswith(b"\xef\xbb\xbf"):
            print("  已有 BOM  %s" % os.path.basename(p))
            continue
        with open(p, "wb") as f:
            f.write(b"\xef\xbb\xbf" + d)
        print("  加 BOM    %s" % os.path.basename(p))


def main():
    print("── .ps1 补 UTF-8 BOM ──")
    add_bom_to_ps1()
    print("\n── 生成启动器 ──")
    write_bat("bg-start.bat", BAT_START)
    write_bat("bg-stop.bat", BAT_STOP)
    write_vbs("bg-start.vbs", VBS)
    print("\n完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
