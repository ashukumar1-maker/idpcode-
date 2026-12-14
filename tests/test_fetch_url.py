"""FR-26 adapter unit tests: URL validation, allow-list, resolved-address check, bounded streaming fetch.

The network is never touched: the resolver and the HTTPS GET are injected. A test that must prove "no socket opened"
uses `no_network` (every socket entry point raises)."""
import socket
from pathlib import Path

import pytest

from barcode_detector.adapters import fetch_url
from barcode_detector.config import BDError, Config

PUBLIC = "20.60.1.2"
GOOD = "https://acct1.blob.core.windows.net/container/blob.pdf?sv=2024&sig=ZQSIG"
SRC = Path(__file__).resolve().parents[1] / "src" / "barcode_detector"


def resolver_for(*ips):
    def resolve(host, port, *a, **k):
        return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]
    return resolve


class Resp:
    def __init__(self, status=200, headers=None, chunks=(b"%PDF-1.4 x",), exc=None, on_read=None):
        self.status, self.headers, self.chunks, self.exc, self.on_read = status, headers or {}, list(chunks), exc, on_read
        self.closed = False

    def getheader(self, name, default=None):
        return self.headers.get(name.lower(), default)

    def read(self, n=-1):
        if self.on_read:
            self.on_read()
        if self.exc:
            raise self.exc
        return self.chunks.pop(0) if self.chunks else b""

    def close(self):
        self.closed = True


class Getter:
    def __init__(self, resp=None, exc=None):
        self.resp, self.exc, self.calls = resp, exc, []

    def __call__(self, host, ips, target, timeout_s):
        self.calls.append((host, tuple(ips), target, timeout_s))
        if self.exc:
            raise self.exc
        return self.resp


def run(url=GOOD, resp=None, exc=None, ips=(PUBLIC,), cfg=None, clock=None, getter=None):
    g = getter or Getter(resp if resp is not None else Resp(), exc)
    kw = {"clock": clock} if clock else {}
    return fetch_url.fetch(url, cfg or Config(enable_url_input=True), resolver=resolver_for(*ips), get=g, **kw), g


def code_of(**kw):
    with pytest.raises(BDError) as e:
        run(**kw)
    return e.value.code, e.value.status


@pytest.fixture
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network used")
    for name in ("getaddrinfo", "gethostbyname", "create_connection", "socket"):
        monkeypatch.setattr(socket, name, boom)


# ------------------------------------------------------------------------------------- validation
@pytest.mark.parametrize("url", [
    "https://acct1.blob.core.windows.net/c/b.pdf?sig=x",
    "https://ACCT1.Blob.Core.Windows.Net/c/b.pdf",
    "https://acct1.blob.core.windows.net:443/c/b.pdf?sig=x",
    "https://a.b.blob.core.windows.net/c",
])
def test_good_urls_validate_and_the_target_keeps_the_query_untouched(url, no_network):
    host, target = fetch_url.validate_url(url, ("*.blob.core.windows.net",))
    assert host.endswith(".blob.core.windows.net") and target.startswith("/c")
    if "sig=x" in url:
        assert target.endswith("?sig=x")


@pytest.mark.parametrize("url", [
    "http://acct1.blob.core.windows.net/c/b.pdf",                    # scheme
    "ftp://acct1.blob.core.windows.net/c/b.pdf",
    "https://acct1.blob.core.windows.net:8443/c/b.pdf",              # port
    "https://acct1.blob.core.windows.net:80/c/b.pdf",
    "https://user@acct1.blob.core.windows.net/c/b.pdf",              # user-info
    "https://user:pw@acct1.blob.core.windows.net/c/b.pdf",
    "https://other.example.com/c/b.pdf",                             # other host
    "https://x.blob.core.windows.net.evil.com/c/b.pdf",              # suffix trick
    "https://evilblob.core.windows.net/c/b.pdf",                     # missing dot
    "https://blob.core.windows.net/c/b.pdf",                         # suffix itself, no account label
    "https://.blob.core.windows.net/c/b.pdf",
    "https://acct1.blob.core.windows.net./c/b.pdf",                  # trailing dot
    "https://evil.com#@acct1.blob.core.windows.net/c",
    "https://127.0.0.1/c/b.pdf",                                     # IP literals
    "https://169.254.169.254/metadata",
    "https://[::1]/c/b.pdf",
    "https://[::ffff:127.0.0.1]/c",
    "https://2130706433/c",
    "https://localhost/c/b.pdf",
    "https://localhost.blob.core.windows.net.localhost/c",
    "https://acct\u00e9.blob.core.windows.net/c",
])
def test_disallowed_urls_are_refused_before_any_socket(url, no_network):
    with pytest.raises(BDError) as e:
        fetch_url.fetch(url, Config(enable_url_input=True))
    assert (e.value.code, e.value.status) == ("url_host_not_allowed", 400)


@pytest.mark.parametrize("url", ["", "   ", "not a url", "acct1.blob.core.windows.net/c", "https://", "https:///c",
                                 "https://acct1.blob.core.windows.net:99999/c", "https://acct1.blob.core.windows.net:abc/c",
                                 "https://acct1.blob.core.windows.net/c d", "https://evil.com\\@acct1.blob.core.windows.net/c", "https://acct1.blob.core.windows.net/c\n",
                                 "https://acct1.blob.core.windows.net/" + "a" * 5000, 5, None, ["https://x"], b"https://x"])
def test_malformed_urls_are_invalid_url(url, no_network):
    with pytest.raises(BDError) as e:
        fetch_url.fetch(url, Config(enable_url_input=True))
    assert (e.value.code, e.value.status) == ("invalid_url", 400)


def test_allow_list_supports_exact_and_star_suffix_entries_only(no_network):
    hosts = ("files.example.org", "*.store.example.net")
    assert fetch_url.validate_url("https://files.example.org/x", hosts)[0] == "files.example.org"
    assert fetch_url.validate_url("https://a.store.example.net/x", hosts)[0] == "a.store.example.net"
    for bad in ("https://sub.files.example.org/x", "https://store.example.net/x", "https://astore.example.net/x",
                "https://a.store.example.net.evil.com/x"):
        with pytest.raises(BDError) as e:
            fetch_url.validate_url(bad, hosts)
        assert e.value.code == "url_host_not_allowed"


@pytest.mark.parametrize("entries", [(), ("*",), ("*.*",), ("a*.example.com",), ("",), ("http://x.com",), ("*.com/",)])
def test_malformed_or_empty_allow_list_entries_allow_nothing(entries, no_network):
    for u in ("https://x.com/a", "https://a.example.com/a", "https://anything.blob.core.windows.net/a"):
        with pytest.raises(BDError) as e:
            fetch_url.validate_url(u, entries)
        assert e.value.code == "url_host_not_allowed"


# ------------------------------------------------------------------------------------- resolved addresses
@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "172.16.3.4", "192.168.1.1", "169.254.169.254", "169.254.0.1",
                                "0.0.0.0", "224.0.0.1", "240.0.0.1", "100.64.0.1", "::1", "fe80::1", "fc00::1", "ff02::1",
                                "::ffff:127.0.0.1", "::ffff:169.254.169.254", "fe80::1%eth0"])
def test_non_global_resolved_addresses_are_refused_and_nothing_is_fetched(ip):
    g = Getter()
    assert code_of(ips=(ip,), getter=g) == ("url_host_not_allowed", 400)
    assert g.calls == []


def test_one_bad_address_among_public_ones_refuses_the_host():
    g = Getter()
    assert code_of(ips=(PUBLIC, "10.1.1.1"), getter=g) == ("url_host_not_allowed", 400)
    assert g.calls == []


def test_public_ipv4_and_ipv6_are_accepted_and_passed_to_the_getter():
    data, g = run(ips=(PUBLIC, "2603:1030:b:3::152"))
    assert data == b"%PDF-1.4 x"
    host, ips, target, timeout = g.calls[0]
    assert (host, ips) == ("acct1.blob.core.windows.net", (PUBLIC, "2603:1030:b:3::152"))
    assert target == "/container/blob.pdf?sv=2024&sig=ZQSIG" and 0 < timeout <= 30


def test_resolution_failure_or_no_address_is_fetch_failed():
    def gai(*a, **k):
        raise socket.gaierror(-2, "ZQ detail")
    with pytest.raises(BDError) as e:
        fetch_url.fetch(GOOD, Config(enable_url_input=True), resolver=gai, get=Getter())
    assert (e.value.code, e.value.status) == ("fetch_failed", 502)
    assert code_of(ips=()) == ("fetch_failed", 502)


def test_resolver_timeout_is_fetch_timeout():
    def slow(*a, **k):
        raise TimeoutError("x")
    with pytest.raises(BDError) as e:
        fetch_url.fetch(GOOD, Config(enable_url_input=True), resolver=slow, get=Getter())
    assert (e.value.code, e.value.status) == ("fetch_timeout", 504)


# ------------------------------------------------------------------------------------- the GET
def test_200_returns_the_bytes_streamed_in_chunks_and_closes_the_response():
    r = Resp(chunks=[b"%PDF-", b"1.4 ", b"end"], headers={"content-length": "12"})
    data, _ = run(resp=r)
    assert data == b"%PDF-1.4 end" and r.closed


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308, 401, 403, 404, 409, 500, 503, 204, 206])
def test_non_200_is_fetch_failed_without_following_redirects(status):
    r = Resp(status=status, headers={"location": "https://evil.example/ZQ?sig=ZQSIG"})
    g = Getter(r)
    assert code_of(getter=g) == ("fetch_failed", 502)
    assert len(g.calls) == 1 and r.closed                        # exactly one request: no redirect followed


def test_content_length_over_the_cap_is_too_large_before_reading():
    r = Resp(headers={"content-length": "2048"}, chunks=[b"x"])
    assert code_of(resp=r, cfg=Config(enable_url_input=True, max_bytes=1024)) == ("too_large", 413)
    assert r.chunks == [b"x"] and r.closed                       # nothing was read


def test_streamed_bytes_over_the_cap_are_too_large_even_without_or_with_lying_length():
    for headers in ({}, {"content-length": "10"}, {"content-length": "oops"}):
        r = Resp(headers=headers, chunks=[b"a" * 700, b"b" * 700, b"c"])
        assert code_of(resp=r, cfg=Config(enable_url_input=True, max_bytes=1024)) == ("too_large", 413), headers
        assert r.closed


def test_exactly_the_cap_is_accepted():
    data, _ = run(resp=Resp(chunks=[b"a" * 512, b"b" * 512]), cfg=Config(enable_url_input=True, max_bytes=1024))
    assert len(data) == 1024


@pytest.mark.parametrize("exc", [TimeoutError("ZQ"), socket.timeout("ZQ")])
def test_timeouts_from_connect_or_read_are_fetch_timeout(exc):
    assert code_of(exc=exc) == ("fetch_timeout", 504)
    assert code_of(resp=Resp(exc=exc)) == ("fetch_timeout", 504)


@pytest.mark.parametrize("exc", [ConnectionResetError("ZQSIG"), OSError("ZQSIG"), ValueError("ZQSIG"),
                                 __import__("ssl").SSLError("ZQSIG"), __import__("http.client").client.HTTPException("ZQSIG")])
def test_other_transport_errors_are_fetch_failed(exc):
    assert code_of(exc=exc) == ("fetch_failed", 502)
    assert code_of(resp=Resp(exc=exc)) == ("fetch_failed", 502)


def test_total_time_is_bounded_to_thirty_seconds_across_reads():
    t = [0.0]

    def tick():
        t[0] += 10.0
    r = Resp(chunks=[b"a"] * 10, on_read=tick)
    assert code_of(resp=r, clock=lambda: t[0]) == ("fetch_timeout", 504)
    assert r.closed


def test_total_timeout_constant_is_thirty_seconds():
    assert fetch_url.TOTAL_TIMEOUT_S == 30


def test_errors_use_fixed_codes_statuses_and_constant_messages():
    expected = {"invalid_url": 400, "url_host_not_allowed": 400, "fetch_failed": 502, "fetch_timeout": 504,
                "too_large": 413, "url_input_not_enabled": 400}
    assert {c: fetch_url.STATUS[c] for c in expected} == expected
    for code in expected:
        msg = fetch_url.MESSAGES[code]
        assert isinstance(msg, str) and "://" not in msg and "sig=" not in msg.lower()
    with pytest.raises(BDError) as e:
        run(url="https://acct1.blob.core.windows.net:99999/c?sig=ZQSIG")
    assert e.value.message == fetch_url.MESSAGES["invalid_url"] and "ZQSIG" not in e.value.message
    assert e.value.__cause__ is None and e.value.__suppress_context__ is True


def test_the_module_writes_nothing_to_disk_and_uses_only_the_standard_library():
    import ast
    text = (SRC / "adapters" / "fetch_url.py").read_text(encoding="utf-8")
    tree = ast.parse(text)
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.level == 0:
            mods.add((n.module or "").split(".")[0])
    assert mods <= set(__import__("sys").stdlib_module_names)
    assert not mods & {"tempfile", "shutil", "pathlib", "os", "requests", "httpx", "urllib3", "aiohttp"}
    assert not any(isinstance(n, ast.Call) and getattr(n.func, "id", "") in {"open", "print"} for n in ast.walk(tree))
    assert "logging" not in mods and "setdefaulttimeout" not in text


# ------------------------------------------------------------------------------------- config
def test_config_defaults_and_env(monkeypatch):
    c = Config()
    assert c.enable_url_input is False and c.url_allowed_hosts == ("*.blob.core.windows.net",)
    monkeypatch.delenv("BD_ENABLE_URL_INPUT", raising=False)
    monkeypatch.delenv("BD_URL_ALLOWED_HOSTS", raising=False)
    assert Config.from_env().enable_url_input is False
    monkeypatch.setenv("BD_ENABLE_URL_INPUT", "1")
    monkeypatch.setenv("BD_URL_ALLOWED_HOSTS", " Files.Example.org , *.Store.example.net ,, ")
    c = Config.from_env()
    assert c.enable_url_input is True and c.url_allowed_hosts == ("files.example.org", "*.store.example.net")


def test_config_survives_the_worker_round_trip():
    from dataclasses import asdict
    c = Config(enable_url_input=True, url_allowed_hosts=("a.example.org",))
    d = asdict(c)
    assert Config(**{**d, "other_font_patterns": tuple(d["other_font_patterns"]),
                     "url_allowed_hosts": tuple(d["url_allowed_hosts"])}) == c
