"""HTTP API for the web front end. Run: uvicorn api:app --port 8000"""
import asyncio
import hmac
import io
import json
import os
import re
import tempfile
import threading
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.routing import Route

import models
from apply import cli, pipeline
from apply.config import load_config
from apply.jobs import Job, jobs_from_csv
from apply.master import parse_master
from apply.render import find_chrome

MAX_UPLOAD = 5 * 1024 * 1024
MAX_BODY = 12 * 1024 * 1024
ORIGINS = [o.strip() for o in os.getenv("OUTREACHR_ALLOWED_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
FILES = ("resume.pdf", "resume.html", "cover-letter.md", "answers.md", "report.md", "posting.txt")
LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_SLOTS = threading.BoundedSemaphore(2)  # runs at most 2 at a time, across both streaming routes
FOLDER_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class _Cancelled(BaseException):
    """Client went away. A BaseException so run_job/run_batch's `except Exception` let it end the whole run."""


class ApiError(Exception):
    def __init__(self, message, status=400):
        self.message, self.status = message, status


def _err(message, status):
    return JSONResponse({"error": message}, status_code=status)


async def _on_api_error(request, exc):
    return _err(exc.message, exc.status)


async def _on_http_error(request, exc):
    return _err(str(exc.detail), exc.status_code)


async def auth(request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or not path.startswith("/api/"):
        return await call_next(request)
    origin = request.headers.get("origin")
    if origin is not None and origin not in ORIGINS:  # another website driving the user's browser
        return _err("origin not allowed; add it to OUTREACHR_ALLOWED_ORIGINS", 403)
    token = os.getenv("OUTREACHR_API_TOKEN")
    if token:
        if path != "/api/health":
            given = request.headers.get("authorization", "")
            if not hmac.compare_digest(given.encode(), f"Bearer {token}".encode()):
                return _err("missing or wrong bearer token", 401)
    elif (request.client.host if request.client else "") not in LOOPBACK or \
            urlsplit("//" + request.headers.get("host", "")).hostname not in LOOPBACK:  # host check stops DNS rebinding
        return _err("set OUTREACHR_API_TOKEN to use the API from another machine", 403)
    return await call_next(request)


def _out():
    return os.getenv("OUTREACHR_OUT", "out")


# ---- helpers ---------------------------------------------------------------

async def _upload(form, key, required=False):
    f = form.get(key)
    data = await f.read(MAX_UPLOAD + 1) if hasattr(f, "read") else b""
    if len(data) > MAX_UPLOAD:
        raise ApiError(f"{key} is larger than 5 MB", 413)
    if required and not data:
        raise ApiError(f"{key} file is required")
    return data


def _master(data):
    try:
        return parse_master(data.decode("utf-8"))
    except Exception as e:
        raise ApiError(f"master is not readable HTML: {e}")


def _config(data):
    if not data:
        return load_config(None)
    try:
        cleaned = json.loads(data)
        if not isinstance(cleaned, dict):
            raise ValueError("must be a JSON object")
        cleaned.pop("skip_companies_path", None)  # would read a file off the server
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cleaned, f)
            return load_config(path)
    except Exception as e:
        raise ApiError(f"config is not valid: {e}")


def _job_json(job, result, out):
    folder = os.path.basename(result.out_path) if result and result.out_path else ""
    note = result.note if result else ""
    for prefix in (os.path.abspath(out), out):  # folder-relative paths only, no server layout
        note = re.sub(r"(?<![\w/.-])" + re.escape(prefix.rstrip("/") + "/"), "", note)
    return {
        "company": job.company, "role": job.role,
        "status": result.status if result else "Skipped", "note": note,
        "folder": folder, "files": [n for n in FILES if folder and os.path.isfile(os.path.join(out, folder, n))],
    }


def _save(job, result):
    try:
        cli._save(job, result)  # a DB error must not break the stream
    except Exception:
        pass


def _form(request):
    """request.form() behind a size gate: the body is spooled to disk, so check the length first."""
    try:
        n = int(request.headers.get("content-length", ""))
    except ValueError:
        n = -1
    if not 0 <= n <= MAX_BODY:
        raise ApiError("upload too large", 413)
    return request.form(max_files=3, max_fields=10)


def _ndjson(work):
    """Run work(put, stop) in a thread; its events stream as NDJSON lines. The stream always ends.
    stop is set when the client disconnects; work must raise _Cancelled when it sees it."""
    if not _SLOTS.acquire(blocking=False):
        return _err("another run is in progress, try again when it finishes", 429)
    loop, q, stop = asyncio.get_running_loop(), asyncio.Queue(), threading.Event()

    def put(event):
        try:
            loop.call_soon_threadsafe(q.put_nowait, event)
        except RuntimeError:  # loop already closed
            pass

    def target():
        try:
            work(put, stop)
        except _Cancelled:
            pass
        except Exception as e:
            put({"type": "error", "message": f"{type(e).__name__}: {e}"})
        finally:
            put(None)
            _SLOTS.release()

    try:
        threading.Thread(target=target, daemon=True).start()
    except BaseException:
        _SLOTS.release()
        raise

    async def lines():
        try:
            while (event := await q.get()) is not None:
                yield json.dumps(event) + "\n"
        finally:
            stop.set()

    return StreamingResponse(lines(), media_type="application/x-ndjson")


def _stepper(stop, put=None):
    def on_step(label):
        if stop.is_set():
            raise _Cancelled()
        if put:
            put({"type": "step", "label": label})
    return on_step


# ---- routes ----------------------------------------------------------------

async def health(request):
    return JSONResponse({
        "ok": True, "auth_required": bool(os.getenv("OUTREACHR_API_TOKEN")),
        "llm": os.getenv("APPLY_LLM", "litellm"), "chrome": bool(find_chrome()),
    })


async def apply_job(request):
    async with _form(request) as form:
        master = _master(await _upload(form, "master", required=True))
        config = _config(await _upload(form, "config"))
        url, text, company, role = (str(form.get(k) or "").strip() for k in ("url", "text", "company", "role"))
    if text:
        job = Job(company=company, role=role, text=text)
    elif url.startswith(("http://", "https://")):
        job = Job.from_url(url, company, role)
    else:
        raise ApiError("give a job url (http:// or https://) or paste the posting text")
    out = _out()

    def work(put, stop):
        result = pipeline.run_job(job, master, config, out_dir=out, on_step=_stepper(stop, put))
        _save(job, result)
        put({"type": "result", "job": _job_json(job, result, out)})

    return _ndjson(work)


async def apply_batch(request):
    async with _form(request) as form:
        master = _master(await _upload(form, "master", required=True))
        csv_bytes = await _upload(form, "csv", required=True)
        config = _config(await _upload(form, "config"))
        force = str(form.get("force") or "").lower() == "true"
    out = _out()

    def work(put, stop):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "tracker.csv")
            with open(path, "wb") as f:
                f.write(csv_bytes)
            put({"type": "start", "total": len(jobs_from_csv(path))})
            seen = {"n": 0, "ready": 0}

            def on_result(job, result):
                _save(job, result)
                seen["ready"] += bool(result and result.status == "Ready")
                put({"type": "row", "index": seen["n"], "job": _job_json(job, result, out)})
                seen["n"] += 1

            pipeline.run_batch(path, master, config, out_dir=out, force=force, on_result=on_result,
                              on_step=_stepper(stop))
            with open(path, newline="", encoding="utf-8") as f:
                put({"type": "done", "csv": f.read(), "ready": seen["ready"], "total": seen["n"]})

    return _ndjson(work)


def get_file(request):
    folder, name = request.path_params["folder"], request.path_params["name"]
    if not FOLDER_RE.match(folder) or name not in FILES:
        raise ApiError("not found", 404)
    root = os.path.realpath(_out())
    path = os.path.realpath(os.path.join(root, folder, name))
    if os.path.commonpath([root, path]) != root or not os.path.isfile(path):
        raise ApiError("not found", 404)
    if name == "resume.pdf":
        return FileResponse(path, media_type="application/pdf")
    return FileResponse(path, media_type="text/plain; charset=utf-8", filename=name, content_disposition_type="attachment")


def applications(request):
    with models.db_session() as db:
        rows = db.query(models.JobApplication).order_by(models.JobApplication.updated_at.desc()).limit(200).all()
        items = [{
            "company": r.company, "role": r.role, "url": r.url, "status": r.status, "notes": r.notes or "",
            "updated_at": r.updated_at.isoformat() if r.updated_at else "", "resume_path": r.resume_path or "",
            "folder": os.path.basename(os.path.dirname(r.resume_path)) if r.resume_path else "",
        } for r in rows]
    return JSONResponse({"items": items})


async def profile(request):
    import main

    if request.method == "GET":
        return JSONResponse({"has_profile": main.get_user_profile() is not None})
    async with _form(request) as form:
        data = await _upload(form, "resume", required=True)
    try:  # same extraction as app.py's parse_pdf
        from pypdf import PdfReader

        text = "".join((p.extract_text() or "") + "\n" for p in PdfReader(io.BytesIO(data)).pages).strip()
    except Exception as e:
        raise ApiError(f"could not read the PDF: {e}")
    if not text:
        raise ApiError("no text found in the PDF")
    try:
        await run_in_threadpool(main.run_profile_parsing, text)
    except RuntimeError as e:
        raise ApiError(str(e))
    return JSONResponse({"has_profile": True})


async def outreach(request):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        return _err("send application/json", 415)  # a text/plain form post must not be parsed as JSON
    try:
        body = await request.json()
        company, role = str(body.get("company") or "").strip(), str(body.get("role") or "").strip()
        force = bool(body.get("force"))
    except Exception:
        raise ApiError("body must be JSON: {company, role, force}")
    if not company or not role:
        raise ApiError("company and role are required")
    import main  # lazy: keeps crewai out of the import

    def run():
        stored = main.get_user_profile()  # tab 1 default: the stored profile, summary preferred
        context = (stored.get("summary_json") or stored.get("raw_text")) if stored else None
        return main.run_recruiter_outreach(company, role, context, force_refresh=force)

    try:
        data = await run_in_threadpool(run)
    except RuntimeError as e:
        raise ApiError(str(e))
    keys = ("recruiter_name", "linkedin_url", "reason_for_ranking", "draft_message")
    return JSONResponse({"results": [{k: r.get(k) for k in keys} for r in data.get("results") or []],
                         "cached": bool(data.get("cached"))})


def outreach_history(request):
    with models.db_session() as db:
        rows = db.query(models.RecruiterOutreach).order_by(models.RecruiterOutreach.created_at.desc()).limit(200).all()
        items = [r.to_dict() | {"company_name": r.company_name, "job_role": r.job_role,
                                "created_at": r.created_at.isoformat() if r.created_at else ""} for r in rows]
    return JSONResponse({"items": items})


@asynccontextmanager
async def lifespan(app):
    models.init_db()
    yield


app = Starlette(
    routes=[
        Route("/api/health", health),
        Route("/api/apply/job", apply_job, methods=["POST"]),
        Route("/api/apply/batch", apply_batch, methods=["POST"]),
        Route("/api/files/{folder}/{name}", get_file),
        Route("/api/applications", applications),
        Route("/api/profile", profile, methods=["GET", "POST"]),
        Route("/api/outreach", outreach, methods=["POST"]),
        Route("/api/outreach/history", outreach_history),
    ],
    middleware=[
        Middleware(
            CORSMiddleware,
            allow_origins=ORIGINS,
            allow_methods=["GET", "POST", "OPTIONS"], allow_headers=["Authorization", "Content-Type"],
        ),
        Middleware(BaseHTTPMiddleware, dispatch=auth),
    ],
    exception_handlers={ApiError: _on_api_error, HTTPException: _on_http_error},
    lifespan=lifespan,
)
