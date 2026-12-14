"""Webhook alerting for failed vendor API calls (4xx / 5xx)."""

import json
import logging
import os
import urllib.request

logger = logging.getLogger(__name__)


def build_alert(integration: str, status: int, url: str, detail: str) -> dict:
    severity = "critical" if status >= 500 else "warning"
    return {
        "text": f"[{severity.upper()}] {integration}: vendor API returned HTTP {status}",
        "integration": integration,
        "status": status,
        "severity": severity,
        "url": url,
        "detail": detail[:500],
        "stage": os.environ.get("STAGE", "dev"),
    }


def send_alert(alert: dict, webhook_url: str | None = None, opener=urllib.request.urlopen) -> bool:
    """Post an alert to a webhook (Slack, Teams, etc). Never raises: alerting must not break the sync."""
    webhook_url = webhook_url or os.environ.get("ALERT_WEBHOOK_URL")
    if not webhook_url:
        logger.warning(json.dumps({"msg": "no alert webhook configured", "alert": alert}))
        return False
    req = urllib.request.Request(
        webhook_url,
        data=json.dumps(alert).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener(req, timeout=5):
            return True
    except Exception as exc:  # noqa: BLE001
        logger.error(json.dumps({"msg": "alert webhook failed", "error": str(exc)}))
        return False
