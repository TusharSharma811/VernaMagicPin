from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from store import ContextStore


AUTO_REPLY_MARKERS = (
    "thank you for contacting",
    "our team will respond shortly",
    "we have received your message",
)

OPT_OUT_MARKERS = (
    "stop messaging",
    "stop",
    "unsubscribe",
    "not interested",
)

OFF_TOPIC_KEYWORDS = (
    "gst",
    "tax",
    "loan",
    "insurance",
)


def decide_actions_for_tick(store: ContextStore, now: str, available_triggers: List[str]) -> List[Dict[str, Any]]:
    actions: List[Dict[str, Any]] = []
    for trigger_id in available_triggers:
        trigger = store.get_payload("trigger", trigger_id)
        if not trigger:
            continue
        suppression_key = trigger.get("suppression_key")
        if store.is_suppressed(suppression_key):
            continue
        action = build_action_from_trigger(store, trigger, now)
        if not action:
            continue
        store.mark_suppressed(suppression_key)
        store.start_conversation(action["conversation_id"], {
            "trigger_id": trigger.get("id"),
            "kind": trigger.get("kind"),
            "merchant_id": action.get("merchant_id"),
            "customer_id": action.get("customer_id"),
            "trigger_payload": trigger.get("payload", {}),
        })
        actions.append(action)
        if len(actions) >= 20:
            break
    return actions


def respond_to_reply(store: ContextStore, reply: Dict[str, Any]) -> Dict[str, Any]:
    message = (reply.get("message") or "").strip()
    message_l = message.lower()
    conversation_id = reply.get("conversation_id", "")
    merchant_id = reply.get("merchant_id")

    if is_commitment(message_l):
        return {
            "action": "send",
            "body": "Great, moving ahead now. I will share the first draft shortly. Any must-have detail before I send it?",
            "cta": "open_ended",
            "rationale": "Merchant committed; switching to action and only asking for final preference.",
        }

    if is_opt_out(message_l):
        return {"action": "end", "rationale": "Merchant opted out; ending conversation."}

    if is_auto_reply(message_l):
        auto_reply_count = store.increment_auto_reply(merchant_id)
        if auto_reply_count >= 4:
            return {"action": "end", "rationale": "Repeated auto-replies; ending conversation."}
        return {"action": "wait", "wait_seconds": 14400, "rationale": "Detected auto-reply; backing off."}

    if is_off_topic(message_l):
        return {
            "action": "send",
            "body": "That topic is outside what I can help with. Want me to continue with the last update?",
            "cta": "open_ended",
            "rationale": "Off-topic request; redirecting to the original thread.",
        }

    conversation = store.get_conversation(conversation_id)
    if conversation:
        kind = conversation.get("kind")
        if kind == "recall_due":
            response = handle_recall_reply(conversation, message)
            if response:
                return response
        if is_affirmative(message_l):
            return {
                "action": "send",
                "body": "Got it. I will draft the next step and share it shortly. Anything specific you want included?",
                "cta": "open_ended",
                "rationale": "Acknowledging acceptance and asking for a small preference to personalize.",
            }

    return {
        "action": "send",
        "body": "Thanks for the reply. Want me to proceed with a draft, or would you like to tweak the offer first?",
        "cta": "open_ended",
        "rationale": "Keeping momentum with a low-effort choice.",
    }


def handle_recall_reply(conversation: Dict[str, Any], message: str) -> Optional[Dict[str, Any]]:
    payload = conversation.get("trigger_payload", {})
    slots = payload.get("available_slots") or []
    choice = message.strip().lower()
    if choice in {"1", "2"} and len(slots) >= int(choice):
        slot = slots[int(choice) - 1]
        return {
            "action": "send",
            "body": f"Booked {slot.get('label')}. I will share confirmation details shortly.",
            "cta": "open_ended",
            "rationale": "Confirmed selected slot from the provided availability.",
        }
    return None


def build_action_from_trigger(store: ContextStore, trigger: Dict[str, Any], now: str) -> Optional[Dict[str, Any]]:
    merchant_id = trigger.get("merchant_id")
    customer_id = trigger.get("customer_id")
    merchant = store.get_payload("merchant", merchant_id) if merchant_id else None
    if not merchant:
        return None
    category = store.get_payload("category", merchant.get("category_slug", ""))
    customer = store.get_payload("customer", customer_id) if customer_id else None
    kind = trigger.get("kind", "")

    if kind == "research_digest":
        message = compose_research_message(category, merchant, trigger)
        template_name = "vera_research_digest_v1"
    elif kind == "recall_due":
        if not customer:
            return None
        message = compose_recall_message(category, merchant, customer, trigger)
        template_name = "vera_recall_due_v1"
    elif kind in {"perf_dip", "perf_spike"}:
        message = compose_performance_message(merchant, trigger)
        template_name = "vera_perf_update_v1"
    else:
        message = compose_generic_message(category, merchant, trigger)
        template_name = "vera_generic_update_v1"

    if not message:
        return None

    send_as = "merchant_on_behalf" if trigger.get("scope") == "customer" else "vera"
    suppression_key = trigger.get("suppression_key")
    conversation_id = make_conversation_id(trigger, merchant_id, customer_id, now)

    return {
        "conversation_id": conversation_id,
        "merchant_id": merchant_id,
        "customer_id": customer_id,
        "send_as": send_as,
        "trigger_id": trigger.get("id"),
        "template_name": template_name,
        "template_params": [],
        "body": message["body"],
        "cta": message["cta"],
        "suppression_key": suppression_key,
        "rationale": message["rationale"],
    }


def compose_research_message(category: Optional[Dict[str, Any]], merchant: Dict[str, Any], trigger: Dict[str, Any]) -> Dict[str, str]:
    digest = (category or {}).get("digest") or []
    top_item_id = (trigger.get("payload") or {}).get("top_item_id")
    item = next((d for d in digest if d.get("id") == top_item_id), None) or (digest[0] if digest else {})

    name = merchant.get("identity", {}).get("owner_first_name") or merchant.get("identity", {}).get("name", "")
    title = item.get("title", "New research item")
    source = item.get("source") or ""
    trial_n = item.get("trial_n")
    trial_bit = f" ({trial_n} patients)" if trial_n else ""
    rationale = "Research digest trigger with category item matched to merchant category."
    body = f"{name}, {title}{trial_bit}. Want me to pull the abstract and draft a patient-friendly note?"
    if source:
        body = f"{body} — {source}"

    return {"body": body.strip(), "cta": "open_ended", "rationale": rationale}


def compose_recall_message(category: Optional[Dict[str, Any]], merchant: Dict[str, Any], customer: Dict[str, Any], trigger: Dict[str, Any]) -> Dict[str, str]:
    customer_name = customer.get("identity", {}).get("name", "")
    merchant_name = merchant.get("identity", {}).get("name", "")
    offers = merchant.get("offers") or []
    active_offer = next((o for o in offers if o.get("status") == "active"), None)
    offer_text = active_offer.get("title") if active_offer else ""

    payload = trigger.get("payload") or {}
    slots = payload.get("available_slots") or []
    slot_labels = [slot.get("label") for slot in slots if slot.get("label")]

    slot_part = ""
    if slot_labels:
        slot_part = f"Slots: {', '.join(slot_labels[:2])}."

    offer_part = f" {offer_text}." if offer_text else ""

    body = (
        f"Hi {customer_name}, {merchant_name} here. Your recall is due." +
        f"{offer_part} {slot_part} Reply 1 or 2 to pick a slot, or suggest another time."
    )
    rationale = "Recall trigger with customer context and available slots."

    return {"body": body.strip(), "cta": "open_ended", "rationale": rationale}


def compose_performance_message(merchant: Dict[str, Any], trigger: Dict[str, Any]) -> Dict[str, str]:
    identity = merchant.get("identity", {})
    name = identity.get("owner_first_name") or identity.get("name", "")
    payload = trigger.get("payload") or {}
    metric = payload.get("metric", "metric")
    delta_pct = payload.get("delta_pct")
    window = payload.get("window", "")
    delta_display = f"{delta_pct * 100:.0f}%" if isinstance(delta_pct, (int, float)) else ""

    body = f"{name}, your {metric} moved {delta_display} over the last {window}. Want me to draft a quick response plan?"
    rationale = "Performance trigger with metric delta from payload."

    return {"body": body.strip(), "cta": "open_ended", "rationale": rationale}


def compose_generic_message(category: Optional[Dict[str, Any]], merchant: Dict[str, Any], trigger: Dict[str, Any]) -> Dict[str, str]:
    name = merchant.get("identity", {}).get("owner_first_name") or merchant.get("identity", {}).get("name", "")
    kind = trigger.get("kind", "update")
    body = f"{name}, quick {kind.replace('_', ' ')} update. Want a short draft you can review?"
    rationale = "Fallback message when no specialized template is available."
    return {"body": body.strip(), "cta": "open_ended", "rationale": rationale}


def make_conversation_id(trigger: Dict[str, Any], merchant_id: Optional[str], customer_id: Optional[str], now: str) -> str:
    base = trigger.get("id") or "conv"
    stamp = now.replace(":", "").replace("-", "")
    return f"{base}_{merchant_id or 'm'}_{customer_id or 'none'}_{stamp}"


def is_auto_reply(message: str) -> bool:
    return any(marker in message for marker in AUTO_REPLY_MARKERS)


def is_opt_out(message: str) -> bool:
    return any(marker in message for marker in OPT_OUT_MARKERS)


def is_off_topic(message: str) -> bool:
    return any(keyword in message for keyword in OFF_TOPIC_KEYWORDS)


def is_affirmative(message: str) -> bool:
    tokens = {"yes", "y", "ok", "okay", "sure", "send", "please"}
    return any(token in message.split() for token in tokens)


def is_commitment(message: str) -> bool:
    phrases = (
        "let's do it",
        "lets do it",
        "do it",
        "go ahead",
        "proceed",
        "ok lets do it",
        "ok let's do it",
        "yes do it",
        "start it",
        "go for it",
    )
    return any(phrase in message for phrase in phrases)
