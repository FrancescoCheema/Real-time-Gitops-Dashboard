import hashlib
import hmac
import logging
import os

from dateutil import parser as date_parser
from flask import Flask, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

app = Flask(__name__)

push_counter = Counter(
    "github_push_total", "Total GitHub push events", ["author", "branch"]
)
webhook_rejected = Counter(
    "github_webhook_rejected_total", "Webhook requests rejected", ["reason"]
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


def webhook_secret():
    return os.environ.get("WEBHOOK_SECRET", "")


def signature_valid(body: bytes, header: str | None) -> bool:
    """Check GitHub's X-Hub-Signature-256 header. Skipped when no secret is set."""
    secret = webhook_secret()
    if not secret:
        return True
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def branch_from_ref(ref: str) -> str:
    """refs/heads/feature/login -> feature/login"""
    return ref.removeprefix("refs/heads/").removeprefix("refs/tags/")


@app.route("/")
def index():
    return "Webhook listener is running.", 200


@app.route("/healthz")
def healthz():
    return jsonify(status="ok"), 200


@app.route("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


@app.route("/test_push")
def test_push():
    if os.environ.get("ENABLE_TEST_ROUTE", "true").lower() != "true":
        return jsonify(message="Not found"), 404
    push_counter.labels(author="test", branch="test-branch").inc()
    return "Test push counted!", 200


@app.route("/webhook", methods=["POST"])
def webhook():
    if not signature_valid(
        request.get_data(), request.headers.get("X-Hub-Signature-256")
    ):
        webhook_rejected.labels(reason="bad_signature").inc()
        return jsonify(message="Invalid signature"), 401

    event_type = request.headers.get("X-GitHub-Event")
    if event_type == "ping":
        return jsonify(message="pong"), 200
    if event_type != "push":
        webhook_rejected.labels(reason="unsupported_event").inc()
        return jsonify(message="Unsupported event type"), 400

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        webhook_rejected.labels(reason="bad_payload").inc()
        return jsonify(message="Invalid JSON payload"), 400

    try:
        author = payload["pusher"]["name"]
        branch = branch_from_ref(payload["ref"])
    except (KeyError, TypeError):
        webhook_rejected.labels(reason="bad_payload").inc()
        return jsonify(message="Missing pusher or ref"), 400

    # head_commit is null when a branch is deleted
    head_commit = payload.get("head_commit") or {}
    timestamp = head_commit.get("timestamp")
    if timestamp:
        timestamp = date_parser.parse(timestamp).isoformat()

    push_counter.labels(author=author, branch=branch).inc()
    event = {"type": "push", "author": author, "branch": branch, "timestamp": timestamp}
    log.info("Push received: %s", event)
    return jsonify(message="Push received", data=event), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
