import csv

from apply import pipeline
import pytest

from apply.jobs import Job, jobs_from_csv, merge_note, write_back
from apply.llm import FakeLLM
from conftest import GOOD_COVER, POSTING, fake_pdf, good_reply, one_page

HEADER = "Company,Role,Apply link,Status,Resume,Notes\r\n"
ROWS = [
    "Acme,Backend Engineer,https://x.example/a,,,my own note\r\n",
    "Bolt,Dev,https://x.example/b,Applied,,\r\n",
    "Crux,Dev,https://x.example/closed,To apply,,\r\n",
    "Dart,Dev,https://x.example/d,Interview,,call Friday,extra cell\r\n",
    "Echo,Dev,https://x.example/e,,\r\n",
]


def fetch(url):
    if url.endswith("closed"):
        return 404, ""
    mark = " ECHOMARK" if url.endswith("/e") else ""
    return 200, f"<title>Dev</title><p>{POSTING}{mark}</p>"


class Router(FakeLLM):
    """Cover letters always work; tailoring raises for Echo's posting until `heal` is set."""

    def __init__(self, master):
        self.master, self.calls, self.heal = master, [], False
        super().__init__(self.reply)

    def reply(self, prompt):
        self.calls.append(prompt)
        if "TASK: write a cover letter" in prompt:
            return {"cover_letter": GOOD_COVER}
        if "ECHOMARK" in prompt and not self.heal:
            raise RuntimeError("llm down")
        return good_reply(self.master)


def batch(path, master, config, tmp_path, llm, **kw):
    return pipeline.run_batch(str(path), master, config, llm, str(tmp_path / "out"), fetch=fetch,
                              pages_of=one_page, render_pdf=fake_pdf, **kw)


def write_csv(tmp_path, rows=ROWS):
    path = tmp_path / "t.csv"
    path.write_bytes(("﻿" + HEADER + "".join(rows)).encode("utf-8"))
    return path


def test_batch_twice(master, config, tmp_path):
    path = write_csv(tmp_path)
    original = path.read_bytes().decode("utf-8-sig").splitlines(keepends=True)
    llm = Router(master)
    seen = []
    first = batch(path, master, config, tmp_path, llm, on_result=lambda job, r: seen.append(job.company))
    assert [r.status if r else None for _, r in first] == ["Ready", None, "Closed", None, "Needs you"]
    assert seen == ["Acme", "Bolt", "Crux", "Dart", "Echo"]  # skipped rows are announced too

    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
    lines = raw.decode("utf-8-sig").splitlines(keepends=True)
    assert lines[2] == original[2] and lines[4] == original[4]  # Applied and Interview rows untouched, byte for byte
    rows = list(csv.reader(lines))
    assert rows[1][3] == "Ready" and rows[1][5].startswith("my own note [apply] ready to submit")
    assert rows[1][4].endswith("resume.pdf")
    assert rows[3][3] == "Closed" and rows[5][3] == "Needs you" and "llm down" in rows[5][5]
    assert rows[4][6] == "extra cell" and rows[4][3] == "Interview"

    # second run: only the Needs you row is tried again
    llm.calls.clear()
    llm.heal = True
    second = batch(path, master, config, tmp_path, llm)
    assert [r.status if r else None for _, r in second] == [None, None, None, None, "Ready"]
    assert sum("TASK: tailor" in c for c in llm.calls) == 1
    final = list(csv.reader(path.read_bytes().decode("utf-8-sig").splitlines(keepends=True)))
    assert final[5][3] == "Ready" and final[5][5].startswith("[apply] ready")
    assert final[1][5].count("[apply]") == 1


def test_force_reruns_applied_row_in_its_own_folder(master, config, tmp_path):
    path = write_csv(tmp_path, [ROWS[1].replace(",Applied,,", ",Applied,out/old.pdf,")])
    original = tmp_path / "out" / "bolt-dev"
    original.mkdir(parents=True)
    (original / "resume.pdf").write_bytes(b"submitted")
    results = batch(path, master, config, tmp_path, Router(master), force=True)
    assert results[0][1].status == "Ready"
    assert (original / "resume.pdf").read_bytes() == b"submitted"
    assert (tmp_path / "out" / "bolt-dev-redo" / "resume.pdf").exists()
    row = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines(keepends=True)))[1]
    assert row[3] == "Applied" and row[4] == "out/old.pdf"
    assert row[5] == "[apply] pack regenerated in bolt-dev-redo: Ready"


def test_shared_folder_rows_do_not_delete_each_other(master, config, tmp_path):
    path = write_csv(tmp_path, [
        "Acme,Backend Engineer,https://x.example/a,,,\r\n",
        "Acme,Backend Engineer,https://x.example/closed,,,\r\n",
    ])
    results = batch(path, master, config, tmp_path, Router(master))
    assert [r.status for _, r in results] == ["Ready", "Closed"]
    out = tmp_path / "out"
    assert (out / "acme-backend-engineer-row2" / "resume.pdf").exists()
    assert (out / "acme-backend-engineer-row3").is_dir()
    assert results[0][1].out_path != results[1][1].out_path


def test_write_back_keeps_ragged_rows_bom_and_mode(tmp_path):
    path = tmp_path / "t.csv"
    path.write_bytes(b"\xef\xbb\xbfCompany,Notes,Status,Notes\r\nA,hi\r\nB,x,y,z,extra\r\n")
    path.chmod(0o640)
    write_back(str(path), {0: {"Status": "Ready", "Resume": "skipped-col"}, 1: {"Status": "Closed"}})
    raw = path.read_bytes()
    assert raw == b"\xef\xbb\xbfCompany,Notes,Status,Notes\r\nA,hi,Ready\r\nB,x,Closed,z,extra\r\n"
    assert oct(path.stat().st_mode & 0o777) == "0o640"
    assert not [p for p in tmp_path.iterdir() if p.suffix == ".tmp"]


def test_write_back_lf_no_bom_no_final_newline(tmp_path):
    path = tmp_path / "t.csv"
    path.write_bytes(b"Company,Status\nA,\nB,Applied")
    write_back(str(path), {1: {"Status": "Applied"}, 0: {"Status": "Ready"}})
    assert path.read_bytes() == b"Company,Status\nA,Ready\nB,Applied"


def test_blank_line_does_not_shift_row_index(tmp_path):
    path = tmp_path / "t.csv"
    path.write_bytes(b"Company,Status\nA,\n\nB,\n")
    jobs = jobs_from_csv(str(path))
    assert [(j.company, j.row_index) for j, _ in jobs] == [("A", 0), ("B", 2)]
    write_back(str(path), {2: {"Status": "Ready"}})
    assert path.read_bytes() == b"Company,Status\nA,\n\nB,Ready\n"


def test_merge_note():
    assert merge_note("mine [apply] old", "new") == "mine [apply] new"
    assert merge_note("[apply] old", "") == ""


def test_failing_callback_does_not_stop_the_batch(master, config, tmp_path):
    path = write_csv(tmp_path)

    def boom(job, result):
        raise RuntimeError("db down")

    results = batch(path, master, config, tmp_path, Router(master), on_result=boom)
    assert [r.status if r else None for _, r in results] == ["Ready", None, "Closed", None, "Needs you"]
    rows = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines(keepends=True)))
    assert rows[1][3] == "Ready" and rows[3][3] == "Closed"


def test_csv_without_status_column_raises_before_running(master, config, tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("Company,Role,Apply link\nAcme,Dev,https://x.example/a\n")
    llm = Router(master)
    with pytest.raises(ValueError, match="needs a Status column"):
        batch(path, master, config, tmp_path, llm)
    assert llm.calls == []


@pytest.mark.parametrize("url, company", [
    ("https://boards.greenhouse.io/acme/jobs/1", "acme"),
    ("https://jobs.lever.co/acme/123", "acme"),
    ("https://careers.kula.ai/acme/1", "acme"),
    ("https://job-boards.greenhouse.io/acme/jobs/9", "acme"),
    ("https://acme.keka.com/careers/jobdetails/1", "acme"),
    ("https://acme.zohorecruit.in/jobs/Careers/1", "acme"),
    ("https://careers.acme.com/jobs/123", "acme"),
    ("https://jobs.acme.com/en-us/job/1", "acme"),
    ("https://www.acme.com/careers/1", "acme"),
    ("https://app.dover.com/apply/acme/1", "acme"),
])
def test_company_guess_from_url(url, company):
    assert Job.from_url(url).company == company


def test_blank_role_row_gets_its_own_folder(master, config, tmp_path):
    path = write_csv(tmp_path, [
        "Acme,,https://x.example/a,,,\r\n",
        "Acme,Dev,https://x.example/closed,,,\r\n",
    ])
    results = batch(path, master, config, tmp_path, Router(master))
    assert [r.status for _, r in results] == ["Ready", "Closed"]
    out = tmp_path / "out"
    assert (out / "acme-role-row2" / "resume.pdf").exists()
    assert (out / "acme-dev").is_dir() and not (out / "acme-dev" / "resume.pdf").exists()


def test_forced_applied_row_reads_job_txt_from_the_base_folder(master, config, tmp_path):
    path = write_csv(tmp_path, ["Bolt,Dev,,Applied,,\r\n"])
    base = tmp_path / "out" / "bolt-dev"
    base.mkdir(parents=True)
    (base / "job.txt").write_text(POSTING)
    results = batch(path, master, config, tmp_path, Router(master), force=True)
    assert results[0][1].status == "Ready"
    assert (tmp_path / "out" / "bolt-dev-redo" / "resume.pdf").exists()


def test_row_moved_to_a_rown_folder_still_finds_the_base_job_txt(master, config, tmp_path):
    path = write_csv(tmp_path, ["Acme,Dev,,,,\r\n", "Acme,Dev,https://x.example/closed,,,\r\n"])
    base = tmp_path / "out" / "acme-dev"
    base.mkdir(parents=True)
    (base / "job.txt").write_text(POSTING)
    results = batch(path, master, config, tmp_path, Router(master))
    assert results[0][1].status == "Ready"
    assert (tmp_path / "out" / "acme-dev-row2" / "resume.pdf").exists()
