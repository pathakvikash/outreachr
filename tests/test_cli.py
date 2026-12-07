import os
import re
import subprocess
import sys

import pytest

from apply.cli import build_parser

ROOT = os.path.dirname(os.path.dirname(__file__))


def test_documented_flags(tmp_path):
    posting = tmp_path / "job.txt"
    posting.write_text("text")
    args = build_parser().parse_args(
        ["--master", "m.html", "--job", str(posting), "--config", "c.json", "--out", "o", "--force",
         "--company", "Acme", "--role", "Dev"]
    )
    assert (args.master, args.job, args.config, args.out, args.force, args.company, args.role) == (
        "m.html", str(posting), "c.json", "o", True, "Acme", "Dev")
    assert build_parser().parse_args(["--master", "m", "--job", "https://example.com/j"]).job == "https://example.com/j"
    args = build_parser().parse_args(["--master", "m", "--jobs", "t.csv"])
    assert args.jobs == "t.csv" and args.out == "out" and not args.force


def test_job_and_jobs_are_exclusive(tmp_path):
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--master", "m", "--job", "https://x.example", "--jobs", "t.csv"])
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--master", "m"])


def test_job_must_be_file_or_url():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["--master", "m", "--job", "not-a-file-or-url"])


def test_main_apply_help_does_not_load_crewai():
    code = "import sys; sys.argv=['main.py','apply','--help']; sys.path.insert(0, %r); import runpy\n" \
           "try:\n runpy.run_path('main.py', run_name='__main__')\nexcept SystemExit:\n print('crewai' in sys.modules)" % ROOT
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert "usage: main.py apply" in out.stdout and out.stdout.strip().endswith("False"), out.stderr


def test_no_crewai_import_in_apply_or_tests():
    pattern = re.compile(r"^\s*(import|from)\s+(crewai|agents|llm_manager)\b", re.M)
    for folder in ("apply", "tests"):
        for name in os.listdir(os.path.join(ROOT, folder)):
            if name.endswith(".py"):
                with open(os.path.join(ROOT, folder, name), encoding="utf-8") as f:
                    assert not pattern.search(f.read()), f"{folder}/{name} imports crewai"


def test_batch_without_status_column_prints_error_and_exits_2(tmp_path, monkeypatch, capsys):
    import models
    from apply import cli

    monkeypatch.setattr(models, "init_db", lambda: None)
    csv_path = tmp_path / "t.csv"
    csv_path.write_text("Company,Role\nAcme,Dev\n")
    master = os.path.join(os.path.dirname(__file__), "fixtures", "master.html")
    assert cli.main(["--master", master, "--jobs", str(csv_path)]) == 2
    assert "Status column" in capsys.readouterr().out


def test_save_ignores_skipped_rows():
    from apply import cli

    assert cli._save(object(), None) is None  # would raise on the DB import path otherwise
