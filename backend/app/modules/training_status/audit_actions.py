"""Audit actions written by the training-status package.

They cover the week's sessions leaving the system as a calendar file.

Ids are stable forever: rows outlive the code. These actions carry no ``details``.
"""

import jasil.audit as jasil_audit

WEEK_CALENDAR_DOWNLOAD = jasil_audit.AuditAction(
    id="training_status.week_calendar.download",
    category=jasil_audit.Category.DATA_TRANSFER,
    severity=jasil_audit.Severity.LOW,
    description_key="audit.training_status.week_calendar.download",
    description_default="A user downloaded the sessions of their week as a calendar file",
)

ACTIONS: tuple[jasil_audit.AuditAction, ...] = (WEEK_CALENDAR_DOWNLOAD,)
