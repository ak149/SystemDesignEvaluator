"""
System Design Evaluator — Streamlit Chat UI (Phase 2)

A conversational system design interviewer powered by Gemini 2.5 Flash.
The agent reads your Excalidraw diagram, asks probing questions, and
evaluates your design — all through natural conversation.
"""

import streamlit as st
from agents.interviewer import create_chat, chat_turn
from memory.session_store import (
    create_conversation, save_message, get_conversation_messages,
    get_recent_conversations, update_conversation_title
)


# --- Page Config ---
st.set_page_config(
    page_title="System Design Evaluator",
    page_icon="🏗️",
    layout="wide"
)

st.title("🏗️ System Design Interviewer")
st.caption("Your AI system design interview partner · Powered by Gemini 2.5 Flash")

# --- Session State Init ---
if "pending_prompt" not in st.session_state:
    st.session_state.pending_prompt = None
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = None
if "messages" not in st.session_state:
    st.session_state.messages = []
if "history" not in st.session_state:
    st.session_state.history = []
if "client" not in st.session_state:
    st.session_state.client = None
    st.session_state.config = None

# --- Sidebar ---
with st.sidebar:
    st.markdown("### ⚡ Quick Actions")
    quick_prompts = [
        ("📐 Evaluate HLD", "Evaluate my HLD diagram"),
        ("🔧 Evaluate LLD", "Evaluate my LLD diagram"),
        ("🎯 Practice Interview", "Let's do a practice interview"),
        ("📊 My Weaknesses", "What are my weak areas?"),
        ("📚 Problem List", "What problems do you have?"),
    ]
    for label, prompt_text in quick_prompts:
        if st.button(label, key=f"qp_{label}", use_container_width=True):
            st.session_state.pending_prompt = prompt_text

    st.divider()

    # Past conversations
    st.markdown("### 💬 Past Sessions")
    past_convos = get_recent_conversations(limit=10)
    if past_convos:
        for conv in past_convos:
            label = f"{conv['title']}"
            if st.button(label, key=f"conv_{conv['id']}", use_container_width=True):
                # Load this conversation
                st.session_state.conversation_id = conv["id"]
                st.session_state.messages = get_conversation_messages(conv["id"])
                st.session_state.history = []  # Gemini history resets (stateless reload)
                st.session_state.client = None
                st.rerun()
    else:
        st.caption("No past sessions yet.")

    st.divider()
    st.markdown("### ⚙️ Prerequisites")
    st.markdown(
        "1. Chrome with `--remote-debugging-port=9222`\n"
        "2. excalidraw.com open with your diagram\n"
        "3. `GEMINI_API_KEY` set in `.env`"
    )
    st.divider()
    if st.button("➕ New Session", use_container_width=True):
        st.session_state.conversation_id = None
        st.session_state.messages = []
        st.session_state.history = []
        st.session_state.client = None
        st.rerun()

# Initialize Gemini client
if st.session_state.client is None:
    client, config = create_chat()
    st.session_state.client = client
    st.session_state.config = config

# Welcome message for new conversations
if not st.session_state.messages:
    welcome = (
        "Hey! I'm your system design interview partner. 👋\n\n"
        "I can **review your Excalidraw diagram**, run a **practice interview**, "
        "or just **discuss system design** with you.\n\n"
        "Make sure Chrome is running with DevTools and excalidraw.com is open. "
        "What would you like to work on?"
    )
    st.session_state.messages.append({"role": "assistant", "content": welcome})

# --- Render Chat History ---
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# --- Resolve Prompt ---
# Always render chat_input so it never disappears
user_input = st.chat_input("Say something...")

prompt = None
if st.session_state.pending_prompt:
    prompt = st.session_state.pending_prompt
    st.session_state.pending_prompt = None
elif user_input:
    prompt = user_input

# --- Process ---
if prompt:
    # Create conversation on first user message
    if st.session_state.conversation_id is None:
        # Use first ~50 chars of the prompt as the title
        title = prompt[:50] + ("..." if len(prompt) > 50 else "")
        st.session_state.conversation_id = create_conversation(title)

    conv_id = st.session_state.conversation_id

    # Save & show user message
    save_message(conv_id, "user", prompt)
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # Get agent response
    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                response_text, updated_history, eval_reports = chat_turn(
                    st.session_state.client,
                    st.session_state.config,
                    st.session_state.history,
                    prompt
                )
                st.session_state.history = updated_history
            except Exception as e:
                response_text = f"❌ Error: {str(e)}"
                eval_reports = []

        # Render agent's conversational response
        st.markdown(response_text)

        # Render evaluation reports directly (bypasses Gemini's formatting)
        content = response_text
        for report in eval_reports:
            st.divider()
            st.markdown(report)
            content += "\n\n---\n\n" + report

        # Save & store assistant message
        save_message(conv_id, "assistant", content)
        st.session_state.messages.append({"role": "assistant", "content": content})
