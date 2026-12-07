import os

import pytest

from apply.config import ApplyConfig
from apply.master import parse_master

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "master.html")

POSTING = (
    "Acme Robotics is hiring a Backend Engineer to build internal APIs in Python and FastAPI. "
    "You will own services end to end, review code, and write tests. "
) * 4

GOOD_COVER = (
    "Hello, I build backend services in Python and FastAPI. At Northwind Labs I built a billing API "
    "and moved invoice storage to PostgreSQL. I would like to bring the same care to Acme Robotics."
)


@pytest.fixture
def master():
    with open(FIXTURE, encoding="utf-8") as f:
        return parse_master(f.read())


@pytest.fixture
def config():
    return ApplyConfig(contact="asha@example.com | Testville", answers={"Notice period": "30 days"})


def all_bullet_ids(master):
    return [b.id for b in master.all_bullets()]


def good_reply(master, **over):
    """A clean tailor reply: three projects, every bullet, two skill lines."""
    reply = {
        "headline": "Backend Engineer | Python, FastAPI, PostgreSQL",
        "summary": "Built a billing API in FastAPI and moved storage to PostgreSQL. Wrote a retry wrapper and added Redis caching.",
        "entries": ["projects-1", "projects-2", "projects-3"],
        "bullets": all_bullet_ids(master),
        "skill_order": ["skills-l1", "skills-l2"],
        "drop_order": [],
    }
    reply.update(over)
    return reply


def one_page(html):
    return 1


def fake_pdf(html_path, pdf_path):
    with open(pdf_path, "wb") as f:
        f.write(b"%PDF-fake")
