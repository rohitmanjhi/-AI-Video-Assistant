from starlette.staticfiles import StaticFiles

# Guard StaticFiles so it ignores non-HTTP ASGI scopes (e.g. websockets)
_orig_static_call = StaticFiles.__call__

async def _safe_static_call(self, scope, receive, send):
    if scope.get("type") != "http":
        return
    return await _orig_static_call(self, scope, receive, send)

StaticFiles.__call__ = _safe_static_call

import streamlit as st
import time
from dotenv import load_dotenv
load_dotenv()
from utils.audio_processor import process_input
from core.transcriber import transcribe_all
from core.summarizer import summarize, generate_title
from core.extractor import extract_action_items, extract_key_decisions, extract_questions
from core.rag_engine import build_rag_chain, ask_question
import os
import uuid
import sys
from utils import logger as app_logger


# Initialize logging
app_logger.setup_logging()

# Global exception hook — logs uncaught exceptions
def _excepthook(exc_type, exc, tb):
    try:
        app_logger.log_exception(exc, context="Uncaught exception")
    except Exception:
        pass

sys.excepthook = _excepthook


st.set_page_config(page_title="AI Video Assistant", page_icon="🎬", layout="wide")

_CSS = """
/* Minimal modern layout */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;600;700&family=JetBrains+Mono:wght@300;400&display=swap');
:root{--bg:#0b1020;--card:#0f1724;--muted:#9aa3bf;--accent:#6d28d9;--glass:rgba(255,255,255,0.03);--success:#10b981}
html,body,[class*='css']{background:var(--bg)!important;color:#e6eef8;font-family:Inter,system-ui,Segoe UI,Roboto,Helvetica,Arial,sans-serif}
.logo {display:flex;align-items:center;gap:12px}
.logo .mark {width:48px;height:48px;border-radius:10px;background:linear-gradient(135deg,var(--accent),#0ea5a4);display:flex;align-items:center;justify-content:center;font-weight:700}
.topbar{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:18px}
.card{background:var(--card);border-radius:12px;padding:18px;border:1px solid rgba(255,255,255,0.03)}
.muted{color:var(--muted);font-size:.9rem}
.small{font-size:.85rem;color:var(--muted)}
.pill{background:var(--glass);padding:6px 10px;border-radius:999px;font-weight:600;color:var(--muted)}
.steps{display:flex;gap:8px;align-items:center}
.step{padding:6px 10px;border-radius:8px;background:rgba(255,255,255,0.02);font-weight:600}
"""

st.markdown(f"<style>{_CSS}</style>", unsafe_allow_html=True)


# --- Header ---
with st.container():
    col1, col2 = st.columns([3,1])
    with col1:
        st.markdown('<div class="logo"><div class="mark">AV</div><div><div style="font-weight:700;font-size:20px">AI Video Assistant</div><div class="muted">From recording to decisions — instantly.</div></div></div>', unsafe_allow_html=True)
    with col2:
        st.markdown('<div style="text-align:right"><div class="pill">Live</div><div class="small muted">Status: Ready</div></div>', unsafe_allow_html=True)


# --- Layout: Left controls, Right canvas ---
left_col, right_col = st.columns([1,2], gap='large')

with left_col:
    st.markdown('<div class="card">', unsafe_allow_html=True)
    st.markdown('<div style="font-weight:700;margin-bottom:8px">Input</div>', unsafe_allow_html=True)

    # URL input is stored in session_state so example buttons can set it
    source = st.session_state.get('source_input', '')
    st.text_input("YouTube URL or local file path", key='source_input', value=source, placeholder="https://youtube.com/watch?v=... or /path/to/file.mp4")
    uploaded_file = st.file_uploader("Or upload audio/video", type=["mp4","m4a","mp3","wav","mov"]) 

    if uploaded_file is not None:
        UPLOAD_DIR = os.path.join(os.getcwd(), "downloades")
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        unique_name = f"uploaded_{uuid.uuid4().hex}_{uploaded_file.name}"
        upload_path = os.path.join(UPLOAD_DIR, unique_name)
        with open(upload_path, "wb") as f:
            f.write(uploaded_file.getbuffer())
        st.success("File uploaded")
        st.session_state['uploaded_file_path'] = upload_path
        st.session_state['source_input'] = upload_path
        source = upload_path

    st.markdown('---')
    st.selectbox("Language", ["english","hinglish"], index=0, key='ui_language')
    # Helpful one-click examples
    st.markdown('<div class="muted" style="margin-top:8px">Try an example:</div>', unsafe_allow_html=True)
    examples = [
        ("English Lecture", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        ("Product Demo", "https://www.youtube.com/watch?v=3JZ_D3ELwOQ"),
        ("Short Interview", "https://www.youtube.com/watch?v=2Vv-BfVoq4g"),
    ]
    ex_cols = st.columns(len(examples))
    for (label, url), c in zip(examples, ex_cols):
        if c.button(label):
            st.session_state['source_input'] = url
            st.experimental_rerun()

    if st.button("Clear input"):
        st.session_state['source_input'] = ""
        st.experimental_rerun()
    st.markdown('<div style="margin-top:6px"/>', unsafe_allow_html=True)

    run_btn = st.button("Analyze — Start Pipeline", key='start_analysis')
    st.markdown('</div>', unsafe_allow_html=True)

    st.markdown('<div style="height:12px"/>', unsafe_allow_html=True)
    st.markdown('<div class="card"><div style="font-weight:700;margin-bottom:8px">Recent</div><div class="muted">No runs yet. Upload or paste a URL to begin.</div></div>', unsafe_allow_html=True)

    # Logs quick access
    st.markdown('<div style="height:8px"></div>', unsafe_allow_html=True)
    if st.button("Show Recent Logs"):
        logs = app_logger.read_recent_logs()
        st.code(logs or "(no logs yet)")

with right_col:
    st.markdown('<div class="card">', unsafe_allow_html=True)
    st.markdown('<div style="display:flex;justify-content:space-between;align-items:center"><div style="font-weight:700">Pipeline</div><div class="small muted">Progress & outputs</div></div>', unsafe_allow_html=True)
    st.markdown('<div style="height:12px"></div>', unsafe_allow_html=True)

    progress_placeholder = st.empty()
    progress_bar = st.empty()
    result_placeholder = st.empty()
    st.markdown('</div>', unsafe_allow_html=True)


def _run_pipeline(source, language):
    try:
        progress_bar.progress(0)
        progress_placeholder.info("Starting: preparing audio")
        chunks = process_input(source)
        progress_bar.progress(20)

        progress_placeholder.info("Transcribing audio — this may take a few minutes")
        transcript = transcribe_all(chunks, language)
        progress_bar.progress(60)

        progress_placeholder.info("Summarizing & extracting insights")
        title = generate_title(transcript)
        summary = summarize(transcript)
        action_items = extract_action_items(transcript)
        decisions = extract_key_decisions(transcript)
        questions = extract_questions(transcript)
        progress_bar.progress(85)

        progress_placeholder.info("Building RAG context")
        rag_chain = build_rag_chain(transcript)
        progress_bar.progress(100)

        progress_placeholder.success("Done")

        return {
            'title': title,
            'transcript': transcript,
            'summary': summary,
            'action_items': action_items,
            'decisions': decisions,
            'questions': questions,
            'rag_chain': rag_chain,
        }

    except Exception as e:
        app_logger.log_exception(e, context='UI pipeline')
        raise


if run_btn:
    if not source or not source.strip():
        st.warning("Enter a URL or upload a file first.")
    else:
        with st.spinner("Processing…"):
            try:
                result = _run_pipeline(source, st.session_state.ui_language)
            except Exception as exc:
                st.error(f"Pipeline error: {exc}")
                raise

        # Render results in structured, user-friendly layout
        title = result.get('title') or 'Analysis Result'
        summary = result.get('summary') or ''
        transcript = result.get('transcript') or ''
        action_items = result.get('action_items') or []
        decisions = result.get('decisions') or []
        questions = result.get('questions') or []

        # Main card
        result_placeholder.markdown('<div class="card">', unsafe_allow_html=True)
        result_placeholder.markdown(f"<h2 style='margin:0'>{title}</h2>", unsafe_allow_html=True)
        result_placeholder.markdown('<div class="muted">Summary</div>', unsafe_allow_html=True)
        result_placeholder.markdown(f"<div style='margin-top:10px'>{summary}</div>", unsafe_allow_html=True)

        # Action items / decisions / questions in columns
        cols = result_placeholder.columns(3)
        with cols[0]:
            result_placeholder.markdown('<div class="small muted">Action Items</div>', unsafe_allow_html=True)
            if action_items:
                for ai in action_items:
                    st.markdown(f"- {ai}")
            else:
                st.markdown('<div class="muted">No action items found.</div>', unsafe_allow_html=True)
        with cols[1]:
            result_placeholder.markdown('<div class="small muted">Decisions</div>', unsafe_allow_html=True)
            if decisions:
                for d in decisions:
                    st.markdown(f"- {d}")
            else:
                st.markdown('<div class="muted">No key decisions found.</div>', unsafe_allow_html=True)
        with cols[2]:
            result_placeholder.markdown('<div class="small muted">Questions</div>', unsafe_allow_html=True)
            if questions:
                for qn in questions:
                    st.markdown(f"- {qn}")
            else:
                st.markdown('<div class="muted">No questions extracted.</div>', unsafe_allow_html=True)

        # Transcript in an expander so UI stays tidy but transcript remains accessible
        with result_placeholder.expander("Full transcript (expand to view)", expanded=False):
            st.text_area("Transcript", value=transcript, height=400)

        result_placeholder.markdown('</div>', unsafe_allow_html=True)

        # Download and logs
        st.download_button("Download Summary", summary, file_name=f"{title}_summary.txt")
        st.download_button("Download Transcript", transcript, file_name=f"{title}_transcript.txt")
        if st.button("Download Logs"):
            log_text = app_logger.read_recent_logs(limit_bytes=100000)
            st.download_button("Save logs", log_text or "", file_name="app_logs.txt")

        # Chat panel
        st.markdown('<div style="height:12px"></div>', unsafe_allow_html=True)
        st.markdown('<div class="card"><div style="font-weight:700">Chat with your meeting</div>', unsafe_allow_html=True)
        q = st.text_input("Ask a question about this meeting", key='chat_q')
        if st.button("Ask") and q.strip():
            with st.spinner('Thinking…'):
                ans = ask_question(result['rag_chain'], q.strip())
            st.markdown(f"**Answer:** {ans}")
        st.markdown('</div>', unsafe_allow_html=True)
