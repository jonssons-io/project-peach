"""The recipe import's page fetcher (app/page_fetcher.py): the SSRF rules, redirects, limits and decoding.

Most tests use httpx's MockTransport and a fake resolver, so no network is touched. The last ones run a real server
on 127.0.0.1 (allowed by `allowed_origins`, as local development does) to check the real transport, the size and time
limits and that the connection goes to the checked address.
"""

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app.page_fetcher import (
    LinkNotAllowed,
    PageFetcher,
    PageNotReadable,
    is_public_address,
)

PUBLIC = "93.184.216.34"
PUBLIC_V6 = "2606:2800:220:1:248:1893:25c8:1946"
HTML = {"content-type": "text/html; charset=utf-8"}


def _resolver(mapping: dict[str, list[str]] | None = None, default: list[str] | None = None):
    """A resolver that knows `mapping` and gives `default` (a public address) for any other name."""
    calls: list[str] = []

    async def resolve(host: str, port: int) -> list[str]:
        calls.append(host)
        return (mapping or {}).get(host, default if default is not None else [PUBLIC])

    resolve.calls = calls
    return resolve


def _fetcher(handler, resolver=None, **kwargs) -> PageFetcher:
    return PageFetcher(resolver=resolver or _resolver(), transport=httpx.MockTransport(handler), **kwargs)


def _ok(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text="<html>hej</html>", headers=HTML)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1", "127.1.2.3", "0.0.0.0", "10.0.0.1", "10.255.255.255", "172.16.0.1", "172.31.255.255",
        "192.168.0.1", "169.254.169.254", "169.254.0.1", "100.64.0.1", "198.18.0.1", "192.0.0.8", "224.0.0.1",
        "240.0.0.1", "255.255.255.255", "::1", "::", "fe80::1", "fc00::1", "fd12:3456::1", "ff02::1",
        "::ffff:127.0.0.1", "::ffff:10.0.0.1", "::ffff:169.254.169.254", "64:ff9b::7f00:1", "64:ff9b::a00:1",
        "2002:7f00:1::", "2001:0:4136:e378:8000:63bf:3fff:fdd2", "2001:db8::1", "not an address", "",
    ],
)  # fmt: skip
def test_private_reserved_and_embedded_addresses_are_not_public(address):
    assert not is_public_address(address)


@pytest.mark.parametrize("address", [PUBLIC, "8.8.8.8", "1.1.1.1", "172.32.0.1", "2606:4700:4700::1111", PUBLIC_V6])
def test_public_addresses_are_public(address):
    assert is_public_address(address)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/x", "file:///etc/passwd", "gopher://example.com/", "javascript:alert(1)", "data:text/html,x",
        "//example.com/x", "example.com/x", "", "   ", "http://", "https:///x", "http://user@example.com/",
        "http://user:pass@example.com/", "http://example.com:8080/", "https://example.com:8443/", "http://example.com:22/",
        "http://localhost/", "http://LOCALHOST/", "http://localhost./", "http://foo.localhost/", "http://db/",
        "http://api:8000/", "http://printer.local/", "http://nas.lan/", "http://x.internal/", "http://router.home.arpa/",
        "http://127.0.0.1/", "http://[::1]/", "http://169.254.169.254/latest/meta-data/", "http://10.1.2.3/",
        "http://192.168.1.1/", "http://2130706433/", "http://0x7f.0.0.1/", "http://0177.0.0.1/", "http://127.1/",
        "http://[::ffff:7f00:1]/", "http://exa mple.com/", "http://example.com/a b", "http://example.com/\n",
        "http://example.com/\x00", "http://[::1/", "https://example.com:99999/", "http://" + "a" * 2000 + ".com/",
    ],
)  # fmt: skip
async def test_links_that_are_not_public_http_links_are_refused_without_a_lookup_or_a_request(url):
    resolver = _resolver()
    requests: list[httpx.Request] = []

    def handler(request):
        requests.append(request)
        return _ok(request)

    with pytest.raises(LinkNotAllowed):
        await _fetcher(handler, resolver).fetch(url)

    assert requests == []
    assert resolver.calls == []


@pytest.mark.parametrize(
    "private", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "fd00::1", "::ffff:192.168.0.1"]
)
async def test_a_name_that_resolves_to_a_private_address_is_refused(private):
    requests = []
    fetcher = _fetcher(lambda r: requests.append(r) or _ok(r), _resolver({"evil.example.com": [private]}))

    with pytest.raises(LinkNotAllowed):
        await fetcher.fetch("https://evil.example.com/recipe")

    assert requests == []


async def test_one_private_address_among_public_ones_refuses_the_name():
    fetcher = _fetcher(_ok, _resolver({"mixed.example.com": [PUBLIC, "10.0.0.1"]}))

    with pytest.raises(LinkNotAllowed):
        await fetcher.fetch("https://mixed.example.com/")


async def test_a_name_that_does_not_resolve_is_not_readable():
    async def nothing(host, port):
        return []

    with pytest.raises(PageNotReadable):
        await PageFetcher(resolver=nothing, transport=httpx.MockTransport(_ok)).fetch("https://nowhere.example.com/")


async def test_the_request_goes_to_the_checked_address_with_the_name_as_host_and_server_name():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return _ok(request)

    html = await _fetcher(handler, _resolver({"www.ica.se": [PUBLIC]})).fetch("https://www.ica.se/recept/x?a=1&b=2")

    assert html == "<html>hej</html>"
    (request,) = seen
    assert request.url.host == PUBLIC  # not a second lookup of the name
    assert request.url.path == "/recept/x" and request.url.query == b"a=1&b=2"
    assert request.headers["host"] == "www.ica.se"
    assert request.extensions["sni_hostname"] == "www.ica.se"  # the certificate is checked against the name


async def test_an_ipv6_address_is_put_in_brackets():
    seen: list[httpx.Request] = []
    fetcher = _fetcher(lambda r: seen.append(r) or _ok(r), _resolver({"v6.example.com": [PUBLIC_V6]}))

    await fetcher.fetch("https://v6.example.com/")

    assert seen[0].url.host == PUBLIC_V6


async def test_the_next_address_is_tried_when_one_does_not_connect():
    hosts: list[str] = []

    def handler(request):
        hosts.append(request.url.host)
        if request.url.host == PUBLIC:
            raise httpx.ConnectError("refused")
        return _ok(request)

    await _fetcher(handler, _resolver({"two.example.com": [PUBLIC, "8.8.8.8"]})).fetch("http://two.example.com/")

    assert hosts == [PUBLIC, "8.8.8.8"]


async def test_a_plain_user_agent_is_sent_and_no_cookies_or_credentials():
    seen: list[httpx.Request] = []
    await _fetcher(lambda r: seen.append(r) or _ok(r)).fetch("https://www.ica.se/recept/x")

    headers = seen[0].headers
    assert headers["user-agent"].startswith("python-httpx/")
    assert "cookie" not in headers and "authorization" not in headers


async def test_a_redirect_is_followed_and_each_hop_is_checked():
    resolver = _resolver()

    def handler(request):
        if request.headers["host"] == "a.example.com":
            return httpx.Response(302, headers={"location": "https://b.example.com/recept"})
        return _ok(request)

    assert await _fetcher(handler, resolver).fetch("https://a.example.com/") == "<html>hej</html>"
    assert resolver.calls == ["a.example.com", "b.example.com"]


async def test_a_relative_redirect_stays_on_the_host():
    def handler(request):
        if request.url.path == "/old":
            return httpx.Response(301, headers={"location": "/new"})
        return _ok(request)

    assert await _fetcher(handler).fetch("https://www.ica.se/old") == "<html>hej</html>"


@pytest.mark.parametrize(
    "location",
    [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8000/health",
        "http://localhost/",
        "http://db:5432/",
        "http://[::1]/",
        "file:///etc/passwd",
        "ftp://example.com/",
        "https://internal.example.com/",  # a public-looking name that resolves to a private address
    ],
)
async def test_a_redirect_to_somewhere_forbidden_is_not_readable_and_not_requested(location):
    hosts: list[str] = []

    def handler(request):
        hosts.append(request.headers["host"])
        return httpx.Response(302, headers={"location": location})

    fetcher = _fetcher(handler, _resolver({"internal.example.com": ["10.0.0.9"]}))

    with pytest.raises(PageNotReadable):
        await fetcher.fetch("https://start.example.com/")

    assert hosts == ["start.example.com"]


async def test_a_redirect_loop_stops_after_three_redirects():
    hits = []

    def handler(request):
        hits.append(1)
        return httpx.Response(302, headers={"location": "https://loop.example.com/"})

    with pytest.raises(PageNotReadable, match="redirected too many times"):
        await _fetcher(handler).fetch("https://loop.example.com/")

    assert len(hits) == 4  # the link and three redirects


async def test_a_redirect_without_a_location_is_not_readable():
    with pytest.raises(PageNotReadable):
        await _fetcher(lambda r: httpx.Response(302)).fetch("https://www.ica.se/")


@pytest.mark.parametrize("status", [401, 403, 404, 410, 429, 500, 503])
async def test_an_error_answer_is_not_readable_and_names_the_status(status):
    with pytest.raises(PageNotReadable, match=str(status)):
        await _fetcher(lambda r: httpx.Response(status, text="no")).fetch("https://www.ica.se/")


@pytest.mark.parametrize("status", [201, 204, 206])
async def test_a_success_that_is_not_a_200_page_is_not_readable(status):
    with pytest.raises(PageNotReadable):
        await _fetcher(lambda r: httpx.Response(status, text="x", headers=HTML)).fetch("https://www.ica.se/")


@pytest.mark.parametrize("content_type", ["application/json", "application/pdf", "image/png", "text/plain", ""])
async def test_only_html_and_xml_are_read(content_type):
    headers = {"content-type": content_type} if content_type else {}
    with pytest.raises(PageNotReadable):
        await _fetcher(lambda r: httpx.Response(200, content=b"x", headers=headers)).fetch("https://www.ica.se/")


@pytest.mark.parametrize("content_type", ["text/html", "TEXT/HTML; charset=UTF-8", "application/xhtml+xml", "text/xml"])
async def test_html_and_xml_types_are_read(content_type):
    page = await _fetcher(lambda r: httpx.Response(200, content=b"x", headers={"content-type": content_type})).fetch(
        "https://www.ica.se/"
    )
    assert page == "x"


async def test_a_page_over_the_size_limit_is_not_read_even_with_no_content_length():
    def handler(request):
        async def body():
            for _ in range(100):
                yield b"x" * 1024

        return httpx.Response(200, headers=HTML, content=body())

    with pytest.raises(PageNotReadable, match="too big"):
        await _fetcher(handler, max_bytes=10 * 1024).fetch("https://www.ica.se/")


async def test_a_content_length_over_the_limit_is_refused_early():
    response = httpx.Response(200, headers=HTML | {"content-length": "999999999"}, content=b"x")

    with pytest.raises(PageNotReadable, match="too big"):
        await _fetcher(lambda r: response, max_bytes=1000).fetch("https://www.ica.se/")


async def test_a_page_just_under_the_limit_is_read():
    page = await _fetcher(lambda r: httpx.Response(200, headers=HTML, content=b"x" * 1000), max_bytes=1000).fetch(
        "https://www.ica.se/"
    )
    assert len(page) == 1000


async def test_a_slow_answer_times_out_instead_of_hanging():
    async def slow(request):
        await asyncio.sleep(5)
        return _ok(request)

    with pytest.raises(PageNotReadable, match="too long"):
        await _fetcher(slow, timeout=0.1).fetch("https://www.ica.se/")


async def test_a_dns_lookup_counts_against_the_time_limit():
    async def slow_resolver(host, port):
        await asyncio.sleep(5)
        return [PUBLIC]

    with pytest.raises(PageNotReadable, match="too long"):
        await PageFetcher(resolver=slow_resolver, transport=httpx.MockTransport(_ok), timeout=0.1).fetch(
            "https://www.ica.se/"
        )


@pytest.mark.parametrize("error", [httpx.ConnectError("x"), httpx.ReadError("x"), httpx.RemoteProtocolError("x")])
async def test_a_network_error_is_not_readable_never_an_unhandled_error(error):
    def handler(request):
        raise error

    with pytest.raises(PageNotReadable):
        await _fetcher(handler).fetch("https://www.ica.se/")


@pytest.mark.parametrize(
    ("headers", "body", "expected"),
    [
        (HTML, "Köttbullar åäö".encode(), "Köttbullar åäö"),
        ({"content-type": "text/html; charset=iso-8859-1"}, "Köttbullar åäö".encode("latin-1"), "Köttbullar åäö"),
        (
            {"content-type": "text/html"},
            b'<meta charset="windows-1252"><p>\xe5\xe4\xf6',
            '<meta charset="windows-1252"><p>åäö',
        ),
        ({"content-type": "text/html"}, b"\xef\xbb\xbf<p>hej", "<p>hej"),
        ({"content-type": "text/html; charset=nonsense"}, "åäö".encode(), "åäö"),
        ({"content-type": "text/html"}, b"<p>\xff\xfe broken", "<p>�� broken"),
    ],
)  # fmt: skip
async def test_the_body_is_decoded_with_its_charset(headers, body, expected):
    page = await _fetcher(lambda r: httpx.Response(200, headers=headers, content=body)).fetch("https://www.ica.se/")
    assert page == expected


async def test_gzip_is_decoded_and_counted_after_decoding():
    import gzip

    compressed = gzip.compress(b"x" * 100_000)  # tiny on the wire, big once decoded
    response = httpx.Response(200, headers=HTML | {"content-encoding": "gzip"}, content=compressed)

    with pytest.raises(PageNotReadable, match="too big"):
        await _fetcher(lambda r: response, max_bytes=10_000).fetch("https://www.ica.se/")


async def test_environment_proxies_are_not_used(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.internal:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.internal:3128")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.internal:3128")

    # With the real transport, a proxy would be asked to connect to the address. The server below is on loopback, which
    # a proxy couldn't reach, so reading it shows the proxy variables are ignored.
    server, origin = _serve(_Handler)
    try:
        assert await PageFetcher(allowed_origins=[origin]).fetch(f"{origin}/page") == "<html>real</html>"
    finally:
        server.shutdown()


class _Handler(BaseHTTPRequestHandler):
    """A real HTTP server for the tests that need a socket."""

    def do_GET(self):
        if self.path == "/page":
            body = b"<html>real</html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/host":
            body = self.headers["Host"].encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/slow":
            threading.Event().wait(3)
            self.send_response(200)
            self.end_headers()
        elif self.path == "/endless":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            try:
                for _ in range(100_000):
                    self.wfile.write(b"x" * 1024)
            except OSError:
                pass
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):
        pass


def _serve(handler) -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


async def test_a_real_server_on_loopback_is_refused_unless_its_origin_is_allowed():
    server, origin = _serve(_Handler)
    try:
        with pytest.raises(LinkNotAllowed):
            await PageFetcher().fetch(f"{origin}/page")
        with pytest.raises(LinkNotAllowed):
            await PageFetcher(allowed_origins=["http://127.0.0.1:1"]).fetch(f"{origin}/page")
        assert await PageFetcher(allowed_origins=[origin]).fetch(f"{origin}/page") == "<html>real</html>"
    finally:
        server.shutdown()


async def test_a_real_name_is_sent_as_the_host_header_to_the_resolved_address():
    server, origin = _serve(_Handler)
    port = server.server_address[1]
    try:
        fetcher = PageFetcher(
            resolver=_resolver({"recipes.test": ["127.0.0.1"]}), allowed_origins=[f"http://recipes.test:{port}"]
        )
        assert await fetcher.fetch(f"http://recipes.test:{port}/host") == f"recipes.test:{port}"
    finally:
        server.shutdown()


async def test_a_real_slow_server_is_cut_off_at_the_time_limit():
    server, origin = _serve(_Handler)
    try:
        with pytest.raises(PageNotReadable, match="too long"):
            await PageFetcher(allowed_origins=[origin], timeout=0.3).fetch(f"{origin}/slow")
    finally:
        server.shutdown()


async def test_a_real_endless_body_is_cut_off_at_the_size_limit():
    server, origin = _serve(_Handler)
    try:
        with pytest.raises(PageNotReadable, match="too big"):
            await PageFetcher(allowed_origins=[origin], max_bytes=64 * 1024).fetch(f"{origin}/endless")
    finally:
        server.shutdown()


async def test_a_real_refused_connection_is_not_readable():
    server, origin = _serve(_Handler)
    server.shutdown()
    server.server_close()

    with pytest.raises(PageNotReadable):
        await PageFetcher(allowed_origins=[origin]).fetch(f"{origin}/page")
