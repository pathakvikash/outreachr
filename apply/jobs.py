"""Jobs from a URL, a text file or CSV tracker rows; posting fetch; atomic CSV write-back."""
import csv
import io
import ipaddress
import os
import re
import shutil
import socket
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from apply.master import slug

CLOSED_MARKERS = (
    "no longer accepting", "position has been filled", "job not found", "no longer available", "job has expired",
    "this position is closed", "position has been closed", "applications are closed", "no longer open",
    "posting has closed", "job is closed",
)
ATS_DOMAINS = {
    "greenhouse.io", "lever.co", "kula.ai", "ashbyhq.com", "workable.com", "smartrecruiters.com", "dover.com",
    "breezy.hr", "recruitee.com", "teamtailor.com", "bamboohr.com", "workday.com", "myworkdayjobs.com",
}
GENERIC_PATHS = {"apply", "jobs", "job", "careers", "en", "en-us", "o", "j"}
GENERIC_HOSTS = {"boards", "job-boards", "jobs", "careers", "apply", "www", "app", "hire", "recruiting", "join"}
MIN_READABLE_CHARS = 300
NOTE_MARKER = "[apply]"

# (status code, body)
Fetcher = Callable[[str], Tuple[int, str]]


@dataclass
class Job:
    company: str = ""
    role: str = ""
    url: str = ""
    text: Optional[str] = None
    city: str = ""
    work_mode: str = ""
    experience_asked: str = ""
    stack: str = ""
    row_index: Optional[int] = None
    title: str = ""
    folder: str = ""

    @property
    def base_slug(self) -> str:
        """The company-role folder name, ignoring any folder override."""
        return f"{slug(self.company) or 'company'}-{slug(self.role) or 'role'}"[:80].rstrip("-")

    @property
    def slug(self) -> str:
        return self.folder or self.base_slug

    @classmethod
    def from_url(cls, url: str, company: str = "", role: str = "") -> "Job":
        parsed = urlparse(url)
        labels = (parsed.hostname or "").split(".")
        guess = labels[0]
        if guess in GENERIC_HOSTS:
            if ".".join(labels[-2:]) in ATS_DOMAINS:  # boards.greenhouse.io/acme/... -> first useful path segment
                guess = next((p for p in parsed.path.split("/") if p and p.lower() not in GENERIC_PATHS), "")
            else:  # careers.acme.com -> acme
                guess = labels[1] if len(labels) > 1 else ""
        return cls(company=company or guess, role=role, url=url)

    @classmethod
    def from_text_file(cls, path: str, company: str = "", role: str = "") -> "Job":
        with open(path, encoding="utf-8") as f:
            text = f.read()
        stem = os.path.splitext(os.path.basename(path))[0]
        return cls(company=company or stem, role=role or "role", text=text)


def read_csv(path: str) -> Tuple[List[str], List[Dict[str, str]]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def _rows(path: str) -> List[List[str]]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.reader(f))


def jobs_from_csv(path: str) -> List[Tuple[Job, str]]:
    """Return (job, current status) per row. row_index is the position after the header, blank lines counted."""
    rows = _rows(path)
    header = [h.strip() for h in rows[0]] if rows else []
    out = []
    for i, cells in enumerate(rows[1:]):
        if not any(c.strip() for c in cells):
            continue
        row = {h: cells[header.index(h)] for h in dict.fromkeys(header) if header.index(h) < len(cells)}
        job = Job(
            company=row.get("Company", ""),
            role=row.get("Role", ""),
            url=row.get("Apply link", "").strip(),
            city=row.get("City", ""),
            work_mode=row.get("Work mode", ""),
            experience_asked=row.get("Experience asked", ""),
            stack=row.get("Stack", ""),
            row_index=i,
        )
        out.append((job, row.get("Status", "")))
    return out


def merge_note(old: str, new: str) -> str:
    """Keep the user's own note text; replace only our previous [apply] part."""
    user_part = old.split(NOTE_MARKER)[0].strip()
    ours = f"{NOTE_MARKER} {new}" if new else ""
    return f"{user_part} {ours}".strip()


def write_back(path: str, updates: Dict[int, Dict[str, str]]) -> None:
    """Set Status/Resume/Notes on data rows by index. Only updated rows are re-serialised; every other
    line is copied as it was. Temp file in the same folder, then os.replace."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        lines = f.readlines()
    with open(path, "rb") as f:
        bom = f.read(3) == b"\xef\xbb\xbf"
    consumed = 0

    def feed():
        nonlocal consumed
        for line in lines:
            consumed += 1
            yield line

    reader, out = csv.reader(feed()), []
    cols: Dict[str, int] = {}
    while True:
        start = consumed
        try:
            cells = next(reader)
        except StopIteration:
            break
        raw = "".join(lines[start:consumed])
        idx = len(out) - 1  # data row index; -1 is the header
        if idx == -1:
            header = [h.strip() for h in cells]
            cols = {n: header.index(n) for n in ("Status", "Resume", "Notes") if n in header}
        elif idx in updates:
            cells = cells + [""] * (max((cols[k] for k in updates[idx] if k in cols), default=-1) + 1 - len(cells))
            for key, value in updates[idx].items():
                if key in cols:
                    cells[cols[key]] = merge_note(cells[cols[key]], value) if key == "Notes" else value
            eol = re.search(r"(\r\n|\n|\r)$", raw)
            buf = io.StringIO()
            csv.writer(buf, lineterminator=eol.group(1) if eol else "").writerow(cells)
            raw = buf.getvalue()
        out.append(raw)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8-sig" if bom else "utf-8") as f:
            f.write("".join(out))
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head"}
    BREAK = {"p", "br", "li", "div", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self.title = ""
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag in self.SKIP:
            self._skip += 1
        if tag in self.BREAK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        if tag in self.BREAK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def html_to_text(markup: str) -> Tuple[str, str]:
    """Return (readable text, page title)."""
    parser = _TextExtractor()
    parser.feed(markup)
    lines = (re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line), " ".join(parser.title.split())


def _check_public(url: str) -> None:
    """Refuse non-http(s) URLs and any host that resolves to a non-public address."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("not a web url")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as e:
        raise OSError("lookup failed") from e
    if not infos or not all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos):
        raise ValueError("address not allowed")


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get(url: str) -> Tuple[int, str]:
    _check_public(url)  # ponytail: DNS could change between this check and the connect; pin the address if this ever faces hostile users
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (apply-pipeline)"})
    opener = urllib.request.build_opener(_PublicRedirects)
    try:
        with opener.open(req, timeout=20) as resp:
            return resp.status, resp.read().decode(resp.headers.get_content_charset() or "utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""


def load_posting(job: Job, fetch: Fetcher = http_get) -> Tuple[Optional[str], str]:
    """Fill job.text. Return (status, note) when the job must stop here, else (None, "")."""
    if job.text is None:
        if not job.url:
            return "Needs you", "no apply link, save the posting text to job.txt"
        try:
            code, body = fetch(job.url)
        except ValueError:
            return "Needs you", "apply link is not a public web address, save the posting text to job.txt"
        except OSError:
            return "Needs you", "could not fetch the posting, save the posting text to job.txt"
        if code in (404, 410):
            return "Closed", f"HTTP {code}"
        if code >= 400:
            return "Needs you", f"posting returned HTTP {code}, save the posting text to job.txt"
        job.text, job.title = html_to_text(body)
    lowered = job.text.lower()
    for marker in CLOSED_MARKERS:
        if marker in lowered:
            return "Closed", f'posting says "{marker}"'
    if len(job.text) < MIN_READABLE_CHARS:
        return "Needs you", f"posting text too short ({len(job.text)} chars, page may need JavaScript), save the posting text to job.txt"
    return None, ""
