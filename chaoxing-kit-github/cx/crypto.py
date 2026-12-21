# -*- coding: utf-8 -*-
"""纯标准库 AES-128-CBC + 学习通登录口令加密 + 视频进度 enc 签名。

不依赖 pycryptodome / cryptography，任何 Python 3.8+ 环境可直接跑。

逆向事实（来自 passport2.chaoxing.com 前端 JS + 多个开源实现交叉验证）：
  1. 登录：AES-128-CBC，key = iv = b"u2oh6Vu^HWe4_AES"，PKCS7 填充，结果 base64。
     字段 uname / password 都需要先加密再提交到 /fanyalogin。
  2. 视频上报：multimedia/log/a/{cpi}/{dtoken} 的 enc 参数 = md5(明文串)，
     明文串固定拼接：
        [{clazzId}][{userid}][{jobid}][{objectId}][{playingTime*1000}]
        [d_yHJ!$pdA~5][{duration*1000}][0_{duration}]
     其中 playingTime / duration 都是「秒」（整数），*1000 后是毫秒。
     注意：不同流传版本有人把 courseId 放最前面，那是错的（超星并未改动），
     校验方式是看服务端返回 200 且 isPassed 字段有变化。
"""
from __future__ import annotations

import base64
import hashlib

__all__ = [
    "AES128_CBC",
    "ChaoxingLoginCipher",
    "video_report_enc",
    "md5_hex",
]

# --------------------------------------------------------------------------
# AES 基础表
# --------------------------------------------------------------------------
_SBOX = bytes((
    0x63, 0x7C, 0x77, 0x7B, 0xF2, 0x6B, 0x6F, 0xC5, 0x30, 0x01, 0x67, 0x2B, 0xFE, 0xD7, 0xAB, 0x76,
    0xCA, 0x82, 0xC9, 0x7D, 0xFA, 0x59, 0x47, 0xF0, 0xAD, 0xD4, 0xA2, 0xAF, 0x9C, 0xA4, 0x72, 0xC0,
    0xB7, 0xFD, 0x93, 0x26, 0x36, 0x3F, 0xF7, 0xCC, 0x34, 0xA5, 0xE5, 0xF1, 0x71, 0xD8, 0x31, 0x15,
    0x04, 0xC7, 0x23, 0xC3, 0x18, 0x96, 0x05, 0x9A, 0x07, 0x12, 0x80, 0xE2, 0xEB, 0x27, 0xB2, 0x75,
    0x09, 0x83, 0x2C, 0x1A, 0x1B, 0x6E, 0x5A, 0xA0, 0x52, 0x3B, 0xD6, 0xB3, 0x29, 0xE3, 0x2F, 0x84,
    0x53, 0xD1, 0x00, 0xED, 0x20, 0xFC, 0xB1, 0x5B, 0x6A, 0xCB, 0xBE, 0x39, 0x4A, 0x4C, 0x58, 0xCF,
    0xD0, 0xEF, 0xAA, 0xFB, 0x43, 0x4D, 0x33, 0x85, 0x45, 0xF9, 0x02, 0x7F, 0x50, 0x3C, 0x9F, 0xA8,
    0x51, 0xA3, 0x40, 0x8F, 0x92, 0x9D, 0x38, 0xF5, 0xBC, 0xB6, 0xDA, 0x21, 0x10, 0xFF, 0xF3, 0xD2,
    0xCD, 0x0C, 0x13, 0xEC, 0x5F, 0x97, 0x44, 0x17, 0xC4, 0xA7, 0x7E, 0x3D, 0x64, 0x5D, 0x19, 0x73,
    0x60, 0x81, 0x4F, 0xDC, 0x22, 0x2A, 0x90, 0x88, 0x46, 0xEE, 0xB8, 0x14, 0xDE, 0x5E, 0x0B, 0xDB,
    0xE0, 0x32, 0x3A, 0x0A, 0x49, 0x06, 0x24, 0x5C, 0xC2, 0xD3, 0xAC, 0x62, 0x91, 0x95, 0xE4, 0x79,
    0xE7, 0xC8, 0x37, 0x6D, 0x8D, 0xD5, 0x4E, 0xA9, 0x6C, 0x56, 0xF4, 0xEA, 0x65, 0x7A, 0xAE, 0x08,
    0xBA, 0x78, 0x25, 0x2E, 0x1C, 0xA6, 0xB4, 0xC6, 0xE8, 0xDD, 0x74, 0x1F, 0x4B, 0xBD, 0x8B, 0x8A,
    0x70, 0x3E, 0xB5, 0x66, 0x48, 0x03, 0xF6, 0x0E, 0x61, 0x35, 0x57, 0xB9, 0x86, 0xC1, 0x1D, 0x9E,
    0xE1, 0xF8, 0x98, 0x11, 0x69, 0xD9, 0x8E, 0x94, 0x9B, 0x1E, 0x87, 0xE9, 0xCE, 0x55, 0x28, 0xDF,
    0x8C, 0xA1, 0x89, 0x0D, 0xBF, 0xE6, 0x42, 0x68, 0x41, 0x99, 0x2D, 0x0F, 0xB0, 0x54, 0xBB, 0x16,
))

_INV_SBOX = bytearray(256)
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i
_INV_SBOX = bytes(_INV_SBOX)


def _xtime(a: int) -> int:
    a <<= 1
    if a & 0x100:
        a = (a ^ 0x1B) & 0xFF
    return a


_GMUL = [[0] * 16 for _ in range(16)]
for _a in range(16):
    for _b in range(16):
        _p, _x, _y = 0, _a, _b
        while _y:
            if _y & 1:
                _p ^= _x
            _x = _xtime(_x)
            _y >>= 1
        _GMUL[_a][_b] = _p


def _gmul(a: int, b: int) -> int:
    """GF(2^8) 乘法（AES 多项式 0x11B）。"""
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


class AES128_CBC:
    """AES-128-CBC + PKCS7，纯 Python 实现（仅供小数据量口令加密用）。"""

    BLOCK = 16
    ROUNDS = 10

    def __init__(self, key: bytes, iv: bytes | None = None):
        if len(key) != 16:
            raise ValueError("AES-128 需要 16 字节密钥，当前 %d" % len(key))
        self.key = bytes(key)
        self.iv = bytes(iv if iv is not None else key)
        if len(self.iv) != 16:
            raise ValueError("IV 需要 16 字节")
        self._rk = self._expand_key(self.key)

    # ---------------- 密钥扩展 ----------------
    @staticmethod
    def _expand_key(key: bytes) -> list:
        w = [list(key[i * 4:i * 4 + 4]) for i in range(4)]
        rcon = 1
        for i in range(4, 44):
            t = list(w[i - 1])
            if i % 4 == 0:
                t = t[1:] + t[:1]                 # RotWord
                t = [_SBOX[b] for b in t]         # SubWord
                t[0] ^= rcon
                rcon = _xtime(rcon)
            w.append([w[i - 4][j] ^ t[j] for j in range(4)])
        return [bytes(b for word in w[r * 4:(r + 1) * 4] for b in word)
                for r in range(11)]

    # ---------------- 轮函数 ----------------
    @staticmethod
    def _add_round_key(s: bytes, rk: bytes) -> bytes:
        return bytes(a ^ b for a, b in zip(s, rk))

    @staticmethod
    def _sub_bytes(s: bytes) -> bytes:
        return bytes(_SBOX[b] for b in s)

    @staticmethod
    def _inv_sub_bytes(s: bytes) -> bytes:
        return bytes(_INV_SBOX[b] for b in s)

    @staticmethod
    def _shift_rows(s: bytes) -> bytes:
        out = bytearray(16)
        for r in range(4):
            for c in range(4):
                out[r + 4 * c] = s[r + 4 * ((c + r) % 4)]
        return bytes(out)

    @staticmethod
    def _inv_shift_rows(s: bytes) -> bytes:
        out = bytearray(16)
        for r in range(4):
            for c in range(4):
                out[r + 4 * c] = s[r + 4 * ((c - r) % 4)]
        return bytes(out)

    @staticmethod
    def _mix_columns(s: bytes) -> bytes:
        out = bytearray(16)
        for c in range(4):
            a0, a1, a2, a3 = s[4 * c:4 * c + 4]
            out[4 * c + 0] = _gmul(a0, 2) ^ _gmul(a1, 3) ^ a2 ^ a3
            out[4 * c + 1] = a0 ^ _gmul(a1, 2) ^ _gmul(a2, 3) ^ a3
            out[4 * c + 2] = a0 ^ a1 ^ _gmul(a2, 2) ^ _gmul(a3, 3)
            out[4 * c + 3] = _gmul(a0, 3) ^ a1 ^ a2 ^ _gmul(a3, 2)
        return bytes(out)

    @staticmethod
    def _inv_mix_columns(s: bytes) -> bytes:
        out = bytearray(16)
        for c in range(4):
            a0, a1, a2, a3 = s[4 * c:4 * c + 4]
            out[4 * c + 0] = _gmul(a0, 14) ^ _gmul(a1, 11) ^ _gmul(a2, 13) ^ _gmul(a3, 9)
            out[4 * c + 1] = _gmul(a0, 9) ^ _gmul(a1, 14) ^ _gmul(a2, 11) ^ _gmul(a3, 13)
            out[4 * c + 2] = _gmul(a0, 13) ^ _gmul(a1, 9) ^ _gmul(a2, 14) ^ _gmul(a3, 11)
            out[4 * c + 3] = _gmul(a0, 11) ^ _gmul(a1, 13) ^ _gmul(a2, 9) ^ _gmul(a3, 14)
        return bytes(out)

    # ---------------- 单块 ----------------
    def encrypt_block(self, block: bytes) -> bytes:
        if len(block) != 16:
            raise ValueError("块长度必须为 16 字节")
        s = self._add_round_key(block, self._rk[0])
        for rnd in range(1, self.ROUNDS):
            s = self._sub_bytes(s)
            s = self._shift_rows(s)
            s = self._mix_columns(s)
            s = self._add_round_key(s, self._rk[rnd])
        s = self._sub_bytes(s)
        s = self._shift_rows(s)
        return self._add_round_key(s, self._rk[self.ROUNDS])

    def decrypt_block(self, block: bytes) -> bytes:
        if len(block) != 16:
            raise ValueError("块长度必须为 16 字节")
        s = self._add_round_key(block, self._rk[self.ROUNDS])
        for rnd in range(self.ROUNDS - 1, 0, -1):
            s = self._inv_shift_rows(s)
            s = self._inv_sub_bytes(s)
            s = self._add_round_key(s, self._rk[rnd])
            s = self._inv_mix_columns(s)
        s = self._inv_shift_rows(s)
        s = self._inv_sub_bytes(s)
        return self._add_round_key(s, self._rk[0])

    # ---------------- CBC ----------------
    @staticmethod
    def _pkcs7_pad(data: bytes) -> bytes:
        n = 16 - (len(data) % 16)
        return data + bytes([n]) * n

    @staticmethod
    def _pkcs7_unpad(data: bytes) -> bytes:
        if not data:
            raise ValueError("空数据")
        n = data[-1]
        if n < 1 or n > 16 or data[-n:] != bytes([n]) * n:
            raise ValueError("PKCS7 填充非法")
        return data[:-n]

    def encrypt(self, data: bytes) -> bytes:
        data = self._pkcs7_pad(data)
        prev, out = self.iv, bytearray()
        for i in range(0, len(data), 16):
            blk = self._add_round_key(data[i:i + 16], prev)
            blk = self.encrypt_block(blk)
            out += blk
            prev = blk
        return bytes(out)

    def decrypt(self, data: bytes) -> bytes:
        if len(data) % 16:
            raise ValueError("密文长度必须是 16 的倍数")
        prev, out = self.iv, bytearray()
        for i in range(0, len(data), 16):
            blk = data[i:i + 16]
            out += self._add_round_key(self.decrypt_block(blk), prev)
            prev = blk
        return self._pkcs7_unpad(bytes(out))


# --------------------------------------------------------------------------
# 学习通专用封装
# --------------------------------------------------------------------------

class ChaoxingLoginCipher:
    """passport2.chaoxing.com/fanyalogin 的 uname / password 加密器。"""

    AES_KEY = b"u2oh6Vu^HWe4_AES"

    def __init__(self, key: bytes | None = None):
        k = key or self.AES_KEY
        self._aes = AES128_CBC(k, k)

    def encrypt(self, plaintext: str) -> str:
        return base64.b64encode(self._aes.encrypt(plaintext.encode("utf-8"))).decode("ascii")

    def decrypt(self, ciphertext: str) -> str:
        return self._aes.decrypt(base64.b64decode(ciphertext)).decode("utf-8")


def md5_hex(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def video_report_enc(clazz_id, userid, jobid, object_id,
                     playing_time: int, duration: int) -> str:
    """multimedia/log 的 enc 参数。

    playing_time / duration 单位：秒（int）。
    """
    plain = (
        "[%s][%s][%s][%s][%d][d_yHJ!$pdA~5][%d][0_%d]"
        % (clazz_id, userid, jobid, object_id,
           int(playing_time) * 1000, int(duration) * 1000, int(duration))
    )
    return md5_hex(plain)
