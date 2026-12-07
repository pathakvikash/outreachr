"""PDF via headless Chrome, page counting, and the drop-bullets-until-one-page loop."""
import os
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Callable, List, Optional

from apply.master import Master
from apply.tailor import Selection, assemble

DEFAULT_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

PagesOf = Callable[[str], int]


class RenderError(Exception):
    pass


def find_chrome() -> Optional[str]:
    env = os.getenv("CHROME_PATH")
    if env and os.path.exists(env):
        return env
    if os.path.exists(DEFAULT_CHROME):
        return DEFAULT_CHROME
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def html_to_pdf(html_path: str, pdf_path: str) -> None:
    chrome = find_chrome()
    if not chrome:
        raise RenderError("Chrome not found; set CHROME_PATH")
    if os.path.exists(pdf_path):
        os.remove(pdf_path)  # a failed run must not leave the previous PDF to be taken as fresh
    with tempfile.TemporaryDirectory() as profile:
        cmd = [
            chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
            f"--user-data-dir={profile}", f"--print-to-pdf={os.path.abspath(pdf_path)}",
            *shlex.split(os.getenv("CHROME_FLAGS", "")),  # e.g. "--no-sandbox" in a container, where Chrome runs as root
            "file://" + os.path.abspath(html_path),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RenderError(f"Chrome did not run: {e}")
    # The old PDF was deleted above, so a non-empty file here is this run's output. The exit code is not
    # checked: headless Chrome can write the PDF and still exit non-zero when its teardown watchdog fires.
    if not os.path.exists(pdf_path) or os.path.getsize(pdf_path) == 0:
        raise RenderError(f"Chrome made no PDF (exit {proc.returncode}): {proc.stderr.strip()[-200:]}")
    with open(pdf_path, "rb") as f:
        head = f.read(4)
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - 1024))
        complete = head == b"%PDF" and b"%%EOF" in f.read()
    if not complete:
        os.remove(pdf_path)
        raise RenderError(f"Chrome wrote an incomplete PDF (exit {proc.returncode}): {proc.stderr.strip()[-200:]}")


def count_pdf_pages(pdf_path: str) -> int:
    from pypdf import PdfReader

    return len(PdfReader(pdf_path).pages)


def chrome_pages(html: str) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        html_path, pdf_path = os.path.join(tmp, "r.html"), os.path.join(tmp, "r.pdf")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html)
        html_to_pdf(html_path, pdf_path)
        return count_pdf_pages(pdf_path)


@dataclass
class FitResult:
    html: str
    selection: Selection
    pages: int
    dropped: List[str]
    density: str = ""


def _next_drop(sel: Selection) -> Optional[str]:
    """Next droppable bullet: drop_order first, then the rest from the end. Never the last bullet of an entry."""
    kept = sel.kept_bullets()
    owner = {b: e for e, ids in sel.bullet_ids.items() for b in ids}
    order = [b for b in sel.drop_order if b in kept] + [b for b in reversed(kept) if b not in sel.drop_order]
    return next((b for b in order if len(sel.bullet_ids[owner[b]]) > 1), None)


def _drop_one(sel: Selection, dropped: List[str]) -> bool:
    """Drop one bullet, else the last project entry. False when nothing is left to drop."""
    victim = _next_drop(sel)
    if victim:
        for ids in sel.bullet_ids.values():
            if victim in ids:
                ids.remove(victim)
        dropped.append(victim)
        return True
    projects = [e for e in sel.entry_ids if e.startswith("projects-")]
    if not projects:
        return False
    dropped += sel.bullet_ids.pop(projects[-1], [])
    sel.entry_ids.remove(projects[-1])
    dropped.append(projects[-1])
    return True


def fit_one_page(
    master: Master,
    selection: Selection,
    contact: Optional[str] = None,
    pages_of: PagesOf = chrome_pages,
    max_iterations: int = 40,
) -> FitResult:
    """Drop bullets at the tightest layout until one page, then loosen the layout as far as it still fits."""
    sel, dropped = selection.copy(), []
    for _ in range(max_iterations):
        markup = assemble(master, sel, contact, "")
        pages = pages_of(markup)
        if pages <= 1 or not _drop_one(sel, dropped):
            break
    else:  # the last pass dropped something we have not measured yet
        markup = assemble(master, sel, contact, "")
        pages = pages_of(markup)
    if pages > 1:
        return FitResult(markup, sel, pages, dropped, "")
    for density in ("roomy", "airy", "semi"):
        looser = assemble(master, sel, contact, density)
        if pages_of(looser) <= 1:
            return FitResult(looser, sel, 1, dropped, density)
    return FitResult(markup, sel, pages, dropped, "")
