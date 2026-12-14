"""Fetch a PDF from a caller-supplied Blob SAS URL (FR-26), for the HTTP adapter only.

This is the one permitted outbound call of the service. Detection (the core and the worker) never imports this module.
Safeguards, in order: https only, port 443 only, no user-info, host on an allow-list (exact or "*.suffix"), every
resolved address must be public, the connection is pinned to the vetted address, redirects are never followed, the
body is streamed into memory with a size cap and a 30 s total time limit. Nothing is written to disk.

Secrecy: the URL, its query string (the SAS token), the host and the blob name are never logged and never put in an
error. Errors carry a fixed code and a constant message only; no exception text from the network layer is kept.
Standard library only. The resolver and the GET are injectable so tests never touch the network."""
from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import time
from urllib.parse import urlsplit

from ..config import BDError, Config

TOTAL_TIMEOUT_S = 30        # resolve + connect + TLS + response, in total
_CHUNK = 64 * 1024
_MAX_URL_CHARS = 4096
_MAX_ADDRESSES = 8

STATUS = {"invalid_url": 400, "url_host_not_allowed": 400, "fetch_failed": 502, "fetch_timeout": 504,
          "too_large": 413, "url_input_not_enabled": 400}
MESSAGES = {
    "invalid_url": "The request body must be JSON of the form {\"url\": \"<https blob SAS url>\"} with a valid https URL.",
    "url_host_not_allowed": "The URL is not allowed. Only https URLs on an allowed storage host are accepted.",
    "fetch_failed": "The file could not be retrieved from the URL.",
    "fetch_timeout": "Retrieving the file from the URL timed out.",
    "too_large": "The file exceeds the size limit.",
    "url_input_not_enabled": "URL input is not enabled on this deployment.",
}

_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*$")


def _err(code: str) -> BDError:
    return BDError(code, MESSAGES[code], STATUS[code])


# ---------------------------------------------------------------------------------------------- validation
def _host_allowed(host: str, patterns) -> bool:
    for raw in patterns:
        p = raw.strip().lower() if isinstance(raw, str) else ""
        if p.startswith("*."):
            suffix = p[1:]
            if _HOST_RE.match(p[2:]) and host.endswith(suffix) and len(host) > len(suffix):
                return True
        elif _HOST_RE.match(p) and host == p:
            return True
    return False


def validate_url(url, allowed_hosts) -> tuple[str, str]:
    """-> (host, request target). Raises BDError invalid_url (malformed) or url_host_not_allowed (policy)."""
    if not isinstance(url, str) or not url or len(url) > _MAX_URL_CHARS or \
            any(ch.isspace() or ch == "\\" or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise _err("invalid_url")
    try:
        parts = urlsplit(url)
        port = parts.port
        host = parts.hostname
    except ValueError:
        raise _err("invalid_url") from None
    if not parts.scheme or not parts.netloc or not host:
        raise _err("invalid_url")
    if parts.scheme != "https" or "@" in parts.netloc or (port is not None and port != 443):
        raise _err("url_host_not_allowed")
    try:
        ipaddress.ip_address(host)
        raise _err("url_host_not_allowed")          # IP literal
    except ValueError:
        pass
    if not _HOST_RE.match(host) or not _host_allowed(host, allowed_hosts):
        raise _err("url_host_not_allowed")
    if not url.isascii():
        raise _err("invalid_url")
    return host, (parts.path or "/") + ("?" + parts.query if parts.query else "")


def _public_ips(host: str, resolver) -> list[str]:
    try:
        infos = resolver(host, 443)
    except TimeoutError:
        raise _err("fetch_timeout") from None
    except Exception:
        raise _err("fetch_failed") from None
    ips: list[str] = []
    for info in infos:
        text = str(info[4][0]).split("%")[0]
        try:
            ip = ipaddress.ip_address(text)
        except ValueError:
            raise _err("fetch_failed") from None
        if ip.version == 6 and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if (not ip.is_global or ip.is_loopback or ip.is_link_local or ip.is_private or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified):
            raise _err("url_host_not_allowed")
        if text not in ips:
            ips.append(text)
    if not ips:
        raise _err("fetch_failed")
    return ips[:_MAX_ADDRESSES]


# ---------------------------------------------------------------------------------------------- real network
def _getaddrinfo(host: str, port: int):
    return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)


class _Pinned(http.client.HTTPSConnection):
    """HTTPS to one vetted IP address, with the certificate checked against the URL's host name (no DNS rebinding)."""

    def __init__(self, host, ip, timeout, context):
        super().__init__(host, 443, timeout=timeout, context=context)
        self._ip, self._ctx = ip, context

    def connect(self):
        sock = socket.create_connection((self._ip, 443), self.timeout)
        try:
            self.sock = self._ctx.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


class _Response:
    def __init__(self, conn, resp, deadline):
        self._conn, self._resp, self._deadline = conn, resp, deadline
        self.status = resp.status

    def getheader(self, name, default=None):
        return self._resp.getheader(name, default)

    def read(self, n=-1):
        left = self._deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError
        if self._conn.sock is not None:
            self._conn.sock.settimeout(left)
        return self._resp.read(n)

    def close(self):
        try:
            self._resp.close()
        finally:
            self._conn.close()


def _https_get(host: str, ips, target: str, timeout_s: float):
    deadline = time.monotonic() + timeout_s
    ctx = ssl.create_default_context()
    last: Exception | None = None
    for ip in ips:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError
        conn = _Pinned(host, ip, left, ctx)
        try:
            conn.request("GET", target, headers={"Accept": "application/pdf, */*", "Connection": "close",
                                                 "User-Agent": "barcode-detector"})
            return _Response(conn, conn.getresponse(), deadline)
        except TimeoutError:
            conn.close()
            raise
        except OSError as e:           # this address did not work: try the next vetted one
            conn.close()
            last = e
    raise last if last else OSError


# ---------------------------------------------------------------------------------------------- entry point
def fetch(url, cfg: Config, *, resolver=None, get=None, clock=None) -> bytes:
    """Validate, resolve, GET once and return the body. Raises BDError with a fixed code and constant message."""
    clock = clock or time.monotonic
    host, target = validate_url(url, cfg.url_allowed_hosts)
    deadline = clock() + TOTAL_TIMEOUT_S
    ips = _public_ips(host, resolver or _getaddrinfo)
    left = deadline - clock()
    if left <= 0:
        raise _err("fetch_timeout")
    try:
        resp = (get or _https_get)(host, ips, target, min(left, TOTAL_TIMEOUT_S))
    except BDError:
        raise
    except TimeoutError:
        raise _err("fetch_timeout") from None
    except Exception:
        raise _err("fetch_failed") from None
    try:
        if resp.status != 200:                      # 3xx is never followed; 401/403/404 give no detail
            raise _err("fetch_failed")
        try:
            declared = int(resp.getheader("content-length", ""))
        except (TypeError, ValueError):
            declared = -1
        if declared > cfg.max_bytes:
            raise _err("too_large")
        buf = bytearray()
        while True:
            chunk = resp.read(_CHUNK)
            if not chunk:
                return bytes(buf)
            buf += chunk
            if len(buf) > cfg.max_bytes:
                raise _err("too_large")
            if clock() >= deadline:
                raise _err("fetch_timeout")
    except BDError:
        raise
    except TimeoutError:
        raise _err("fetch_timeout") from None
    except Exception:
        raise _err("fetch_failed") from None
    finally:
        try:
            resp.close()
        except Exception:
            pass
