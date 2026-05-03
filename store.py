from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from typing import Any, Dict, Optional, Tuple


@dataclass
class ContextEntry:
    version: int
    payload: Dict[str, Any]


class ContextStore:
    def __init__(self) -> None:
        self._lock = Lock()
        self._contexts: Dict[Tuple[str, str], ContextEntry] = {}
        self._conversations: Dict[str, Dict[str, Any]] = {}
        self._suppression_keys: set[str] = set()
        self._auto_reply_counts: Dict[str, int] = {}

    def reset(self) -> None:
        with self._lock:
            self._contexts.clear()
            self._conversations.clear()
            self._suppression_keys.clear()
            self._auto_reply_counts.clear()

    def put_context(self, scope: str, context_id: str, version: int, payload: Dict[str, Any]) -> Tuple[bool, int]:
        with self._lock:
            key = (scope, context_id)
            current = self._contexts.get(key)
            if current and current.version >= version:
                return False, current.version
            self._contexts[key] = ContextEntry(version=version, payload=payload)
            return True, version

    def get_payload(self, scope: str, context_id: str) -> Optional[Dict[str, Any]]:
        entry = self._contexts.get((scope, context_id))
        return entry.payload if entry else None

    def counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
        for (scope, _context_id) in self._contexts.keys():
            counts[scope] = counts.get(scope, 0) + 1
        return counts

    def mark_suppressed(self, key: Optional[str]) -> None:
        if not key:
            return
        with self._lock:
            self._suppression_keys.add(key)

    def is_suppressed(self, key: Optional[str]) -> bool:
        if not key:
            return False
        return key in self._suppression_keys

    def start_conversation(self, conversation_id: str, data: Dict[str, Any]) -> None:
        with self._lock:
            self._conversations[conversation_id] = data

    def get_conversation(self, conversation_id: str) -> Optional[Dict[str, Any]]:
        return self._conversations.get(conversation_id)

    def update_conversation(self, conversation_id: str, updates: Dict[str, Any]) -> None:
        with self._lock:
            if conversation_id not in self._conversations:
                self._conversations[conversation_id] = {}
            self._conversations[conversation_id].update(updates)

    def increment_auto_reply(self, merchant_id: Optional[str]) -> int:
        if not merchant_id:
            return 0
        with self._lock:
            self._auto_reply_counts[merchant_id] = self._auto_reply_counts.get(merchant_id, 0) + 1
            return self._auto_reply_counts[merchant_id]
