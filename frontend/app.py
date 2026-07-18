import os
from typing import Any

import streamlit as st

from frontend.api_client import ApiClientError, RagApiClient
from frontend.rendering import admin_url, citation_heading, citation_metadata, document_summary


API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")
ADMIN_BASE_URL = os.getenv("ADMIN_BASE_URL", API_BASE_URL).rstrip("/")
API_TIMEOUT_SECONDS = float(os.getenv("API_TIMEOUT_SECONDS", "15"))

EXAMPLE_QUESTIONS = [
    "Which version of the retail lending policy is currently effective?",
    "Are there conflicts between customer data retention requirements?",
    "What does the AML procedure require for high-risk alerts?",
]


st.set_page_config(
    page_title="SHB Knowledge Assistant",
    page_icon="🏦",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp { background: #f6f8fb; }
    [data-testid="stChatMessage"] {
        background: white;
        border: 1px solid #e5eaf2;
        border-radius: 14px;
        padding: 0.35rem 0.8rem;
        box-shadow: 0 2px 8px rgba(15, 42, 75, 0.04);
    }
    [data-testid="stSidebar"] { background: #0f2a4b; }
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3,
    [data-testid="stSidebar"] p,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] [data-testid="stMetricLabel"],
    [data-testid="stSidebar"] [data-testid="stMetricValue"] { color: #f7f9fc; }
    [data-testid="stSidebar"] .stButton button,
    [data-testid="stSidebar"] a[data-testid^="stBaseLinkButton"] {
        color: #0f2a4b !important;
        background: white;
        border: 1px solid #d7e0eb;
    }
    [data-testid="stSidebar"] .stButton button *,
    [data-testid="stSidebar"] a[data-testid^="stBaseLinkButton"] * {
        color: inherit !important;
    }
    [data-testid="stSidebar"] .stButton button:hover,
    [data-testid="stSidebar"] a[data-testid^="stBaseLinkButton"]:hover {
        color: #ffffff !important;
        background: #d61f2c;
        border-color: #d61f2c;
    }
    [data-testid="stSidebar"] .stButton button:focus-visible,
    [data-testid="stSidebar"] a[data-testid^="stBaseLinkButton"]:focus-visible {
        outline: 3px solid #f2c94c;
        outline-offset: 2px;
    }
    [data-testid="stSidebar"] .stButton button:disabled {
        color: #64748b !important;
        background: #e9eef5;
    }
    .demo-banner {
        border: 1px solid #f2c94c;
        background: #fff9df;
        color: #5f4b00;
        border-radius: 10px;
        padding: 0.75rem 1rem;
        margin-bottom: 1.2rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_api_client(base_url: str, timeout_seconds: float) -> RagApiClient:
    return RagApiClient(base_url, timeout_seconds=timeout_seconds)


def render_citations(citations: list[dict[str, Any]]) -> None:
    if not citations:
        st.caption("No citations were returned.")
        return
    st.markdown("**Sources**")
    for position, citation in enumerate(citations, start=1):
        with st.expander(citation_heading(citation, position)):
            st.caption(citation_metadata(citation))
            st.markdown(f"> {citation.get('excerpt', 'No excerpt available.')} ")


def render_warnings(warnings: list[dict[str, Any]]) -> None:
    for warning in warnings:
        message = f"**{warning.get('title', 'Notice')}** — {warning.get('message', '')}"
        if warning.get("severity") == "critical":
            st.error(message)
        elif warning.get("severity") == "warning":
            st.warning(message)
        else:
            st.info(message)


def render_assistant_payload(payload: dict[str, Any]) -> None:
    st.markdown(payload["answer"])
    render_warnings(payload.get("warnings", []))
    render_citations(payload.get("citations", []))
    if payload.get("mock"):
        st.caption("Deterministic mock response · No LLM or retrieval pipeline was used")


client = get_api_client(API_BASE_URL, API_TIMEOUT_SECONDS)

if "messages" not in st.session_state:
    st.session_state.messages = []
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = None

with st.sidebar:
    st.markdown("## Knowledge service")
    st.caption("INTERFACE PROTOTYPE · DEMO MODE")
    try:
        health = client.health()
        documents = client.list_documents()
        indexed_count, pending_count = document_summary(documents)
        st.success("API connected")
        col1, col2 = st.columns(2)
        col1.metric("Demo docs", indexed_count)
        col2.metric("Pending", pending_count)
        st.caption(f"API version {health.get('version', 'unknown')}")
    except ApiClientError as exc:
        st.error("API unavailable")
        st.caption(exc.message)

    st.divider()
    if st.button("Clear conversation", use_container_width=True):
        st.session_state.messages = []
        st.session_state.conversation_id = None
        st.rerun()

    st.link_button(
        "Open Document Admin",
        admin_url(ADMIN_BASE_URL),
        use_container_width=True,
    )
    st.caption("Manage persistent local documents and compliance metadata.")

st.title("SHB Knowledge Assistant")
st.markdown("Ask questions across banking policies, procedures, and regulatory documents.")
st.markdown(
    '<div class="demo-banner"><strong>Fictional demo data.</strong> Answers are deterministic '
    "interface examples and must not be used for compliance or legal decisions.</div>",
    unsafe_allow_html=True,
)

selected_prompt: str | None = None
if not st.session_state.messages:
    st.subheader("Try an example")
    columns = st.columns(len(EXAMPLE_QUESTIONS))
    for column, example in zip(columns, EXAMPLE_QUESTIONS, strict=True):
        if column.button(example, use_container_width=True):
            selected_prompt = example

for message in st.session_state.messages:
    avatar = "👤" if message["role"] == "user" else "🏦"
    with st.chat_message(message["role"], avatar=avatar):
        if message["role"] == "assistant":
            render_assistant_payload(message["payload"])
        else:
            st.markdown(message["content"])

prompt = st.chat_input("Ask about a banking policy or regulation…") or selected_prompt
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user", avatar="👤"):
        st.markdown(prompt)

    with st.chat_message("assistant", avatar="🏦"):
        with st.spinner("Checking document versions and clauses…"):
            try:
                response = client.chat(prompt, st.session_state.conversation_id)
                st.session_state.conversation_id = response["conversation_id"]
                render_assistant_payload(response)
                st.session_state.messages.append({"role": "assistant", "payload": response})
            except ApiClientError as exc:
                st.error(exc.message)
                if exc.retryable:
                    st.caption("You can retry once the FastAPI service is available.")
