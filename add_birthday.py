import base64
import hmac
import json
import os
import uuid

import boto3

table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
API_KEY = os.environ["API_KEY"]
DAYS_IN_MONTH = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
MAX_BATCH = 100


def respond(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def clean(raw):
    """Validate one entry and return a DynamoDB item, or raise ValueError."""
    name = str(raw.get("name", "")).strip()
    if not name or len(name) > 100:
        raise ValueError("name is required (max 100 characters)")
    try:
        month, day = int(raw["month"]), int(raw["day"])
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"{name}: month and day must be numbers")
    if not 1 <= month <= 12 or not 1 <= day <= DAYS_IN_MONTH[month - 1]:
        raise ValueError(f"{name}: {day}/{month} is not a valid date")

    item = {"id": str(uuid.uuid4()), "name": name, "month": month, "day": day}
    if raw.get("year") not in (None, ""):
        try:
            year = int(raw["year"])
        except (TypeError, ValueError):
            raise ValueError(f"{name}: year must be a number")
        if not 1900 <= year <= 2100:
            raise ValueError(f"{name}: year must be between 1900 and 2100")
        item["year"] = year
    return item


def lambda_handler(event, context):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if not hmac.compare_digest(headers.get("x-api-key", ""), API_KEY):
        return respond(401, {"error": "Invalid API key"})

    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return respond(400, {"error": "Body must be valid JSON"})

    # Accepts one object, a list of objects, or {"birthdays": [...]}
    if isinstance(payload, dict) and "birthdays" in payload:
        payload = payload["birthdays"]
    entries = payload if isinstance(payload, list) else [payload]
    if not entries or len(entries) > MAX_BATCH:
        return respond(400, {"error": f"Send between 1 and {MAX_BATCH} birthdays"})

    try:
        items = [clean(e) for e in entries]
    except (ValueError, AttributeError) as err:
        return respond(400, {"error": str(err)})

    with table.batch_writer() as batch:
        for item in items:
            batch.put_item(Item=item)

    return respond(201, {"added": len(items), "names": [i["name"] for i in items]})
