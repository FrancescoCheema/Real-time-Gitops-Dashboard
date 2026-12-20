import hashlib
import hmac
import json

import pytest

import app as webhook_app

PUSH = {
    "ref": "refs/heads/feature/login",
    "pusher": {"name": "octocat"},
    "head_commit": {"timestamp": "2026-01-01T12:00:00Z"},
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    return webhook_app.app.test_client()


def sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def post(client, payload, event="push", headers=None):
    return client.post(
        "/webhook",
        data=json.dumps(payload),
        content_type="application/json",
        headers={"X-GitHub-Event": event, **(headers or {})},
    )


def counter_value(author, branch):
    return webhook_app.push_counter.labels(author=author, branch=branch)._value.get()


def test_health(client):
    assert client.get("/healthz").status_code == 200


def test_push_counts_full_branch_name(client):
    before = counter_value("octocat", "feature/login")
    resp = post(client, PUSH)
    assert resp.status_code == 200
    assert resp.get_json()["data"]["branch"] == "feature/login"
    assert counter_value("octocat", "feature/login") == before + 1


def test_branch_delete_has_no_head_commit(client):
    resp = post(client, {**PUSH, "head_commit": None})
    assert resp.status_code == 200
    assert resp.get_json()["data"]["timestamp"] is None


def test_ping_and_unsupported_events(client):
    assert post(client, {}, event="ping").status_code == 200
    assert post(client, PUSH, event="issues").status_code == 400


def test_missing_fields_is_400(client):
    assert post(client, {"ref": "refs/heads/main"}).status_code == 400


def test_signature_required_when_secret_set(client, monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cret")
    body = json.dumps(PUSH).encode()
    assert post(client, PUSH).status_code == 401
    assert (
        post(
            client, PUSH, headers={"X-Hub-Signature-256": sign(body, "wrong")}
        ).status_code
        == 401
    )
    assert (
        post(
            client, PUSH, headers={"X-Hub-Signature-256": sign(body, "s3cret")}
        ).status_code
        == 200
    )


def test_metrics_exposed(client):
    post(client, PUSH)
    assert b"github_push_total" in client.get("/metrics").data
