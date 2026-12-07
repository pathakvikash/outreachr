import pytest

from apply.config import ApplyConfig, load_config
from apply.fit import check_fit
from apply.jobs import Job

TEXT = "We build APIs. Remote friendly team."


def verdict(experience="", text=TEXT, **cfg):
    config = ApplyConfig(**{"allowed_locations": [], **cfg})
    return check_fit(Job(company="Acme", role="Dev", text=text, experience_asked=experience), config)


@pytest.mark.parametrize("asked, ok, stretch", [
    ("0-2 years", True, False),
    ("1-3 years", True, False),
    ("2-4 years", True, True),
    ("2+ years", True, False),
    ("3+ years", False, False),
    ("3-5 years", False, False),
    ("5 years", False, False),
    ("", True, False),
])
def test_years_from_tracker_column(asked, ok, stretch):
    v = verdict(asked)
    assert v.ok is ok
    assert bool(v.stretch) is stretch
    assert v.ok or v.reason


def test_years_from_posting_when_tracker_has_no_number():
    assert not verdict("", "You bring 5 years of experience. " + TEXT).ok
    assert verdict("", "0-2 years of experience. " + TEXT).ok
    v = verdict("", TEXT)
    assert v.ok and v.results[0].detail == "years not stated"


def test_tracker_number_wins_over_posting():
    assert verdict("1-2 years", "Needs 8 years of experience. " + TEXT).ok


def test_big_numbers_are_not_years():
    assert verdict("", "Founded 100 years ago, we build APIs. " + TEXT).ok


def test_location_structured_and_text():
    cfg = {"allowed_locations": ["Testville", "Remote"]}
    ok = check_fit(Job(company="A", text=TEXT, city="Testville", work_mode="Onsite"), ApplyConfig(**cfg))
    assert ok.ok
    bad = check_fit(Job(company="A", text=TEXT, city="Elsewhere", work_mode="Onsite"), ApplyConfig(**cfg))
    assert not bad.ok and "Elsewhere" in bad.reason
    assert verdict("", "Join our Testville office.", **cfg).ok
    no_loc = verdict("", "Join our Faraway office.", **cfg)
    assert not no_loc.ok and no_loc.reason == "no allowed location found in the posting; add the city or check the posting"


@pytest.mark.parametrize("phrase", ["night shifts", "rotational shift", "UK hours", "Night shift role", "US hours overlap"])
def test_night_phrases_fail(phrase):
    v = verdict("", f"The role has {phrase}. " + TEXT)
    assert not v.ok and v.reason


def test_negated_night_phrase_passes():
    assert verdict("", "There are no night shifts here. " + TEXT).ok


def test_skip_list_matches_either_way_case_insensitive():
    assert not verdict(skip_companies=["acme"]).ok
    assert not verdict(skip_companies=["Acme Robotics Ltd"]).ok
    assert verdict(skip_companies=["Ac"]).ok
    assert verdict(skip_companies=["Other Co"]).ok


def test_every_failing_verdict_has_a_reason():
    v = verdict("9 years", "night shift. " + TEXT, allowed_locations=["Nowhere"], skip_companies=["Acme"])
    assert not v.ok
    assert all(r.detail for r in v.results) and v.reason.count(";") == 4  # the location reason has its own ";"


def test_config_inline_skip_list_and_default_years(tmp_path):
    (tmp_path / "skip.txt").write_text("# note\nFile Corp\n")
    path = tmp_path / "c.json"
    path.write_text('{"skip_companies": ["Inline Inc"], "skip_companies_path": "skip.txt"}')
    cfg = load_config(str(path))
    assert cfg.skip_companies == ["Inline Inc", "File Corp"]
    assert cfg.max_minimum_years == 2


@pytest.mark.parametrize("text, ok, stretch", [
    ("LOCATION Remote Experience 2-4 Apply Now. ", True, True),
    ("Experience: 5 Apply Now. Remote. ", False, False),
    ("Experience 1 Apply Now. Remote. ", True, False),
])
def test_years_from_a_labelled_bare_number_in_the_posting(text, ok, stretch):
    v = verdict("", text + TEXT)
    assert v.ok is ok
    assert bool(v.stretch) is stretch


def test_location_unsure_when_posting_names_no_city():
    v = verdict("", "Join our Faraway office.", allowed_locations=["Testville"])
    assert not v.ok and [r.unsure for r in v.results if not r.ok] == [True]
    where = check_fit(Job(company="A", text=TEXT, city="Elsewhere"), ApplyConfig(allowed_locations=["Testville"]))
    assert [r.unsure for r in where.results if not r.ok] == [False]


def test_location_and_skip_terms_match_whole_words():
    assert not verdict("", "Join our Dropbox office.", allowed_locations=["Box"]).results[1].ok
    assert verdict("", "Join our Box office.", allowed_locations=["Box"]).ok
    assert not verdict("", "Our Indiana office.", allowed_locations=["India"]).results[1].ok
    assert verdict(skip_companies=["Acm"]).ok
    assert not verdict(skip_companies=["Acme Robotics Ltd"]).ok


@pytest.mark.parametrize("text, ok, detail", [
    ("We need 5+ years of backend experience, including 2+ years with Kubernetes.", False, None),
    ("Minimum 6 years experience. We are a 2 year old startup.", False, None),
    ("We are a 10 year old company. 1-2 years of experience.", True, None),
    ("Founded 12 years ago.", True, "years not stated"),
    ("0 to 3 years of experience, or a strong portfolio", True, None),
])
def test_years_only_near_experience(text, ok, detail):
    v = verdict("", text + " Remote.")
    assert v.ok is ok and not v.stretch
    if detail:
        assert v.results[0].detail == detail


@pytest.mark.parametrize("text", [
    "The team is spread across various time zones.", "A focus shift toward APIs.",
    "You are not required to work night shift.", "There are no night shifts.", "We never do night shift work.",
])
def test_night_phrases_that_must_pass(text):
    assert verdict("", text + " " + TEXT).ok


@pytest.mark.parametrize("text", ["A night shift role.", "You will work in US hours.", "A rotational shift pattern."])
def test_night_phrases_that_must_fail(text):
    assert not verdict("", text + " " + TEXT).ok


@pytest.mark.parametrize("text, ok, stretch", [
    ("Requirements: 5+ years in backend development with Python.", False, False),
    ("What you bring:\n- 6+ years building distributed systems", False, False),
    ("Minimum of 4 years as a software engineer. Experienced engineers preferred.", False, False),
    ("We want someone with experience. Must have 7 years in Java.", False, False),
    ("Experience level: Mid-Senior. 3-5 yrs", False, False),
    ("Experience in Python. 8 years", False, False),
    ("We need 5+ years of backend experience, including 2+ years with Kubernetes.", False, False),
    ("Minimum 6 years experience. We are a 2 year old startup.", False, False),
    ("We are a 10 year old company. 1-2 years of experience.", True, False),
    ("Founded 12 years ago.", True, False),
    ("0 to 3 years of experience, or a strong portfolio", True, False),
    ("Experience: 0-2 years; nice to have 3 years of Go", True, False),
    ("1-3 years of experience (5+ years for senior)", True, True),
    ("LOCATION Remote Experience 2-4 Apply Now. Later: 2\u20135 years of hands-on development", True, True),
    ("Experience: 5 Apply Now.", False, False),
    ("2+ years of experience", True, False),
    ("3+ years of experience", False, False),
])
def test_years_first_figure_rule(text, ok, stretch):
    v = verdict("", text + " " + TEXT)
    assert v.ok is ok and bool(v.stretch) is stretch
    if text.startswith("Founded"):
        assert v.results[0].detail == "years not stated"


@pytest.mark.parametrize("text", [
    "No relocation needed. Night shift.", "Non-negotiable: night shift.", "We have no on-call. Must be OK with night shift.",
    "Benefits: no dress code. Rotational shift.", "night shift role", "work in US hours",
])
def test_night_negation_stays_in_its_sentence(text):
    assert not verdict("", text + " " + TEXT).ok


@pytest.mark.parametrize("text", [
    "no night shifts", "You are not required to work night shift", "There isn't any night shift",
    "spread across various time zones", "a focus shift toward APIs",
])
def test_night_negation_passes(text):
    assert verdict("", text + " " + TEXT).ok


@pytest.mark.parametrize("text, ok, stretch", [
    ("Requirements: 5+ years in backend development with Python.", False, False),
    ("What you bring:\n- 6+ years building distributed systems", False, False),
    ("Minimum of 4 years as a software engineer. Experienced engineers preferred.", False, False),
    ("We want someone with experience. Must have 7 years in Java.", False, False),
    ("Experience level: Mid-Senior. 3-5 yrs", False, False),
    ("Experience in Python. 8 years", False, False),
    ("We need 5+ years of backend experience, including 2+ years with Kubernetes.", False, False),
    ("Minimum 6 years experience. We are a 2 year old startup.", False, False),
    ("You must have worked with Python for over 4 years.", False, False),
    ("At least three years of experience.", False, False),
    ("Must have 5+ years in business software development experience.", False, False),
    ("Our product launched last year. 4+ years of experience required.", False, False),
    ("We have shipped within the last 2 years. Requires 3+ years of experience.", False, False),
    ("Nice to have: 1 year of Go. Minimum 3 years experience.", False, False),
    ("Experience: 5 Apply Now.", False, False),
    ("3+ years of experience", False, False),
    ("Experience: 10% travel. 3+ years of experience.", False, False),
    ("We are a 10 year old company. 1-2 years of experience.", True, False),
    ("Founded 12 years ago.", True, False),
    ("We have 3 years of runway. Requires 1-2 years of experience.", True, False),
    ("Over 5 years we grew to 200 people. Need 1+ years experience.", True, False),
    ("With 7 years of profitable growth, we need someone with 1-2 years experience.", True, False),
    ("0 to 3 years of experience, or a strong portfolio", True, False),
    ("Experience: 0-2 years; nice to have 3 years of Go", True, False),
    ("1-3 years of experience (5+ years for senior)", True, True),
    ("LOCATION Remote Experience 2-4 Apply Now. Later: Experience 2–5 years of hands-on development", True, True),
    ("At least two years of experience.", True, False),
    ("2+ years of experience", True, False),
    ("1+ yr of experience", True, False),
    ("0-1 year experience", True, False),
    ("CTC 12-18 LPA. Fresher welcome.", True, False),
    ("Experience : 2 - 4 Yrs", True, True),
    ("5 - 8 Years of experience", False, False),
])
def test_years_by_clause(text, ok, stretch):
    v = verdict("", text + " " + TEXT)
    assert v.ok is ok and bool(v.stretch) is stretch
