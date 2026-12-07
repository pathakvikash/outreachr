"""run_job and run_batch: posting check, fit, tailor, one page, checks, cover letter, files."""
import os
import re
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from apply import checks, cover, fit, jobs, render, tailor
from apply.config import ApplyConfig
from apply.jobs import Fetcher, Job
from apply.llm import LLM, get_llm
from apply.master import Master

RUN_STATUSES = {"", "to apply", "needs you"}
GENERATED_FILES = ("resume.html", "resume.pdf", "cover-letter.md", "answers.md", "report.md", "posting.txt")


@dataclass
class JobResult:
    status: str
    note: str = ""
    resume_path: str = ""
    cover_path: str = ""
    out_path: str = ""


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _check_lines(items: List[checks.Check]) -> List[str]:
    return [f"- {'PASS' if c.ok else 'FAIL'}: {c.name}" + (f" ({c.detail})" if c.detail else "") for c in items]


def _answers_md(config: ApplyConfig) -> str:
    return "\n".join(f"**{q}**\n{a}\n" for q, a in config.answers.items()) or "No standard answers in the config.\n"


def _feedback(failed: List[checks.Check]) -> str:
    return "; ".join(f"{c.name}" + (f" ({c.detail})" if c.detail else "") for c in failed)


def run_job(
    job: Job,
    master: Master,
    config: ApplyConfig,
    llm: Optional[LLM] = None,
    out_dir: str = "out",
    fetch: Fetcher = jobs.http_get,
    pages_of: render.PagesOf = render.chrome_pages,
    render_pdf: Callable[[str, str], None] = render.html_to_pdf,
    on_step: Optional[Callable[[str], None]] = None,
) -> JobResult:
    ctx: dict = {"target": "", "posting": "", "fit": [], "resume": None, "resume_checks": [], "cover_checks": []}

    def step(label: str) -> None:
        if on_step:
            on_step(label)

    def report(status: str, note: str) -> str:
        lines = [f"# {job.company} - {job.role}", "", f"Status: {status}", note, "", f"## Posting\n{ctx['posting']}", "", "## Fit"]
        lines += ctx["fit"] or ["- not checked"]
        fit_result = ctx["resume"]
        if fit_result:
            sel = fit_result.selection
            by_id = {b.id: b.text for b in master.all_bullets()}
            lines += ["", "## Bullets picked"]
            lines += [f"- {b}: {by_id[b][:60]}" for b in sel.kept_bullets()]
            lines += ["", "## Bullets dropped to fit one page"] + ([f"- {b}" for b in fit_result.dropped] or ["- none"])
            lines += ["", "## Ignored ids from the LLM"] + ([f"- {i}" for i in sel.ignored] or ["- none"])
            lines += ["", f"## Layout\ndensity: {fit_result.density or 'tight'}, pages: {fit_result.pages}"]
        if ctx["resume_checks"]:
            lines += ["", "## Resume checks"] + _check_lines(ctx["resume_checks"])
        if ctx["cover_checks"]:
            lines += ["", "## Cover letter checks"] + _check_lines(ctx["cover_checks"])
        return "\n".join(lines) + "\n"

    def finish(status: str, note: str, **paths) -> JobResult:
        target = ctx["target"]
        if target:
            try:
                _write(os.path.join(target, "report.md"), report(status, note))
            except OSError:
                pass
        return JobResult(status, note, out_path=target, **paths)

    try:
        step("Checking the posting")
        saved = ""
        if job.text is None:  # the job's own folder first, then the plain company-role folder it may have moved out of
            own, base = (os.path.join(out_dir, name, "job.txt") for name in (job.slug, job.base_slug))
            saved = own if os.path.exists(own) else base if os.path.exists(base) else ""
        if saved:
            with open(saved, encoding="utf-8") as f:
                job.text = f.read()
        stop, note = jobs.load_posting(job, fetch)
        job.role = job.role or job.title
        target = ctx["target"] = os.path.join(out_dir, job.slug)
        os.makedirs(target, exist_ok=True)
        for name in GENERATED_FILES:  # nothing from an earlier run may look like this run's output
            if os.path.exists(os.path.join(target, name)):
                os.remove(os.path.join(target, name))
        final = os.path.join(target, "job.txt")
        if stop == "Needs you" and final != saved and os.path.exists(final):
            with open(final, encoding="utf-8") as f:
                job.text = f.read()
            stop, note = jobs.load_posting(job, fetch)
        if stop == "Needs you":
            note = note.replace("save the posting text to job.txt", f"save the posting text to {final} and run again")
        if job.text:
            _write(os.path.join(target, "posting.txt"), job.text)
        ctx["posting"] = note or "open and readable"
        if stop:
            return finish(stop, note)

        step("Checking fit")
        verdict = fit.check_fit(job, config)
        ctx["fit"] = [f"- {'PASS' if r.ok else 'FAIL'}: {r.name}: {r.detail}" for r in verdict.results]
        if verdict.stretch:
            ctx["fit"].append(f"- Stretch: {verdict.stretch}")
        if not verdict.ok:
            if all(r.unsure for r in verdict.results if not r.ok):
                return finish("Needs you", verdict.reason)
            return finish("Not a fit", verdict.reason)

        llm = llm or get_llm()
        vocab = [t.strip() for t in re.split(r"[,/]", job.stack) if t.strip()]
        extra_text = "\n".join(f"{q} {a}" for q, a in config.answers.items())
        contact = config.contact or None

        def tailor_once(feedback: str = "") -> List[checks.Check]:
            step("Tailoring the resume")
            selection = tailor.tailor(master, job.text, llm, feedback, job.role)
            step("Fitting to one page")
            ctx["resume"] = render.fit_one_page(master, selection, contact, pages_of)
            step("Running checks")
            found = ctx["resume_checks"] = checks.resume_checks(
                master, ctx["resume"].selection, ctx["resume"].html, job.text,
                config.extra_banned_words, vocab, extra_text, job.role,
            )
            return checks.failures(found)

        failed = tailor_once()
        if failed:
            failed = tailor_once(_feedback(failed))
        result = ctx["resume"]
        resume_html = os.path.join(target, "resume.html")
        if failed:
            _write(resume_html, result.html)
            return finish("Needs you", "check failed: " + "; ".join(f"{c.name} ({c.detail})" for c in failed))
        if result.pages != 1:
            _write(resume_html, result.html)
            return finish("Needs you", f"could not fit one page ({result.pages} pages)")

        step("Writing files")
        _write(resume_html, result.html)
        pdf = os.path.join(target, "resume.pdf")
        try:
            render_pdf(resume_html, pdf)
        except Exception as e:
            return finish("Needs you", f"pdf failed: {e}")

        step("Writing the cover letter")
        cover_path = os.path.join(target, "cover-letter.md")

        def cover_once(feedback: str = "") -> Tuple[str, List[checks.Check]]:
            letter = cover.write_cover_letter(master, job.text, llm, feedback)
            found = ctx["cover_checks"] = checks.cover_checks(
                master, letter, job.text, config.extra_banned_words, cover.MAX_WORDS, vocab, extra_text,
                job.company, job.role,
            )
            if not letter:
                found.append(checks.Check("cover letter not empty", False))
            return letter, checks.failures(found)

        letter, failed = cover_once()
        if failed:
            letter, failed = cover_once(_feedback(failed))
        _write(cover_path, letter + "\n")
        if failed:
            return finish(
                "Needs you", "check failed: " + "; ".join(f"{c.name} ({c.detail})" for c in failed),
                resume_path=pdf, cover_path=cover_path,
            )

        _write(os.path.join(target, "answers.md"), _answers_md(config))
        ready_note = f"ready to submit; {verdict.stretch}" if verdict.stretch else "ready to submit"
        return finish("Ready", ready_note, resume_path=pdf, cover_path=cover_path)
    except Exception as e:
        return finish("Needs you", f"{type(e).__name__}: {e}")


def run_batch(
    csv_path: str,
    master: Master,
    config: ApplyConfig,
    llm: Optional[LLM] = None,
    out_dir: str = "out",
    force: bool = False,
    on_result: Optional[Callable[[Job, JobResult], None]] = None,
    **kwargs,
) -> List[Tuple[Job, Optional[JobResult]]]:
    header = [h.strip() for h in jobs.read_csv(csv_path)[0]]
    if "Status" not in header:
        raise ValueError(f"tracker CSV needs a Status column (found: {', '.join(header) or 'no header'})")

    def notify(job: Job, result: Optional[JobResult]) -> None:
        if on_result:
            try:
                on_result(job, result)
            except Exception:  # a failing callback (e.g. a DB error) must not stop the batch
                pass

    done: List[Tuple[Job, Optional[JobResult]]] = []
    rows = jobs.jobs_from_csv(csv_path)
    counts: dict = {}
    for job, _ in rows:
        counts[job.slug] = counts.get(job.slug, 0) + 1
    for job, status in rows:
        # shared folder, or a blank Role/Company whose real name is only known after the fetch: each row gets
        # its own folder, named by its line in the sheet
        if counts[job.slug] > 1 or not (job.company.strip() and job.role.strip()):
            job.folder = f"{job.slug}-row{job.row_index + 2}"
        if status.strip().lower() not in RUN_STATUSES and not force:
            notify(job, None)
            done.append((job, None))
            continue
        applied = status.strip().lower() == "applied"
        if applied:  # the pack that was submitted must survive a forced rerun
            job.folder = f"{job.slug}-redo"
        try:
            result = run_job(job, master, config, llm, out_dir, **kwargs)
        except Exception as e:
            result = JobResult("Needs you", f"error: {type(e).__name__}: {e}")
        if applied:  # never un-apply a row, never repoint its Resume
            update = {"Notes": f"pack regenerated in {job.folder}: {result.status}"}
        else:
            update = {"Status": result.status, "Notes": result.note}
            if result.resume_path:
                update["Resume"] = result.resume_path
        jobs.write_back(csv_path, {job.row_index: update})
        notify(job, result)
        done.append((job, result))
    return done
