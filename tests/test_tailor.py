import pytest

from apply.llm import FakeLLM
from apply.master import parse_master
from apply.tailor import TailorError, assemble, parse_selection, tailor
from conftest import all_bullet_ids, good_reply


def test_all_experience_and_education_kept_in_master_order_even_if_llm_omits(master):
    sel = parse_selection(master, good_reply(master, entries=["projects-2", "experience-3", "experience-1"]))
    kept = [e for e in sel.entry_ids if not e.startswith("projects")]
    assert kept == ["experience-1", "experience-2", "experience-3", "education-1"]
    assert [e for e in sel.entry_ids if e.startswith("projects")] == ["projects-2"]


def test_more_than_three_projects_cut_to_three_in_llm_order(master):
    sel = parse_selection(master, good_reply(master, entries=["projects-4", "projects-3", "projects-2", "projects-1"]))
    assert [e for e in sel.entry_ids if e.startswith("projects")] == ["projects-4", "projects-3", "projects-2"]


def test_entry_without_picked_bullet_keeps_its_first(master):
    sel = parse_selection(master, good_reply(master, bullets=["experience-1-b3", "experience-1-b1"]))
    assert sel.bullet_ids["experience-1"] == ["experience-1-b3", "experience-1-b1"]
    assert sel.bullet_ids["experience-2"] == ["experience-2-b1"]


def test_unknown_ids_are_ignored_and_listed(master):
    sel = parse_selection(master, good_reply(master, entries=["projects-1", "nope-1"], skill_order=["skills-l2", "bogus"],
                                             drop_order=["experience-1-b9"]))
    assert sorted(sel.ignored) == ["bogus", "experience-1-b9", "nope-1"]
    assert sel.skill_ids == ["skills-l2"]


def test_skill_lines_only_from_skills_section_default_master_order(master):
    sel = parse_selection(master, good_reply(master, skill_order=["education-l1"]))
    assert sel.skill_ids == [f"skills-l{i}" for i in range(1, 9)]
    assert "education-l1" in sel.ignored


def test_errors(master):
    with pytest.raises(TailorError):
        parse_selection(master, good_reply(master, summary=""))
    empty = parse_master("<h1>X</h1><h2>Education</h2><table><tr><td><b>A</b></td><td class=\"right\">2020</td></tr></table>")
    with pytest.raises(TailorError, match="no bullet"):
        parse_selection(empty, {"headline": "h", "summary": "s"})


def test_assemble_shape(master):
    sel = parse_selection(master, good_reply(master))
    html = assemble(master, sel)
    assert '<body class="semi">' in html and "<style>" in html
    for part in ("<h1>ASHA RAO</h1>", '<div class="headline">Backend Engineer | Python, FastAPI, PostgreSQL</div>',
                 '<div class="contact">asha@example.com', "<h2>Summary</h2>", '<p class="summary">',
                 "<h2>Experience</h2>", '<div class="row"><span><b>Northwind Labs, Testville - Backend Engineer</b></span>'
                 '<span class="right">May 2024 - Present</span></div>', "<h2>Projects</h2>",
                 '<ul class="skills">', "<li><strong>Languages:</strong> Python, TypeScript/JavaScript, SQL</li>",
                 "<h2>Education</h2>"):
        assert part in html
    assert html.count("<li>") == 21 + 2  # bullets + two skill lines
    assert html.index("<h2>Experience</h2>") < html.index("<h2>Projects</h2>") < html.index("<h2>Skills</h2>")


def test_density_and_contact(master):
    sel = parse_selection(master, good_reply(master))
    assert "<body>" in assemble(master, sel, density="")
    assert '<body class="roomy">' in assemble(master, sel, density="roomy")
    html = assemble(master, sel, contact="a&b <x@y.z>")
    assert '<div class="contact">a&amp;b &lt;x@y.z&gt;</div>' in html


def test_prompt_rules_and_feedback(master):
    llm = FakeLLM([good_reply(master), good_reply(master)])
    tailor(master, "x" * 20000, llm)
    tailor(master, "job", llm, feedback="banned words (passionate)")
    first, second = llm.prompts
    assert "x" * 12000 in first and "x" * 12001 not in first
    assert "trailing -ing clause" in first and "spelled exactly" in first
    assert "failed these checks" not in first
    assert "Your previous answer failed these checks, fix them: banned words (passionate)" in second


def test_outline_offers_only_skills_section_lines(master):
    from apply.tailor import outline

    lines = [x for x in outline(master).splitlines() if x.startswith("skill line")]
    assert len(lines) == 8 and all(x.startswith("skill line skills-l") for x in lines)
    assert "education-l1" not in outline(master)


def test_prompt_wording(master):
    from apply.tailor import build_prompt

    prompt = build_prompt(master, "job")
    assert "copy the role title exactly as the posting writes it" in prompt
    assert "Name no company, product or tool that is not in the master" in prompt
    assert "9 " + "services" not in prompt


def test_cover_prompt_has_name_and_no_contact(master):
    from apply.cover import build_prompt

    prompt = build_prompt(master, "job")
    assert "sign the letter with this name): Asha Rao" in prompt
    assert "asha@example.com" not in prompt and "11111" not in prompt
    assert "even to say you want to learn it" in prompt
    assert "at most 200 words" in prompt and "under 200 words" in prompt


def test_prompt_carries_listed_role_unless_placeholder(master):
    from apply.tailor import build_prompt, tailor
    from apply.llm import FakeLLM

    assert "Role as listed: Backend Engineer\njob" in build_prompt(master, "job", role="Backend Engineer")
    assert "Role as listed" not in build_prompt(master, "job", role="role")
    assert "Role as listed" not in build_prompt(master, "job")
    from conftest import good_reply
    llm = FakeLLM([good_reply(master)])
    tailor(master, "job", llm, role="Dev")
    assert "Role as listed: Dev" in llm.prompts[0]
