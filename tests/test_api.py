import asyncio
import json
import os
import threading

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request
from starlette.testclient import TestClient

import api
import main
import models
from apply import pipeline
from apply.llm import FakeLLM
from conftest import FIXTURE, GOOD_COVER, POSTING, fake_pdf, good_reply, one_page

CLOSED = "This position has been filled. " + "We thank everyone who applied. " * 20
TOKEN = "s3cret"


@pytest.fixture
def client(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    engine = create_engine(url)
    monkeypatch.setattr(models, "DATABASE_URL", url)
    monkeypatch.setattr(models, "engine", engine)
    monkeypatch.setattr(models, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    models.init_db()
    monkeypatch.setenv("OUTREACHR_OUT", str(tmp_path / "out"))
    monkeypatch.delenv("OUTREACHR_API_TOKEN", raising=False)
    return TestClient(api.app, base_url="http://localhost:8000", client=("127.0.0.1", 50000))


def master_bytes():
    with open(FIXTURE, "rb") as f:
        return f.read()


def post_job(client, data=None, files=None, **kw):
    files = {"master": ("master.html", master_bytes(), "text/html")} if files is None else files
    return client.post("/api/apply/job", data=data or {}, files=files, **kw)


def events(resp):
    return [json.loads(line) for line in resp.text.splitlines() if line]


def closed_job(client):
    return events(post_job(client, {"text": CLOSED, "company": "Acme", "role": "AI Engineer"}))


def test_health(client, monkeypatch):
    body = client.get("/api/health").json()
    assert body["ok"] is True and body["auth_required"] is False and body["llm"] == "litellm"
    assert isinstance(body["chrome"], bool)
    monkeypatch.setenv("OUTREACHR_API_TOKEN", TOKEN)
    monkeypatch.setenv("APPLY_LLM", "cli")
    body = client.get("/api/health").json()
    assert body["auth_required"] is True and body["llm"] == "cli"


def test_token_auth_and_cors(client, monkeypatch):
    monkeypatch.setenv("OUTREACHR_API_TOKEN", TOKEN)
    assert client.get("/api/health").status_code == 200
    for headers in ({}, {"Authorization": "Bearer nope"}):
        r = client.get("/api/applications", headers=headers)
        assert r.status_code == 401 and "error" in r.json()
    assert client.get("/api/applications", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200
    r = client.options("/api/applications", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_no_token_serves_only_loopback(client):
    assert client.get("/api/applications").status_code == 200
    remote = TestClient(api.app, client=("203.0.113.5", 50000))
    r = remote.get("/api/applications")
    assert r.status_code == 403 and "OUTREACHR_API_TOKEN" in r.json()["error"]


def test_apply_job_validation(client):
    assert post_job(client, {"text": CLOSED}, files={"x": ("x.txt", b"x")}).status_code == 400
    assert post_job(client).status_code == 400
    assert post_job(client, {"url": "ftp://x"}).status_code == 400
    big = {"master": ("master.html", b"x" * (5 * 1024 * 1024 + 1), "text/html")}
    assert post_job(client, {"text": CLOSED}, files=big).status_code == 413
    bad_config = {"master": ("m.html", master_bytes()), "config": ("c.json", b"{nope")}
    assert post_job(client, {"text": CLOSED}, files=bad_config).status_code == 400


def test_closed_posting_stream_and_files(client):
    resp = post_job(client, {"text": CLOSED, "company": "Acme", "role": "AI Engineer"})
    assert resp.status_code == 200 and resp.headers["content-type"].startswith("application/x-ndjson")
    evs = events(resp)
    assert any(e["type"] == "step" for e in evs)
    job = evs[-1]["job"]
    assert evs[-1]["type"] == "result" and job["status"] == "Closed"
    folder = job["folder"]
    assert folder and "/" not in folder and "report.md" in job["files"]
    r = client.get(f"/api/files/{folder}/report.md")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    for path in (f"/api/files/{folder}/../../etc/passwd", "/api/files/BAD_Folder/report.md", f"/api/files/{folder}/secret.txt"):
        assert client.get(path).status_code == 404
    assert client.get(f"/api/files/{folder}/resume.pdf").status_code == 404  # not generated


def test_ready_path_and_applications(client, monkeypatch):
    real = pipeline.run_job

    def wrapped(job, master, config, **kw):
        llm = FakeLLM([good_reply(master), {"cover_letter": GOOD_COVER}])
        return real(job, master, config, llm, pages_of=one_page, render_pdf=fake_pdf, **kw)

    monkeypatch.setattr(pipeline, "run_job", wrapped)
    evs = events(post_job(client, {"text": POSTING, "company": "Acme", "role": "Backend Engineer"}))
    job = evs[-1]["job"]
    assert evs[-1]["type"] == "result" and job["status"] == "Ready"
    assert {"resume.pdf", "cover-letter.md"} <= set(job["files"])
    r = client.get(f"/api/files/{job['folder']}/resume.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    item = client.get("/api/applications").json()["items"][0]
    assert (item["company"], item["status"], item["folder"]) == ("Acme", "Ready", job["folder"])


def test_pipeline_exception_ends_with_error_event(client, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("kaput")

    monkeypatch.setattr(pipeline, "run_job", boom)
    resp = post_job(client, {"text": CLOSED})
    evs = events(resp)
    assert resp.status_code == 200 and evs[-1]["type"] == "error" and "kaput" in evs[-1]["message"]


def test_applications_lists_job_run(client):
    closed_job(client)
    items = client.get("/api/applications").json()["items"]
    assert [(i["company"], i["role"], i["status"]) for i in items] == [("Acme", "AI Engineer", "Closed")]
    assert items[0]["updated_at"] and items[0]["folder"] == ""  # no resume, so no folder


def test_batch(client, monkeypatch):
    real = pipeline.run_job
    monkeypatch.setattr(pipeline, "run_job", lambda job, master, config, *a, **kw: real(
        job, master, config, *a, fetch=lambda url: (200, CLOSED), **kw))
    applied = "Beta,Dev,https://example.com/b,Applied,,mine"
    text = ("Company,Role,Apply link,Status,Resume,Notes\n"
            "Acme,AI Engineer,https://example.com/a,To apply,,\n" + applied + "\n"
            "Gamma,Backend,https://example.com/c,,,\n")
    resp = client.post("/api/apply/batch", files={"master": ("m.html", master_bytes()), "csv": ("t.csv", text.encode())})
    evs = events(resp)
    assert evs[0] == {"type": "start", "total": 3}
    rows = [e for e in evs if e["type"] == "row"]
    assert [e["index"] for e in rows] == [0, 1, 2]
    assert [e["job"]["status"] for e in rows] == ["Closed", "Skipped", "Closed"]
    assert rows[1]["job"]["folder"] == "" and rows[1]["job"]["files"] == []
    done = evs[-1]
    assert done["type"] == "done" and done["total"] == 3 and done["ready"] == 0
    lines = done["csv"].splitlines()
    assert lines[2] == applied and "Closed" in lines[1] and "Closed" in lines[3]


def test_outreach(client, monkeypatch):
    assert client.post("/api/outreach", json={"company": "", "role": "Dev"}).status_code == 400
    assert client.post("/api/outreach", json={"company": "Acme", "role": " "}).status_code == 400
    seen = []
    rows = [{"recruiter_name": f"R{i}", "linkedin_url": f"https://li/{i}", "reason_for_ranking": "r", "draft_message": "d"} for i in (1, 2)]

    def fake(company, role, context, force_refresh=False):
        seen.append((company, role, context, force_refresh))
        return {"results": rows, "usage": None, "cached": True}

    monkeypatch.setattr(main, "run_recruiter_outreach", fake)
    r = client.post("/api/outreach", json={"company": "Acme", "role": "Dev", "force": True})
    assert r.status_code == 200 and r.json() == {"results": rows, "cached": True}
    assert seen == [("Acme", "Dev", None, True)]

    def no_model(*a, **kw):
        raise RuntimeError("No model configured. Set GEMINI_MODEL ...")

    monkeypatch.setattr(main, "run_recruiter_outreach", no_model)
    r = client.post("/api/outreach", json={"company": "Acme", "role": "Dev"})
    assert r.status_code == 400 and "No model configured" in r.json()["error"]


def test_outreach_history_and_profile(client):
    main.save_outreach("Acme", "Dev", [{"recruiter_name": "R1", "linkedin_url": "https://li/1",
                                       "reason_for_ranking": "r", "draft_message": "d"}], "h", "v1", "mock")
    item = client.get("/api/outreach/history").json()["items"][0]
    assert item["recruiter_name"] == "R1" and item["company_name"] == "Acme"
    assert item["created_at"] and item["draft_message"] == "d"
    assert client.get("/api/profile").json() == {"has_profile": False}
    main.save_user_profile("raw", "{}")
    assert client.get("/api/profile").json() == {"has_profile": True}


# ---- security ----------------------------------------------------------------

EVIL = {"Origin": "https://evil.example"}


def test_foreign_origin_refused_in_both_modes(client, monkeypatch):
    msg = "origin not allowed; add it to OUTREACHR_ALLOWED_ORIGINS"
    for r in (client.get("/api/applications", headers=EVIL), client.get("/api/health", headers=EVIL),
              client.post("/api/outreach", json={"company": "A", "role": "B"}, headers=EVIL)):
        assert r.status_code == 403 and r.json() == {"error": msg}
    ok = {"Origin": "http://localhost:3000"}
    assert client.get("/api/applications", headers=ok).status_code == 200
    monkeypatch.setenv("OUTREACHR_API_TOKEN", TOKEN)
    r = client.get("/api/applications", headers={**EVIL, "Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 403 and r.json() == {"error": msg}


def test_no_token_checks_host_header(client):
    r = client.get("/api/applications", headers={"Host": "evil.example:8000"})
    assert r.status_code == 403 and "OUTREACHR_API_TOKEN" in r.json()["error"]
    for host in ("localhost:8000", "127.0.0.1:8000", "[::1]:8000", "localhost"):
        assert client.get("/api/applications", headers={"Host": host}).status_code == 200, host


def test_outreach_requires_json_content_type(client):
    r = client.post("/api/outreach", content='{"company":"A","role":"B"}', headers={"Content-Type": "text/plain"})
    assert r.status_code == 415 and r.json() == {"error": "send application/json"}


# ---- uploads -----------------------------------------------------------------

def test_oversize_body_rejected_before_form_parse(client, monkeypatch):
    def boom(self, *a, **kw):
        raise AssertionError("form parsed")

    monkeypatch.setattr(Request, "form", boom)
    r = client.post("/api/apply/job", content=b"x", headers={"Content-Length": str(api.MAX_BODY + 1),
                                                           "Content-Type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413 and r.json() == {"error": "upload too large"}
    r = client.post("/api/apply/job", content=iter([b"x"]), headers={"Content-Type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413  # no Content-Length


def test_too_many_files(client):
    files = {k: (f"{k}.txt", b"x") for k in ("master", "a", "b", "c")}
    assert post_job(client, {"text": CLOSED}, files=files).status_code == 400


# ---- config upload -----------------------------------------------------------

def test_config_upload_ignores_skip_companies_path(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("Leaked Corp\n")
    cfg = json.dumps({"skip_companies_path": str(secret), "skip_companies": ["Inline Co"]}).encode()
    assert api._config(cfg).skip_companies == ["Inline Co"]
    with pytest.raises(api.ApiError) as e:
        api._config(b"[1]")
    assert e.value.status == 400


# ---- streaming ----------------------------------------------------------------

def test_stream_busy_returns_429_and_releases_only_its_own(client):
    assert api._SLOTS.acquire(blocking=False) and api._SLOTS.acquire(blocking=False)
    try:
        r = post_job(client, {"text": CLOSED})
        assert r.status_code == 429 and r.json() == {"error": "another run is in progress, try again when it finishes"}
        assert not api._SLOTS.acquire(blocking=False)  # still both taken: nothing released
    finally:
        api._SLOTS.release()
        api._SLOTS.release()
    assert post_job(client, {"text": CLOSED}).status_code == 200


def test_stream_slot_released_after_run(client):
    closed_job(client)
    for _ in range(2):
        assert api._SLOTS.acquire(blocking=False)
    api._SLOTS.release()
    api._SLOTS.release()


def test_cancelled_run_stops_and_saves_nothing(client, monkeypatch):
    saved, steps, seen = [], [], {}
    monkeypatch.setattr(api, "_save", lambda job, result: saved.append(job))

    def fake_run_job(job, master, config, on_step=None, **kw):
        on_step("one")
        seen["stop"].set()  # the client goes away mid-run
        steps.append("before-two")
        on_step("two")  # must raise
        steps.append("after-two")
        return None

    monkeypatch.setattr(pipeline, "run_job", fake_run_job)
    real = api._ndjson

    def spy(work):
        def wrapped(put, stop):
            seen["stop"] = stop
            work(put, stop)
        return real(wrapped)

    monkeypatch.setattr(api, "_ndjson", spy)
    evs = events(post_job(client, {"text": CLOSED}))
    assert steps == ["before-two"] and saved == []
    assert [e["label"] for e in evs if e["type"] == "step"][0] == "one"
    assert not evs or evs[-1]["type"] != "result" and all(e["type"] != "error" for e in evs)


def test_generator_close_sets_stop(client):
    async def go():
        resp = api._ndjson(lambda put, stop: (put({"type": "step", "label": "x"}), stop.wait(5)))
        gen = resp.body_iterator
        assert json.loads(await gen.__anext__())["label"] == "x"
        await gen.aclose()

    asyncio.run(go())
    deadline = threading.Event()
    for _ in range(100):  # the worker exits once stop is set, freeing its slot
        if api._SLOTS._value == 2:
            break
        deadline.wait(0.05)
    assert api._SLOTS._value == 2


def test_note_paths_are_folder_relative(tmp_path):
    out = str(tmp_path / "out")
    job = api.Job(company="Acme", role="Dev")
    result = pipeline.JobResult("Needs you", f"save the posting text to {out}/acme-dev/job.txt and run again", out_path=f"{out}/acme-dev")
    assert api._job_json(job, result, out)["note"] == "save the posting text to acme-dev/job.txt and run again"
