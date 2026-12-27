# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Engineering lifecycle state machine.

RECEIVED -> DISCOVERING -> ANALYZING -> PLANNING -> AWAITING_AUTHORIZATION
-> EXECUTING -> VERIFYING -> COMPLETED
Plus: PAUSED, BLOCKED, FAILED, RECOVERING, CANCELLED, ROLLED_BACK.
Every transition is validated; illegal transitions raise TransitionError.
"""
from __future__ import annotations

STATES = [
    "RECEIVED", "DISCOVERING", "ANALYZING", "PLANNING",
    "AWAITING_AUTHORIZATION", "EXECUTING", "VERIFYING", "COMPLETED",
    "PAUSED", "BLOCKED", "FAILED", "RECOVERING", "CANCELLED", "ROLLED_BACK",
]

TRANSITIONS: dict[str, set[str]] = {
    "RECEIVED": {"DISCOVERING", "CANCELLED", "BLOCKED"},
    "DISCOVERING": {"ANALYZING", "FAILED", "BLOCKED", "CANCELLED", "PAUSED"},
    "ANALYZING": {"PLANNING", "FAILED", "BLOCKED", "CANCELLED", "PAUSED"},
    "PLANNING": {"AWAITING_AUTHORIZATION", "EXECUTING", "FAILED", "BLOCKED", "CANCELLED", "PAUSED"},
    "AWAITING_AUTHORIZATION": {"EXECUTING", "CANCELLED", "BLOCKED", "PAUSED"},
    "EXECUTING": {"VERIFYING", "FAILED", "RECOVERING", "PAUSED", "CANCELLED"},
    "VERIFYING": {"COMPLETED", "FAILED", "RECOVERING", "ROLLED_BACK"},
    "RECOVERING": {"EXECUTING", "VERIFYING", "FAILED", "ROLLED_BACK", "BLOCKED"},
    "PAUSED": {"DISCOVERING", "ANALYZING", "PLANNING", "AWAITING_AUTHORIZATION",
               "EXECUTING", "CANCELLED"},
    "BLOCKED": {"RECEIVED", "DISCOVERING", "PLANNING", "CANCELLED"},
    "FAILED": {"RECOVERING", "ROLLED_BACK", "CANCELLED"},
    "ROLLED_BACK": {"RECEIVED", "CANCELLED"},
    "COMPLETED": set(),
    "CANCELLED": set(),
}

TERMINAL = {"COMPLETED", "CANCELLED"}


class TransitionError(ValueError):
    pass


def can_transition(src: str, dst: str) -> bool:
    return dst in TRANSITIONS.get(src, set())


def validate_transition(src: str, dst: str) -> None:
    if src not in TRANSITIONS:
        raise TransitionError(f"unknown state: {src}")
    if dst not in TRANSITIONS[src]:
        raise TransitionError(f"illegal transition {src} -> {dst}")
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
