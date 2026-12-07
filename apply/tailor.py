"""One LLM call returns ids and two short strings; code assembles the HTML from the master."""
import copy
import html
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from apply.checks import BANNED
from apply.llm import LLM
from apply.master import Master

MAX_PROJECTS = 3
_CSS_PATH = os.path.join(os.path.dirname(__file__), "resume.css")


class TailorError(Exception):
    pass


@dataclass
class Selection:
    headline: str
    summary: str
    entry_ids: List[str]
    bullet_ids: Dict[str, List[str]]
    skill_ids: List[str]
    drop_order: List[str] = field(default_factory=list)
    ignored: List[str] = field(default_factory=list)

    def copy(self) -> "Selection":
        return copy.deepcopy(self)

    def kept_bullets(self) -> List[str]:
        return [b for ids in self.bullet_ids.values() for b in ids]


def outline(master: Master) -> str:
    lines = []
    for sec in master.sections:
        for e in sec.entries:
            if not e.bullets:
                continue
            lines.append(f"[{sec.name}] entry {e.id}: {e.title} ({e.dates})")
            lines += [f"    {b.id}: {b.text}" for b in e.bullets]
    for sec in master.sections:
        if sec.id == "skills":
            lines += [f"skill line {line.id}: {line.text}" for line in sec.lines]
    return "\n".join(lines)


def build_prompt(master: Master, job_text: str, feedback: str = "", role: str = "") -> str:
    role_line = f"Role as listed: {role}\n" if role and role.lower() != "role" else ""
    prompt = f"""TASK: tailor a one-page resume to a job posting by choosing from the master resume below.

Rules:
- Return ids only for entries, bullets and skill lines. Never write bullet text.
- Use only facts present in the master. Do not invent tools, numbers, titles or employers. Name no company, product or tool that is not in the master.
- Headline: copy the role title exactly as the posting writes it, then " | ", then 4-6 stack items that appear in both the posting and the master. Spell every stack item exactly as the master spells it.
- Summary: exactly two sentences built from master facts that match the job. Plain verbs: built, added, wrote, moved, fixed, cut. Any technology named in the summary must be spelled exactly as in the master. Do not attach a result as a trailing -ing clause.
- Entries: list only the project entry ids to keep, at most {MAX_PROJECTS}, most relevant first. Jobs and education are always kept in master order.
- Bullets: list the bullet ids to keep, most relevant first within each entry.
- Skill lines: list the ids to keep, the job's stack first.
- drop_order: bullet ids, least relevant first (used if the page is too long).
- Do not use these words: {", ".join(BANNED)}.

Master resume:
{outline(master)}

Job posting:
{role_line}{job_text[:12000]}

Return valid JSON only:
{{"headline": "...", "summary": "...", "entries": ["project entry ids in order"], "bullets": ["bullet ids in order"], "skill_order": ["skill line ids"], "drop_order": ["bullet ids"]}}
"""
    if feedback:
        prompt += f"\nYour previous answer failed these checks, fix them: {feedback}\n"
    return prompt


def _ids(value, valid: set, ignored: List[str]) -> List[str]:
    """Keep known ids in the LLM's order; anything else goes to `ignored`."""
    if not isinstance(value, list):
        return []
    good = [v for v in value if isinstance(v, str) and v in valid]
    ignored += [str(v) for v in value if not (isinstance(v, str) and v in valid)]
    return list(dict.fromkeys(good))


def parse_selection(master: Master, data: dict) -> Selection:
    entries = {e.id: e for s in master.sections for e in s.entries}
    owner = {b.id: e.id for e in entries.values() for b in e.bullets}
    skills = {line.id for s in master.sections if s.id == "skills" for line in s.lines}
    headline, summary = data.get("headline"), data.get("summary")
    if not isinstance(headline, str) or not isinstance(summary, str) or not headline.strip() or not summary.strip():
        raise TailorError("headline or summary missing")

    ignored: List[str] = []
    wanted_entries = _ids(data.get("entries"), set(entries), ignored)
    wanted_bullets = _ids(data.get("bullets"), set(owner), ignored)
    skill_ids = _ids(data.get("skill_order"), skills, ignored) or [
        line.id for s in master.sections if s.id == "skills" for line in s.lines
    ]
    drop = _ids(data.get("drop_order"), set(owner), ignored)

    kept: List[str] = []
    for sec in master.sections:
        if sec.id == "projects":
            ids = {e.id for e in sec.entries}
            kept += [e for e in wanted_entries if e in ids][:MAX_PROJECTS]
        else:
            kept += [e.id for e in sec.entries]
    per_entry = {}
    for e in kept:
        if entries[e].bullets:
            per_entry[e] = [b for b in wanted_bullets if owner[b] == e] or [entries[e].bullets[0].id]
    if not any(per_entry.values()):
        raise TailorError("no bullet survived the selection")
    return Selection(headline.strip(), summary.strip(), kept, per_entry, skill_ids, drop, ignored)


def tailor(master: Master, job_text: str, llm: LLM, feedback: str = "", role: str = "") -> Selection:
    return parse_selection(master, llm.complete_json(build_prompt(master, job_text, feedback, role)))


def _esc(text: str) -> str:
    return html.escape(text, quote=False)


def assemble(master: Master, sel: Selection, contact: Optional[str] = None, density: str = "semi") -> str:
    """Build the one-page resume HTML in the shape of the reference template."""
    with open(_CSS_PATH, encoding="utf-8") as f:
        css = f.read()
    contact_html = _esc(contact) if contact else (master.header_lines[1] if len(master.header_lines) > 1 else "")
    body = f'<body class="{density}">' if density else "<body>"
    out = [
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">',
        f"<title>{_esc(master.name.title())} - {_esc(sel.headline.split('|')[0].strip())}</title>",
        f"<style>\n{css}</style>\n</head>\n{body}",
        f"<h1>{_esc(master.name)}</h1>",
        f'<div class="headline">{_esc(sel.headline)}</div>',
        f'<div class="contact">{contact_html}</div>',
        "",
        "<h2>Summary</h2>",
        f'<p class="summary">{_esc(sel.summary)}</p>',
    ]
    for sec in master.sections:
        entries = [e for e in sec.entries if e.id in sel.entry_ids]
        entries.sort(key=lambda e: sel.entry_ids.index(e.id))
        if entries:
            out += ["", f"<h2>{_esc(sec.name)}</h2>"]
        for e in entries:
            out.append(f'<div class="row"><span>{e.title_html}</span><span class="right">{_esc(e.dates)}</span></div>')
            kept = sel.bullet_ids.get(e.id, [])
            if kept:
                by_id = {b.id: b for b in e.bullets}
                out.append("<ul>")
                out += [f"<li>{by_id[b].html}</li>" for b in kept]
                out.append("</ul>")
        lines = [line for line in sec.lines if line.id in sel.skill_ids]
        if lines and sec.id == "skills":
            lines.sort(key=lambda line: sel.skill_ids.index(line.id))
            out += ["", f"<h2>{_esc(sec.name)}</h2>", '<ul class="skills">']
            out += [f"<li><strong>{_esc(line.label)}:</strong> {line.items_html}</li>" for line in lines]
            out.append("</ul>")
    out.append("</body>\n</html>\n")
    return "\n".join(out)
