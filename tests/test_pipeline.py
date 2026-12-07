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
