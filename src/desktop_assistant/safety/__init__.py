"""Safety: injection defence, policy, approvals, audit, PII, alerts and data control."""

from __future__ import annotations

from desktop_assistant.safety.alerts import AlertService, SafetyMonitor
from desktop_assistant.safety.approvals import Approval, ApprovalService
from desktop_assistant.safety.audit import AuditLog
from desktop_assistant.safety.data import CONFIRM_PHRASE, DataManager
from desktop_assistant.safety.injection import Finding, is_suspicious, scan, wrap_untrusted
from desktop_assistant.safety.pii import PIIRedactor
from desktop_assistant.safety.policy import MUTATING_ACTIONS, Decision, Policy

__all__ = [
    "CONFIRM_PHRASE",
    "MUTATING_ACTIONS",
    "AlertService",
    "Approval",
    "ApprovalService",
    "AuditLog",
    "DataManager",
    "Decision",
    "Finding",
    "PIIRedactor",
    "Policy",
    "SafetyMonitor",
    "is_suspicious",
    "scan",
    "wrap_untrusted",
]
