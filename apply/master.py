"""Parse the master resume HTML into sections, entries and bullets with stable ids."""
import html
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import List, Optional


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _words(text: str) -> str:
    return " ".join(text.split())


VOID_TAGS = {"br", "hr", "img", "wbr"}


def strip_tags(markup: str) -> str:
    return _words(html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", " ", markup))))


@dataclass
class Bullet:
    id: str
    html: str
    text: str


@dataclass
class Entry:
    id: str
    title_html: str
    dates: str
    bullets: List[Bullet] = field(default_factory=list)

    @property
    def title(self) -> str:
        return strip_tags(self.title_html)


@dataclass
class SkillLine:
    id: str
    label: str
    items_html: str

    @property
    def text(self) -> str:
        return f"{self.label}: {strip_tags(self.items_html)}"


@dataclass
class Section:
    id: str
    name: str
    entries: List[Entry] = field(default_factory=list)
    lines: List[SkillLine] = field(default_factory=list)
    paragraphs: List[str] = field(default_factory=list)


@dataclass
class Master:
    name: str = ""
    header_lines: List[str] = field(default_factory=list)
    sections: List[Section] = field(default_factory=list)

    def section(self, name: str) -> Optional[Section]:
        return next((s for s in self.sections if s.id == slug(name)), None)

    def all_bullets(self) -> List[Bullet]:
        return [b for s in self.sections for e in s.entries for b in e.bullets]

    def full_text(self, header: bool = True) -> str:
        parts = [self.name] + [strip_tags(h) for h in self.header_lines] if header else []
        for s in self.sections:
            parts.append(s.name)
            parts += [strip_tags(p) for p in s.paragraphs]
            for e in s.entries:
                parts += [e.title, e.dates] + [b.text for b in e.bullets]
            parts += [line.text for line in s.lines]
        return "\n".join(parts)

    def profile_text(self) -> str:
        """full_text() without the name and contact lines: what the LLM sees."""
        return self.full_text(header=False)


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.master = Master()
        self._cap_tag = None
        self._cap_attrs = {}
        self._html: List[str] = []
        self._text: List[str] = []
        self._cells: List[tuple] = []
        self._in_tr = False

    @property
    def _section(self) -> Optional[Section]:
        return self.master.sections[-1] if self.master.sections else None

    def handle_starttag(self, tag, attrs):
        if self._cap_tag:
            if tag in VOID_TAGS:
                self._html.append(re.sub(r"\s*/>$", ">", self.get_starttag_text()))
                self._text.append(" ")
            else:
                self._html.append(self.get_starttag_text())
            return
        if tag in ("h1", "h2", "p", "li", "td"):
            self._cap_tag, self._cap_attrs = tag, dict(attrs)
            self._html, self._text = [], []
        elif tag == "tr":
            self._in_tr, self._cells = True, []

    def handle_endtag(self, tag):
        if self._cap_tag and tag != self._cap_tag:
            if tag not in VOID_TAGS:
                self._html.append(f"</{tag}>")
            return
        if self._cap_tag:
            self._finish_capture()
        elif tag == "tr":
            self._finish_row()

    def handle_data(self, data):
        if self._cap_tag:
            self._text.append(data)
            self._html.append(html.escape(data, quote=False))

    def _finish_capture(self):
        tag, attrs = self._cap_tag, self._cap_attrs
        inner, text = _words("".join(self._html)), _words("".join(self._text))
        self._cap_tag = None
        sec = self._section
        if tag == "h1":
            self.master.name = text
        elif tag == "h2":
            self.master.sections.append(Section(id=slug(text), name=text))
        elif tag == "td":
            self._cells.append((inner, text, "right" in attrs.get("class", "")))
        elif tag == "p":
            self._finish_paragraph(sec, inner, text, attrs)
        elif tag == "li" and sec and sec.entries:
            entry = sec.entries[-1]
            entry.bullets.append(Bullet(f"{entry.id}-b{len(entry.bullets) + 1}", inner, text))

    def _finish_paragraph(self, sec, inner, text, attrs):
        if sec is None:
            if "center" in attrs.get("class", ""):
                self.master.header_lines.append(inner)
            return
        match = re.match(r"^<b>(.*?):</b>\s*(.*)$", inner)
        if match:
            sec.lines.append(SkillLine(f"{sec.id}-l{len(sec.lines) + 1}", strip_tags(match.group(1)), match.group(2)))
        else:
            sec.paragraphs.append(inner)

    def _finish_row(self):
        self._in_tr = False
        sec = self._section
        if not sec or not self._cells:
            return
        title = next((c[0] for c in self._cells if not c[2]), "")
        dates = next((c[1] for c in self._cells if c[2]), "")
        sec.entries.append(Entry(f"{sec.id}-{len(sec.entries) + 1}", title, dates))


def parse_master(markup: str) -> Master:
    parser = _Parser()
    parser.feed(markup)
    parser.close()
    return parser.master
