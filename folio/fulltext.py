"""Public full text only. No browser cookies, API secrets, paywall interaction or private hosts."""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import time
import unicodedata
from contextlib import closing
from html.parser import HTMLParser
from urllib.parse import quote, urlencode, urljoin, urlsplit

import certifi
import urllib3

from .imports import MAX_PDF_BYTES
from .sources import clean_url, doi_of

MESSAGES = {
    "paid": "需要付费或订阅，已跳过",
    "login": "需要登录或机构访问",
    "denied": "站点拒绝访问",
    "verify": "站点要求人工验证",
    "limited": "站点限流，请稍后重试",
    "missing": "未找到公开 PDF",
    "nomatch": "无法唯一匹配题名，请补充 DOI 或 PDF 链接",
    "unsafe": "不支持的地址或重定向",
    "unavailable": "链接失效或资源不存在",
    "invalid": "返回内容不是可读的 PDF",
    "large": "响应超过大小上限",
    "network": "网络连接或证书校验失败",
    "timeout": "请求超时",
    "http": "站点暂时不可用",
    "service": "题录查询服务暂时不可用",
    "error": "处理失败，请检查文件与本地存储",
    "cancelled": "用户取消",
    "duplicate": "已入库，跳过重复",
    "ok": "PDF 已入库",
}


class Failure(Exception):
    def __init__(self, code, status=None):
        self.code, self.status = code, status
        super().__init__(MESSAGES[code] + (f"（HTTP {status}）" if status else ""))


def _host_allowed(host):
    return not (
        host.startswith("scholar.google.")
        or host == "webofscience.com"
        or host.endswith(".webofscience.com")
        or host.endswith(".local")
    )


def _endpoint(host):
    # Validate every address and connect to the selected IP, keeping the original TLS name.
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses:
        raise Failure("network")
    for info in addresses:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip, "ipv4_mapped", None):
            raise Failure("unsafe")
    return min(addresses, key=lambda a: a[0] != socket.AF_INET)[4][0]


def _guard(stop, deadline):
    if stop():
        raise Failure("cancelled")
    if time.monotonic() > deadline:
        raise Failure("timeout")


def _fetch(url, stop, *, metadata=False):
    deadline = time.monotonic() + (18 if metadata else 55)
    try:
        for _ in range(6):
            _guard(stop, deadline)
            url = clean_url(url)
            parts = urlsplit(url)
            if not parts.hostname:
                raise Failure("unsafe")
            host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
            if not _host_allowed(host):
                raise Failure("missing")
            if not re.fullmatch(r"[a-z0-9.-]+", host):
                raise Failure("unsafe")
            path = quote(parts.path or "/", safe="/%:@&=+$,;!()*'~-")
            if parts.query:
                path += "?" + quote(parts.query, safe="/%:@&=+$,;!()*'~?-")
            with urllib3.HTTPSConnectionPool(
                _endpoint(host),
                port=443,
                server_hostname=host,
                assert_hostname=host,
                cert_reqs="CERT_REQUIRED",
                ca_certs=certifi.where(),
            ) as pool:
                resp = pool.urlopen(
                    "GET",
                    path,
                    headers={
                        "Host": host,
                        "User-Agent": "Folio/0.4 (local research reader)",
                        "Accept-Encoding": "identity",
                        "Accept": "application/json" if metadata else "application/pdf,text/html;q=0.8",
                    },
                    timeout=urllib3.Timeout(connect=6, read=12),
                    retries=False,
                    redirect=False,
                    preload_content=False,
                )
                try:
                    status = resp.status
                    if status in (301, 302, 303, 307, 308):
                        target = resp.headers.get("Location", "")
                        if not target:
                            raise Failure("unsafe")
                        url = urljoin(url, target)
                        if re.search(r"/(login|signin|sign-in|shibboleth)(?:[/?#]|$)", url, re.I):
                            raise Failure("login")
                        if re.search(r"/(paywall|checkout|purchase)(?:[/?#]|$)", url, re.I):
                            raise Failure("paid")
                        continue
                    if status != 200:
                        code = {
                            401: "login",
                            402: "paid",
                            403: "denied",
                            404: "unavailable",
                            410: "unavailable",
                            429: "limited",
                            451: "denied",
                        }.get(status, "http")
                        if metadata and code != "limited":
                            code = "missing" if status == 404 else "service"
                        raise Failure(code, status)
                    limit = 4_000_000 if metadata else MAX_PDF_BYTES
                    if int(resp.headers.get("Content-Length") or 0) > limit:
                        raise Failure("large")
                    buf = bytearray()
                    for chunk in resp.stream(65536, decode_content=True):
                        _guard(stop, deadline)
                        buf.extend(chunk)
                        if len(buf) > limit:
                            raise Failure("large")
                        if not metadata and not buf.startswith(b"%PDF-") and len(buf) > 2_000_000:
                            break
                    return url, bytes(buf)
                finally:
                    resp.close()
    except urllib3.exceptions.TimeoutError as exc:
        raise Failure("timeout") from exc
    except (urllib3.exceptions.HTTPError, OSError, UnicodeError, ValueError) as exc:
        raise Failure("network") from exc
    raise Failure("unsafe")


class Landing(HTMLParser):
    def __init__(self):
        super().__init__()
        self.visible, self.pdf, self.skip, self.doi = [], "", False, ""

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip = True
        if tag == "meta":
            a = dict(attrs)
            name = (a.get("name") or "").lower()
            if name == "citation_pdf_url":
                self.pdf = a.get("content") or ""
            elif name in ("citation_doi", "dc.identifier"):
                self.doi = doi_of(a.get("content")) or self.doi

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = False

    def handle_data(self, data):
        if not self.skip:
            self.visible.append(data)


def _document(url, stop, row):
    for hop in range(2):
        url, body = _fetch(url, stop)
        if body.startswith(b"%PDF-"):
            import pypdfium2 as pdfium

            try:
                with pdfium.PdfDocument(body) as doc:
                    if not len(doc):
                        raise Failure("invalid")
                    with closing(doc[0]) as page:
                        page.get_size()
                    if row["title"] in (row["url"], row["pdf"]):
                        name = doc.get_metadata_value("Title")
                        row["title"] = (
                            " ".join((name or "").split())[:360]
                            or urlsplit(url).path.split("/")[-1]
                            or "文献"
                        )
            except Exception as exc:
                raise Failure("invalid") from exc
            return body
        if b"<" not in body[:1024]:
            raise Failure("invalid")
        html = Landing()
        html.feed(body.decode("utf-8", "replace"))
        text = " ".join(" ".join(html.visible).split()).lower()
        if re.search(
            r"purchase (this |the )?(article|chapter|pdf|access)|buy (this |the )?(article|chapter|pdf)|rent this (article|chapter)|subscribe to (read|access|continue)|subscription required|purchase full text|付费阅读|购买全文|订阅后阅读|付费下载",
            text,
        ):
            raise Failure("paid")
        if re.search(r"verify you are human|checking your browser|captcha|人机验证|安全验证", text):
            raise Failure("verify")
        if re.search(
            r"(?:log ?in|sign in) (?:to (?:read|access|download)|via your institution)|请先登录|登录后下载",
            text,
        ):
            raise Failure("login")
        if row["doi"] and html.doi and row["doi"] != html.doi:
            raise Failure("nomatch")
        if not row["doi"] and html.doi:
            row["doi"] = html.doi
        if not html.pdf or hop:
            raise Failure("missing")
        url = urljoin(url, html.pdf)
    raise Failure("missing")


def _json(url, stop):
    try:
        value = json.loads(_fetch(url, stop, metadata=True)[1])
        if isinstance(value, dict):
            return value
    except (UnicodeError, ValueError):
        pass
    raise Failure("service")


def _key(title):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", title or "").casefold())


def lookup_title(row, stop):
    # Scholar's BibTeX export often omits the DOI. Never use the first fuzzy hit.
    title = row["title"]
    if len(_key(title)) < 12 or title.startswith("https://"):
        raise Failure("nomatch")
    query = {"rows": "5", "query.title": title, "select": "DOI,title,author,published,container-title"}
    first = row["author"].split(";")[0].strip().rstrip("…")
    family = first.split(",")[0] if "," in first else (first.split() or [""])[-1]
    if family:
        query["query.author"] = family
    data = _json("https://api.crossref.org/works?" + urlencode(query), stop)
    found = set()
    for item in data.get("message", {}).get("items", []):
        year = (item.get("published") or {}).get("date-parts", [[]])[0]
        if row["date"] and (not year or str(year[0]) != row["date"][:4]):
            continue
        author = (item.get("author") or [{}])[0].get("family") or ""
        if family and _key(author) != _key(family):
            continue
        candidate = (item.get("title") or [""])[0]
        # Crossref may append an editorial section label missing from the WoS title.
        if family and row["date"]:
            candidate = re.sub(r"\s*\[From the Editor\]$", "", candidate, flags=re.I)
        if _key(candidate) == _key(title) and doi_of(item.get("DOI")):
            found.add(doi_of(item["DOI"]))
    if len(found) != 1:
        raise Failure("nomatch")
    return found.pop()


def resolve(row, stop):
    """Try public PDF candidates, using only explicitly open locations for DOI lookups."""
    tried = set()
    last = None

    def attempt(link):
        nonlocal last
        url = clean_url(link)
        if not url or url in tried:
            return None
        tried.add(url)
        try:
            return _document(url, stop, row)
        except Failure as exc:
            if exc.code not in ("missing", "unavailable", "invalid", "network", "timeout", "http"):
                raise
            last = exc
            return None

    direct = row["pdf"]
    url = row["url"]
    if not direct and re.search(r"\.pdf(?:$|\?)|/pdf/|/pdf$", url, re.I):
        direct = url
    if direct:
        pdf = attempt(direct)
        if pdf:
            return pdf
    if url and not row["doi"] and not direct and _host_allowed(urlsplit(url).hostname):
        pdf = attempt(url)
        if pdf:
            return pdf
    if not row["doi"]:
        if row["title"] in (url, direct):
            raise last or Failure("missing")
        try:
            row["doi"] = lookup_title(row, stop)
        except Failure as exc:
            raise last if last and last.code != "missing" else exc
    doi = row["doi"]
    data = _json("https://api.openalex.org/works/https://doi.org/" + quote(doi, safe="/"), stop)
    if doi_of(data.get("doi")) != doi:
        raise Failure("nomatch")
    if row["title"] == doi:
        row["title"] = (data.get("title") or doi)[:500]
    row["author"] = (
        row["author"]
        or "; ".join(
            (a.get("author") or {}).get("display_name") or "" for a in data.get("authorships", [])[:25]
        )[:500]
    )
    row["date"] = row["date"] or str(data.get("publication_year") or "")
    row["source"] = (
        row["source"] or ((data.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
    )
    row["url"] = row["url"] or "https://doi.org/" + doi
    locations = [data.get("best_oa_location")] + (data.get("locations") or [])
    # Prefer an open publisher copy over a repository mirror when both exist.
    locations.sort(key=lambda loc: ((loc or {}).get("source") or {}).get("type") != "journal")
    links = [loc["pdf_url"] for loc in locations if loc and loc.get("is_oa") and loc.get("pdf_url")]
    if (data.get("open_access") or {}).get("is_oa"):
        links.append((data.get("open_access") or {}).get("oa_url"))
    if not links and row["url"] and not doi_of(row["url"]) and not direct:
        # A publisher landing page may explicitly request payment. Never submit forms.
        pdf = attempt(row["url"])
        if pdf:
            return pdf
    for link in list(dict.fromkeys(filter(None, links)))[:3]:
        pdf = attempt(link)
        if pdf:
            return pdf
    raise last or Failure("missing")
