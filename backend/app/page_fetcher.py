"""Fetching a web page for the recipe import: a user-supplied link, so every step is checked (SSRF).

The API makes this request on a signed-in user's say-so, from the home server's network, so it must never reach an
internal address. What `PageFetcher.fetch` does, in order, for the link and for each redirect (at most MAX_REDIRECTS):

1. The link must be `http` or `https`, with no user name or password, on port 80 or 443, and a host that is a public
   IP address or a dotted name that isn't an internal one (`localhost`, a bare Docker name such as `db`, `.local`).
2. The host is resolved here, and every address it resolves to must be public (see `is_public_address`).
3. The request goes to one of those addresses, not to a second lookup of the name, so DNS can't answer differently
   between the check and the connection (rebinding). The name is still sent as the Host header and the TLS server
   name, so certificates are checked against it.
4. Redirects are followed by hand, one hop at a time, with steps 1–3 for each.

Also: environment proxies and cookies are not used, the whole fetch has one deadline, at most MAX_BYTES of the
(decoded) body are read, and only an HTML or XML answer is accepted. A fresh client is made per hop, so nothing
carries from one site to the next.

Local development and the integration tests reach a fake site on the compose network through `allowed_origins`
(LOCAL_IMPORT_FETCH_ORIGINS, refused unless APP_ENV=local): an exact scheme://host:port skips steps 1–2's name, port
and address rules, and nothing else.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
from collections.abc import Awaitable, Callable, Iterable
from urllib.parse import urljoin, urlsplit

import httpx

logger = logging.getLogger(__name__)

MAX_URL_LENGTH = 2000
MAX_REDIRECTS = 3
MAX_BYTES = 3 * 1024 * 1024
TIMEOUT_SECONDS = 10.0
MAX_ADDRESSES = 4
ALLOWED_PORTS = {"http": 80, "https": 443}
# Plain and honest: some sites (ICA) refuse the library's own and a browser's, and answer an ordinary script's.
USER_AGENT = f"python-httpx/{httpx.__version__}"
ACCEPTED_TYPES = ("text/html", "application/xhtml+xml", "application/xml", "text/xml")
# Names that mean "this machine or this network", whatever they resolve to.
INTERNAL_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".home.arpa", ".corp", ".intranet")
# Ranges `is_global` calls global but which embed or tunnel to other addresses, or are not a public host's.
EXTRA_BLOCKED = tuple(
    ipaddress.ip_network(n)
    for n in (
        "64:ff9b::/96",  # NAT64: 64:ff9b::7f00:1 is 127.0.0.1 to a gateway
        "64:ff9b:1::/48",
        "2002::/16",  # 6to4
        "2001::/32",  # Teredo
        "100.64.0.0/10",  # carrier-grade NAT
        "192.0.0.0/24",
        "198.18.0.0/15",
        "2001:db8::/32",
    )
)


class PageFetchError(Exception):
    """The page couldn't be fetched. `detail` is English and safe to show the user."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class LinkNotAllowed(PageFetchError):
    """The link itself can't be fetched: not a public http(s) link. Nothing was sent."""


class PageNotReadable(PageFetchError):
    """The page was asked for and didn't give us a usable answer."""


Resolver = Callable[[str, int], Awaitable[list[str]]]


def is_public_address(address: str) -> bool:
    """Whether an IP address is on the public internet. Everything else is refused."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    ):
        return False
    return not any(ip.version == net.version and ip in net for net in EXTRA_BLOCKED)


async def system_resolver(host: str, port: int) -> list[str]:
    """Every address the system's DNS gives for the host, first four unique ones."""
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise PageNotReadable("The address of the page couldn't be found.") from None
    seen: dict[str, None] = {}
    for info in infos:
        seen.setdefault(str(info[4][0]), None)
    return list(seen)


def _origin(scheme: str, host: str, port: int) -> str:
    return f"{scheme}://{host}:{port}"


class PageFetcher:
    def __init__(
        self,
        *,
        resolver: Resolver = system_resolver,
        transport: httpx.AsyncBaseTransport | None = None,
        allowed_origins: Iterable[str] = (),
        timeout: float = TIMEOUT_SECONDS,
        max_bytes: int = MAX_BYTES,
        max_redirects: int = MAX_REDIRECTS,
    ) -> None:
        self._resolver = resolver
        self._transport = transport
        self._allowed_origins = frozenset(o.lower().rstrip("/") for o in allowed_origins)
        self._timeout = timeout
        self._max_bytes = max_bytes
        self._max_redirects = max_redirects

    async def fetch(self, url: str) -> str:
        """The page's HTML as text. Raises LinkNotAllowed or PageNotReadable, never anything else of its own."""
        try:
            async with asyncio.timeout(self._timeout):
                return await self._fetch(url)
        except TimeoutError:
            raise PageNotReadable("The page took too long to answer.") from None
        except PageFetchError:
            raise
        except httpx.HTTPError as exc:
            logger.info("fetch failed | %s", type(exc).__name__)
            raise PageNotReadable("The page couldn't be fetched.") from None

    async def _fetch(self, url: str) -> str:
        current = url
        for hop in range(self._max_redirects + 1):
            try:
                scheme, host, port, target = self._check_link(current)
                addresses = await self._public_addresses(scheme, host, port)
            except LinkNotAllowed as exc:
                # The link as given is the user's mistake; a redirect to somewhere forbidden is the page's.
                if hop == 0:
                    raise
                raise PageNotReadable("The page redirected somewhere that can't be fetched.") from exc
            response = await self._get(scheme, host, port, target, addresses)
            if isinstance(response, str):
                return response
            current = urljoin(current, response.location)
        raise PageNotReadable("The page redirected too many times.")

    def _check_link(self, url: str) -> tuple[str, str, int, str]:
        """(scheme, host, port, path and query) of a link that may be fetched, or LinkNotAllowed."""
        refused = LinkNotAllowed("Only public http and https links can be imported.")
        if len(url) > MAX_URL_LENGTH or any(ord(c) <= 32 or ord(c) == 127 for c in url):
            raise refused
        try:
            parts = urlsplit(url)
            host = parts.hostname
            port = parts.port
        except ValueError:
            raise refused from None
        scheme = parts.scheme.lower()
        if scheme not in ALLOWED_PORTS or not host or parts.username is not None or parts.password is not None:
            raise refused
        host = host.lower().rstrip(".")
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            raise refused from None
        effective_port = port if port is not None else ALLOWED_PORTS[scheme]
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        if _origin(scheme, host, effective_port) in self._allowed_origins:
            return scheme, host, effective_port, target
        if effective_port != ALLOWED_PORTS[scheme]:
            raise refused
        if _is_ip_literal(host):
            return scheme, host, effective_port, target
        # A name has a dot and a top-level domain that isn't a number: 127.1, 0x7f.1 and 2130706433 are ways of writing
        # an address that the system's lookup would accept.
        if (
            "." not in host
            or host.endswith(INTERNAL_SUFFIXES)
            or not re.fullmatch(r"[a-z0-9._-]+", host)
            or re.fullmatch(r"\d+|0x[0-9a-f]*", host.rsplit(".", 1)[1])
        ):
            raise refused
        return scheme, host, effective_port, target

    async def _public_addresses(self, scheme: str, host: str, port: int) -> list[str]:
        """The addresses to connect to: all of the host's, each of which must be public."""
        allowed = _origin(scheme, host, port) in self._allowed_origins
        addresses = [host] if _is_ip_literal(host) else await self._resolver(host, port)
        if not addresses:
            raise PageNotReadable("The address of the page couldn't be found.")
        if not allowed and not all(is_public_address(a) for a in addresses):
            raise LinkNotAllowed("Only public http and https links can be imported.")
        return addresses[:MAX_ADDRESSES]

    async def _get(self, scheme: str, host: str, port: int, target: str, addresses: list[str]) -> str | _Redirect:
        """One request, to the first address that connects. The HTML, or the redirect it answered with."""
        host_header = host if port == ALLOWED_PORTS[scheme] else f"{host}:{port}"
        last_error: httpx.HTTPError | None = None
        for address in addresses:
            literal = f"[{address}]" if ":" in address else address
            request_url = f"{scheme}://{literal}:{port}{target}"
            headers = {
                "Host": host_header,
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
                "Accept-Language": "sv,en;q=0.7",
            }
            client = httpx.AsyncClient(transport=self._transport, follow_redirects=False, trust_env=False)
            try:
                async with client:
                    request = client.build_request(
                        "GET", request_url, headers=headers, extensions={"sni_hostname": host}
                    )
                    response = await client.send(request, stream=True)
                    try:
                        return await self._read(response)
                    finally:
                        await response.aclose()
            except httpx.ConnectError as exc:
                last_error = exc
        assert last_error is not None
        raise last_error

    async def _read(self, response: httpx.Response) -> str | _Redirect:
        status = response.status_code
        if status in (301, 302, 303, 307, 308):
            location = response.headers.get("location")
            if not location:
                raise PageNotReadable("The page redirected without saying where.")
            return _Redirect(location)
        if status >= 400:
            raise PageNotReadable(f"The page answered {status}, so it can't be read.")
        if status != 200:
            raise PageNotReadable(f"The page answered {status}, which isn't a page.")
        content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content_type not in ACCEPTED_TYPES:
            raise PageNotReadable("The link doesn't lead to a web page.")
        declared = response.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > self._max_bytes:
            raise PageNotReadable("The page is too big.")
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body.extend(chunk)
            if len(body) > self._max_bytes:
                raise PageNotReadable("The page is too big.")
        return _decode(bytes(body), response.headers.get("content-type", ""))


class _Redirect:
    def __init__(self, location: str) -> None:
        self.location = location


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return True


_META_CHARSET = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([a-zA-Z0-9_.:-]+)""", re.IGNORECASE)


def _decode(data: bytes, content_type: str) -> str:
    """Text of the body in the charset the header, a byte order mark or a <meta> tag names, else UTF-8."""
    candidates: list[str] = []
    header = re.search(r"charset\s*=\s*([^\s;]+)", content_type, re.IGNORECASE)
    if header:
        candidates.append(header.group(1).strip("\"'"))
    meta = _META_CHARSET.search(data[:4096])
    if meta:
        candidates.append(meta.group(1).decode("ascii", "ignore"))
    candidates.append("utf-8-sig")
    for name in candidates:
        try:
            return data.decode(name)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", errors="replace")
