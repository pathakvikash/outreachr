"""Wording and truth checks in code. A failed check stops the row with Status "Needs you"."""
import html
import re
from dataclasses import dataclass
from typing import List, Optional

from apply.master import Master, strip_tags

BANNED = [
    "Engineered", "Spearheaded", "Leveraged", "Track record of", "specializing in", "passionate",
    "results-driven", "cutting-edge", "seamless", "delve", "synergy",
]

# Names we can recognise in free text; headline items are checked against the master separately.
TECH_VOCAB = [
    "Python", "TypeScript", "JavaScript", "Java", "Golang", "Rust", "C++", "C#", "Ruby", "PHP", "Kotlin",
    "Node.js", "NestJS", "Fastify", "FastAPI", "Flask", "Django", "Rails", "Laravel",
    "React", "Next.js", "Vue", "Angular", "Svelte", "Redux", "Tailwind", "GraphQL", "gRPC",
    "PostgreSQL", "MySQL", "MongoDB", "Redis", "SQLite", "DuckDB", "Elasticsearch", "Cassandra", "DynamoDB",
    "Kafka", "RabbitMQ", "Temporal", "Celery", "Docker", "Kubernetes", "Terraform", "AWS", "GCP", "Azure",
    "Jenkins", "GitHub Actions", "LangChain", "LlamaIndex", "LiteLLM", "OpenAI", "Anthropic", "PyTorch", "TensorFlow",
    "Hugging Face", "RAG", "MCP", "pgvector", "Pinecone", "Airflow", "Snowflake", "Cursor", "ChatGPT",
    "Copilot", "Prisma", "Socket.IO", "OAuth",
    "Scala", "Spark", "Hadoop", "Lambda", "Vue.js", "Nuxt", "React Native", "Flutter", "Swift", "Spring Boot", ".NET",
    "Express", "Firebase", "Supabase", "BigQuery", "Databricks", "LangGraph", "CrewAI", "AutoGen", "Bedrock",
    "Vertex AI", "Gemini", "Claude", "GitHub Copilot", "n8n", "Make.com", "Postgres", "Ansible", "Nginx", "Linux",
    "Selenium", "Playwright", "Cypress", "Jest", "Pandas", "NumPy", "scikit-learn", "Keras", "OpenCV", "Tableau",
    "Power BI", "Salesforce", "Shopify", "WordPress", "Figma",
]


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


def _find(term: str, text: str, ignore_case: bool = True) -> bool:
    flags = re.I if ignore_case else 0
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", text, flags) is not None


def banned_words(text: str, extra: Optional[List[str]] = None) -> Check:
    hits = [w for w in BANNED + list(extra or []) if _find(w, text)]
    return Check("banned words", not hits, ", ".join(hits))


PLAIN_WORD_TECH = {"Express", "Swift", "Spark", "Lambda", "Rust", "Cursor", "Flask", "Rails", "Gemini", "Claude", "Jest", "Make.com",
                   "Bedrock", "Angular", "Temporal", "React", "Next", "Go", "Make", "Azure", "Ruby", "Cypress", "Playwright", "Tableau"}


def unknown_tech(text: str, master: Master, extra_vocab: Optional[List[str]] = None) -> Check:
    known = master.full_text()
    canon = {t.lower(): t for t in PLAIN_WORD_TECH}
    extra = [t for t in (extra_vocab or []) if t]
    # names that are also plain English words only count when capitalised as the product is; that holds for tracker terms too
    missing = [t for t in TECH_VOCAB if _find(t, text, ignore_case=t not in PLAIN_WORD_TECH) and not _find(t, known)]
    for t in extra:
        plain = canon.get(t.lower().strip())
        if _find(plain or t, text, ignore_case=not plain) and not _find(t, known):
            missing.append(t)
    return Check("technologies exist in master", not missing, ", ".join(dict.fromkeys(missing)))


def headline_tech(headline: str, master: Master) -> Check:
    known = master.full_text()
    if "|" not in headline:
        return Check("headline stack in master", True)
    items = [i.strip() for part in headline.split("|", 1)[1].split(",") for i in part.split("/")]
    missing = [i for i in items if i and not _find(i, known)]
    return Check("headline stack in master", not missing, ", ".join(missing))


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?(?:\s?(?:%|x\b|k\b\+?|\+))?", re.I)
_NUMBER_WORDS = ["hundred", "hundreds", "thousand", "thousands", "million", "millions", "billion", "billions",
                 "dozen", "dozens", "doubled", "tripled", "halved"]


def _numbers(text: str) -> List[str]:
    return [re.sub(r"[\s,]", "", m).lower().rstrip("+") for m in _NUMBER.findall(text)]


def numbers_known(text: str, master: Master, job_text: str, name: str, extra_text: str = "") -> Check:
    pool_text = f"{master.profile_text()}\n{job_text}\n{extra_text}"
    pool = set(_numbers(pool_text))
    missing = [n for n in _numbers(text) if n not in pool]
    missing += [w for w in _NUMBER_WORDS if _find(w, text) and not _find(w, pool_text)]
    return Check(name, not missing, ", ".join(dict.fromkeys(missing)))


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_TOKEN_SPLIT = re.compile(r"[\s/\u2013\u2014-]+")
_LIST_MARKER = re.compile(r"^(?:\s+|[*\u2022\u2013\u2014>#-]|\d+[.)])+")
_PRONOUNS = {"I", "I'm", "I'd", "I've", "I'll"}
# letter furniture and calendar words that are capitalised without being a claim
_LETTER_WORDS = {
    "Dear", "Hi", "Hello", "Hiring", "Manager", "Team", "Sir", "Madam", "Subject", "Application", "Re",
    "Thanks", "Thank", "Regards", "Sincerely", "Best", "Kind", "Yours", "Monday", "Tuesday", "Wednesday",
    "Thursday", "Friday", "Saturday", "Sunday", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
}


# ponytail: capitalised-token heuristic; misses lower-case names and can fire on an unlisted capitalised word. Ceiling: add words to the posting/master or reword
def unknown_names(text: str, allowed_text: str, name: str) -> Check:
    missing: List[str] = []
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    for line in text.splitlines():
        line = _LIST_MARKER.sub("", line)
        for sentence in _SENTENCE_END.split(line):
            for i, raw in enumerate(t for t in _TOKEN_SPLIT.split(sentence) if t):
                if raw in _PRONOUNS:
                    continue
                tok = re.sub(r"['\u2019]s$", "", raw.strip(".,;:!?()[]{}\"'\u201c\u201d\u2018\u2019*_"))
                if len(tok) < 2 or not re.search(r"[A-Z]", tok) or tok in _LETTER_WORDS:
                    continue
                if i == 0 and not (re.search(r"[A-Z0-9]", tok[1:]) or any(c in tok[1:] for c in ".+#")):
                    continue
                if not (_find(tok, allowed_text) or (tok.endswith("s") and _find(tok[:-1], allowed_text))):
                    missing.append(tok)
    return Check(name, not missing, ", ".join(dict.fromkeys(missing)))


# ponytail: fixed verb list, misses other participles; extend when one slips through
_TRAILING_ING = re.compile(
    r",\s+(reducing|cutting|improving|resulting|leading|enabling|increasing|ensuring|driving|delivering|boosting|saving|allowing|helping|making)\b",
    re.I,
)


def trailing_ing(text: str) -> Check:
    hits = [m.group(0).strip(", ") for m in _TRAILING_ING.finditer(text)]
    return Check("no result tacked on as a trailing -ing clause", not hits, ", ".join(hits))


def word_limit(text: str, limit: int, label: str = "") -> Check:
    count = len(text.split())
    return Check(label or f"at most {limit} words", count <= limit, f"{count} words")


def summary_sentences(summary: str) -> Check:
    count = len(re.findall(r"[.!?](?:\s+|$)", summary.strip()))
    return Check("summary is at most two sentences", count <= 2, f"{count} sentences")


def bullets_verbatim(resume_html: str, master: Master) -> Check:
    allowed = {b.text for b in master.all_bullets()}
    allowed |= {line.text for s in master.sections for line in s.lines}
    found = [" ".join(html.unescape(re.sub(r"<[^>]+>", "", li)).split()) for li in re.findall(r"<li>(.*?)</li>", resume_html, re.S)]
    changed = [t[:50] for t in found if t not in allowed]
    return Check("bullets and skill lines match master word for word", not changed, "; ".join(changed))


def titles_and_dates(resume_html: str, master: Master, entry_ids: List[str]) -> Check:
    wanted = {e.id: e for s in master.sections for e in s.entries}
    bad = [
        i for i in entry_ids
        if f"{wanted[i].title_html}</span>" not in resume_html or html.escape(wanted[i].dates, quote=False) not in resume_html
    ]
    return Check("entry titles and dates unchanged", not bad, ", ".join(bad))


def headline_role(headline: str, job_text: str, role: str = "") -> Check:
    norm = lambda t: " ".join(t.lower().replace("\u2013", " ").replace("\u2014", " ").replace("-", " ").split())
    within = lambda a, b: len(a.split()) > 1 and re.search(rf"(?<!\w){re.escape(a)}(?!\w)", b) is not None
    part, wanted = norm(headline.split("|", 1)[0]), norm(role)
    # a one-word headline role ("AI", "We") is too easy to find in a posting: it must be the whole job role
    ok = bool(part) and (
        part == wanted
        or (wanted not in ("", "role") and within(part, wanted))
        or within(part, norm(job_text))
    )
    return Check("headline role comes from the posting", ok, "" if ok else part)


def resume_checks(
    master: Master, sel, resume_html: str, job_text: str,
    extra_banned: Optional[List[str]] = None, extra_vocab: Optional[List[str]] = None, extra_text: str = "",
    role: str = "",
) -> List[Check]:
    generated = f"{sel.headline}\n{sel.summary}"
    skills = " ".join(strip_tags(line.items_html) for s in master.sections for line in s.lines if line.id in sel.skill_ids)
    return [
        banned_words(generated, extra_banned),
        headline_tech(sel.headline, master),
        headline_role(sel.headline, job_text, role),
        unknown_tech(f"{generated}\n{skills}", master, extra_vocab),
        unknown_names(sel.summary, master.full_text(), "summary names exist in master"),
        numbers_known(sel.headline, master, job_text, "headline numbers in master or job", extra_text),
        numbers_known(sel.summary, master, job_text, "summary numbers in master or job", extra_text),
        summary_sentences(sel.summary),
        word_limit(sel.summary, 75, "summary at most 75 words"),
        trailing_ing(sel.summary),
        bullets_verbatim(resume_html, master),
        titles_and_dates(resume_html, master, sel.entry_ids),
    ]


def cover_checks(
    master: Master, cover: str, job_text: str,
    extra_banned: Optional[List[str]] = None, limit: int = 250,
    extra_vocab: Optional[List[str]] = None, extra_text: str = "", company: str = "", role: str = "",
) -> List[Check]:
    allowed = f"{master.full_text()}\n{job_text}\n{extra_text}\n{company}\n{role}"
    return [
        word_limit(cover, limit),
        banned_words(cover, extra_banned),
        unknown_tech(cover, master, extra_vocab),
        unknown_names(cover, allowed, "cover letter names exist in master or job"),
        numbers_known(cover, master, job_text, "cover letter numbers in master or job", extra_text),
        trailing_ing(cover),
    ]


def failures(checks: List[Check]) -> List[Check]:
    return [c for c in checks if not c.ok]


def first_failure(checks: List[Check]) -> Optional[Check]:
    return next(iter(failures(checks)), None)
