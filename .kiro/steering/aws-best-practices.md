# AWS Best Practices

## General

- Follow the [AWS Well-Architected Framework](https://aws.amazon.com/architecture/well-architected/) principles
- Apply least-privilege IAM policies — grant only the permissions the agent actually needs
- Never hardcode credentials; use IAM roles or environment-based credential resolution
- Tag all AWS resources with at minimum: `Project=ReturnsRefundsAssistant`, `Environment=<env>`

## Region

All AWS resources and API calls must target **us-west-2**. This includes:
- boto3 client/resource instantiation
- AWS CLI `--region` flag
- CDK/CloudFormation stack deployments
- AgentCore CLI deployments

## AgentCore CLI

- Always look up the latest AgentCore CLI documentation via MCP tools before running commands
- Use `--region us-west-2` on all AgentCore CLI commands
- Include `--no-cli-pager` equivalent flags where supported to avoid interactive prompts

## Strands Agents SDK

- Always look up the latest Strands Agents SDK documentation via MCP tools before writing agent code
- Use the official `@tool` decorator pattern — do not monkey-patch or subclass tool behavior
- Prefer built-in Strands integrations over custom boto3 calls where available

## Error Handling

- Catch specific boto3 `ClientError` codes, not broad exceptions
- Log errors with enough context to diagnose issues without exposing sensitive data
- Return structured error responses from tools so the agent can reason about failures

```python
from botocore.exceptions import ClientError

try:
    response = client.get_item(...)
except ClientError as e:
    error_code = e.response["Error"]["Code"]
    if error_code == "ResourceNotFoundException":
        return {"error": "Order not found", "order_id": order_id}
    raise
```

## Security

- Store secrets in AWS Secrets Manager, not environment variables or config files
- Validate and sanitize all inputs before passing them to AWS services
- Use VPC endpoints where possible to keep traffic off the public internet
