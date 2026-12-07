"""python main.py apply ..."""
import argparse
import os
from typing import List, Optional

from dotenv import load_dotenv

from apply import jobs, pipeline
from apply.config import load_config
from apply.jobs import Job
from apply.master import parse_master


def _job_arg(value: str) -> str:
    if os.path.isfile(value) or value.startswith(("http://", "https://")):
        return value
    raise argparse.ArgumentTypeError(f"{value!r} is not an existing text file or an http(s) URL")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="main.py apply", description="Prepare a resume, cover letter and answers per job.")
    p.add_argument("--master", required=True, help="Master resume HTML")
    target = p.add_mutually_exclusive_group(required=True)
    target.add_argument("--job", type=_job_arg, help="Job posting URL or a text file")
    target.add_argument("--jobs", help="Tracker CSV; Status, Resume and Notes are written back")
    p.add_argument("--config", help="Apply config JSON (see apply_config.example.json)")
    p.add_argument("--out", default="out", help="Output folder (default: out)")
    p.add_argument("--force", action="store_true", help="Redo rows already Applied, Closed, Not a fit or Ready")
    p.add_argument("--company", default="", help="Company name for a single job")
    p.add_argument("--role", default="", help="Role for a single job")
    return p


def _save(job: Job, result: Optional[pipeline.JobResult]) -> None:
    if result is None:
        return
    from models import db_session, save_job_application

    with db_session() as db:
        save_job_application(db, job.company, job.role, job.url, result.status, result.resume_path, result.cover_path, result.note)


def main(argv: List[str]) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)
    from models import init_db

    init_db()
    with open(args.master, encoding="utf-8") as f:
        master = parse_master(f.read())
    config = load_config(args.config)

    if args.jobs:
        try:
            pairs = pipeline.run_batch(args.jobs, master, config, out_dir=args.out, force=args.force, on_result=_save)
        except ValueError as e:
            print(e)
            return 2
    else:
        if os.path.isfile(args.job):
            job = Job.from_text_file(args.job, args.company, args.role)
        else:
            job = Job.from_url(args.job, args.company, args.role)
        result = pipeline.run_job(job, master, config, out_dir=args.out)
        _save(job, result)
        pairs = [(job, result)]

    for job, result in pairs:
        print(f"{job.company} - {job.role}: " + (f"{result.status} ({result.note}) {result.out_path}" if result else "skipped"))
    return 0
