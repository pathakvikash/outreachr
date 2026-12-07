import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import main
import models


@pytest.fixture
def db(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    engine = create_engine(url)
    monkeypatch.setattr(models, "DATABASE_URL", url)
    monkeypatch.setattr(models, "engine", engine)
    monkeypatch.setattr(models, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    models.init_db()  # must create job_applications on a fresh database
    return models.db_session


def test_save_job_application_upserts(db):
    with db() as s:
        models.save_job_application(s, "Acme", "Dev", "https://x", "Ready", "a.pdf", "c.md", "ok")
    with db() as s:
        models.save_job_application(s, "Acme", "Dev", "https://x", "Needs you", None, None, "later")
        models.save_job_application(s, "Acme", "Dev", None, "Ready")  # no url is stored as "", a different row
    with db() as s:
        rows = s.query(models.JobApplication).order_by(models.JobApplication.id).all()
        assert [(r.url, r.status) for r in rows] == [("https://x", "Needs you"), ("", "Ready")]
        assert rows[0].notes == "later"


def test_recruiter_upsert_ignores_search_mode(db):
    item = {"recruiter_name": "R One", "linkedin_url": "https://li/r1", "reason_for_ranking": "r", "draft_message": "d"}
    main.save_outreach("Acme", "Dev", [item], "hash", "v1", "mock")
    main.save_outreach("Acme", "Dev", [dict(item, recruiter_name="R Two")], "hash", "v1", "real")  # no IntegrityError
    with db() as s:
        rows = s.query(models.RecruiterOutreach).all()
        assert len(rows) == 1
        assert rows[0].search_mode == "real" and rows[0].recruiter_name == "R Two"
