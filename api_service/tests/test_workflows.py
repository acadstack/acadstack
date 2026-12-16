"""Unit tests for the approval workflow functions. No database needed."""

import pytest

import policy as P
import workflows as WF
from common import AcadStackException


def actor(*perms):
    return P.Actor(1, "u", "X", "CSE", frozenset(perms))


# ---- enrolment approval ----

ACA = actor("enrolments.edit:any", "enrolments.approve:any")
FAC = actor("enrolments.approve:own")
HOD = actor("enrolments.approve:own", "enrolments.approve:any")


@pytest.mark.parametrize("who,status,action,instr,adv,expected", [
    (ACA, "IPEN", "approve", False, False, "ENRO"),
    (ACA, "APEN", "reject", False, False, "ASREJ"),
    (FAC, "IPEN", "approve", True, False, "APEN"),
    (FAC, "IPEN", "reject", True, False, "IREJ"),
    (FAC, "APEN", "approve", False, True, "ENRO"),
    (FAC, "APEN", "reject", False, True, "AREJ"),
    (FAC, "IPEN", "approve", False, True, "ENRO"),   # C11: advisor skips the instructor step
    (FAC, "IPEN", "approve", True, True, "APEN"),
    (FAC, "APEN", "approve", True, True, "ENRO"),
    (FAC, "IPEN", "reject", True, True, "AREJ"),
    (HOD, "APEN", "approve", False, False, "ENRO"),
    (HOD, "APEN", "reject", False, False, "AREJ"),
])
def test_enrolment_next_status(who, status, action, instr, adv, expected):
    assert WF.enrolment_next_status(who, status, action, instr, adv) == expected


@pytest.mark.parametrize("who,status,instr,adv", [
    (FAC, "IPEN", False, False),   # unrelated faculty
    (HOD, "IPEN", False, False),   # HoD cannot take the instructor's step
    (FAC, "ENRO", True, True),     # both roles, nothing pending
    (actor(), "APEN", True, True),  # related but without the permission
])
def test_enrolment_refused(who, status, instr, adv):
    with pytest.raises(AcadStackException, match="cannot approve or reject"):
        WF.enrolment_next_status(who, status, "approve", instr, adv)


# ---- DC approval ----

SUP = actor("dc.edit:own")
DEPT = actor("dc.edit:dept")
DEAN = actor("dc.edit:any")


@pytest.mark.parametrize("who,old,new", [
    (SUP, None, "DRA"), (SUP, None, "SUB"), (SUP, "DRA", "DRA"), (SUP, "DRA", "SUB"),
    (SUP, "RTS", "SUB"), (SUP, "RTS", "RTS"), (SUP, "DRA", "DEL"),
    (DEPT, "SUB", "FTD"), (DEPT, "SUB", "RTS"), (DEPT, "RTH", "FTD"), (DEPT, "SUB", "SUB"),
    (DEAN, "FTD", "APP"), (DEAN, "FTD", "RTH"), (DEAN, "APP", "DEL"), (DEAN, "DRA", "APP"),
])
def test_dc_allowed(who, old, new):
    assert WF.dc_next_status(who, old, new) == new


@pytest.mark.parametrize("who,old,new", [
    (SUP, "DRA", "APP"), (SUP, "DRA", "FTD"), (SUP, None, "APP"), (SUP, "RTS", "RTH"),
    (DEPT, "SUB", "APP"), (DEPT, "SUB", "RTH"),
])
def test_dc_transition_refused(who, old, new):
    with pytest.raises(AcadStackException, match="Cannot change the DC status"):
        WF.dc_next_status(who, old, new)


@pytest.mark.parametrize("who,old", [(SUP, "SUB"), (SUP, "APP"), (DEPT, "FTD"),
                                     (DEPT, "DRA"), (DEPT, "APP")])
def test_dc_status_not_editable_by_scope(who, old):
    with pytest.raises(AcadStackException, match="Insufficient privileges"):
        WF.dc_next_status(who, old, old)


# ---- PhD progress report ----

MEMBER = actor("ppr.edit:own")
ACAD = actor("ppr.edit:any")


@pytest.mark.parametrize("who,old,new,author,chair", [
    (MEMBER, "DRA", "SUB", True, False), (MEMBER, "DRA", "DRA", True, False),
    (MEMBER, "RET", "SUB", True, False), (MEMBER, "SUB", "APP", False, True),
    (ACAD, "APP", "DRA", False, False), (ACAD, "SUB", "APP", False, True),
])
def test_ppr_allowed(who, old, new, author, chair):
    assert WF.ppr_next_status(who, old, new, author, chair) == new


@pytest.mark.parametrize("old,new,author,chair", [
    ("SUB", "DRA", True, False), ("DRA", "APP", False, True), ("APP", "DRA", False, True),
])
def test_ppr_member_transition_refused(old, new, author, chair):
    with pytest.raises(AcadStackException, match="Cannot change the report status"):
        WF.ppr_next_status(MEMBER, old, new, author, chair)


def test_chair_cannot_approve_own_report():
    with pytest.raises(AcadStackException, match="cannot approve their own"):
        WF.ppr_next_status(MEMBER, "SUB", "APP", True, True)


def test_academic_section_saves_an_approved_report():
    assert WF.ppr_next_status(ACAD, "APP", "APP", False, False) == "APP"


def test_only_the_author_submits_a_report():
    with pytest.raises(AcadStackException, match="Cannot change the report status"):
        WF.ppr_next_status(MEMBER, "DRA", "SUB", False, True)


@pytest.mark.parametrize("who", [MEMBER, ACAD])
def test_only_chair_approves_report(who):
    with pytest.raises(AcadStackException, match="Only DC chair"):
        WF.ppr_next_status(who, "SUB", "APP", True, False)


@pytest.mark.parametrize("who,status,author,chair,expected", [
    (MEMBER, "DRA", True, False, ["SUB"]), (MEMBER, "RET", True, False, ["SUB"]),
    (MEMBER, "SUB", True, False, []), (MEMBER, "SUB", False, True, ["APP"]),
    (MEMBER, "DRA", False, True, []), (ACAD, "SUB", False, False, ["DRA", "RET"]),
    (MEMBER, "SUB", True, True, []),
])
def test_ppr_allowed_statuses(who, status, author, chair, expected):
    assert WF.ppr_allowed_statuses(who, status, author, chair) == expected


@pytest.mark.parametrize("who,status,editable,expected", [
    (SUP, "DRA", True, ["SUB", "DEL"]), (SUP, "SUB", False, []),
    (DEPT, "SUB", True, ["DRA", "FTD", "RTS"]), (DEPT, "FTD", False, []),
    (DEAN, "FTD", True, ["DRA", "SUB", "RTS", "RTH", "APP", "DEL"]),
])
def test_dc_allowed_statuses(who, status, editable, expected):
    assert WF.dc_editable(who, status) == editable
    assert WF.dc_allowed_statuses(who, status) == expected
