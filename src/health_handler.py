"""Health endpoint used by the post-deploy smoke test."""

import json
import os


def lambda_handler(event, context):
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({"status": "ok", "stage": os.environ.get("STAGE", "dev")}),
    }
