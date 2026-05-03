from fastapi.testclient import TestClient

from app import app, STORE


client = TestClient(app)


def test_context_idempotency():
    STORE.reset()
    body = {
        "scope": "category",
        "context_id": "dentists",
        "version": 1,
        "payload": {"slug": "dentists"},
        "delivered_at": "2026-05-03T00:00:00Z",
    }
    response = client.post("/v1/context", json=body)
    assert response.status_code == 200
    duplicate = client.post("/v1/context", json=body)
    assert duplicate.status_code == 409


def test_tick_empty_actions():
    STORE.reset()
    response = client.post("/v1/tick", json={"now": "2026-05-03T00:00:00Z", "available_triggers": []})
    assert response.status_code == 200
    assert response.json() == {"actions": []}


def test_context_payload_too_large():
    STORE.reset()
    big_payload = {"blob": "x" * 600_000}
    body = {
        "scope": "category",
        "context_id": "dentists",
        "version": 1,
        "payload": big_payload,
        "delivered_at": "2026-05-03T00:00:00Z",
    }
    response = client.post("/v1/context", json=body)
    assert response.status_code == 413


def test_reply_auto_reply_ends_after_four():
    STORE.reset()
    payload = {
        "conversation_id": "conv_auto_1",
        "merchant_id": "m_001",
        "customer_id": None,
        "from_role": "merchant",
        "message": "Thank you for contacting us. Our team will respond shortly.",
        "received_at": "2026-05-03T00:00:00Z",
        "turn_number": 1,
    }
    for idx in range(1, 4):
        payload["conversation_id"] = f"conv_auto_{idx}"
        response = client.post("/v1/reply", json=payload)
        assert response.status_code == 200
        assert response.json()["action"] == "wait"
    payload["conversation_id"] = "conv_auto_4"
    response = client.post("/v1/reply", json=payload)
    assert response.status_code == 200
    assert response.json()["action"] == "end"


def test_reply_commitment_switches_to_action():
    STORE.reset()
    STORE.start_conversation("conv_commit", {"kind": "research_digest"})
    payload = {
        "conversation_id": "conv_commit",
        "merchant_id": "m_001",
        "customer_id": None,
        "from_role": "merchant",
        "message": "Ok lets do it. Whats next?",
        "received_at": "2026-05-03T00:00:00Z",
        "turn_number": 2,
    }
    response = client.post("/v1/reply", json=payload)
    assert response.status_code == 200
    assert response.json()["action"] == "send"
