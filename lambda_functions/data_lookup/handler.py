"""
Lambda handler for order, customer, and product lookups from DynamoDB.

Supports three AgentCore Gateway tools:
  - order_lookup    : query all orders for a customer_id
  - user_lookup     : get customer details by customer_id
  - product_lookup  : get product details by product_id

The gateway passes the tool name via context.client_context.custom['bedrockAgentCoreToolName'].
The tool name is prefixed with the target name and a triple-underscore delimiter (___),
so we strip the prefix before dispatching.

Ref: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html
"""

import json
import logging
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Always target us-west-2 explicitly — never rely on environment defaults
dynamodb = boto3.resource("dynamodb", region_name="us-west-2")

ORDERS_TABLE = "workshop-orders"
CUSTOMERS_TABLE = "workshop-customers"
PRODUCTS_TABLE = "workshop-products"

# Delimiter used by AgentCore Gateway to prefix the tool name with the target name
_TOOL_NAME_DELIMITER = "___"


def _strip_tool_prefix(raw_tool_name: str) -> str:
    """Strip the target-name prefix that AgentCore prepends to the tool name."""
    if _TOOL_NAME_DELIMITER in raw_tool_name:
        return raw_tool_name[raw_tool_name.index(_TOOL_NAME_DELIMITER) + len(_TOOL_NAME_DELIMITER):]
    return raw_tool_name


def order_lookup(event: dict) -> dict:
    """
    Query all orders for a given customer_id.
    customer_id is the partition key, so a Query is efficient and avoids a full scan.
    """
    customer_id: str = event["customer_id"]
    table = dynamodb.Table(ORDERS_TABLE)

    try:
        response = table.query(
            KeyConditionExpression=Key("customer_id").eq(customer_id)
        )
    except ClientError as e:
        error_code: str = e.response["Error"]["Code"]
        logger.error("DynamoDB error querying orders: %s", error_code)
        if error_code == "ResourceNotFoundException":
            return {"error": "Orders table not found"}
        raise

    items: list[dict] = response.get("Items", [])
    if not items:
        return {"orders": [], "message": f"No orders found for customer '{customer_id}'"}

    return {"orders": items}


def user_lookup(event: dict) -> dict:
    """
    Retrieve a single customer record by customer_id (partition key — GetItem is O(1)).
    """
    customer_id: str = event["customer_id"]
    table = dynamodb.Table(CUSTOMERS_TABLE)

    try:
        response = table.get_item(Key={"customer_id": customer_id})
    except ClientError as e:
        error_code: str = e.response["Error"]["Code"]
        logger.error("DynamoDB error fetching customer: %s", error_code)
        if error_code == "ResourceNotFoundException":
            return {"error": "Customers table not found"}
        raise

    item: dict | None = response.get("Item")
    if not item:
        return {"error": f"Customer '{customer_id}' not found"}

    return {"customer": item}


def product_lookup(event: dict) -> dict:
    """
    Retrieve a single product record by product_id (partition key — GetItem is O(1)).
    """
    product_id: str = event["product_id"]
    table = dynamodb.Table(PRODUCTS_TABLE)

    try:
        response = table.get_item(Key={"product_id": product_id})
    except ClientError as e:
        error_code: str = e.response["Error"]["Code"]
        logger.error("DynamoDB error fetching product: %s", error_code)
        if error_code == "ResourceNotFoundException":
            return {"error": "Products table not found"}
        raise

    item: dict | None = response.get("Item")
    if not item:
        return {"error": f"Product '{product_id}' not found"}

    return {"product": item}


# Dispatch table — maps tool name to handler function
_TOOL_HANDLERS = {
    "order_lookup": order_lookup,
    "user_lookup": user_lookup,
    "product_lookup": product_lookup,
}


def lambda_handler(event: dict, context: Any) -> dict:
    """
    Main Lambda entrypoint. Reads the tool name from the AgentCore Gateway context,
    strips the target prefix, and dispatches to the appropriate handler.
    """
    # bedrockAgentCoreToolName is injected by the gateway into client_context.custom
    raw_tool_name: str = context.client_context.custom["bedrockAgentCoreToolName"]
    tool_name: str = _strip_tool_prefix(raw_tool_name)

    logger.info("Dispatching tool: %s (raw: %s)", tool_name, raw_tool_name)

    handler = _TOOL_HANDLERS.get(tool_name)
    if handler is None:
        logger.error("Unknown tool name: %s", tool_name)
        return {"error": f"Unknown tool '{tool_name}'"}

    return handler(event)
