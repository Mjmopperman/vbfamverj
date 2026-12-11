import datetime as dt
import json
import os
from zoneinfo import ZoneInfo

import boto3

table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
TZ = ZoneInfo(os.environ.get("TZ_NAME", "Africa/Johannesburg"))


def occurrence(month, day, year):
    """Date of a birthday in a given year. 29 Feb falls back to 28 Feb in non-leap years."""
    try:
        return dt.date(year, month, day)
    except ValueError:
        return dt.date(year, 2, 28)


def next_date(month, day, today):
    this_year = occurrence(month, day, today.year)
    return this_year if this_year >= today else occurrence(month, day, today.year + 1)


def scan_all():
    items, kwargs = [], {}
    while True:
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            return items
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def respond(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body),
    }


def lambda_handler(event, context):
    today = dt.datetime.now(TZ).date()
    best_date, best = None, []

    for item in scan_all():
        d = next_date(int(item["month"]), int(item["day"]), today)
        person = {"name": item["name"]}
        if "year" in item:
            person["turning"] = d.year - int(item["year"])
        if best_date is None or d < best_date:
            best_date, best = d, [person]
        elif d == best_date:
            best.append(person)

    if best_date is None:
        return respond(200, {"next": None})

    return respond(200, {
        "next": {
            "date": best_date.isoformat(),
            "days_until": (best_date - today).days,
            "people": best,
        }
    })
