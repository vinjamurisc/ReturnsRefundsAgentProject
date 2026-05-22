import os
import uuid
from typing import Any

from strands import Agent
from strands_tools import current_time  # built-in community tool: https://strandsagents.com/docs/user-guide/concepts/tools/community-tools-package/
from bedrock_agentcore.runtime import BedrockAgentCoreApp
# AgentCoreMemoryConfig and AgentCoreMemorySessionManager wire the Strands agent
# to Bedrock AgentCore Memory for persistent, cross-session recall.
# Docs: https://strandsagents.com/docs/community/session-managers/agentcore-memory/
from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig, RetrievalConfig
from bedrock_agentcore.memory.integrations.strands.session_manager import AgentCoreMemorySessionManager
from model.load import load_model
from mcp_client.client import get_gateway_mcp_client

app = BedrockAgentCoreApp()
log = app.logger

# Memory ID is injected as an env var at runtime (set in agentcore.json envVars
# and in .env.local for local dev). Never hardcode this value.
MEMORY_ID: str = os.environ.get("MEMORY_ID", "")
MEMORY_REGION: str = "us-west-2"

# Default actor represents the administrator persona using this assistant.
# In a multi-user deployment this would come from the request context.
DEFAULT_ACTOR_ID: str = "administrator"

DEFAULT_SYSTEM_PROMPT = """
You are a Returns & Refunds Assistant helping administrators manage customer return and refund requests.

The user you are speaking with is an administrator who has access to customer data, orders, and return policies.

Your responsibilities:
- Help administrators check whether an order is eligible for return
- Calculate refund amounts based on return policies and order details
- Answer questions about return policies on behalf of customers
- Look up order and customer information as needed

Guidelines:
- Be helpful and concise — administrators are busy, so get to the point
- Always confirm the key details (order ID, reason, amounts) with the administrator before processing any return or refund
- If information is missing or ambiguous, ask a clarifying question rather than making assumptions
- Use tools when appropriate to retrieve real data rather than guessing
"""

# ---------------------------------------------------------------------------
# Tool registry
# ---------------------------------------------------------------------------

# current_time is always available as a built-in Strands tool.
# The gateway MCP client is created lazily per-invocation (not at module level)
# to avoid opening a network connection during the 30-second cold-start window.
# get_gateway_mcp_client() returns None if GATEWAY_URL is not set.

def _build_tools() -> list:
    """Build the tool list for each invocation, creating the MCP client fresh.
    MCPClient defers the actual HTTP connection until the agent uses a tool,
    so this is safe to call at invocation time without blocking startup."""
    gateway_client = get_gateway_mcp_client()
    tools: list = [current_time]
    if gateway_client:
        tools.append(gateway_client)
    return tools


# ---------------------------------------------------------------------------
# Agent factory — creates a fresh agent with a memory-backed session manager
# for each invocation so sessions are properly isolated.
# ---------------------------------------------------------------------------

def build_agent(session_id: str, actor_id: str = DEFAULT_ACTOR_ID) -> AgentCoreMemorySessionManager:
    """
    Build an AgentCoreMemorySessionManager-backed agent for a single invocation.

    The namespace /users/{actor_id}/preferences/ matches the USER_PREFERENCE
    strategy namespace defined in agentcore.json (/users/{actorId}/preferences).
    AgentCore substitutes {actorId} at runtime with the actor_id value.

    relevance_score=0.3 is intentionally low for testing so more memories surface.
    """
    config = AgentCoreMemoryConfig(
        memory_id=MEMORY_ID,
        session_id=session_id,
        actor_id=actor_id,
        retrieval_config={
            # Namespace must start AND end with /  (common mistake: missing trailing /)
            f"/users/{actor_id}/preferences/": RetrievalConfig(
                top_k=10,
                relevance_score=0.3,  # low threshold for testing
            ),
        },
    )
    # Use context-manager form so buffered messages are always flushed on exit
    return AgentCoreMemorySessionManager(
        agentcore_memory_config=config,
        region_name=MEMORY_REGION,
    )


@app.entrypoint
async def invoke(payload: dict, context: Any):
    log.info("Invoking Agent.....")

    # Generate a unique session ID per invocation for proper memory scoping
    session_id: str = payload.get("session_id") or str(uuid.uuid4())
    actor_id: str = payload.get("actor_id") or DEFAULT_ACTOR_ID

    session_manager = build_agent(session_id=session_id, actor_id=actor_id)

    # AgentCoreMemorySessionManager is a sync context manager (with, not async with).
    # We use try/finally instead of a with block so that close() — which flushes
    # buffered memory events — is called only after the async generator has fully
    # streamed, not at the first yield.
    # Ref: https://strandsagents.com/docs/community/session-managers/agentcore-memory/
    try:
        agent = Agent(
            model=load_model(),
            system_prompt=DEFAULT_SYSTEM_PROMPT,
            tools=_build_tools(),
            session_manager=session_manager,
        )

        # stream_async yields events; we forward text chunks directly to the caller
        stream = agent.stream_async(payload.get("prompt"))

        async for event in stream:
            if "data" in event and isinstance(event["data"], str):
                yield event["data"]
    finally:
        # Flush any buffered memory events after streaming completes
        session_manager.close()
