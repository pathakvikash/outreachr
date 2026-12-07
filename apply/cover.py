"""Cover letter from the full master text plus the job. Checks live in checks.py."""
from apply.checks import BANNED
from apply.llm import LLM
from apply.master import Master

MAX_WORDS = 250
TARGET_WORDS = 200  # ask for less than the limit: the LLM overshoots


def build_prompt(master: Master, job_text: str, feedback: str = "") -> str:
    prompt = f"""TASK: write a cover letter.

Create a tailored cover letter for the job description using the candidate profile.

Candidate name (sign the letter with this name): {master.name.title()}

Candidate profile:
{master.profile_text()}

Job description:
{job_text[:12000]}

Deliverable: a short email pitch, at most {TARGET_WORDS} words.

Use only facts present in the candidate profile and job description.
Do not invent employers, metrics, credentials, or shared connections.
Plain verbs (built, added, wrote, moved, fixed, cut). Do not attach a result as a trailing -ing clause. Spell technologies exactly as in the candidate profile. Name no tool or technology that is not in the candidate profile, even to say you want to learn it. Do not use these words: {", ".join(BANNED)}.

Return valid JSON only:
{{
    "cover_letter": "Email pitch under {TARGET_WORDS} words"
}}
"""
    if feedback:
        prompt += f"\nYour previous answer failed these checks, fix them: {feedback}\n"
    return prompt


def write_cover_letter(master: Master, job_text: str, llm: LLM, feedback: str = "") -> str:
    text = llm.complete_json(build_prompt(master, job_text, feedback)).get("cover_letter", "")
    return text.strip() if isinstance(text, str) else ""
