"""Scheduled vendor data sync.

EventBridge triggers this Lambda on a schedule. It reads the latest export from
S3 (standing in for a Snowflake unload), sends the records to a vendor REST API
in batches, and posts a webhook alert on any 4xx/5xx response.
"""

import json
import logging
import os
import urllib.error
import urllib.request

from alerts import build_alert, send_alert

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "100"))


def log(msg: str, **fields) -> None:
    logger.info(json.dumps({"msg": msg, **fields}))


def chunk(records: list, size: int) -> list[list]:
    return [records[i : i + size] for i in range(0, len(records), size)]


def load_records(s3, bucket: str, key: str) -> list[dict]:
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    return json.loads(body)


def get_vendor_config(secrets, secret_id: str) -> dict:
    """Vendor URL and API key live in Secrets Manager, never in code or env vars."""
    return json.loads(secrets.get_secret_value(SecretId=secret_id)["SecretString"])


def post_batch(url: str, api_key: str, batch: list, opener=urllib.request.urlopen) -> int:
    req = urllib.request.Request(
        url,
        data=json.dumps({"records": batch}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with opener(req, timeout=15) as resp:
            return resp.status
    except urllib.error.HTTPError as err:
        return err.code


def run_sync(records, vendor, integration, opener=urllib.request.urlopen, alert_fn=send_alert) -> dict:
    sent, failed = 0, 0
    for batch in chunk(records, BATCH_SIZE):
        status = post_batch(vendor["url"], vendor["api_key"], batch, opener)
        if 200 <= status < 300:
            sent += len(batch)
        else:
            failed += len(batch)
            alert_fn(build_alert(integration, status, vendor["url"], f"{len(batch)} records not delivered"))
    result = {"integration": integration, "total": len(records), "sent": sent, "failed": failed}
    log("sync complete", **result)
    return result


def lambda_handler(event, context, s3=None, secrets=None):
    integration = os.environ.get("INTEGRATION_NAME", "dealer-sync")
    if s3 is None or secrets is None:
        import boto3  # available in the Lambda runtime

        s3 = s3 or boto3.client("s3")
        secrets = secrets or boto3.client("secretsmanager")

    records = load_records(s3, os.environ["SOURCE_BUCKET"], os.environ.get("SOURCE_KEY", "exports/latest.json"))
    vendor = get_vendor_config(secrets, os.environ["VENDOR_SECRET_ID"])
    result = run_sync(records, vendor, integration)

    if result["failed"]:
        # Fail the invocation so EventBridge retries and the CloudWatch alarm fires.
        raise RuntimeError(f"{result['failed']} of {result['total']} records failed for {integration}")
    return result
