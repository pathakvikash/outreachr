from apply.checks import (
    banned_words, cover_checks, failures, numbers_known, resume_checks, trailing_ing, unknown_names, unknown_tech,
)
import pytest
from apply.tailor import assemble, parse_selection
from conftest import GOOD_COVER, POSTING, good_reply


def run(master, **over):
    sel = parse_selection(master, good_reply(master, **over))
    return resume_checks(master, sel, assemble(master, sel), POSTING)


def failed_names(checks):
    return [c.name for c in failures(checks)]


def test_clean_selection_passes_everything(master):
    assert failed_names(run(master)) == []


def test_invented_skill_in_headline_fails(master):
    checks = run(master, headline="Backend Engineer | Python, Elixir")
    assert failed_names(checks) == ["headline stack in master"]
    assert "Elixir" in failures(checks)[0].detail


def test_invented_tech_in_summary_fails(master):
    checks = run(master, summary="Built APIs in Rust. Added caching.")
    assert "technologies exist in master" in failed_names(checks)


def test_stack_column_term_missing_from_master_fails(master):
    assert unknown_tech("We used Elixir daily.", master).ok  # not in the built-in vocabulary
    check = unknown_tech("We used Elixir daily.", master, extra_vocab=["Elixir", "Python"])
    assert not check.ok and check.detail == "Elixir"


def test_banned_word_fails(master):
    assert "banned words" in failed_names(run(master, summary="Spearheaded a billing API. Added caching."))
    assert not banned_words("a custom word", ["custom word"]).ok


def test_number_not_in_master_or_job_fails(master):
    assert "summary numbers in master or job" in failed_names(run(master, summary="Cut costs by 77 percent. Added caching."))
    assert numbers_known("Notice 45 days", master, POSTING, "n", extra_text="Notice period 45 days").ok
    assert not numbers_known("Notice 45 days", master, POSTING, "n").ok


def test_trailing_ing_clause_fails():
    assert not trailing_ing("Built the API, reducing latency by half.").ok
    assert not trailing_ing("Added a cache, Improving speed.").ok
    assert trailing_ing("Built the API and reduced latency.").ok


def test_summary_sentences(master):
    assert "summary is at most two sentences" in failed_names(run(master, summary="One. Two. Three."))


def test_changed_bullet_fails(master):
    sel = parse_selection(master, good_reply(master))
    html = assemble(master, sel).replace("billing API in FastAPI", "billing API in FastAPI v2")
    assert "bullets and skill lines match master word for word" in failed_names(resume_checks(master, sel, html, POSTING))


def test_cover_checks(master):
    assert failed_names(cover_checks(master, GOOD_COVER, POSTING)) == []
    assert failed_names(cover_checks(master, "word " * 251, POSTING)) == ["at most 250 words"]
    assert "technologies exist in master" in failed_names(cover_checks(master, "I know Rust.", POSTING))
    assert "no result tacked on as a trailing -ing clause" in failed_names(cover_checks(master, "I built it, saving time.", POSTING))


@pytest.mark.parametrize("summary", [
    "Built APIs in kubernetes and python. Added caching.",
    "BUILT APIS IN KUBERNETES AND PYTHON. ADDED CACHING.",
    "Moved jobs to aws lambda. Added caching.",
    "Built Zorblax pipelines. Added caching.",
])
def test_unknown_tech_and_names_in_summary_fail(master, summary):
    names = failed_names(run(master, summary=summary))
    assert "technologies exist in master" in names or "summary names exist in master" in names


def test_vocabulary_matches_whole_words_case_insensitively(master):
    assert not unknown_tech("We run kubernetes and KAFKA.", master).ok
    assert unknown_tech("We write JavaScript.", master).ok  # "Java" must not fire on JavaScript
    assert unknown_tech("Built it in React.", master).ok
    assert not unknown_tech("Built it in React Native.", master).ok


def test_unknown_names_sentence_start_rules(master):
    full = master.full_text()
    assert unknown_names("Built a billing API in FastAPI. Wrote tests.", full, "n").ok
    assert not unknown_names("Built a service. FastAPIs and Zorblax.", full, "n").ok
    assert not unknown_names("Node.js is nice.", full, "n").ok
    assert unknown_names("I'm happy. I'd say Python's fine.", full, "n").ok
    assert not unknown_names("Built things at Globex.", full, "n").ok


@pytest.mark.parametrize("headline", ["Senior Backend Engineer with 9 years | Python", "Ex-Google Staff Engineer | Python"])
def test_headline_role_must_come_from_posting(master, headline):
    assert "headline role comes from the posting" in failed_names(run(master, headline=headline))


def test_headline_role_may_equal_job_role(master):
    sel = parse_selection(master, good_reply(master, headline="Platform Dev | Python"))
    names = failed_names(resume_checks(master, sel, assemble(master, sel), POSTING, role="platform  dev"))
    assert "headline role comes from the posting" not in names


def test_numbers_carry_their_unit(master):
    assert not numbers_known("Cut it 12x.", master, POSTING, "n").ok
    assert numbers_known("Cut it from 40 minutes to 12 minutes.", master, POSTING, "n").ok
    assert numbers_known("Saved 30%.", master, "We save 30% of time.", "n").ok
    assert not numbers_known("Saved 30%.", master, "Takes 30 days.", "n").ok
    assert numbers_known("Notice 1,000 users", master, "1000 users", "n").ok
    assert not numbers_known("Call +00 11111 11111", master, POSTING, "n").ok  # header digits are not in the pool
    assert "summary numbers in master or job" in failed_names(run(master, summary="Cut it 12x. Added caching."))


def test_number_words_fail(master):
    assert "summary numbers in master or job" in failed_names(run(master, summary="Served ten thousand users. Added caching."))
    assert numbers_known("Served thousands.", master, "thousands of users", "n").ok


def test_headline_numbers_checked(master):
    assert "headline numbers in master or job" in failed_names(run(master, headline="Backend Engineer | Python, 99"))


def test_summary_word_limit(master):
    assert "summary at most 75 words" in failed_names(run(master, summary="word " * 80 + "x."))


def test_cover_names(master):
    posting = POSTING + " The office is in Berlin."
    ok = "Hello, I build services in Python. I would like to work at Acme Robotics in Berlin."
    assert failed_names(cover_checks(master, ok, posting, company="Acme Robotics", role="Backend Engineer")) == []
    bad = "Hello, I worked at Globex Corporation on APIs."
    assert failed_names(cover_checks(master, bad, posting, company="Acme Robotics")) == ["cover letter names exist in master or job"]


def test_nine_services_is_not_banned_unless_configured():
    phrase = "9 " + "services"
    assert banned_words(f"across {phrase}").ok
    assert not banned_words(f"across {phrase}", [phrase]).ok


def test_plain_words_and_letter_furniture_are_not_flagged(master):
    letter = "Dear Hiring Team,\nI would like to express my interest and send a swift reply.\nThanks,"
    assert unknown_tech(letter, master).ok
    assert unknown_names(letter, master.full_text(), "names").ok
    assert not unknown_tech("Rewrote the parser in Rust.", master).ok


@pytest.mark.parametrize("text, job_text, pool_ok", [
    ("Engineer with 3 years of backend work.", "We want 3+ years.", True),
    ("5,000 products", "5,000+ products", True),
    ("10k examples", "10k+ examples", True),
    ("12x faster", "12 minutes", False),
    ("30% faster", "30 requests", False),
])
def test_trailing_plus_ignored_but_units_kept(master, text, job_text, pool_ok):
    assert numbers_known(text, master, job_text, "n").ok is pool_ok
    if "products" in job_text or "examples" in job_text:  # the plus is in the pool here; also test it in the text
        assert numbers_known(job_text, master, text, "n").ok


@pytest.mark.parametrize("text, vocab, ok", [
    ("I'd like to go deeper into backend work.", ["Go"], True),
    ("I built the next version.", ["Next"], True),
    ("the bedrock of my work", [], True),
    ("angular momentum", [], True),
    ("Built services in Go.", ["Go"], False),
    ("Built services in Go.", ["go"], False),
    ("I'd like to go deeper.", ["go"], True),
    ("I built the next version.", ["next"], True),
    ("Deployed on Bedrock.", [], False),
    ("built APIs in kubernetes", [], False),
])
def test_plain_word_tech(master, text, vocab, ok):
    assert unknown_tech(text, master, vocab).ok is ok


def test_react_as_plain_verb_passes_without_react_in_master(master, monkeypatch):
    monkeypatch.setattr(type(master), "full_text", lambda self: "Python only")
    assert unknown_tech("react to incidents", master).ok
    assert not unknown_tech("Built it in React.", master).ok


@pytest.mark.parametrize("text, ok", [
    ("Hi Acme team, I\u2019m Asha and I\u2019d like to apply.", True),
    ("* Shipped a billing API", True),
    ("1. Shipped a billing API", True),
    ("- Shipped a billing API", True),
    ("* Shipped it at Zorblax", False),
])
def test_unknown_names_apostrophes_and_list_markers(text, ok):
    assert unknown_names(text, "Acme Asha billing API", "n").ok is ok


@pytest.mark.parametrize("headline, job_text, role, ok", [
    ("Backend Engineer \u2013 Payments | Python", "Backend Engineer - Payments", "", True),
    ("AI Engineer | Python", "unrelated", "AI Engineer (Python)", True),
    ("Senior Backend Engineer | Python", "Backend Engineer wanted", "Backend Engineer", False),
    ("Lead | Python", "work in a leading team", "Backend Engineer", False),
    ("ng | Python", "work in a leading team", "Backend Engineer", False),
    ("Lead | Python", "report to our lead", "Backend Engineer", False),
    ("AI | Python", "unrelated", "AI Engineer - Ahmedabad", False),
    ("Engineer | Python", "unrelated", "AI Engineer - Ahmedabad", False),
    ("Ahmedabad | Python", "unrelated", "AI Engineer - Ahmedabad", False),
    ("We | Python", "we build things", "Backend Engineer", False),
    ("Full-Stack Engineer | Python", "unrelated", "Full Stack Engineer", True),
    ("Full Stack Engineer | Python", "unrelated", "Full-Stack Engineer", True),
    ("AI Engineer | Python", "unrelated", "AI Engineer - Ahmedabad", True),
    ("Developer | Python", "unrelated", "Developer", True),
])
def test_headline_role_word_boundaries(headline, job_text, role, ok):
    from apply.checks import headline_role
    assert headline_role(headline, job_text, role).ok is ok


def test_stack_terms_match_case_insensitively(master):
    assert not unknown_tech("Built evals with Langfuse and Qdrant.", master, ["langfuse", "qdrant"]).ok
