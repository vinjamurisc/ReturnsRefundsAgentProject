# Coding Standards

## Python Style

- Always use type hints on function signatures and variable declarations
- Add educational inline comments that explain *why*, not just *what*
- Keep functions small and focused on a single responsibility
- Prefer explicit over implicit

```python
# Good example
def process_return_request(order_id: str, reason: str) -> dict:
    # Validate the order exists before attempting any state changes
    order = get_order(order_id)
    ...
```

## Strands Agent Tools

- Always use the `@tool` decorator pattern for defining agent tools
- Tool docstrings are the agent's instructions — make them clear and descriptive
- Keep tool logic focused; one tool = one capability

```python
from strands import tool

@tool
def check_return_eligibility(order_id: str) -> str:
    """
    Check whether an order is eligible for return based on purchase date and item condition.
    Returns eligibility status and reason.
    """
    ...
```

## AWS Operations

- All AWS SDK calls must target region `us-west-2` explicitly
- Use boto3 with explicit region_name parameter — never rely on environment defaults
- Always handle AWS exceptions with specific error codes

```python
import boto3

# Always specify region explicitly
client = boto3.client("dynamodb", region_name="us-west-2")
```

## AWS CLI Commands

- Always include `--no-cli-pager` on every AWS CLI command to prevent interactive paging
- Always include `--region us-west-2` unless a profile already sets it

```bash
aws dynamodb list-tables --region us-west-2 --no-cli-pager
```

## Documentation Lookup Rule

Before writing any code that uses AgentCore or Strands Agents APIs:
1. Use available MCP tools to search the latest official documentation
2. Do not rely on training knowledge for SDK method signatures or CLI commands
3. Cite the documentation source in a comment when using a non-obvious API

## AgentCore Configuration Rules

- ALWAYS run `agentcore validate` after editing `agentcore.json`
- Runtime environment variables in `agentcore.json` are arrays of objects, not key-value maps:

```json
"envVars": [
  { "name": "KEY", "value": "VALUE" }
]
```

- NEVER write `${SHELL_VARIABLE}` or `${PARAM}` placeholders into `agentcore.json`. The CLI does not expand environment variables in this file — placeholders propagate verbatim into the deployed CDK stack and the runtime IAM policy, producing `AccessDenied` errors at invoke time. Always resolve the variable first (e.g., run the lookup CLI command to get the real memory ID) and write the literal value into `agentcore.json`.
