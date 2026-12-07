# Status: the "apply" pipeline

Last updated 2026-12-07 (web UI and API added the same day). This file is the handoff: what exists, how to run it, what is not done, and what was decided without asking.

## What exists

`python main.py apply` prepares an application pack per job and stops there. It never submits anything.

| Path | What it does |
|---|---|
| `apply/master.py` | Parses the master resume HTML into sections, entries, bullets and skill lines with stable ids. Bullet text round-trips word for word. |
| `apply/jobs.py` | A job from a URL, a text file or tracker CSV rows. Fetches the posting, detects closed and unreadable ones, writes Status / Resume / Notes back to the CSV atomically. Rows it does not update are copied byte for byte. |
| `apply/fit.py` | Fit rules in code: years asked, location allowlist, night-shift / US-hours phrases, skip-company list. Every rule returns its reason. |
| `apply/tailor.py` | One LLM call returns JSON: headline, two-sentence summary, ids of projects and bullets to keep, skill-line order, drop order. It never returns bullet text. Code assembles the HTML from the master. |
| `apply/render.py` | Headless Chrome PDF, page count, and the loop that drops the next bullet until the PDF is one page. Then it picks the roomiest spacing that still fits. |
| `apply/checks.py` | Checks in code on everything the LLM wrote (headline, summary, cover letter). A failed check ends the job as "Needs you" and names the check. |
| `apply/cover.py` | Cover letter of at most 250 words from the full master plus the posting, with the same checks. |
| `apply/llm.py` | `complete_json(prompt)`. Backend by env `APPLY_LLM`: `litellm` (default), `cli` (the local `claude` CLI), and `FakeLLM` for tests. |
| `apply/pipeline.py` | `run_job` and `run_batch`. |
| `apply/cli.py`, `main.py` | `python main.py apply ...`. The old `python main.py --company ... --role ...` recruiter flow is unchanged. |
| `app.py` | Streamlit "Apply" tab: same run from the browser, with live step status, a progress bar, toasts and download buttons. |
| `models.py` | `JobApplication` table and `save_job_application` (upsert on company, role, url). |
| `api.py` | HTTP API around the pipeline and the recruiter flow (Starlette). Token or this-machine-only access, allowed-origins check, progress streamed as NDJSON, generated files served by name. |
| `web/` | Next.js static web UI: Apply, Recruiters, History, Settings. Deployed at https://outreachr-seven.vercel.app (Vercel project `outreachr`, deployed from the CLI; no Git auto-deploy is connected). It calls the API from the browser; it has no server code and no secrets. |
| `Dockerfile` | Image of the API with Chromium, for hosting the API. Built and tested locally: Chromium renders a one-page PDF inside the container. |
| `tests/` | 278 Python tests with an invented fixture resume, plus 4 Node tests in `web/`. No network, no real LLM. One test uses real Chrome and skips itself when Chrome cannot start. |

Also fixed in the existing code: the recruiter upsert in `main.py::save_outreach` now filters on exactly the unique constraint's columns (it used to raise `IntegrityError` when a mock row and a real row shared company, role and URL); requirements are pinned and `pandas` is listed; the retired default model id is gone (see "LLM" below); `crewai` is imported only inside the recruiter functions, so `apply` never loads it.

## How to run

```
uv venv --python 3.12
uv pip install -r requirements.txt
cp apply_config.example.json apply_config.json     # git-ignored; put your own answers in it

APPLY_LLM=cli python main.py apply --master master.html --job https://company.example/careers/123
APPLY_LLM=cli python main.py apply --master master.html --job posting.txt --company Acme --role "AI Engineer"
APPLY_LLM=cli python main.py apply --master master.html --jobs tracker.csv --config apply_config.json --out out

pytest -q
streamlit run app.py

# web UI + API (see README, "Web UI and API")
APPLY_LLM=cli uvicorn api:app --port 8000
cd web && pnpm install && pnpm dev
```

Chrome must be installed for the PDF (`CHROME_PATH` if it is somewhere unusual). Each job writes `out/<company>-<role>/` with `resume.html`, `resume.pdf`, `cover-letter.md`, `answers.md`, `report.md` and `posting.txt` (the posting text that was used).

Statuses: **Ready** (pack complete, you submit it), **Closed** (posting gone or says it is closed), **Not a fit** (a fit rule failed, reason in Notes), **Needs you** (the code could not decide or a check failed; Notes names what).

If a posting cannot be read (login wall, JavaScript-only page), the note names a file: save the posting text to `out/<company>-<role>/job.txt` and run again.

### LLM

- `APPLY_LLM=cli` runs `claude -p <prompt> --tools "" --strict-mcp-config --setting-sources ""` from a neutral working directory. It needs a logged-in `claude` CLI.
- `APPLY_LLM=litellm` needs `GEMINI_API_KEY` or `OPENAI_API_KEY`, and a model id in `GEMINI_MODEL`, `OPENAI_MODEL` or `LLM_MODEL`. There is deliberately no default model id: the old default was retired, and a hard-coded id goes stale again. With no id set you get an error naming the variables. The recruiter flow uses the same rule.

## Proof on real input (2026-12-07)

Two real postings were run with `APPLY_LLM=cli`, a real master resume and a real config kept outside this repo. Both ended **Ready** with a one-page PDF and every check passing (12 resume checks, 6 cover-letter checks).

| Posting | Result | Fit notes |
|---|---|---|
| Zignuts, AI-Powered Software Development Engineer | Ready, 1 page | Passed with a stretch note: the posting asks 2 to 5 years |
| Wadhwani AI, Associate Full Stack Engineer | Ready, 1 page | Passed, 0 to 3 years, remote |

### Compared with the resumes made by hand for the same two jobs

| Area | Generated | Hand-made | Verdict |
|---|---|---|---|
| Bullets | Copied from the master word for word | Several were rewritten: shortened, and some gained a result as a trailing "-ing" clause, a banned verb, or a count of services, all of which the user's own wording rules forbid | Generated is better on the rules. It is worse on space: untouched bullets are longer |
| Tools and skills | Only what the master has | One resume listed tools in a "Tools" skill line and in the summary that the master does not have | Generated is better. This was the main mistake of the manual run |
| Headline role | The posting's title, copied exactly | A shorter, more generic title for one job | Neutral: exact title matches the posting; the generic one reads better |
| Headline stack | 6 items, all in the master and in the posting | 5 to 6 items; one was a generic phrase that is not a master term | Same items otherwise |
| Summary | Two sentences, about 50 words, master facts only | Two sentences, about 35 to 40 words | Hand-made is tighter and opens with a role identity. Generated is accurate but reads like a list of achievements |
| Bullet count | 17 and 18 | 16 and 20 | Similar. For the second job the hand-made one fits more because its bullets were shortened |
| Projects | Three, most relevant first. Same first project as the hand-made resume for one job; for the other, a different third project | Three | Neutral: a judgment call either way |
| Skill lines | All 8 master lines, the job's stack lines first, items inside a line in master order | Merged into 4 to 6 lines, items reordered so the job's stack comes first | Hand-made is better: it saves 2 to 4 lines and puts the right items first |
| Spacing | Tightest layout, page nearly full | One used the looser "semi" layout | Hand-made is easier on the eye; generated carries more content |
| Contact line | The master's line, unless `contact` is set in the config | Relocation city tailored per job | Hand-made is better by default. Set `contact` per run to match |
| Cover letter | Written, 220 to 249 words, all checks pass | None was written for one of the two jobs | Generated is better |

What to take from this: the pipeline is safer than the manual process (it cannot add a tool or reword a fact) and somewhat less polished (it cannot shorten a bullet or merge skill lines). The two improvements that would close most of the gap are listed first under "Not done".

## Not done

0. **The API is not hosted anywhere.** The web UI works against an API on your own machine. To use it from a phone or another computer, host the Docker image with a token and an LLM API key plus model id (the `claude` CLI login does not exist in a container).

1. **Skill lines are all-or-nothing.** The LLM orders whole lines; it cannot reorder items inside a line, merge lines or drop a line to save space. Next step: let it return an item order per line and a list of lines to drop, still validated against the master.
2. **Bullets cannot be shortened.** A "short form" per bullet in the master (written by the user, picked by id) would keep the no-invention rule and recover the space.
3. **Submission.** Phase 1 stops at the pack. Filling the form is done by the user or by a browser agent reading `out/<job>/`.
4. **Google Sheets.** Input is a CSV download of the tracker; nothing writes to a sheet directly.
5. **Recruiter step per job.** The product doc mentions "also find recruiters at this company" as an optional last step. It is not wired in; run the recruiter flow separately.
6. **Appending to an "applications" sheet** after submitting is still manual.

## Known limits

- **The technology check is a vocabulary** (`TECH_VOCAB` in `apply/checks.py`, plus the tracker's Stack column) and a capitalised-name heuristic. A tool that is lower-case, unlisted and present in the posting can still slip into a cover letter. Read the letter before sending.
- **Soft claims are not checked.** "I care about X" or "this project came from my interest in Y" passes every check. Numbers, tools, names and banned wording are checked; motives are not.
- **The years rule is a clause heuristic, not a parser.** It takes the first figure that reads like a requirement ("3+ years of experience", "minimum 4 years"), ignores figures about company age or history, and treats "nice to have" and "senior" figures as optional. Odd phrasings can fool it either way. The tracker's "Experience asked" cell overrides it, and the reason is always in `report.md`.
- **The night-shift rule** treats a phrase as negated when "no / not / never / without" is in the same sentence within 40 characters, even if the negation is about something else ("no remote option, night shift required" passes).
- **The headline role check is loose.** Any phrase of two or more words that appears in the posting passes, so a title that the posting mentions for someone else would pass too.
- **Common acronyms can fail the summary check** if the master does not contain them (REST, CI, UI, JSON). Add them to the master or expect "Needs you".
- **Location is a word match against the allowlist.** "Remote work is not available" still matches "Remote". City aliases (Bengaluru / Bangalore) must both be listed.
- **JavaScript-only postings** come back as "Needs you": there is no browser fetch. Use `job.txt`.
- **A URL-only job on LinkedIn or a similar board** has no company in the URL. Pass `--company` (and `--role`), or use tracker rows. Without `--role` the folder is named from the page title, so it changes if a later fetch fails.
- **Folders for duplicate rows are named by sheet line** (`-row<N>`). Inserting a row above renames them; `job.txt` is still found in the plain `<company>-<role>` folder, which duplicate rows share.
- **A saved `job.txt` always wins over fetching**, so a posting pasted by hand is never re-checked for "Closed".
- **In a CLI batch a failed database save is silent** (the CSV and the files are still written). The Streamlit tab shows a warning.
- **Chrome** sometimes writes the PDF and then exits with an error code. The code accepts a freshly written, non-empty PDF and ignores the exit code.
- **One retry.** A failed check is fed back to the LLM once. A second failure is "Needs you".
- **Web UI and API:** the server-side URL check resolves the host and then connects, so a hostile DNS server could still switch the address in between; a cancelled batch keeps the rows that finished before the cancel; the hosted image is about 3.3 GB because of the recruiter flow's dependencies; Safari may block a hosted (https) page from calling an API on `http://localhost`.
- `models.py` uses `datetime.utcnow()`, which is deprecated in Python 3.12 (warnings only).

## Decisions made without asking (defaults; change them if they are wrong)

- **The web UI is a static site and the API stays with you.** Vercel cannot run Chrome or the `claude` CLI, and this way the resume never passes through a third host. A hosted API is possible (Dockerfile) but is your call.
- **With no token the API answers only this machine**, and in every mode it refuses a browser request from a site that is not in `OUTREACHR_ALLOWED_ORIGINS`.
- **Cover letters are asked for at 200 words; the check stays at 250.** A real run came back at 259 words twice when the prompt said 250.

- **Experience limit:** `max_minimum_years` defaults to 2. A posting whose minimum is above it is "Not a fit". A range whose top is above 3 passes with a "stretch" note. So "2-4 years" passes with a note and "3+ years" does not pass.
- **Which tracker rows run:** only rows whose Status is empty, "To apply" or "Needs you". Every other status, including ones the pipeline does not know ("Interview"), is skipped and its row is left untouched. `--force` reruns everything, but a row that was "Applied" keeps its Status and Resume cells and is regenerated in `<company>-<role>-redo/`, so the pack that was submitted is never overwritten.
- **Rows that share a company and role, or have a blank one, get their own folder** (`-row<N>`), so one row cannot delete another's pack.
- **Jobs and education are never dropped or reordered** by the LLM. It chooses and orders projects (three at most) and bullets.
- **Unknown location is "Needs you", not "Not a fit".** When a job has no city and the posting names none from the allowlist, the code cannot tell, so it asks.
- **The headline's role must be the posting's own title.** A reworded title fails the check.
- **Phrases specific to one person are not in the public banned list.** Put them in `extra_banned_words` in your config.
- **Contact details never go to the LLM.** The cover-letter prompt gets the name (for the signature) and the resume body, not the phone or email.
- **No default model id** (see "LLM").

## How it was reviewed

The web UI and API had one review by a separate reviewer (one blocker: other websites could drive an API running without a token; fixed, with tests), and the fixes were read by the coordinating session.

For the pipeline: three review rounds by a separate reviewer that did not write the code, each followed by fixes with a regression test per finding. The fixes of the third round were read by the coordinating session and not sent to a fourth review, to stop the loop; what the reviewer rated minor and was not fixed is listed under "Known limits" above.

## Differences from the product doc

- The doc says "reuse outreachr's drafting task" for the cover letter. The CrewAI task was not reused: its prompt wording was carried into `apply/cover.py` as a plain call, so `apply` runs without CrewAI.
- The doc's size estimate was 600 to 800 lines; the package is about 1,600 lines plus about 1,400 lines of tests. The extra is the checks, the CSV write-back and the retry.
- The doc's steps 1 to 5 and 7 are built. Step 6 in the build plan (compare with the hand-made resumes) is the table above.
- Added beyond the doc: `job.txt` rescue for unreadable postings, one retry with the failed checks fed back, `posting.txt` kept for the record, spacing chosen after the page fits.
