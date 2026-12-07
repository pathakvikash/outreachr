"""Click-path smoke test for the Streamlit Apply tab: a closed posting needs no LLM, network or Chrome."""
import os

from streamlit.testing.v1 import AppTest

HERE = os.path.dirname(__file__)
FIXTURE = os.path.join(HERE, "fixtures", "master.html")
APP = os.path.join(HERE, "..", "app.py")


def test_apply_tab_click_shows_a_result(tmp_path, monkeypatch):
    monkeypatch.setattr("apply.cli._save", lambda job, result: None)  # keep the test out of the real DB
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    with open(FIXTURE, "rb") as f:
        at.file_uploader(key="apply_master").upload("master.html", f.read(), "text/html")
    at.text_area(key="apply_text").input("This position has been filled. " + "We thank everyone who applied. " * 20)
    at.text_input(key="apply_company").input("Acme")
    at.text_input(key="apply_role").input("AI Engineer")
    at.text_input(key="apply_out").input(str(tmp_path))
    at.button(key="apply_run").click().run()
    assert not at.exception
    rows = at.session_state["apply_results"]
    assert [r["Status"] for r in rows] == ["Closed"]
    assert os.path.isfile(os.path.join(tmp_path, "acme-ai-engineer", "report.md"))
    assert any("Closed" in t.value for t in at.toast)
