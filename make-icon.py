# -*- coding: utf-8 -*-
"""纯标准库生成桌面快捷方式用的图标（.ico + .png）。

不依赖 Pillow：自己拼 PNG（zlib）和 ICO（内嵌 32 位 BMP + 256px PNG）。
画的是一个蓝色圆角方块 + 白色播放三角 + 底部进度条。
"""
from __future__ import annotations

import os
import struct
import zlib

SIZES = [16, 24, 32, 48, 64, 128, 256]
SUPER = 4                       # 超采样倍数，用来做抗锯齿

BG = (30, 111, 219)             # 学习通蓝
BG_TOP = (58, 145, 240)         # 顶部稍亮，做一点渐变
WHITE = (255, 255, 255)
TRACK = (255, 255, 255, 90)     # 半透明轨道


# --------------------------------------------------------------------------
# 几何：全部用 0..1 的归一化坐标，方便按尺寸缩放
# --------------------------------------------------------------------------
def _round_rect(px, py, x0, y0, x1, y1, r):
    cx = min(max(px, x0 + r), x1 - r)
    cy = min(max(py, y0 + r), y1 - r)
    dx, dy = px - cx, py - cy
    return dx * dx + dy * dy <= r * r


def _triangle(px, py, a, b, c):
    def edge(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    d1 = edge(a, b, (px, py))
    d2 = edge(b, c, (px, py))
    d3 = edge(c, a, (px, py))
    neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
    pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
    return not (neg and pos)


def sample(px, py):
    """返回 (r, g, b, a)，px/py 是 0..1 坐标。"""
    # 底：圆角方块
    if not _round_rect(px, py, 0.03, 0.03, 0.97, 0.97, 0.22):
        return (0, 0, 0, 0)

    # 渐变背景
    t = min(1.0, max(0.0, (py - 0.03) / 0.94))
    col = tuple(int(BG_TOP[i] + (BG[i] - BG_TOP[i]) * t) for i in range(3))
    r, g, b, a = col[0], col[1], col[2], 255

    # 播放三角
    tri = ((0.38, 0.28), (0.38, 0.66), (0.69, 0.47))
    if _triangle(px, py, *tri):
        r, g, b, a = WHITE[0], WHITE[1], WHITE[2], 255

    # 底部进度条：轨道 + 已完成的 70%（两端圆角）
    bar_y0, bar_y1 = 0.735, 0.815
    bar_r = (bar_y1 - bar_y0) / 2.0
    if _round_rect(px, py, 0.17, bar_y0, 0.83, bar_y1, bar_r):
        done_x = 0.17 + (0.83 - 0.17) * 0.7
        if px <= done_x:
            r, g, b, a = 255, 255, 255, 255
        else:
            r, g, b, a = TRACK
    return (r, g, b, a)


def render(size):
    """渲染成 size×size 的 RGBA 行列表（每行 bytes）。"""
    step = 1.0 / (size * SUPER)
    half = step / 2.0
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            ar = ag = ab = aa = 0.0
            for sy in range(SUPER):
                py = (y * SUPER + sy) * step + half
                for sx in range(SUPER):
                    px = (x * SUPER + sx) * step + half
                    sr, sg, sb, sa = sample(px, py)
                    w = sa / 255.0
                    ar += sr * w
                    ag += sg * w
                    ab += sb * w
                    aa += sa
            n = float(SUPER * SUPER)
            a = aa / n
            if aa > 0:
                # 预乘还原
                row += bytes((int(round(ar / (aa / 255.0))), int(round(ag / (aa / 255.0))),
                              int(round(ab / (aa / 255.0))), int(round(a))))
            else:
                row += b"\x00\x00\x00\x00"
        rows.append(bytes(row))
    return rows


# --------------------------------------------------------------------------
# PNG
# --------------------------------------------------------------------------
def png_bytes(size, rows):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


# --------------------------------------------------------------------------
# ICO：小尺寸用 32 位 BMP，256 用内嵌 PNG
# --------------------------------------------------------------------------
def bmp_entry(size, rows):
    header = struct.pack("<IiiHHIIiiII",
                         40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = b""
    for y in range(size - 1, -1, -1):          # BMP 自下而上
        r = rows[y]
        for x in range(size):
            b, g, rr, a = r[x * 4], r[x * 4 + 1], r[x * 4 + 2], r[x * 4 + 3]
            pixels += bytes((b, g, rr, a))
    mask_row = ((size + 31) // 32) * 4
    mask = b"\x00" * (mask_row * size)
    return header + pixels + mask


def ico_bytes(images):
    """images: [(size, payload_bytes)]"""
    n = len(images)
    out = struct.pack("<HHH", 0, 1, n)
    offset = 6 + 16 * n
    entries, blobs = b"", b""
    for size, data in images:
        w = 0 if size >= 256 else size
        h = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs += data
    return out + entries + blobs


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    rendered = {}
    for s in SIZES:
        rendered[s] = render(s)
        print("rendered %3dpx" % s)

    # 256 单独存一份 PNG，方便预览/校验
    with open(os.path.join(here, "icon-256.png"), "wb") as f:
        f.write(png_bytes(256, rendered[256]))

    images = [(s, bmp_entry(s, rendered[s])) for s in SIZES if s < 256]
    images.append((256, png_bytes(256, rendered[256])))
    ico = ico_bytes(images)
    path = os.path.join(here, "chaoxing.ico")
    with open(path, "wb") as f:
        f.write(ico)
    print("\n写出 %s (%d bytes, %d 个尺寸)" % (path, len(ico), len(images)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
