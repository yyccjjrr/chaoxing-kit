# -*- coding: utf-8 -*-
"""零依赖 HTTP 会话层（urllib + http.cookiejar）。

对标 requests.Session 的最小可用子集：
  * 自动 cookie 管理（跨域 .chaoxing.com 正常持久化）
  * gzip/deflate 自动解压
  * 4xx/5xx 不抛异常，直接返回 Response（超星的 403 = 触发验证码，需要被上层看到）
  * 重试 + 指数退避
  * cookie 导入/导出（JSON 或 Netscape/浏览器复制格式的字符串）
"""
from __future__ import annotations

import gzip
import io
import json
import os
import random
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from http.cookiejar import Cookie, CookieJar
from typing import Any, Iterable, Mapping, Optional

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 Edg/129.0.0.0"
)

DEFAULT_HEADERS = {
    "User-Agent": DEFAULT_UA,
    "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
               "image/avif,image/webp,image/apng,*/*;q=0.8"),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

# 视频 / 音频模块要求带正确的 Referer，否则 dtoken 校验会失败
VIDEO_HEADERS = {
    "Referer": "https://mooc1.chaoxing.com/ananas/modules/video/index.html?v=2025-0725-1842",
}
AUDIO_HEADERS = {
    "Referer": "https://mooc1.chaoxing.com/ananas/modules/audio/index_new.html?v=2025-0725-1842",
}


class Response:
    __slots__ = ("status_code", "content", "headers", "url", "_text")

    def __init__(self, status_code: int, content: bytes, headers, url: str):
        self.status_code = status_code
        self.content = content
        self.headers = headers
        self.url = url
        self._text: Optional[str] = None

    @property
    def text(self) -> str:
        if self._text is None:
            ctype = ""
            try:
                ctype = self.headers.get("Content-Type", "") or ""
            except Exception:
                pass
            charset = "utf-8"
            if "charset=" in ctype:
                charset = ctype.split("charset=", 1)[1].split(";")[0].strip() or "utf-8"
            try:
                self._text = self.content.decode(charset, errors="replace")
            except LookupError:
                self._text = self.content.decode("utf-8", errors="replace")
        return self._text

    def json(self) -> Any:
        txt = self.text.strip()
        # 兼容 JSONP:  jsonp123({...})
        if txt and not txt.startswith(("{", "[")):
            i, j = txt.find("("), txt.rfind(")")
            if 0 <= i < j:
                txt = txt[i + 1:j]
        txt = txt.strip().rstrip(";")
        return json.loads(txt)

    def ok(self) -> bool:
        return 200 <= self.status_code < 400

    def __repr__(self):
        return "<Response %s %s %dB>" % (self.status_code, self.url, len(self.content))


def _decode_body(raw: bytes, encoding: str) -> bytes:
    enc = (encoding or "").lower()
    try:
        if enc == "gzip":
            return gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
        if enc == "deflate":
            try:
                return zlib.decompress(raw)
            except zlib.error:
                return zlib.decompress(raw, -zlib.MAX_WBITS)
    except Exception:
        return raw
    return raw


class Session:
    def __init__(self, headers: Optional[Mapping[str, str]] = None,
                 timeout: float = 20.0, retries: int = 3, verify: bool = True,
                 proxy: Optional[str] = None):
        self.headers = dict(DEFAULT_HEADERS)
        if headers:
            self.headers.update(headers)
        self.timeout = timeout
        self.retries = retries
        self.jar = CookieJar()
        self._ctx = ssl.create_default_context()
        if not verify:
            self._ctx.check_hostname = False
            self._ctx.verify_mode = ssl.CERT_NONE
        handler_kwargs = {}
        if proxy:
            handler_kwargs["proxies"] = {"http": proxy, "https": proxy}
        handlers = [
            urllib.request.HTTPCookieProcessor(self.jar),
            urllib.request.HTTPSHandler(context=self._ctx),
        ]
        if proxy:
            handlers.append(urllib.request.ProxyHandler(handler_kwargs["proxies"]))
        else:
            handlers.append(urllib.request.ProxyHandler({}))
        self._opener = urllib.request.build_opener(*handlers)

    # ------------------------------------------------------------------ cookies
    def cookies_dict(self) -> dict:
        return {c.name: c.value for c in self.jar}

    def set_cookie(self, name: str, value: str, domain: str = ".chaoxing.com"):
        c = Cookie(version=0, name=name, value=value, port=None, port_specified=False,
                   domain=domain, domain_specified=True, domain_initial_dot=domain.startswith("."),
                   path="/", path_specified=True, secure=False, expires=None,
                   discard=False, comment=None, comment_url=None, rest={}, rfc2109=False)
        self.jar.set_cookie(c)

    def update_cookies(self, mapping: Mapping[str, str]):
        for k, v in mapping.items():
            if v is None:
                continue
            self.set_cookie(str(k), str(v))

    def load_cookie_string(self, raw: str):
        """支持三种格式：
        1) 'a=1; b=2'
        2) 多行 'a=1' 每行一个
        3) JSON 对象 / JSON 数组（cookie-editor 导出格式）
        """
        raw = raw.strip()
        if not raw:
            return
        if raw.startswith(("{", "[")):
            data = json.loads(raw)
            if isinstance(data, dict):
                self.update_cookies(data)
            else:
                for item in data:
                    name = item.get("name") or item.get("key")
                    if name:
                        self.set_cookie(name, item.get("value", ""),
                                        item.get("domain") or ".chaoxing.com")
            return
        for part in raw.replace("\n", ";").split(";"):
            part = part.strip()
            if not part or "=" not in part:
                continue
            k, v = part.split("=", 1)
            self.update_cookies({k.strip(): v.strip()})

    def cookie_string(self) -> str:
        return "; ".join("%s=%s" % (k, v) for k, v in self.cookies_dict().items())

    def save_cookies(self, path: str):
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.cookies_dict(), f, ensure_ascii=False, indent=2)

    def load_cookies(self, path: str):
        with open(path, "r", encoding="utf-8") as f:
            self.update_cookies(json.load(f))

    # ------------------------------------------------------------------ request
    def request(self, method: str, url: str,
                params: Optional[Mapping[str, Any]] = None,
                data: Optional[Mapping[str, Any]] = None,
                headers: Optional[Mapping[str, str]] = None,
                timeout: Optional[float] = None,
                raw_body: Optional[bytes] = None,
                allow_redirects: bool = True) -> Response:
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            sep = "&" if "?" in url else "?"
            url = url + sep + urllib.parse.urlencode(clean, doseq=True)

        body = raw_body
        hdrs = dict(self.headers)
        if data is not None:
            body = urllib.parse.urlencode(data, doseq=True).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded; charset=UTF-8")
        if body is not None:
            hdrs["Content-Length"] = str(len(body))
        if headers:
            hdrs.update(headers)

        last_err = None
        for attempt in range(max(1, self.retries)):
            req = urllib.request.Request(url, data=body, headers=hdrs, method=method.upper())
            try:
                with self._opener.open(req, timeout=timeout or self.timeout) as resp:
                    raw = resp.read()
                    return Response(resp.status, _decode_body(raw, resp.headers.get("Content-Encoding")),
                                    resp.headers, resp.url if hasattr(resp, "url") else url)
            except urllib.error.HTTPError as e:
                raw = e.read() if hasattr(e, "read") else b""
                return Response(e.code, _decode_body(raw, (e.headers or {}).get("Content-Encoding")),
                                e.headers or {}, url)
            except Exception as e:            # 超时 / DNS / 连接重置
                last_err = e
                if attempt < self.retries - 1:
                    time.sleep(0.8 * (attempt + 1) + random.random() * 0.6)
        raise ConnectionError("请求失败 %s %s: %s" % (method, url, last_err))

    def get(self, url, params=None, headers=None, timeout=None, allow_redirects=True) -> Response:
        return self.request("GET", url, params=params, headers=headers,
                            timeout=timeout, allow_redirects=allow_redirects)

    def post(self, url, data=None, params=None, headers=None, timeout=None) -> Response:
        return self.request("POST", url, params=params, data=data or {}, headers=headers,
                            timeout=timeout)
