import base64
import hashlib
import hmac
import logging
import os
import time

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# OAuth token cache — shared across invocations in the same warm instance
# ---------------------------------------------------------------------------

_cached_token: str = ""
_token_expiry: float = 0.0  # Unix timestamp when the token expires


def _get_access_token() -> str:
    """
    Obtain a client_credentials JWT from Cognito, using a module-level cache.
    Refreshes automatically when the token is within 60 seconds of expiry.

    Reads credentials from environment variables so no secrets are hardcoded:
      GATEWAY_CLIENT_ID, GATEWAY_CLIENT_SECRET, GATEWAY_TOKEN_ENDPOINT, GATEWAY_SCOPE
    """
    import json
    import urllib.parse
    import urllib.request

    global _cached_token, _token_expiry

    # Return cached token if it still has more than 60 seconds of life
    if _cached_token and time.time() < _token_expiry - 60:
        return _cached_token

    client_id      = os.environ["GATEWAY_CLIENT_ID"]
    client_secret  = os.environ["GATEWAY_CLIENT_SECRET"]
    token_endpoint = os.environ["GATEWAY_TOKEN_ENDPOINT"]
    scope          = os.environ["GATEWAY_SCOPE"]

    # Basic auth header encodes client_id:client_secret in base64
    credentials = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()

    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "scope": scope,
    }).encode()

    req = urllib.request.Request(
        token_endpoint,
        data=body,
        headers={
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )

    with urllib.request.urlopen(req) as resp:
        token_data = json.loads(resp.read())

    _cached_token = token_data["access_token"]
    # expires_in is in seconds; record the absolute expiry time
    _token_expiry = time.time() + token_data.get("expires_in", 3600)
    logger.info("Obtained new gateway access token (expires_in=%s)", token_data.get("expires_in"))
    return _cached_token


def get_gateway_mcp_client():
    """
    Build a Strands MCPClient that connects to the AgentCore Gateway via
    Streamable HTTP, injecting a Cognito Bearer token on every connection.

    Returns None if GATEWAY_URL is not set so the agent degrades gracefully.

    Imports are intentionally deferred inside this function so that the mcp
    and httpx packages are not loaded at module import time — this avoids
    triggering slow or failing imports during the 30-second cold-start window.

    Ref: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-agent-integration.html
    """
    # Defer heavy imports to invocation time, not module load time
    from mcp.client.streamable_http import streamablehttp_client
    from strands.tools.mcp.mcp_client import MCPClient

    gateway_url = os.environ.get("GATEWAY_URL", "")
    if not gateway_url:
        logger.warning("GATEWAY_URL not set — gateway MCP client disabled.")
        return None

    def _transport():
        # Fetch (or reuse cached) token on each new MCP connection
        token = _get_access_token()
        return streamablehttp_client(
            gateway_url,
            headers={"Authorization": f"Bearer {token}"},
        )

    try:
        return MCPClient(_transport)
    except Exception:
        logger.warning("Gateway MCP client could not be created; skipping gateway tools.")
        return None
