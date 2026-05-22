"""
Returns & Refunds Assistant — Streamlit Chat UI

Authentication: Cognito USER_PASSWORD_AUTH with NEW_PASSWORD_REQUIRED challenge handling.
Agent invocation: AgentCore Runtime InvokeAgentRuntime (streaming).

Ref: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-invoke-agent.html
"""

import hashlib
import hmac
import base64
import json
import uuid
from typing import Generator

import boto3
import streamlit as st
from botocore.exceptions import ClientError

# ---------------------------------------------------------------------------
# Configuration — read from project config files
# ---------------------------------------------------------------------------

# Cognito config written by the workshop setup step
with open("../cognito_config.json") as f:
    _COGNITO = json.load(f)

USER_POOL_ID: str = _COGNITO["user_pool_id"]
CLIENT_ID: str = _COGNITO["ui_client_id"]
CLIENT_SECRET: str = _COGNITO["ui_client_secret"]

# Runtime ARN from the AgentCore CLI deployed state
RUNTIME_ARN: str = (
    "arn:aws:bedrock-agentcore:us-west-2:652382343597:"
    "runtime/AgentCoreProject_CustomerAssistantAgent-jokTz4Bna6"
)

REGION: str = "us-west-2"

# Default credentials pre-filled for workshop convenience
DEFAULT_EMAIL: str = "administrator@example.com"
DEFAULT_PASSWORD: str = "Workshop1!"

WELCOME_MESSAGE: str = (
    "Hello! I'm your Returns & Refunds Assistant. "
    "I can help you look up orders, check return eligibility, "
    "calculate refunds and answer policy questions. How can I help you today?"
)

# ---------------------------------------------------------------------------
# AWS clients
# ---------------------------------------------------------------------------

cognito = boto3.client("cognito-idp", region_name=REGION)
agentcore = boto3.client("bedrock-agentcore", region_name=REGION)

# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------

def _secret_hash(username: str) -> str:
    """
    Cognito requires a SECRET_HASH when the app client has a secret.
    Computed as Base64(HMAC-SHA256(username + client_id, client_secret)).
    """
    message = (username + CLIENT_ID).encode("utf-8")
    key = CLIENT_SECRET.encode("utf-8")
    digest = hmac.new(key, message, digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def _cognito_login(email: str, password: str) -> dict:
    """
    Initiate USER_PASSWORD_AUTH. Returns the full Cognito response so the
    caller can inspect AuthenticationResult or ChallengeName.
    """
    return cognito.initiate_auth(
        AuthFlow="USER_PASSWORD_AUTH",
        AuthParameters={
            "USERNAME": email,
            "PASSWORD": password,
            "SECRET_HASH": _secret_hash(email),
        },
        ClientId=CLIENT_ID,
    )


def _cognito_respond_new_password(
    email: str, new_password: str, session: str
) -> dict:
    """Respond to the NEW_PASSWORD_REQUIRED challenge."""
    return cognito.respond_to_auth_challenge(
        ClientId=CLIENT_ID,
        ChallengeName="NEW_PASSWORD_REQUIRED",
        Session=session,
        ChallengeResponses={
            "USERNAME": email,
            "NEW_PASSWORD": new_password,
            "SECRET_HASH": _secret_hash(email),
        },
    )


# ---------------------------------------------------------------------------
# Agent invocation
# ---------------------------------------------------------------------------

def _parse_chunk(raw: str) -> str:
    """
    Try to parse a streaming chunk as JSON. If it's a JSON string, unwrap it
    (removes the extra surrounding quotes). Otherwise return the raw text.
    """
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, str):
            return parsed
        return raw
    except (json.JSONDecodeError, ValueError):
        return raw


def invoke_agent(prompt: str, session_id: str, actor_id: str) -> Generator[str, None, None]:
    """
    Call InvokeAgentRuntime and yield decoded text chunks as they arrive.
    Passes session_id and actor_id in the payload so the agent's memory
    is scoped correctly per user and session.

    Ref: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-invoke-agent.html
    """
    payload = json.dumps({
        "prompt": prompt,
        "session_id": session_id,
        "actor_id": actor_id,
    }).encode()

    try:
        response = agentcore.invoke_agent_runtime(
            agentRuntimeArn=RUNTIME_ARN,
            runtimeSessionId=session_id,
            payload=payload,
        )
    except ClientError as e:
        error_code = e.response["Error"]["Code"]
        yield f"[Error invoking agent: {error_code}]"
        return

    content_type: str = response.get("contentType", "")

    if "text/event-stream" in content_type:
        # SSE stream — each line is prefixed with "data: "
        for line in response["response"].iter_lines(chunk_size=64):
            if line:
                decoded = line.decode("utf-8")
                if decoded.startswith("data: "):
                    decoded = decoded[6:]
                yield _parse_chunk(decoded)
    else:
        # Fallback: collect all chunks and emit at once
        chunks = [chunk.decode("utf-8") for chunk in response.get("response", [])]
        yield _parse_chunk("".join(chunks))


# ---------------------------------------------------------------------------
# Session state initialisation
# ---------------------------------------------------------------------------

def _init_state() -> None:
    """Initialise all session-state keys on first run."""
    defaults = {
        "authenticated": False,
        "id_token": None,
        "access_token": None,
        "email": None,
        # Stable session ID for the lifetime of this browser session
        "session_id": str(uuid.uuid4()),
        "chat_history": [],
        # Cognito challenge state
        "challenge_name": None,
        "challenge_session": None,
        "pending_email": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


# ---------------------------------------------------------------------------
# UI — Login / New-password forms
# ---------------------------------------------------------------------------

def _render_login() -> None:
    st.title("Returns & Refunds Assistant")
    st.subheader("Sign in")

    with st.form("login_form"):
        email = st.text_input("Email", value=DEFAULT_EMAIL)
        password = st.text_input("Password", value=DEFAULT_PASSWORD, type="password")
        submitted = st.form_submit_button("Sign in")

    if submitted:
        try:
            resp = _cognito_login(email, password)
        except ClientError as e:
            st.error(f"Login failed: {e.response['Error']['Message']}")
            return

        if "AuthenticationResult" in resp:
            # Successful login
            st.session_state.authenticated = True
            st.session_state.id_token = resp["AuthenticationResult"]["IdToken"]
            st.session_state.access_token = resp["AuthenticationResult"]["AccessToken"]
            st.session_state.email = email
            st.rerun()
        elif resp.get("ChallengeName") == "NEW_PASSWORD_REQUIRED":
            # Store challenge state and show the password-reset form
            st.session_state.challenge_name = "NEW_PASSWORD_REQUIRED"
            st.session_state.challenge_session = resp["Session"]
            st.session_state.pending_email = email
            st.rerun()
        else:
            st.error(f"Unexpected challenge: {resp.get('ChallengeName')}")


def _render_new_password_form() -> None:
    st.title("Returns & Refunds Assistant")
    st.subheader("Set a new password")
    st.info("This is your first login. Please set a permanent password.")

    with st.form("new_password_form"):
        new_password = st.text_input("New password", type="password")
        confirm = st.text_input("Confirm new password", type="password")
        submitted = st.form_submit_button("Set password")

    if submitted:
        if new_password != confirm:
            st.error("Passwords do not match.")
            return
        try:
            resp = _cognito_respond_new_password(
                email=st.session_state.pending_email,
                new_password=new_password,
                session=st.session_state.challenge_session,
            )
        except ClientError as e:
            st.error(f"Failed to set password: {e.response['Error']['Message']}")
            return

        if "AuthenticationResult" in resp:
            st.session_state.authenticated = True
            st.session_state.id_token = resp["AuthenticationResult"]["IdToken"]
            st.session_state.access_token = resp["AuthenticationResult"]["AccessToken"]
            st.session_state.email = st.session_state.pending_email
            # Clear challenge state
            st.session_state.challenge_name = None
            st.session_state.challenge_session = None
            st.session_state.pending_email = None
            st.rerun()
        else:
            st.error(f"Unexpected response: {resp.get('ChallengeName')}")


# ---------------------------------------------------------------------------
# UI — Chat
# ---------------------------------------------------------------------------

def _render_sidebar() -> None:
    with st.sidebar:
        st.markdown("### Session info")
        st.write(f"**User:** {st.session_state.email}")
        st.write(f"**Session ID:** `{st.session_state.session_id[:8]}…`")
        st.divider()
        if st.button("Logout"):
            # Clear all auth and chat state
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.rerun()


def _render_chat() -> None:
    st.title("Returns & Refunds Assistant")

    # Seed the welcome message on first load
    if not st.session_state.chat_history:
        st.session_state.chat_history.append(
            {"role": "assistant", "content": WELCOME_MESSAGE}
        )

    # Render existing history
    for msg in st.session_state.chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    # Chat input
    user_input = st.chat_input("Type your message…")
    if not user_input:
        return

    # Show user message immediately
    st.session_state.chat_history.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    # actor_id is the part of the email before @
    actor_id: str = st.session_state.email.split("@")[0]

    # Stream the agent response
    with st.chat_message("assistant"):
        response_placeholder = st.empty()
        full_response: str = ""

        for chunk in invoke_agent(
            prompt=user_input,
            session_id=st.session_state.session_id,
            actor_id=actor_id,
        ):
            full_response += chunk
            response_placeholder.markdown(full_response + "▌")

        response_placeholder.markdown(full_response)

    st.session_state.chat_history.append(
        {"role": "assistant", "content": full_response}
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

st.set_page_config(page_title="Returns & Refunds Assistant", page_icon="🛍️")
_init_state()

if st.session_state.challenge_name == "NEW_PASSWORD_REQUIRED":
    _render_new_password_form()
elif not st.session_state.authenticated:
    _render_login()
else:
    _render_sidebar()
    _render_chat()
