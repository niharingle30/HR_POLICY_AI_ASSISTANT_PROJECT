
"""23 · app.py — Streamlit chat UI with secure pipeline.

Features:
- Conversation history
- Independent conversation threads
- Input and output guardrails
- Persistent guardrail warnings in UI history
- Semantic cache integration
- Suggested questions
- Feedback buttons

Run with: streamlit run app.py
"""

import uuid
import logging
import streamlit as st

from hr_assistant import config
from hr_assistant.logging_config import configure_logging
from hr_assistant.pipeline import (
    INPUT_BLOCKED_MESSAGE,
    OUTPUT_BLOCKED_MESSAGE,
    ask,
    build_hr_assistant,
)
from hr_assistant.tracing import check_langsmith_tracing


# --------------------------------------------------
# Page Configuration
# --------------------------------------------------

st.set_page_config(
    page_title="HR Policy Assistant",
    page_icon="🤖",
    layout="wide"
)

configure_logging()
check_langsmith_tracing()

logger = logging.getLogger(__name__)


# --------------------------------------------------
# Guardrail Messages
# --------------------------------------------------

BLOCKED_MESSAGES = (
    INPUT_BLOCKED_MESSAGE,
    OUTPUT_BLOCKED_MESSAGE
)


# --------------------------------------------------
# Initialize Agent and Cache
# --------------------------------------------------

@st.cache_resource(
    show_spinner="Setting up the HR assistant..."
)
def get_agent():
    return build_hr_assistant()


agent, cache = get_agent()


# --------------------------------------------------
# Session Initialization
# --------------------------------------------------

if "conversations" not in st.session_state:
    st.session_state.conversations = {}


def new_conversation():
    # Generate a fresh thread without adding empty history
    st.session_state.thread_id = str(uuid.uuid4())


if "thread_id" not in st.session_state:
    new_conversation()


# --------------------------------------------------
# Sidebar
# --------------------------------------------------

with st.sidebar:

    st.title("🏢 HR Workspace")

    if st.button(
        "➕ New Conversation",
        use_container_width=True
    ):
        new_conversation()
        st.rerun()

    st.divider()

    st.subheader("💬 Conversation History")

    if not st.session_state.conversations:
        st.caption("No conversations yet.")

    for thread_id, conversation in reversed(
        list(st.session_state.conversations.items())
    ):

        col1, col2 = st.columns([5, 1])

        with col1:

            if st.button(
                conversation["title"],
                key=f"chat_{thread_id}",
                use_container_width=True,
                type=(
                    "primary"
                    if thread_id == st.session_state.thread_id
                    else "secondary"
                )
            ):
                st.session_state.thread_id = thread_id
                st.rerun()

        with col2:

            if st.button(
                "🗑️",
                key=f"delete_{thread_id}",
                help="Delete conversation"
            ):

                del st.session_state.conversations[thread_id]

                if thread_id == st.session_state.thread_id:
                    new_conversation()

                st.rerun()

    st.divider()

    st.subheader("Assistant Status")
    st.success("Assistant initialized")

    st.subheader("🛡️ Security")

    st.info(
        f"Guardrail Provider: {config.GUARDRAIL_PROVIDER}"
    )

    st.subheader("Knowledge Base")
    st.info("Company HR Policies")

    st.metric(
        "Total Conversations",
        len(st.session_state.conversations)
    )

    st.divider()

    st.caption("Powered by LangChain & Qdrant")


# --------------------------------------------------
# Get Active Conversation
# --------------------------------------------------

current_chat = st.session_state.conversations.get(
    st.session_state.thread_id
)

messages = current_chat["messages"] if current_chat else []


# --------------------------------------------------
# Main UI
# --------------------------------------------------

st.title("🤖 HR Policy Assistant")

st.caption(
    "Your intelligent workplace companion — "
    "Leave, WFH, Notice Period and more."
)

st.divider()

selected_question = None


# --------------------------------------------------
# Suggested Questions
# --------------------------------------------------

if not messages:

    st.subheader("How can I help you today?")

    suggestions = {

        "📅 Annual Leave":
            "How many paid annual leave days do I get?",

        "🏠 Work From Home":
            "Can I work from home every day?",

        "⏳ Notice Period":
            "What is the notice period during probation?",

        "👶 Maternity Leave":
            "How many weeks of maternity leave "
            "am I entitled to?",

        "💰 Reimbursement":
            "What is the company reimbursement policy?",

        "📋 Exit Process":
            "What is the employee exit process?"
    }

    columns = st.columns(2)

    for index, (label, question_text) in enumerate(
        suggestions.items()
    ):

        with columns[index % 2]:

            if st.button(
                label,
                key=f"suggestion_{index}",
                use_container_width=True
            ):
                selected_question = question_text


# --------------------------------------------------
# Display Conversation History
# --------------------------------------------------

for index, message in enumerate(messages):

    with st.chat_message(message["role"]):

        # Display both input and output guardrail warnings
        if (
            message["role"] == "assistant"
            and message["content"] in BLOCKED_MESSAGES
        ):
            st.warning(message["content"])

        else:
            st.markdown(message["content"])

        # Feedback only for normal assistant responses
        if (
            message["role"] == "assistant"
            and message["content"] not in BLOCKED_MESSAGES
        ):

            st.feedback(
                "thumbs",
                key=(
                    f"feedback_"
                    f"{st.session_state.thread_id}_{index}"
                )
            )


# --------------------------------------------------
# Chat Input
# --------------------------------------------------

user_input = st.chat_input(
    "Ask anything about HR policies..."
)

question = user_input or selected_question


# --------------------------------------------------
# Process User Question
# --------------------------------------------------

if question:

    thread_id = st.session_state.thread_id

    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):

        try:

            with st.spinner("Searching HR policies..."):

                # Execute the secure, cached RAG pipeline
                answer = ask(
                    agent,
                    cache,
                    question,
                    thread_id=thread_id
                )

            # Display guardrail warnings
            if answer in BLOCKED_MESSAGES:
                st.warning(answer)

            else:
                st.markdown(answer)

            # ------------------------------------------
            # Create Conversation
            # ------------------------------------------

            # Create conversation after receiving a response,
            # including input/output guardrail warnings.

            if thread_id not in st.session_state.conversations:

                if answer == INPUT_BLOCKED_MESSAGE:

                    title = "Blocked request"

                else:

                    title = (
                        question[:35] + "..."
                        if len(question) > 35
                        else question
                    )

                st.session_state.conversations[thread_id] = {
                    "title": title,
                    "messages": []
                }

            messages = st.session_state.conversations[
                thread_id
            ]["messages"]

            # ------------------------------------------
            # Store User Message in UI History
            # ------------------------------------------

            # Do not retain raw blocked input in UI history.
            # Store a safe placeholder instead.

            display_question = (
                "[Blocked request]"
                if answer == INPUT_BLOCKED_MESSAGE
                else question
            )

            messages.append({
                "role": "user",
                "content": display_question
            })

            # ------------------------------------------
            # Store Assistant Response in UI History
            # ------------------------------------------

            # Store all response types:
            # - Normal response
            # - Semantic cache response
            # - Input-blocked warning
            # - Output-blocked warning

            messages.append({
                "role": "assistant",
                "content": answer
            })

            st.rerun()

        except Exception:

            logger.exception("Failed to generate response")

            st.error(
                "Unable to generate a response. "
                "Please try again shortly."
            )
