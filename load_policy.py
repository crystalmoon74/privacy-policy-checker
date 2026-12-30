"""붙여넣은 글, 파일, 링크에서 처리방침 본문만 꺼낸다. 어디에도 저장하지 않는다.

문제가 있으면 PolicyError 로 사용자에게 보여 줄 문장을 준다.
"""
import http.client
import io
import ipaddress
import re
import socket
import ssl
import time
import zipfile
import zlib
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import certifi

MAX_CHARS = 60_000
MIN_CHARS = 200
MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 200
MAX_MOVES = 4          # 다른 주소로 이동하는 것을 따라가는 횟수
WAIT, TOTAL = 8, 20    # 응답 하나를 기다리는 시간과 전체 시간(초)
FILES = ("txt", "md", "html", "htm", "pdf", "docx")
PASTE = "본문을 복사해 '붙여넣기'에 넣어 주세요."


class PolicyError(Exception):
    """사용자에게 그대로 보여 줄 안내 문장."""


# ── 글 정리 ───────────────────────────────────────────────────

def clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060\ufeff]", "", text)   # 보이지 않는 글자
    text = "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n"))
    text = re.sub(r"^-$", "", text, flags=re.M)   # 글이 없는 목록 표시
    # 브라우저가 PDF로 인쇄할 때 쪽마다 붙이는 날짜와 주소
    text = re.sub(r"^(?:\d\d\. ?\d+\. ?\d+\. 오[전후] \d+:\d\d.*|(?:https?|file)://\S+ \d+/\d+)$", "", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def from_text(text: str) -> str:
    text = clean(text)
    if not text:
        raise PolicyError("점검할 개인정보처리방침을 넣어 주세요.")
    if len(text) > MAX_CHARS:
        raise PolicyError(f"글이 {len(text):,}자입니다. {MAX_CHARS:,}자까지 점검할 수 있습니다.")
    if len(text) < MIN_CHARS:
        raise PolicyError(f"글이 {len(text)}자로 너무 짧습니다. 개인정보처리방침 전체를 넣어 주세요.")
    if not re.search(r"개인\s*정보", text):
        raise PolicyError("'개인정보'라는 말이 없습니다. 한국어로 된 개인정보처리방침인지 확인해 주세요.")
    return text


class Reader(HTMLParser):
    """HTML에서 화면에 보이는 글만 꺼낸다. main 이나 article 안의 글은 따로도 모은다."""
    SKIP = {"script", "style", "noscript", "template", "svg", "nav", "header", "footer", "button", "select", "head", "iframe"}
    BLOCK = {"p", "div", "section", "article", "main", "ul", "ol", "li", "table", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6", "dl", "dt", "dd"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip, self.inside, self.all, self.main = [], 0, [], []

    def put(self, text):
        self.all.append(text)
        if self.inside:
            self.main.append(text)

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip.append(tag)
        if tag in ("main", "article"):
            self.inside += 1
        if tag in self.BLOCK:
            self.put("\n- " if tag == "li" else "\n")
        elif tag in ("td", "th"):
            self.put(" | ")

    def handle_endtag(self, tag):
        if tag in self.skip:   # 닫지 않은 태그가 있어도 바깥 태그가 닫히면 함께 끝낸다
            del self.skip[len(self.skip) - 1 - self.skip[::-1].index(tag):]
        if tag in self.BLOCK:
            self.put("\n")
        if tag in ("main", "article"):
            self.inside = max(0, self.inside - 1)

    def handle_data(self, data):
        if not self.skip:
            self.put(re.sub(r"\s+", " ", data))


def html_text(html: str) -> str:
    r = Reader()
    r.feed(html)
    r.close()
    whole, main = clean("".join(r.all)), clean("".join(r.main))
    return main if len(main) >= 1000 and "개인정보" in main else whole


def decode(data: bytes, charset: str = "") -> str:
    meta = re.search(rb"charset\s*=\s*[\"']?([\w-]+)", data[:3000])
    for name in (charset, meta.group(1).decode() if meta else "", "utf-8", "cp949"):
        try:
            if name:
                return data.decode(name)
        except (LookupError, UnicodeDecodeError):
            pass
    return data.decode("utf-8", errors="replace")


# ── 파일 ──────────────────────────────────────────────────────

def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    try:
        pages = PdfReader(io.BytesIO(data)).pages
        if len(pages) > MAX_PAGES:
            raise PolicyError(f"PDF가 {len(pages)}쪽입니다. {MAX_PAGES}쪽까지 읽을 수 있습니다.")
        out, size = [], 0
        for p in pages:
            out.append(p.extract_text() or "")
            size += len(out[-1])
            if size > MAX_CHARS * 2:
                break
    except PolicyError:
        raise
    except Exception:
        raise PolicyError(f"PDF를 읽지 못했습니다. 암호가 걸려 있는지 확인하거나 {PASTE}") from None
    if size < MIN_CHARS:
        raise PolicyError(f"PDF에서 글자를 찾지 못했습니다. 사진으로 된 PDF일 수 있습니다. {PASTE}")
    return "\n".join(out)


def docx_text(data: bytes) -> str:
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            with z.open("word/document.xml") as f:   # 압축을 풀면 엄청나게 커지는 파일을 막는다
                xml = f.read(MAX_BYTES * 4 + 1)
        if len(xml) > MAX_BYTES * 4 or b"<!DOCTYPE" in xml[:2000]:
            raise ValueError
        root = ElementTree.fromstring(xml)
    except Exception:
        raise PolicyError(f"워드 파일을 읽지 못했습니다. {PASTE}") from None
    return "\n".join("".join(t.text or "" if t.tag == w + "t" else " " for t in p.iter() if t.tag in (w + "t", w + "tab", w + "br"))
                     for p in root.iter(w + "p"))


def from_file(name: str, data: bytes) -> str:
    kind = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if kind not in FILES:
        more = " 한글(HWP) 파일은 PDF로 저장해 올려 주세요." if kind in ("hwp", "hwpx") else ""
        raise PolicyError(f"읽을 수 없는 파일입니다. {', '.join(FILES)} 파일을 올려 주세요.{more}")
    if len(data) > MAX_BYTES:
        raise PolicyError("파일이 5MB보다 큽니다.")
    if kind == "pdf":
        return from_text(pdf_text(data))
    if kind == "docx":
        return from_text(docx_text(data))
    return from_text(html_text(decode(data)) if kind.startswith("htm") else decode(data))


# ── 링크 ──────────────────────────────────────────────────────

def is_public(ip: str) -> bool:
    """누구나 접속하는 인터넷 주소인지 본다. 서버 자신이나 내부망 주소이면 False."""
    a = ipaddress.ip_address(ip.split("%")[0])
    if a.version == 6:
        if a.ipv4_mapped:
            return is_public(str(a.ipv4_mapped))
        if a.sixtofour or a.teredo or a in ipaddress.ip_network("64:ff9b::/96"):   # 안에 다른 주소를 숨길 수 있다
            return False
    return a.is_global and not a.is_multicast


def safe_target(url: str, resolve=socket.getaddrinfo) -> tuple:
    """주소를 검사하고 (주소 조각, 접속할 IP 목록)을 준다. 이동할 때마다 다시 검사한다."""
    try:
        u = urlsplit(url)
        host, port = u.hostname, u.port
    except ValueError:
        raise PolicyError("링크 주소가 올바르지 않습니다.") from None
    if u.scheme not in ("http", "https") or not host:
        raise PolicyError("http:// 나 https:// 로 시작하는 링크를 넣어 주세요.")
    if u.username or u.password or port not in (None, 80, 443):
        raise PolicyError("이 링크는 열 수 없습니다. 일반 웹 페이지 주소를 넣어 주세요.")
    try:
        ips = [r[4][0] for r in resolve(host, port or (443 if u.scheme == "https" else 80), type=socket.SOCK_STREAM)]
    except (OSError, UnicodeError):
        raise PolicyError("링크의 사이트를 찾지 못했습니다. 주소를 확인해 주세요.") from None
    if not ips or not all(is_public(ip) for ip in ips):
        raise PolicyError("이 링크는 열 수 없습니다. 공개된 웹 페이지 주소를 넣어 주세요.")
    return u, list(dict.fromkeys(ips))[:4]


def fetch(url: str, end: float) -> tuple:
    """한 번 접속한다. (상태, 머리말, 본문). 검사한 IP로만 접속해, 검사 뒤에 주소가 바뀌는 속임수를 막는다."""
    u, ips = safe_target(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    for n, ip in enumerate(ips, 1):   # 한 주소가 응답하지 않으면 다음 주소로 접속한다
        try:
            sock = socket.create_connection((ip, port), timeout=WAIT / 2)
            break
        except OSError:
            if n == len(ips) or time.time() > end:
                raise
    sock.settimeout(WAIT)
    try:
        if u.scheme == "https":
            sock = ssl.create_default_context(cafile=certifi.where()).wrap_socket(sock, server_hostname=u.hostname)
        con = http.client.HTTPConnection(u.hostname, port, timeout=WAIT)
        con.sock = sock
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        path = re.sub(r"[^\x21-\x7e]", lambda m: "".join(f"%{b:02X}" for b in m.group(0).encode()), path)
        con.request("GET", path, headers={"User-Agent": "Mozilla/5.0 (compatible; PolicyChecker/1.0)", "Accept": "text/html,application/pdf,text/plain",
                                          "Accept-Language": "ko", "Accept-Encoding": "identity", "Connection": "close"})
        r = con.getresponse()
        body = b""
        while r.status == 200 and (part := r.read1(65536)):
            body += part
            if len(body) > MAX_BYTES:
                raise PolicyError(f"페이지가 5MB보다 큽니다. {PASTE}")
            if time.time() > end:
                raise TimeoutError
        head = {k.lower(): v for k, v in r.getheaders()}
    finally:
        sock.close()
    if head.get("content-encoding", "").lower() == "gzip":
        body = zlib.decompressobj(31).decompress(body, MAX_BYTES * 2)
    return r.status, head, body


def from_link(url: str, get=fetch) -> str:
    url, end = url.strip(), time.time() + TOTAL
    if not url:
        raise PolicyError("개인정보처리방침이 있는 링크를 넣어 주세요.")
    if "://" not in url:
        url = "https://" + url
    try:
        for _ in range(MAX_MOVES + 1):
            status, head, body = get(url, end)
            if status not in (301, 302, 303, 307, 308) or not head.get("location"):
                break
            url = urljoin(url, head["location"])
        else:
            raise PolicyError(f"링크가 다른 주소로 너무 많이 이동합니다. {PASTE}")
    except (OSError, http.client.HTTPException, zlib.error, ValueError):
        raise PolicyError(f"링크에 접속하지 못했습니다. {PASTE}") from None
    if status != 200:
        raise PolicyError(f"사이트가 페이지를 보여 주지 않았습니다(상태 {status}). {PASTE}")
    kind = head.get("content-type", "").lower()
    if "pdf" in kind or body[:5] == b"%PDF-":
        return from_text(pdf_text(body))
    if kind and "html" not in kind and "text/plain" not in kind:
        raise PolicyError(f"웹 페이지나 PDF가 아닌 링크입니다. {PASTE}")
    charset = re.search(r"charset=[\"']?([\w-]+)", kind)
    text = decode(body, charset.group(1) if charset else "")
    text = clean(text) if "text/plain" in kind else html_text(text)
    if len(text) < MIN_CHARS or not re.search(r"개인\s*정보", text):
        raise PolicyError(f"이 페이지에서 개인정보처리방침 본문을 찾지 못했습니다. 화면을 나중에 그리는 페이지일 수 있습니다. {PASTE}")
    return from_text(text)
