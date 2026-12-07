import streamlit as st
import json
import os
import html
import tempfile
import pandas as pd
from json import JSONDecodeError
from models import db_session, init_db, UsageLog, RecruiterOutreach
from main import (
    run_recruiter_outreach,
    run_profile_parsing,
    get_user_profile,
    run_job_application,
)

init_db()

st.set_page_config(page_title="Recruiter Outreach", layout="wide")

st.title("Recruiter Outreach MVP")

# --- Sidebar: User Profile Manager ---
with st.sidebar:
    st.header("My Profile")
    
    # Fetch existing profile
    current_profile = get_user_profile()
    
    if current_profile:
        st.success(f"Profile Active (Last Updated: {current_profile['updated_at'].strftime('%Y-%m-%d %H:%M')})")
        with st.expander("View Stored Summary"):
            try:
                summary_data = json.loads(current_profile['summary_json'])
                st.write("**Bio:**", summary_data.get("bio", "N/A"))
                st.write("**Top Skills:**", ", ".join(summary_data.get("skills", [])))
            except (JSONDecodeError, TypeError):
                st.text(current_profile['summary_json'])
    else:
        st.info("No profile stored. Upload a resume to get started.")


def parse_pdf(uploaded_file):
    """Helper to extract text from an uploaded PDF file."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(uploaded_file)
        text = ""
        for page in reader.pages:
            text += page.extract_text() + "\n"
        return text.strip()
    except Exception as e:
        st.error(f"Error reading PDF: {e}")
        return None
        
# --- Main Interface ---
tab1, tab_apply, tab2, tab3, tab4 = st.tabs(["New Outreach (Recruiters)", "Apply", "Job Application Assistant", "History", "Settings"])

# TAB 1: Recruiter Outreach
with tab1:
    st.header("Find Recruiters")
    company_name = st.text_input("Company Name", placeholder="e.g. Google")
    job_role = st.text_input("Job Role", placeholder="e.g. Software Engineer")
    
    # Resume Logic: Sidebar Profile vs Manual Upload
    resume_context = None
    use_stored_profile = False
    
    if current_profile:
        use_stored_profile = st.checkbox(f"Use Stored Profile", value=True)
    
    if not use_stored_profile:
        uploaded_resume_manual = st.file_uploader("Upload Specific Resume (Optional Override)", type="pdf", key="manual_resume")
        if uploaded_resume_manual:
             resume_context = parse_pdf(uploaded_resume_manual)
    else:
        # Prefer the structured summary to keep outreach prompts focused and cheaper.
        resume_context = current_profile.get("summary_json") or current_profile.get("raw_text")

    uploaded_resume_sidebar = st.file_uploader("Update/Upload Resume (PDF)", type="pdf", key="sidebar_resume")
    
    if uploaded_resume_sidebar:
        if st.button("Process & Update Profile"):
            with st.spinner("Parsing resume and building profile..."):
                raw_text = parse_pdf(uploaded_resume_sidebar)
                if raw_text:
                    # Run Agent
                    run_profile_parsing(raw_text)
                    st.success("Profile Updated Successfully!")
                    st.rerun()

    force_refresh = st.checkbox("Force Refresh (Ignore Cache)")
    
    if st.button("Search & Draft"):
        if not company_name or not job_role:
            st.error("Please provide both Company Name and Job Role.")
        else:
            with st.spinner(f"Agents are working on finding recruiters for {job_role} at {company_name}..."):
                try:
                    data = run_recruiter_outreach(company_name, job_role, resume_context, force_refresh=force_refresh)
                    results = data.get("results")
                    usage = data.get("usage")
                    
                    if usage:
                        st.markdown("### Session Usage")
                        col1, col2 = st.columns(2)
                        col1.metric("Total Tokens", usage.get("total_tokens", 0))
                        col2.metric("Approx. Cost", "N/A" if usage.get("total_cost") is None else f"${usage.get('total_cost'):.4f}")

                    if results:
                        st.success(f"Found {len(results)} recruiters!")
                        for item in results:
                            with st.expander(f"{item.get('recruiter_name')} (Ranked)", expanded=True):
                                st.markdown(f"**LinkedIn:** [{item.get('linkedin_url')}]({item.get('linkedin_url')})")
                                st.markdown(f"**Reason:** {item.get('reason_for_ranking')}")
                                st.text_area("Draft Message", value=item.get('draft_message'), height=150)
                    else:
                        st.warning("No results found or an error occurred.")
                except Exception as e:
                    st.error(f"An error occurred: {e}")


with tab2:
    st.header("Job Application Assistant")
    st.markdown("Generate a tailored Cold DM and Cover Letter for a specific Job Description.")
    
    if not current_profile:
        st.warning("Please upload your resume in the Sidebar to use this feature.")
    else:
        jd_input = st.text_area("Paste Job Description (JD)", height=300, placeholder="Paste the full job description here...")
        
        if st.button("Generate Application Kit"):
            if not jd_input:
                st.error("Please paste a Job Description.")
            else:
                 with st.spinner("Analyzing JD and crafting tailored assets..."):
                    try:
                        app_data = run_job_application(jd_input)
                        results = app_data.get("results", {})
                        usage = app_data.get("usage", {})
                        
                        if results:
                             st.success("Assets Generated!")
                             
                             col_dm, col_cov = st.columns(2)
                             
                             with col_dm:
                                 st.subheader("Cold DM (LinkedIn)")
                                 st.info(results.get("cold_dm", "No DM generated."))
                                 st.button("Copy DM", disabled=True, help="Streamlit copy coming soon")

                             with col_cov:
                                 st.subheader("Cover Letter / Email Pitch")
                                 st.text_area("Email Content", value=results.get("cover_letter", ""), height=400)
                        else:
                            st.error("Failed to generate assets.")
                            
                    except Exception as e:
                        st.error(f"Error: {e}")

# TAB 3: History
with tab3:
    st.header("Outreach History")
    if st.button("Refresh History"):
        st.rerun()
        
    st.subheader("Accumulated Usage")
    with db_session() as db:
        usage_logs = db.query(UsageLog).all()
        history = db.query(RecruiterOutreach).order_by(RecruiterOutreach.created_at.desc()).all()

    if usage_logs:
        total_tokens = sum(log.total_tokens for log in usage_logs)
        st.metric("Total Tokens Used (All Time)", total_tokens)
    else:
        st.info("No usage logs yet.")

    st.markdown("---")

    if history:
        data = [r.to_dict() | {"created_at": r.created_at, "company_name": r.company_name, "job_role": r.job_role} for r in history]
        df = pd.DataFrame(data)
        st.dataframe(df.drop(columns=["draft_message", "reason_for_ranking"]), use_container_width=True)
        
        selected_id = st.selectbox("Select a Record to View Details", options=range(len(data)), format_func=lambda x: f"{data[x]['company_name']} - {data[x]['recruiter_name']}")
        if selected_id is not None:
             record = data[selected_id]
             st.markdown(f"### {record['recruiter_name']} at {record['company_name']}")
             st.markdown(f"**Role:** {record['job_role']}")
             st.markdown(f"**LinkedIn:** {record['linkedin_url']}")
             st.info(f"**Reason:** {record['reason_for_ranking']}")
             st.success(f"**Draft Message:**\n\n{record['draft_message']}")
    else:
        st.info("No history found.")

# TAB 4: Settings
with tab4:
    st.header("Settings")
    st.markdown("### API Keys")
    openai_key = st.text_input("OpenAI API Key", type="password", placeholder="sk-...", key="openai_key")
    tavily_key = st.text_input("Tavily API Key", type="password", placeholder="sk-...", key="tavily_key")
    
    if st.button("Save API Keys"):
        if openai_key:
            os.environ["OPENAI_API_KEY"] = openai_key
        if tavily_key:
            os.environ["TAVILY_API_KEY"] = tavily_key
        st.success("API keys updated for this Streamlit session.")

    st.markdown("---")
    st.markdown("### Database Settings")
    database_url = st.text_input("Database URL", placeholder="sqlite:///recruiter_outreach.db", key="database_url")
    
    if st.button("Save Database Settings"):
        if database_url:
            os.environ["DATABASE_URL"] = database_url
            st.info("Restart the app for DATABASE_URL changes to rebuild the SQLAlchemy engine.")


# TAB: Apply (prepares a pack per job; never submits)
APPLY_CSS = """<style>
.stButton > button, .stDownloadButton > button { transition: transform 130ms ease, box-shadow 130ms ease; }
.stButton > button:hover, .stDownloadButton > button:hover { transform: translateY(-1px); box-shadow: 0 3px 10px rgba(0,0,0,.15); }
.stButton > button:active, .stDownloadButton > button:active { transform: scale(0.97); box-shadow: none; }
.ap-card { padding: .55rem .8rem; margin: .35rem 0; border: 1px solid rgba(128,128,128,.25); border-radius: .6rem; animation: ap-in 200ms ease-out both; }
.ap-pill { display: inline-block; padding: .1rem .6rem; margin-right: .6rem; border-radius: 999px; font-size: .8rem; font-weight: 600; color: #fff; }
@keyframes ap-in { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
@media (prefers-reduced-motion: reduce) {
  .stButton > button, .stDownloadButton > button { transition: none; }
  .stButton > button:hover, .stButton > button:active, .stDownloadButton > button:hover, .stDownloadButton > button:active { transform: none; }
  .ap-card { animation: none; }
}
</style>"""
APPLY_COLORS = {"Ready": "#2e9e5b", "Needs you": "#d98e04", "Not a fit": "#7a7f87", "Closed": "#d64545"}


def _apply_run(master_file, config_file, mode, out_dir, url, pasted, company, role, csv_file, force):
    """Run the pipeline; fills st.session_state['apply_results'] (and 'apply_csv')."""
    from apply import pipeline
    from apply.cli import _save
    from apply.config import load_config
    from apply.jobs import Job, read_csv
    from apply.master import parse_master

    rows, csv_path, csv_bytes = [], None, None

    def record(job, result):
        if result is None:
            return
        try:
            _save(job, result)
        except Exception as e:
            st.warning(f"Not saved to history: {e}")
        rows.append({"Company": job.company, "Role": job.role, "Status": result.status, "Note": result.note,
                     "Folder": result.out_path, "resume": result.resume_path, "cover": result.cover_path})
        st.toast(f"{result.status}: {job.company} - {job.role}")

    with st.status("Preparing ...", expanded=True) as status:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                master = parse_master(master_file.getvalue().decode("utf-8"))
                cfg_path = None
                if config_file:
                    cfg_path = os.path.join(tmp, "config.json")
                    with open(cfg_path, "wb") as f:
                        f.write(config_file.getvalue())
                config = load_config(cfg_path)
                if mode == "One job":
                    job = Job(company=company, role=role, text=pasted) if pasted.strip() else Job.from_url(url.strip(), company, role)
                    status.write(f"Job: {job.company} - {job.role or 'role'}")
                    result = pipeline.run_job(job, master, config, out_dir=out_dir, on_step=lambda label: status.write(label))
                    record(job, result)
                else:
                    csv_path = os.path.join(tmp, "tracker.csv")
                    with open(csv_path, "wb") as f:
                        f.write(csv_file.getvalue())
                    total = max(len(read_csv(csv_path)[1]), 1)
                    bar, seen = st.progress(0.0), [0]

                    def on_result(job, result):
                        seen[0] += 1
                        bar.progress(min(seen[0] / total, 1.0), text=f"{seen[0]} of {total}: {job.company} - {job.role}")
                        status.write(f"{job.company} - {job.role}: {result.status if result else 'skipped'}")
                        record(job, result)

                    pipeline.run_batch(csv_path, master, config, out_dir=out_dir, force=force, on_result=on_result)
                    bar.progress(1.0)
                    with open(csv_path, "rb") as f:
                        csv_bytes = f.read()
        except Exception as e:
            status.update(label=f"Failed: {e}", state="error")
            st.error(f"Could not prepare the pack: {e}")
            return
        status.update(label=f"Done: {len(rows)} job(s) prepared", state="complete")
    st.session_state["apply_results"] = rows
    if csv_bytes is not None:
        st.session_state["apply_csv"] = csv_bytes
    ready = sum(r["Status"] == "Ready" for r in rows)
    st.toast(f"{ready} of {len(rows)} ready")


with tab_apply:
    st.markdown(APPLY_CSS, unsafe_allow_html=True)
    st.header("Apply")
    st.caption("Prepares a resume, cover letter and answers per job. It never submits an application.")
    master_file = st.file_uploader("Master resume (HTML)", type="html", key="apply_master")
    mode = st.radio("Run", ["One job", "Tracker CSV"], horizontal=True, key="apply_mode")
    url = pasted = company = role = ""
    csv_file, force = None, False
    if mode == "One job":
        url = st.text_input("Job URL", key="apply_url")
        pasted = st.text_area("...or paste the posting", height=150, key="apply_text")
        c1, c2 = st.columns(2)
        company = c1.text_input("Company (optional)", key="apply_company")
        role = c2.text_input("Role (optional)", key="apply_role")
    else:
        csv_file = st.file_uploader("Tracker CSV", type="csv", key="apply_csv_file")
        force = st.checkbox("Redo finished rows", key="apply_force")
    config_file = st.file_uploader("Config JSON (optional)", type="json", key="apply_config")
    out_dir = st.text_input("Output folder", value="out", key="apply_out")

    if st.button("Prepare application pack", type="primary", key="apply_run"):
        if master_file is None:
            st.error("Upload the master resume (HTML).")
        elif mode == "One job" and not (url.strip() or pasted.strip()):
            st.error("Give a job URL or paste the posting.")
        elif mode == "Tracker CSV" and csv_file is None:
            st.error("Upload the tracker CSV.")
        else:
            st.session_state.pop("apply_results", None)
            st.session_state.pop("apply_csv", None)
            _apply_run(master_file, config_file, mode, out_dir.strip() or "out", url, pasted, company, role, csv_file, force)

    results = st.session_state.get("apply_results")
    if results:
        st.dataframe(pd.DataFrame(results)[["Company", "Role", "Status", "Note", "Folder"]], use_container_width=True)
        if st.session_state.get("apply_csv"):
            st.download_button("Download updated CSV", st.session_state["apply_csv"], "tracker.csv", "text/csv", key="apply_dl_csv")
        for i, r in enumerate(results):
            color = APPLY_COLORS.get(r["Status"], "#7a7f87")
            st.markdown(
                f'<div class="ap-card"><span class="ap-pill" style="background:{color}">{html.escape(r["Status"])}</span>'
                f'<b>{html.escape(r["Company"])} - {html.escape(r["Role"])}</b> {html.escape(r["Note"])}</div>',
                unsafe_allow_html=True,
            )
            if r["Status"] == "Ready":
                d1, d2 = st.columns(2)
                for col, label, path, mime in ((d1, "resume.pdf", r["resume"], "application/pdf"), (d2, "cover-letter.md", r["cover"], "text/markdown")):
                    if path and os.path.isfile(path):
                        with open(path, "rb") as f:
                            col.download_button(f"Download {label}", f.read(), label, mime, key=f"apply_dl_{label}_{i}")
            # the report matters most when the job is NOT ready: it names the rule or check that stopped it
            report = os.path.join(r["Folder"], "report.md") if r["Folder"] else ""
            if os.path.isfile(report):
                with st.expander("Why: report.md", expanded=r["Status"] == "Needs you"):
                    with open(report, encoding="utf-8") as f:
                        st.markdown(f.read())
