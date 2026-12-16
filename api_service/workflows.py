"""The approval workflows: one plain function per chain.

Each takes the acting user, the record's current status, the requested
action or status and any facts about the record the caller looked up, and
returns the next status or raises AcadStackException. They never touch the
database or the session.
"""

from common import AcadStackException


def enrolment_next_status(actor, status, action, is_instructor, is_advisor):
    """Enrolment approval: the course coordinator approves IPEN -> APEN,
    then the batch advisor APEN -> ENRO. ``action`` is "approve"; anything
    else rejects."""
    approve = action == "approve"
    if actor.has("enrolments.edit:any"):
        return "ENRO" if approve else "ASREJ"
    # Instructors and batch advisors approve their step through
    # enrolments.approve:own.
    own = actor.has("enrolments.approve:own")
    # User is course instructor
    if own and is_instructor and not is_advisor:
        return "APEN" if approve else "IREJ"
    # User is batch advisor
    if own and is_advisor and not is_instructor:
        return "ENRO" if approve else "AREJ"
    # User is both instructor and batch advisor
    if own and is_instructor and is_advisor and status == "IPEN":
        return "APEN" if approve else "AREJ"
    if own and is_instructor and is_advisor and status == "APEN":
        return "ENRO" if approve else "AREJ"
    # Advisor's step for any enrolment
    if actor.has("enrolments.approve:any") and status == "APEN":
        return "ENRO" if approve else "AREJ"
    raise AcadStackException("You cannot approve or reject one or more of the selected "
                             "requests at this stage: only the course instructor, then the "
                             "student's advisor, can act on a request.")


# DC statuses each scope of dc.edit may change, and the statuses it may
# move them to: the supervisor drafts (or deletes the draft) and submits to
# the HoD, the HoD forwards to the Dean or returns to the supervisor.
# dc.edit:any (Dean, academic section) makes any change, including approving.
_DC_STEPS = {
    "own": ({None, "DRA", "RTS"}, {"DRA", "SUB", "DEL"}),
    "dept": ({None, "SUB", "RTH"}, {"DRA", "SUB", "FTD", "RTS"}),
}


def dc_next_status(actor, old_status, requested):
    """DC approval: DRA -> SUB (supervisor), SUB -> FTD or RTS (HoD),
    FTD -> APP or RTH (Dean). ``old_status`` is None for a new DC."""
    if actor.has("dc.edit:any"):
        return requested
    steps = [s for scope, s in _DC_STEPS.items() if actor.has(f"dc.edit:{scope}")]
    if not any(old_status in editable for editable, _ in steps):
        raise AcadStackException("Insufficient privileges to change  "
                                 "Please contact academic section.")
    if requested != old_status and \
            not any(old_status in editable and requested in targets
                    for editable, targets in steps):
        raise AcadStackException(f"Cannot change the DC status from {old_status} "
                                 f"to {requested}!")
    return requested


_DC_STATUSES = ("DRA", "SUB", "FTD", "RTS", "RTH", "APP", "DEL")


def dc_editable(actor, status):
    """Whether ``actor``'s dc.edit scopes let it change a DC in ``status``.
    The caller checks that the scope covers the DC (supervisor, HoD)."""
    return actor.has("dc.edit:any") or \
        any(actor.has(f"dc.edit:{scope}") and status in editable
            for scope, (editable, _) in _DC_STEPS.items())


def dc_allowed_statuses(actor, status):
    """The statuses dc_next_status lets ``actor`` move a DC in ``status``
    to, in workflow order. The caller checks the scope, as for dc_editable."""
    if actor.has("dc.edit:any"):
        targets = set(_DC_STATUSES)
    else:
        targets = set()
        for scope, (editable, tgts) in _DC_STEPS.items():
            if actor.has(f"dc.edit:{scope}") and status in editable:
                targets |= tgts
    return [s for s in _DC_STATUSES if s in targets and s != status]


# Progress report steps: the report's author (a DC member) submits a draft
# or a returned report; the student's DC chair approves a submitted one,
# unless the chair wrote it.
_PPR_STATUSES = ("DRA", "SUB", "RET", "APP")
_PPR_AUTHOR_STEPS = ("DRA>SUB", "RET>SUB")
_PPR_CHAIR_STEPS = ("SUB>APP",)


def _ppr_step_allowed(actor, old_status, requested, is_author, is_chair):
    step = f"{old_status}>{requested}"
    return actor.has("ppr.edit:any") or \
        (is_author and step in _PPR_AUTHOR_STEPS) or \
        (is_chair and not is_author and step in _PPR_CHAIR_STEPS)


def ppr_next_status(actor, old_status, requested, is_author, is_chair):
    """PhD progress report: the author submits the draft or a returned
    report (DRA/RET -> SUB) and the DC chair approves it (SUB -> APP).
    ppr.edit:any makes any change, but only the DC chair may approve a
    report, and not one the chair wrote. Saving a report without changing
    its status is not a step."""
    if old_status == requested:
        return requested
    if requested == "APP" and not is_chair:
        raise AcadStackException("Only DC chair can approve the report!")
    if requested == "APP" and is_author:
        raise AcadStackException("The DC chair cannot approve their own report!")
    if not _ppr_step_allowed(actor, old_status, requested, is_author, is_chair):
        raise AcadStackException("Cannot change the report status!")
    return requested


def ppr_allowed_statuses(actor, status, is_author, is_chair):
    """The statuses ppr_next_status lets ``actor`` move a report in
    ``status`` to."""
    return [s for s in _PPR_STATUSES if s != status and
            (s != "APP" or (is_chair and not is_author)) and
            _ppr_step_allowed(actor, status, s, is_author, is_chair)]
