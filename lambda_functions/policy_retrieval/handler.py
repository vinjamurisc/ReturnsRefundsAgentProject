"""
Lambda handler for return policy retrieval via Bedrock Knowledge Base.

Supports one AgentCore Gateway tool:
  - policy_retrieval : retrieve return policy chunks for a given query

The Knowledge Base ID is read from SSM at cold-start and cached for the lifetime
of the Lambda execution environment to avoid a redundant SSM call on every invocation.

The gateway passes the tool name via context.client_context.custom['bedrockAgentCoreToolName'].

Ref: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html
"""

import logging
from typing import Any

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Always target us-west-2 explicitly — never rely on environment defaults
_REGION = "us-west-2"

ssm = boto3.client("ssm", region_name=_REGION)
bedrock_agent_runtime = boto3.client("bedrock-agent-runtime", region_name=_REGION)

SSM_PARAM_NAME = "/app/workshop/kb/knowledge-base-id"

# Cache the KB ID after the first SSM lookup so subsequent invocations in the
# same execution environment skip the SSM round-trip (Lambda warm-start optimisation).
_KB_ID_CACHE: str | None = None

# Delimiter used by AgentCore Gateway to prefix the tool name with the target name
_TOOL_NAME_DELIMITER = "___"


def _get_knowledge_base_id() -> str:
    """Fetch the Knowledge Base ID from SSM, using the module-level cache."""
    global _KB_ID_CACHE
    if _KB_ID_CACHE:
        return _KB_ID_CACHE

    try:
        response = ssm.get_parameter(Name=SSM_PARAM_NAME)
        _KB_ID_CACHE = response["Parameter"]["Value"]
        logger.info("Loaded Knowledge Base ID from SSM: %s", _KB_ID_CACHE)
        return _KB_ID_CACHE
    except ClientError as e:
        error_code: str = e.response["Error"]["Code"]
        logger.error("SSM error fetching KB ID: %s", error_code)
        if error_code == "ParameterNotFound":
            raise ValueError(f"SSM parameter '{SSM_PARAM_NAME}' not found") from e
        raise


def _strip_tool_prefix(raw_tool_name: str) -> str:
    """Strip the target-name prefix that AgentCore prepends to the tool name."""
    if _TOOL_NAME_DELIMITER in raw_tool_name:
        return raw_tool_name[raw_tool_name.index(_TOOL_NAME_DELIMITER) + len(_TOOL_NAME_DELIMITER):]
    return raw_tool_name


def policy_retrieval(event: dict) -> dict:
    """
    Retrieve return policy excerpts from the Bedrock Knowledge Base.

    Expects event fields:
      - query (str)       : natural-language query, e.g. "electronics return policy US"
      - num_results (int) : optional, number of chunks to return (default 5)
    """
    query: str = event["query"]
    num_results: int = int(event.get("num_results", 5))

    kb_id: str = _get_knowledge_base_id()

    try:
        response = bedrock_agent_runtime.retrieve(
            knowledgeBaseId=kb_id,
            retrievalQuery={"text": query},
            retrievalConfiguration={
                "vectorSearchConfiguration": {"numberOfResults": num_results}
            },
        )
    except ClientError as e:
        error_code: str = e.response["Error"]["Code"]
        logger.error("Bedrock retrieve error: %s", error_code)
        if error_code == "ResourceNotFoundException":
            return {"error": f"Knowledge Base '{kb_id}' not found"}
        raise

    results: list[dict] = response.get("retrievalResults", [])
    if not results:
        return {"results": [], "message": f"No policy documents found for query: '{query}'"}

    # Return only the fields the agent needs — strip internal metadata noise
    excerpts: list[dict] = [
        {
            "text": r["content"]["text"],
            "source": r["location"].get("s3Location", {}).get("uri", ""),
            "score": r.get("score"),
            "metadata": {
                k: v for k, v in r.get("metadata", {}).items()
                # Keep only human-readable metadata; skip internal bedrock chunk IDs
                if not k.startswith("x-amz-bedrock-kb-chunk")
            },
        }
        for r in results
    ]

    return {"results": excerpts}


# Dispatch table — maps tool name to handler function
_TOOL_HANDLERS = {
    "policy_retrieval": policy_retrieval,
}


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Main Lambda entrypoint. Reads the tool name from the AgentCore Gateway context,
    strips the target prefix, and dispatches to the appropriate handler.
    """
    raw_tool_name: str = context.client_context.custom["bedrockAgentCoreToolName"]
    tool_name: str = _strip_tool_prefix(raw_tool_name)

    logger.info("Dispatching tool: %s (raw: %s)", tool_name, raw_tool_name)

    handler = _TOOL_HANDLERS.get(tool_name)
    if handler is None:
        logger.error("Unknown tool name: %s", tool_name)
        return {"error": f"Unknown tool '{tool_name}'"}

    return handler(event)
