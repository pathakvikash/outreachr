# Outreachr

This project automates the process of finding and drafting outreach messages to recruiters using a multi-agent system powered by CrewAI.

## Setup

1.  **Install Dependencies**:
    ```bash
    uv venv --python 3.12
    uv pip install -r requirements.txt
    ```

2.  **Environment Variables**:
    Create a `.env` file in the root directory or set the variables.

    Required (recruiter outreach and Apply with `APPLY_LLM=litellm`):
    - An API key: `GEMINI_API_KEY` or `OPENAI_API_KEY`.
    - A model id: `GEMINI_MODEL`, `OPENAI_MODEL` or `LLM_MODEL`. There is deliberately no default model id; without one the app will not run.

    Optional:
    - `TAVILY_API_KEY`: API key for Tavily Search (required for real search).
    - `MOCK_SEARCH`: Set to `True` (case-insensitive) to use mock search results (no API key needed).
    - `DATABASE_URL`: Connection string for SQLAlchemy (defaults to `sqlite:///recruiter_outreach.db`).

## Usage

Run the script with the company name and target role:

```bash
python main.py --company "Google" --role "Software Engineer"
```

## How it Works

1.  **Cache Check**: Checks the local database for recent outreach (last 24 hours).
2.  **Research Agent**: Finds recruiters using Tavily (or mock data).
3.  **Ranking Agent**: Selects the top 3 relevant recruiters.
4.  **Copywriter Agent**: Drafts a personalized LinkedIn DM for each.
5.  **Output**: Prints the result as JSON and saves it to the database.

## Output Format

The output is a JSON list:
```json
[
  {
    "recruiter_name": "Name",
    "linkedin_url": "URL",
    "reason_for_ranking": "Reason...",
    "draft_message": "Message..."
  }
]
```

## Apply

Apply prepares an application pack for each job: a one-page resume tailored from your master resume, a cover letter, answers to standard questions and a report. It checks the posting, your fit and the resume before writing anything. It never submits an application; you do that yourself.

Setup: install as above. Chrome is needed for the PDF; set `CHROME_PATH` if it is not at the default location.

LLM backend, chosen with `APPLY_LLM`:
- `cli`: uses the local `claude` CLI.
- `litellm` (default): needs `GEMINI_API_KEY` or `OPENAI_API_KEY` and a model id in `GEMINI_MODEL`, `OPENAI_MODEL` or `LLM_MODEL`. There is no default model id.

Commands:

```bash
python main.py apply --master master.html --job https://company.example/careers/123
python main.py apply --master master.html --job posting.txt --company Acme --role "AI Engineer"
python main.py apply --master master.html --jobs tracker.csv --config apply_config.json --out out
```

The same flow is in the Streamlit app, in the "Apply" tab (`streamlit run app.py`).

Master resume HTML shape:
- `h1` for the name and two `p.center` lines for the header.
- `h2` for each section.
- A `table` row per entry (role and company on the left, dates in `td.right`).
- `ul/li` for bullets.
- `<p><b>Label:</b> items</p>` for skill lines.

Tracker CSV:
- Columns read: Status, Company, Role, City, Work mode, Experience asked, Stack, Apply link.
- Columns written: Status, Resume, Notes.
- Rows that run: Status empty, "To apply" or "Needs you". All other rows are skipped unless you pass `--force`. With `--force`, an "Applied" row keeps its Status and Resume cells and its pack is regenerated in `out/<company>-<role>-redo/`, so what you submitted is not overwritten.
- Two rows with the same company and role get separate folders (`...-row<N>`, the row's line in the sheet).
- A Status column is required.

Output: `out/<company>-<role>/` holds `resume.html`, `resume.pdf` (one page), `cover-letter.md`, `answers.md` and `report.md`.

Statuses:
- `Ready`: the pack is written and the checks passed.
- `Needs you`: something needs a person, such as an unreadable posting or a failed check. See `report.md`.
- `Not a fit`: the posting does not match your config (location, years asked, skipped company).
- `Closed`: the posting is no longer open.

If a posting cannot be read, paste its text into `out/<company>-<role>/job.txt` and run again.

Config: copy `apply_config.example.json` to `apply_config.json` (git-ignored) and fill in your details.

Tests: `pytest -q`. See `STATUS.md` for what is not done.

## Web UI and API

A second way to use the same pipeline: a web UI (`web/`, Next.js, a static site) that talks to a small HTTP API (`api.py`). The API runs where Chrome and your LLM login are; the web UI holds no secrets and can be hosted anywhere, for example on Vercel.

Start the API:

```bash
APPLY_LLM=cli uvicorn api:app --port 8000
```

Start the UI locally (or open the hosted one):

```bash
cd web
pnpm install
pnpm dev        # http://localhost:3000
```

Open Settings in the UI once and enter the API address (default `http://localhost:8000`) and, if you set one, the token. Pages: Apply (one job or a tracker CSV, live steps, files to open and download), Recruiters, History, Settings.

API settings (environment variables):

| Variable | What it does |
|---|---|
| `OUTREACHR_API_TOKEN` | When set, every call needs `Authorization: Bearer <token>`. When not set, the API answers only requests from this machine. Set it before you expose the API to a network. |
| `OUTREACHR_ALLOWED_ORIGINS` | Comma-separated sites allowed to call the API from a browser. Default `http://localhost:3000`. Add the address of your hosted UI, then restart the API. |
| `OUTREACHR_OUT` | Folder for the packs. Default `out`. |

The API fetches only public web addresses, accepts uploads up to 5 MB per file, and runs at most two jobs at a time.

The UI is deployed at https://outreachr-seven.vercel.app. To use it with an API on your machine, start the API with that address allowed:

```bash
OUTREACHR_ALLOWED_ORIGINS=http://localhost:3000,https://outreachr-seven.vercel.app APPLY_LLM=cli uvicorn api:app --port 8000
```

To deploy your own copy: `cd web && vercel deploy` (or import the repository in Vercel with Root Directory `web`, framework Next.js, no environment variables), then add its address to `OUTREACHR_ALLOWED_ORIGINS`.

Hosting the API: `docker build -t outreachr-api .` gives an image with Chromium. Run it with `OUTREACHR_API_TOKEN`, `OUTREACHR_ALLOWED_ORIGINS`, an LLM key (`GEMINI_API_KEY` or `OPENAI_API_KEY`) and a model id (`GEMINI_MODEL`, `OPENAI_MODEL` or `LLM_MODEL`). The `claude` CLI backend is not available in the image. Mount a volume at `/data` to keep packs and history.
