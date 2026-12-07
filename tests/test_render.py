import os

import pytest

from apply import render
from apply.render import fit_one_page, find_chrome, html_to_pdf
from apply.tailor import parse_selection
from conftest import good_reply


def selection(master, **over):
    return parse_selection(master, good_reply(master, **over))


def li_counter(limit):
    return lambda html: 2 if html.count("<li>") > limit else 1


def test_drop_order_first_and_no_entry_loses_last_bullet(master):
    drop = ["projects-3-b1", "experience-1-b4", "projects-1-b3"]
    sel = selection(master, drop_order=drop)
    result = fit_one_page(master, sel, pages_of=li_counter(23 - 3))
    assert result.pages == 1
    assert result.dropped[:3] == drop
    assert len(result.dropped) == 3
    assert all(ids for ids in result.selection.bullet_ids.values())


def test_remaining_bullets_dropped_from_the_end_never_last_of_entry(master):
    sel = selection(master)
    result = fit_one_page(master, sel, pages_of=li_counter(14))
    assert result.pages == 1
    assert all(len(ids) >= 1 for ids in result.selection.bullet_ids.values())
    assert result.html.count("<li>") <= 14
    assert result.dropped[0] == "projects-3-b4"  # last kept bullet goes first


def test_drops_whole_projects_when_bullets_cannot_go(master):
    sel = selection(master)
    # 6 entries keep one bullet each, plus 2 skill lines = 8 <li>; 7 forces a project out
    result = fit_one_page(master, sel, pages_of=li_counter(7))
    assert result.pages == 1
    assert "projects-3" not in result.selection.entry_ids and "projects-1" in result.selection.entry_ids


def test_never_one_page_terminates_with_real_page_count(master):
    calls = []

    def never(html):
        calls.append(1)
        return 3

    result = fit_one_page(master, selection(master), pages_of=never, max_iterations=5)
    assert result.pages == 3 and len(calls) <= 6


def test_densities_loosest_that_fits(master):
    sel = selection(master)
    tight_only = lambda html: 1 if "<body>" in html else 2
    assert fit_one_page(master, sel, pages_of=tight_only).density == ""
    fits_semi = lambda html: 2 if 'class="roomy"' in html or 'class="airy"' in html else 1
    result = fit_one_page(master, sel, pages_of=fits_semi)
    assert result.density == "semi" and '<body class="semi">' in result.html
    assert fit_one_page(master, sel, pages_of=lambda h: 1).density == "roomy"


def test_find_chrome_env(tmp_path, monkeypatch):
    fake = tmp_path / "chrome"
    fake.write_text("")
    monkeypatch.setenv("CHROME_PATH", str(fake))
    assert find_chrome() == str(fake)


@pytest.mark.skipif(find_chrome() is None, reason="Chrome not installed")
def test_real_chrome_one_page_pdf(master, tmp_path):
    sel = selection(master)
    try:
        result = fit_one_page(master, sel, "asha@example.com | Testville")
    except render.RenderError as e:
        pytest.skip(f"Chrome is installed but could not start here: {e}")
    html_path, pdf_path = tmp_path / "r.html", tmp_path / "r.pdf"
    html_path.write_text(result.html, encoding="utf-8")
    html_to_pdf(str(html_path), str(pdf_path))
    assert render.count_pdf_pages(str(pdf_path)) == 1
    assert os.path.getsize(pdf_path) > 1000


def test_failed_chrome_removes_the_old_pdf(tmp_path, monkeypatch):
    script = tmp_path / "chrome"
    script.write_text("#!/bin/sh\nexit 1\n")
    script.chmod(0o755)
    monkeypatch.setenv("CHROME_PATH", str(script))
    html_path, pdf_path = tmp_path / "r.html", tmp_path / "r.pdf"
    html_path.write_text("<p>x</p>")
    pdf_path.write_bytes(b"%PDF-old")
    with pytest.raises(render.RenderError):
        html_to_pdf(str(html_path), str(pdf_path))
    assert not pdf_path.exists()


def test_pdf_written_then_nonzero_exit_is_accepted(tmp_path, monkeypatch):
    """Headless Chrome sometimes writes the PDF and then exits 2 (teardown watchdog)."""
    script = tmp_path / "chrome"
    script.write_text('#!/bin/sh\nfor a in "$@"; do case "$a" in --print-to-pdf=*) printf "%%PDF-1.4\\n...\\n%%%%EOF\\n" > "${a#--print-to-pdf=}";; esac; done\nexit 2\n')
    script.chmod(0o755)
    monkeypatch.setenv("CHROME_PATH", str(script))
    html_path, pdf_path = tmp_path / "r.html", tmp_path / "r.pdf"
    html_path.write_text("<p>x</p>")
    pdf_path.write_bytes(b"%PDF-old")
    html_to_pdf(str(html_path), str(pdf_path))
    assert pdf_path.read_bytes() == b"%PDF-1.4\n...\n%%EOF\n"


def test_truncated_pdf_is_rejected_and_removed(tmp_path, monkeypatch):
    script = tmp_path / "chrome"
    script.write_text('#!/bin/sh\nfor a in "$@"; do case "$a" in --print-to-pdf=*) printf "%%PDF-1.4 abc" > "${a#--print-to-pdf=}";; esac; done\nexit 0\n')
    script.chmod(0o755)
    monkeypatch.setenv("CHROME_PATH", str(script))
    html_path, pdf_path = tmp_path / "r.html", tmp_path / "r.pdf"
    html_path.write_text("<p>x</p>")
    with pytest.raises(render.RenderError, match="incomplete"):
        html_to_pdf(str(html_path), str(pdf_path))
    assert not pdf_path.exists()


def test_chrome_flags_env_is_passed_to_chrome(tmp_path, monkeypatch):
    """Containers run Chrome as root and need --no-sandbox; CHROME_FLAGS carries it."""
    script = tmp_path / "chrome"
    script.write_text(
        '#!/bin/sh\nfor a in "$@"; do case "$a" in --print-to-pdf=*) out="${a#--print-to-pdf=}";; esac; done\n'
        'printf "%%PDF-1.4\\n%s\\n%%%%EOF" "$*" > "$out"\n'
    )
    script.chmod(0o755)
    monkeypatch.setenv("CHROME_PATH", str(script))
    monkeypatch.setenv("CHROME_FLAGS", "--no-sandbox --disable-dev-shm-usage")
    html_path, pdf_path = tmp_path / "r.html", tmp_path / "r.pdf"
    html_path.write_text("<p>x</p>")
    html_to_pdf(str(html_path), str(pdf_path))
    assert b"--no-sandbox --disable-dev-shm-usage file://" in pdf_path.read_bytes()
