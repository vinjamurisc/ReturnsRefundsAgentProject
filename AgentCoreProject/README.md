# AgentCore Project

This project was created with the [AgentCore CLI](https://github.com/aws/agentcore-cli).

## Project Structure

```
my-project/
├── AGENTS.md               # AI coding assistant context
├── agentcore/
│   ├── agentcore.json      # Project config (agents, memories, credentials, gateways, evaluators)
│   ├── aws-targets.json    # Deployment targets (account + region)
│   ├── .env.local          # Secrets — API keys (gitignored)
│   ├── .llm-context/       # TypeScript type definitions for AI assistants
│   │   ├── agentcore.ts    # AgentCoreProjectSpec types
│   │   ├── aws-targets.ts  # Deployment target types
│   │   └── mcp.ts          # Gateway and MCP tool types
│   └── cdk/                # CDK infrastructure (@aws/agentcore-cdk)
├── app/                    # Agent application code
└── evaluators/             # Custom evaluator code (if any)
```

## Getting Started

### Prerequisites

- **Node.js** 20.x or later
- **Python 3.10+** and **uv** for Python agents ([install uv](https://docs.astral.sh/uv/getting-started/installation/))
- **AWS credentials** configured (`aws configure` or environment variables)
- **Docker** (only for Container build agents)

### Development

Run your agent locally:

```bash
agentcore dev
```

### Deployment

Deploy to AWS:

```bash
agentcore deploy
```

## Commands

| Command | Description |
| --- | --- |
| `agentcore create` | Create a new AgentCore project |
| `agentcore add` | Add resources (agent, memory, credential, gateway, evaluator, policy) |
| `agentcore remove` | Remove resources |
| `agentcore dev` | Run agent locally with hot-reload |
| `agentcore deploy` | Deploy to AWS via CDK |
| `agentcore status` | Show deployment status |
| `agentcore invoke` | Invoke agent (local or deployed) |
| `agentcore logs` | View agent logs |
| `agentcore traces` | View agent traces |
| `agentcore eval` | Run evaluations |
| `agentcore package` | Package agent artifacts |
| `agentcore validate` | Validate configuration |
| `agentcore pause` | Pause a deployed agent |
| `agentcore resume` | Resume a paused agent |
| `agentcore fetch` | Fetch remote resource definitions |
| `agentcore import` | Import existing resources |
| `agentcore update` | Check for CLI updates |

## Configuration

Edit the JSON files in `agentcore/` to configure your project. See `agentcore/.llm-context/` for type definitions and validation constraints.

The project uses a **flat resource model** — agents, memories, credentials, gateways, evaluators, and policies are top-level arrays in `agentcore.json`. Resources are independent; agents discover memories and credentials at runtime via environment variables or SDK calls.

## Resources

| Resource | Purpose |
| --- | --- |
| Agent (runtime) | HTTP, MCP, or A2A agent deployed to AgentCore Runtime |
| Memory | Persistent context storage with configurable strategies |
| Credential | API key or OAuth credential providers |
| Gateway | MCP gateway that routes tool calls to targets |
| Gateway Target | Tool implementation (Lambda, MCP server, OpenAPI, Smithy, API Gateway) |
| Evaluator | Custom LLM-as-a-Judge or code-based evaluation |
| Online Eval Config | Continuous evaluation pipeline for deployed agents |
| Policy | Cedar authorization policies for gateway tools |

### Agent Types

- **Template agents**: Created from framework templates (Strands, LangChain/LangGraph, GoogleADK, OpenAI Agents, Autogen)
- **BYO agents**: Bring your own code with `agentcore add agent --type byo`
- **Import agents**: Import existing Bedrock agents with `agentcore import`

### Build Types

- **CodeZip**: Python source packaged as a zip and deployed directly to AgentCore Runtime
- **Container**: Docker image built via CodeBuild (ARM64), pushed to ECR, and deployed to AgentCore Runtime

## Streamlit UI

A browser-based chat interface for the Returns & Refunds Assistant lives in `streamlit-ui/streamlit_app.py`.

### Authentication

Uses Cognito `USER_PASSWORD_AUTH`. On first login, a `NEW_PASSWORD_REQUIRED` challenge is handled inline — the user is prompted to set a permanent password before reaching the chat.

Both the initial `initiate_auth` call and the `NEW_PASSWORD_REQUIRED` challenge response include a `SECRET_HASH` (Base64-encoded HMAC-SHA256 of `username + client_id`, signed with the client secret). This is required whenever the Cognito app client has a client secret configured.

Cognito config (`user_pool_id`, `ui_client_id`, `ui_client_secret`) is read from `cognito_config.json` at the project root, which is written by the workshop setup step.

### Running the UI

```bash
cd streamlit-ui
pip install streamlit boto3
streamlit run streamlit_app.py
```

### Configuration

| Constant | Source | Description |
| --- | --- | --- |
| `USER_POOL_ID` / `CLIENT_ID` / `CLIENT_SECRET` | `../cognito_config.json` | Cognito user pool (`user_pool_id`), app client (`ui_client_id`), and client secret (`ui_client_secret`) |
| `RUNTIME_ARN` | Hardcoded in file | AgentCore Runtime ARN for `CustomerAssistantAgent` |
| `DEFAULT_EMAIL` / `DEFAULT_PASSWORD` | Hardcoded in file | Pre-filled credentials for workshop convenience |

### Agent Invocation

Calls `bedrock-agentcore.invoke_agent_runtime` with a JSON payload containing `prompt`, `session_id`, and `actor_id`. The `session_id` is stable for the lifetime of the browser session (generated once in `st.session_state`). The `actor_id` is derived from the email address (the part before `@`).

Streaming responses are handled in two modes:
- `text/event-stream` — SSE lines prefixed with `data: ` are parsed and streamed token-by-token into the chat bubble.
- Fallback — all chunks are collected and emitted at once.

## Lambda Functions

The `lambda_functions/` directory contains two Lambda functions used as AgentCore Gateway targets.

### `data_lookup`

Handles order, customer, and product lookups from DynamoDB. Supports three tools: `order_lookup`, `user_lookup`, and `product_lookup`.

Dependencies (`requirements.txt`):
```
boto3>=1.34.0
```

### `policy_retrieval`

Retrieves return policies from the Bedrock Knowledge Base using the Bedrock Agent Runtime `retrieve` API. Reads the Knowledge Base ID from SSM parameter `/app/workshop/kb/knowledge-base-id`.

Both functions read the tool name from `context.client_context.custom["bedrockAgentCoreToolName"]` (injected by the AgentCore Gateway) and strip the target-name prefix before dispatching.

## Documentation

- [AgentCore CLI](https://github.com/aws/agentcore-cli)
- [AgentCore CDK Constructs](https://github.com/aws/agentcore-l3-cdk-constructs)
- [Amazon Bedrock AgentCore](https://aws.amazon.com/bedrock/agentcore/)
