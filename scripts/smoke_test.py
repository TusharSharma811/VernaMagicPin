import argparse
import json
from pathlib import Path

import requests


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def post_context(base_url: str, scope: str, context_id: str, payload: dict, version: int = 1):
    body = {
        "scope": scope,
        "context_id": context_id,
        "version": version,
        "payload": payload,
        "delivered_at": "2026-05-03T00:00:00Z",
    }
    response = requests.post(f"{base_url}/v1/context", json=body, timeout=10)
    response.raise_for_status()
    return response.json()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8080")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[1]
    expanded = root / "expanded"
    if not expanded.exists():
        print("Expanded dataset not found. Run dataset/generate_dataset.py first.")
        return 1

    category = load_json(expanded / "categories" / "dentists.json")
    merchant = load_json(expanded / "merchants" / "m_001_drmeera_dentist_delhi.json")
    customer = load_json(expanded / "customers" / "c_001_priya_for_m001.json")
    trigger = load_json(expanded / "triggers" / "trg_003_recall_due_priya.json")

    post_context(args.base_url, "category", "dentists", category)
    post_context(args.base_url, "merchant", merchant["merchant_id"], merchant)
    post_context(args.base_url, "customer", customer["customer_id"], customer)
    post_context(args.base_url, "trigger", trigger["id"], trigger)

    tick_body = {
        "now": "2026-11-01T10:00:00Z",
        "available_triggers": [trigger["id"]],
    }
    tick_response = requests.post(f"{args.base_url}/v1/tick", json=tick_body, timeout=10)
    print("Tick response:", tick_response.json())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
