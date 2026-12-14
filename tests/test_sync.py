import io
import json
import urllib.error

import pytest

import alerts
import health_handler
import sync_handler


class FakeResp:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def opener_returning(*statuses):
    calls = []
    it = iter(statuses)

    def opener(req, timeout=None):
        calls.append(json.loads(req.data))
        status = next(it)
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "err", {}, io.BytesIO(b""))
        return FakeResp(status)

    opener.calls = calls
    return opener


class FakeS3:
    def __init__(self, records):
        self.records = records

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(json.dumps(self.records).encode())}


class FakeSecrets:
    def get_secret_value(self, SecretId):
        return {"SecretString": json.dumps({"url": "https://vendor.example/api", "api_key": "k"})}


VENDOR = {"url": "https://vendor.example/api", "api_key": "k"}


def test_chunk_splits_records():
    assert sync_handler.chunk(list(range(5)), 2) == [[0, 1], [2, 3], [4]]


def test_successful_sync_sends_all_batches(monkeypatch):
    monkeypatch.setattr(sync_handler, "BATCH_SIZE", 2)
    opener = opener_returning(200, 200)
    alerts_sent = []
    result = sync_handler.run_sync([{"id": i} for i in range(4)], VENDOR, "dealer-sync", opener, alerts_sent.append)
    assert result == {"integration": "dealer-sync", "total": 4, "sent": 4, "failed": 0}
    assert len(opener.calls) == 2
    assert alerts_sent == []


@pytest.mark.parametrize("status,severity", [(400, "warning"), (503, "critical")])
def test_error_response_triggers_alert(monkeypatch, status, severity):
    monkeypatch.setattr(sync_handler, "BATCH_SIZE", 2)
    opener = opener_returning(200, status)
    alerts_sent = []
    result = sync_handler.run_sync([{"id": i} for i in range(4)], VENDOR, "door-sync", opener, alerts_sent.append)
    assert result["sent"] == 2 and result["failed"] == 2
    assert alerts_sent[0]["status"] == status
    assert alerts_sent[0]["severity"] == severity


def test_handler_raises_when_records_fail(monkeypatch):
    monkeypatch.setenv("SOURCE_BUCKET", "b")
    monkeypatch.setenv("VENDOR_SECRET_ID", "s")
    monkeypatch.setattr(sync_handler, "run_sync", lambda *a, **k: {"total": 3, "failed": 1})
    with pytest.raises(RuntimeError):
        sync_handler.lambda_handler({}, None, s3=FakeS3([{"id": 1}]), secrets=FakeSecrets())


def test_handler_loads_source_and_secret(monkeypatch):
    monkeypatch.setenv("SOURCE_BUCKET", "b")
    monkeypatch.setenv("VENDOR_SECRET_ID", "s")
    seen = {}

    def fake_run(records, vendor, integration):
        seen.update(records=records, vendor=vendor)
        return {"total": 1, "sent": 1, "failed": 0}

    monkeypatch.setattr(sync_handler, "run_sync", fake_run)
    sync_handler.lambda_handler({}, None, s3=FakeS3([{"id": 1}]), secrets=FakeSecrets())
    assert seen["records"] == [{"id": 1}]
    assert seen["vendor"]["url"] == "https://vendor.example/api"


def test_send_alert_without_webhook_does_not_raise(monkeypatch):
    monkeypatch.delenv("ALERT_WEBHOOK_URL", raising=False)
    assert alerts.send_alert({"text": "x"}) is False


def test_send_alert_swallows_webhook_errors():
    def broken(req, timeout=None):
        raise OSError("down")

    assert alerts.send_alert({"text": "x"}, "https://hooks.example", broken) is False


def test_health():
    resp = health_handler.lambda_handler({}, None)
    assert resp["statusCode"] == 200
    assert json.loads(resp["body"])["status"] == "ok"
