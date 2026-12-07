import os

import pytest

from apply import pipeline
from apply.config import ApplyConfig
from apply.jobs import Job
from apply.llm import FakeLLM
from conftest import GOOD_COVER, POSTING, fake_pdf, good_reply, one_page

PAGE = f"<html><head><title>Backend Engineer</title></head><body><p>{POSTING}</p></body></html>"


def fetch_ok(url):
    return 200, PAGE


def make_llm(master, replies):
    return FakeLLM(replies)


def run(master, config, tmp_path, replies, job=None, fetch=fetch_ok, **kw):
    job = job or Job(company="Acme", role="Backend Engineer", url="https://example.com/job")
    llm = FakeLLM(replies)
    result = pipeline.run_job(job, master, config, llm, str(tmp_path), fetch=fetch, pages_of=one_page,
                              render_pdf=fake_pdf, **kw)
    return result, llm


def test_ready_path_writes_everything(master, config, tmp_path):
    steps = []
    result, _ = run(master, config, tmp_path, [good_reply(master), {"cover_letter": GOOD_COVER}], on_step=steps.append)
    assert (result.status, result.note) == ("Ready", "ready to submit")
    folder = tmp_path / "acme-backend-engineer"
    for name in ("resume.html", "resume.pdf", "cover-letter.md", "answers.md", "report.md", "posting.txt"):
        assert (folder / name).exists(), name
    assert result.resume_path == str(folder / "resume.pdf") and result.out_path == str(folder)
    assert "**Notice period**\n30 days" in (folder / "answers.md").read_text()
    report = (folder / "report.md").read_text()
    for part in ("Status: Ready", "PASS: years", "## Bullets picked", "- experience-1-b1: ", "## Ignored ids", "density:", "PASS: banned words"):
        assert part in report
    assert steps == ["Checking the posting", "Checking fit", "Tailoring the resume", "Fitting to one page",
                     "Running checks", "Writing files", "Writing the cover letter"]


def test_stretch_note_on_ready(master, config, tmp_path):
    job = Job(company="Acme", role="Dev", url="https://example.com/j", experience_asked="2-4 years")
    result, _ = run(master, config, tmp_path, [good_reply(master), {"cover_letter": GOOD_COVER}], job=job)
    assert result.status == "Ready" and "stretch" in result.note


@pytest.mark.parametrize("body, code", [("<p>This job is no longer available. " + "x " * 200 + "</p>", 200), ("", 404)])
def test_closed(master, config, tmp_path, body, code):
    result, llm = run(master, config, tmp_path, [], fetch=lambda url: (code, body))
    assert result.status == "Closed" and llm.prompts == []
    assert (tmp_path / "acme-backend-engineer" / "report.md").exists()


@pytest.mark.parametrize("fetch", [
    lambda url: (200, "<p>too short</p>"),
    lambda url: (_ for _ in ()).throw(OSError("network down")),
    lambda url: (500, ""),
    lambda url: (_ for _ in ()).throw(ValueError("unknown url type")),
])
def test_unreadable_needs_you(master, config, tmp_path, fetch):
    result, llm = run(master, config, tmp_path, [], fetch=fetch)
    assert result.status == "Needs you" and "job.txt" in result.note and llm.prompts == []


def test_not_a_fit_stops_before_llm(master, config, tmp_path):
    job = Job(company="Acme", role="Dev", url="https://example.com/j", experience_asked="5 years")
    result, llm = run(master, config, tmp_path, [], job=job)
    assert result.status == "Not a fit" and "limit is 2" in result.note and llm.prompts == []
    assert "FAIL: years" in (tmp_path / "acme-dev" / "report.md").read_text()


def test_one_retry_with_feedback_then_ready(master, config, tmp_path):
    bad = good_reply(master, headline="Backend Engineer | Python, Elixir")
    result, llm = run(master, config, tmp_path, [bad, good_reply(master), {"cover_letter": GOOD_COVER}])
    assert result.status == "Ready"
    assert "Your previous answer failed these checks" in llm.prompts[1] and "headline stack in master" in llm.prompts[1]
    assert "Elixir" in llm.prompts[1]


def test_invented_skill_twice_needs_you(master, config, tmp_path):
    bad = good_reply(master, headline="Backend Engineer | Python, Elixir")
    result, llm = run(master, config, tmp_path, [bad, bad])
    assert result.status == "Needs you" and "check failed: headline stack in master (Elixir)" in result.note
    assert (tmp_path / "acme-backend-engineer" / "resume.html").exists()
    assert not (tmp_path / "acme-backend-engineer" / "resume.pdf").exists()
    assert len(llm.prompts) == 2


def test_long_cover_letter_twice_keeps_resume(master, config, tmp_path):
    long_letter = {"cover_letter": "word " * 260}
    result, llm = run(master, config, tmp_path, [good_reply(master), long_letter, long_letter])
    folder = tmp_path / "acme-backend-engineer"
    assert result.status == "Needs you" and "at most 250 words" in result.note
    assert (folder / "resume.pdf").exists() and (folder / "cover-letter.md").exists()
    assert not (folder / "answers.md").exists()
    assert "failed these checks" in llm.prompts[-1]


def test_job_txt_replaces_fetch(master, config, tmp_path):
    folder = tmp_path / "acme-backend-engineer"
    folder.mkdir()
    (folder / "job.txt").write_text(POSTING)

    def boom(url):
        raise AssertionError("must not fetch")

    result, _ = run(master, config, tmp_path, [good_reply(master), {"cover_letter": GOOD_COVER}], fetch=boom)
    assert result.status == "Ready"
    assert (folder / "posting.txt").read_text() == POSTING


def test_role_comes_from_page_title(master, config, tmp_path):
    job = Job.from_url("https://www.acme.example/jobs/1")
    result, _ = run(master, config, tmp_path, [good_reply(master), {"cover_letter": GOOD_COVER}], job=job)
    assert result.out_path.endswith("acme-backend-engineer")


def test_unexpected_exception_is_needs_you(master, config, tmp_path):
    def explode(prompt):
        raise RuntimeError("model fell over")

    result, _ = run(master, config, tmp_path, explode)
    assert result.status == "Needs you" and "model fell over" in result.note


def test_two_pages_needs_you(master, config, tmp_path):
    job = Job(company="Acme", role="Dev", url="https://example.com/j")
    llm = FakeLLM([good_reply(master)])
    result = pipeline.run_job(job, master, config, llm, str(tmp_path), fetch=fetch_ok, pages_of=lambda h: 2, render_pdf=fake_pdf)
    assert result.status == "Needs you" and "could not fit one page (2 pages)" in result.note


def test_stale_files_removed_on_next_run(master, config, tmp_path):
    folder = tmp_path / "acme-backend-engineer"
    result, _ = run(master, config, tmp_path, [good_reply(master), {"cover_letter": GOOD_COVER}])
    assert result.status == "Ready"
    (folder / "job.txt").write_text("keep me")
    bad = good_reply(master, headline="Backend Engineer | Python, Elixir")
    result, _ = run(master, config, tmp_path, [bad, bad])
    assert result.status == "Needs you"
    for name in ("resume.pdf", "cover-letter.md", "answers.md"):
        assert not (folder / name).exists(), name
    assert (folder / "job.txt").read_text() == "keep me"


def test_job_txt_for_url_only_job_lives_under_the_final_folder(master, config, tmp_path):
    short = lambda url: (200, "<html><head><title>Backend Engineer</title></head><body><p>Loading...</p></body></html>")
    result, llm = run(master, config, tmp_path, [], job=Job.from_url("https://www.acme.example/jobs/1"), fetch=short)
    path = str(tmp_path / "acme-backend-engineer" / "job.txt")
    assert result.status == "Needs you" and f"save the posting text to {path} and run again" in result.note
    (tmp_path / "acme-backend-engineer" / "job.txt").write_text(POSTING)
    result, _ = run(master, config, tmp_path, [good_reply(master), {"cover_letter": GOOD_COVER}],
                    job=Job.from_url("https://www.acme.example/jobs/1"), fetch=short)
    assert result.status == "Ready"


def test_unsure_location_is_needs_you_not_not_a_fit(master, tmp_path):
    cfg = ApplyConfig(allowed_locations=["Testville"])
    banner = "<p>" + "We use cookies to improve your experience. " * 10 + "</p>"
    result, llm = run(master, cfg, tmp_path, [], fetch=lambda url: (200, banner))
    assert result.status == "Needs you" and "add the city" in result.note and llm.prompts == []
    result, _ = run(master, ApplyConfig(allowed_locations=["Testville"], skip_companies=["Acme"]), tmp_path, [],
                    fetch=lambda url: (200, banner))
    assert result.status == "Not a fit"


# ---- fetch safety (no network) -------------------------------------------------

def _resolve(monkeypatch, mapping):
    import socket

    def fake(host, port, *a, **kw):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in mapping.get(host, [host])]

    monkeypatch.setattr(socket, "getaddrinfo", fake)


@pytest.fixture
def opener(monkeypatch):
    import urllib.request

    calls = []

    def build(*handlers):
        class Op:
            def open(self, *a, **kw):
                calls.append(a)
                raise AssertionError("connected")
        return Op()

    monkeypatch.setattr(urllib.request, "build_opener", build)
    return calls


@pytest.mark.parametrize("url", [
    "file:///etc/hosts", "ftp://x/y", "http://127.0.0.1:1/", "http://169.254.169.254/latest/",
    "http://internal.example/", "http://mixed.example/",
])
def test_http_get_refuses_before_connecting(monkeypatch, opener, url):
    from apply import jobs

    _resolve(monkeypatch, {"internal.example": ["10.0.0.5"], "mixed.example": ["93.184.216.34", "10.0.0.5"]})
    with pytest.raises(ValueError):
        jobs.http_get(url)
    assert opener == []
    status, note = jobs.load_posting(jobs.Job(url=url))
    assert status == "Needs you" and "Errno" not in note and "10.0.0.5" not in note and "169.254" not in note


def test_redirect_to_private_address_refused(monkeypatch):
    import urllib.request
    from apply import jobs

    _resolve(monkeypatch, {"public.example": ["93.184.216.34"]})
    handler = jobs._PublicRedirects()
    req = urllib.request.Request("http://public.example/")
    with pytest.raises(ValueError):
        handler.redirect_request(req, None, 302, "Found", {}, "http://127.0.0.1/")
    assert handler.redirect_request(req, None, 302, "Found", {}, "http://public.example/b") is not None


def test_fetch_oserror_note_is_fixed_wording(master):
    from apply import jobs

    def fail(url):
        raise OSError(111, "Errno 111 refused 10.0.0.5")

    status, note = jobs.load_posting(jobs.Job(url="http://x.example/"), fail)
    assert status == "Needs you" and "Errno" not in note and "10.0.0.5" not in note
