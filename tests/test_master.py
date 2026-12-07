import html
import re

from apply.master import parse_master
from conftest import FIXTURE


def _raw_text():
    with open(FIXTURE, encoding="utf-8") as f:
        return f.read()


def test_every_li_round_trips_word_for_word(master):
    expected = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", li)).split()) for li in re.findall(r"<li>(.*?)</li>", _raw_text(), re.S)]
    assert [b.text for b in master.all_bullets()] == expected
    assert len(expected) == 23


def test_bullet_html_keeps_inline_markup_and_entities(master):
    htmls = [b.html for b in master.all_bullets()]
    assert any("<b>retry</b>" in h and '<a href="https://example.com/pay">payment gateway</a>' in h for h in htmls)
    assert any("FastAPI &amp; SQLite" in h for h in htmls)


def test_ids_unique_and_stable(master):
    again = parse_master(_raw_text())
    ids = [b.id for b in master.all_bullets()]
    assert len(ids) == len(set(ids))
    assert ids == [b.id for b in again.all_bullets()]
    assert ids[0] == "experience-1-b1" and "projects-4-b2" in ids


def test_entries_dates_and_skill_lines(master):
    assert [len(master.section(n).entries) for n in ("Experience", "Projects", "Education")] == [3, 4, 1]
    assert master.section("Experience").entries[0].dates == "May 2024 - Present"
    assert master.section("Projects").entries[0].title_html.count('<a href="https://example.com/shelfscan">') == 1
    skills = master.section("Skills").lines
    assert [line.id for line in skills] == [f"skills-l{i}" for i in range(1, 9)]
    assert skills[0].text == "Languages: Python, TypeScript/JavaScript, SQL"
    assert master.section("Education").lines[0].label == "Coursework"
    assert master.name == "ASHA RAO"


def test_br_never_becomes_closing_tag():
    m = parse_master("<h2>Experience</h2><table><tr><td><b>A - B</b></td><td class=\"right\">2020</td></tr></table>"
                     "<ul><li>one<br>two<br/>three</li></ul>")
    bullet = m.all_bullets()[0]
    assert bullet.html == "one<br>two<br>three"
    assert "</br>" not in bullet.html
    assert bullet.text == "one two three"


def test_profile_text_hides_contact_but_full_text_keeps_it(master):
    profile, full = master.profile_text(), master.full_text()
    for secret in ("asha@example.com", "+00 11111 11111", "ASHA RAO", "Testville<"):
        assert secret not in profile
    assert "asha@example.com" in full and "+00 11111 11111" in full
    assert "Northwind Labs" in profile
