"""Characterization tests for doctoral committee (DC) save and PhD progress
reports.

Tests whose name starts with a bug code (C9, ...) pin behaviour that
looks wrong; flip them when fixing it.
"""

import pytest

import models as M
from conftest import make_user


@pytest.fixture
def people(db):
    return {
        "stu": make_user("stu", role="STU", degree="PHD"),
        "sup": make_user("sup", role="FAC"),
        "cp": make_user("cp", role="FAC"),
        "mem": make_user("mem", role="FAC"),
    }


def dc_payload(p, **extra):
    return {"student": {"user_id": p["stu"].id},
            "members": [{"role": "SU", "user_id": p["sup"].id},
                        {"role": "CP", "user_id": p["cp"].id},
                        {"role": "ME", "user_id": p["mem"].id}],
            "effective_from": "2026-01-01", "status": "DRA", **extra}


async def dc_create(client, payload):
    res = await client.post("/acadstack/dc_create", json=payload)
    return res.status_code, await res.get_json()


async def dc_update(client, dc_id, payload):
    res = await client.post(f"/acadstack/dc_update/{dc_id}", json=payload)
    return res.status_code, await res.get_json()


def make_dc(p, status="DRA", effective_from="2026-01-01"):
    dc = M.DcForStudent.create(student=p["stu"], status=status, effective_from=effective_from)
    for role, key in (("SU", "sup"), ("CP", "cp"), ("ME", "mem")):
        M.DcMember.create(dc=dc, member=p[key], role=role)
    return dc


# ---- dc_create / dc_update ----

async def test_c9_new_dc_is_saved_and_returned(client, auth, people):
    await auth.login("sup")
    status, body = await dc_create(client, dc_payload(people))
    assert status == 200
    dc = M.DcForStudent.get()
    assert (body["status"], body["body"]["id"]) == ("OK", dc.id)
    assert (dc.student_id, dc.status) == (people["stu"].id, "DRA")
    assert sorted(m.role for m in dc.dc_members) == ["CP", "ME", "SU"]
    assert [m.milestone for m in dc.acad_milestones] == ["DC Proposed"]


@pytest.mark.parametrize("drop_role", ["SU", "CP", "ME"])
async def test_supervisor_chair_and_member_are_required(client, auth, people, drop_role):
    payload = dc_payload(people)
    payload["members"] = [m for m in payload["members"] if m["role"] != drop_role]
    await auth.login("sup")
    _, body = await dc_create(client, payload)
    assert body["status"] == "ERROR"
    assert "supervisor" in body["body"]
    assert M.DcForStudent.select().count() == 0


async def test_faculty_must_be_the_supervisor(client, auth, people):
    await auth.login("mem")
    _, body = await dc_create(client, dc_payload(people))
    assert body["status"] == "ERROR"
    assert M.DcForStudent.select().count() == 0


async def test_supervisor_must_be_faculty(client, auth, people):
    M.User.update(role="HOD").where(M.User.id == people["sup"].id).execute()
    make_user("aca", role="ACA")
    await auth.login("aca")
    _, body = await dc_create(client, dc_payload(people))
    assert body == {"status": "ERROR", "body": "The supervisor must be an instructor!"}


async def test_supervisor_must_be_from_students_department(client, auth, people):
    M.Person.update(dept_name="MEC").where(M.Person.id == people["sup"].person_id).execute()
    await auth.login("sup")
    _, body = await dc_create(client, dc_payload(people))
    assert body["body"] == "Supervisor and student must be from same department!"


async def test_hod_of_other_department_cannot_save(client, auth, people):
    make_user("hod", role="HOD", dept_name="MEC")
    await auth.login("hod")
    _, body = await dc_create(client, dc_payload(people))
    assert body["body"] == "Only the head of the student's department can make changes!"


async def test_overlapping_dc_dates_are_rejected(client, auth, people):
    dc = make_dc(people, effective_from="2025-06-01")
    M.DcForStudent.update(effective_to="2026-06-01").where(M.DcForStudent.id == dc.id).execute()
    await auth.login("sup")
    _, body = await dc_create(client, dc_payload(people))
    assert body["body"] == "DC dates overlap with an existing DC of the same student!"


async def test_existing_dc_enclosing_the_new_dates_overlaps(client, auth, people):
    dc = make_dc(people, effective_from="2025-06-01")
    M.DcForStudent.update(effective_to="2027-01-01").where(M.DcForStudent.id == dc.id).execute()
    await auth.login("sup")
    _, body = await dc_create(client, dc_payload(people, effective_to="2026-06-01"))
    assert body["body"] == "DC dates overlap with an existing DC of the same student!"


async def test_open_ended_existing_dc_overlaps_later_dcs(client, auth, people):
    make_dc(people, effective_from="2025-06-01")
    await auth.login("sup")
    _, body = await dc_create(client, dc_payload(people))
    assert body["body"] == "DC dates overlap with an existing DC of the same student!"
    assert M.DcForStudent.select().count() == 1


async def test_deleted_dc_does_not_block_the_dates(client, auth, people):
    make_dc(people, status="DEL")
    await auth.login("sup")
    _, body = await dc_create(client, dc_payload(people))
    assert body["status"] == "OK", body
    assert M.DcForStudent.select().count() == 2


async def test_duplicate_dc_gets_a_clear_message(client, auth, people):
    make_dc(people, status="DEL")
    make_user("aca", role="ACA")
    await auth.login("aca")
    _, body = await dc_create(client, dc_payload(people, effective_to="2026-03-01"))
    dc_id = body["body"]["id"]
    _, body = await dc_update(client, dc_id, dc_payload(
        people, status="DEL", txn_no=1,
        members=dc_members_payload(M.DcForStudent.get_by_id(dc_id))))
    assert body == {"status": "ERROR",
                    "body": "Duplicate record! Please check existing DC for the student."}


async def test_student_cannot_save(client, auth, people):
    await auth.login("stu")
    _, body = await dc_create(client, dc_payload(people))
    assert body["status"] == "ERROR"


async def test_faculty_cannot_edit_submitted_dc(client, auth, people):
    dc = make_dc(people, status="SUB")
    await auth.login("sup")
    _, body = await dc_update(client, dc.id, dc_payload(people, txn_no=1))
    assert body["status"] == "ERROR"
    assert "Insufficient privileges" in body["body"]


async def test_c9_approving_dc_adds_milestone(client, auth, people):
    dc = make_dc(people, status="SUB")
    members = [{"id": m.id, "txn_no": m.txn_no, "role": m.role, "user_id": m.member_id}
               for m in dc.dc_members]
    make_user("aca", role="ACA")
    await auth.login("aca")
    status, body = await dc_update(client, dc.id, dc_payload(people, txn_no=1,
                                                    status="APP", members=members))
    assert (status, body["body"]["status"]) == (200, "APP")
    dc = M.DcForStudent.get_by_id(dc.id)
    assert (dc.status, dc.txn_no) == ("APP", 2)
    assert [m.milestone for m in dc.acad_milestones] == ["DC Approved"]


def dc_members_payload(dc):
    return [{"id": m.id, "txn_no": m.txn_no, "role": m.role, "user_id": m.member_id}
            for m in dc.dc_members]


@pytest.mark.parametrize("status", ["APP", "FTD"])
async def test_supervisor_cannot_approve_own_draft_dc(client, auth, people, status):
    dc = make_dc(people)
    await auth.login("sup")
    _, body = await dc_update(client, dc.id, dc_payload(people, txn_no=1, status=status,
                                               members=dc_members_payload(dc)))
    assert body == {"status": "ERROR",
                    "body": f"Cannot change the DC status from DRA to {status}!"}
    assert M.DcForStudent.get_by_id(dc.id).status == "DRA"


async def test_supervisor_submits_draft_dc(client, auth, people):
    dc = make_dc(people)
    await auth.login("sup")
    _, body = await dc_update(client, dc.id, dc_payload(people, txn_no=1, status="SUB",
                                               members=dc_members_payload(dc)))
    assert body["body"]["status"] == "SUB"


@pytest.mark.parametrize("status,allowed", [("FTD", True), ("RTS", True), ("APP", False)])
async def test_hod_forwards_or_returns_submitted_dc(client, auth, people, status, allowed):
    dc = make_dc(people, status="SUB")
    make_user("hod", role="HOD")
    await auth.login("hod")
    _, body = await dc_update(client, dc.id, dc_payload(people, txn_no=1, status=status,
                                               members=dc_members_payload(dc)))
    assert (body["status"] == "OK") == allowed
    assert M.DcForStudent.get_by_id(dc.id).status == (status if allowed else "SUB")


# ---- progress reports ----

async def ppr_create(client, payload):
    return await (await client.post("/acadstack/ppr_create", json=payload)).get_json()


async def ppr_update(client, ppr_id, payload):
    return await (await client.post(f"/acadstack/ppr_update/{ppr_id}", json=payload)).get_json()


def make_ppr(p, dc, status="DRA", acad_session="2026-I"):
    dcm = M.DcMember.get((M.DcMember.dc == dc) & (M.DcMember.member == p["mem"]))
    return M.PhDProgressReport.create(student=p["stu"], dc_member=dcm, status=status,
                                      acad_session=acad_session, note="n")


@pytest.mark.parametrize("status", ["DRA", "SUB"])
async def test_dc_member_creates_draft_or_submitted_report(client, auth, people, status):
    dc = make_dc(people, status="APP")
    await auth.login("mem")
    body = await ppr_create(client, {"student": people["stu"].id, "acad_session": "2026-I",
                                     "note": "fine", "status": status})
    assert body["status"] == "OK"
    ppr = M.PhDProgressReport.get()
    assert (ppr.status, ppr.note) == (status, "fine")
    assert ppr.dc_member.dc_id == dc.id
    assert (body["body"]["id"], body["body"]["can_edit"]) == (ppr.id, status == "DRA")


async def test_new_report_cannot_start_approved(client, auth, people):
    make_dc(people, status="APP")
    await auth.login("mem")
    body = await ppr_create(client, {"student": people["stu"].id, "acad_session": "2026-I",
                                     "note": "x", "status": "APP"})
    assert body["status"] == "ERROR"
    assert M.PhDProgressReport.select().count() == 0


async def test_report_uses_the_membership_of_that_students_dc(client, auth, people):
    other_stu = make_user("stu2", role="STU", degree="PHD")
    other_dc = M.DcForStudent.create(student=other_stu, status="APP")
    M.DcMember.create(dc=other_dc, member=people["mem"], role="ME")
    dc = make_dc(people, status="APP")
    await auth.login("mem")
    await ppr_create(client, {"student": people["stu"].id, "acad_session": "2026-I", "note": "x"})
    assert M.PhDProgressReport.get().dc_member.dc_id == dc.id


async def test_create_rejects_an_existing_report(client, auth, people):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc)
    await auth.login("mem")
    body = await ppr_create(client, {"id": ppr.id, "student": people["stu"].id,
                                     "acad_session": "2026-II", "note": "x"})
    assert body["status"] == "ERROR"
    assert M.PhDProgressReport.select().count() == 1


async def test_duplicate_report_is_rejected(client, auth, people):
    dc = make_dc(people, status="APP")
    make_ppr(people, dc)
    await auth.login("mem")
    body = await ppr_create(client, {"student": people["stu"].id, "acad_session": "2026-I",
                                   "note": "again"})
    assert body["status"] == "ERROR"
    assert "already submitted" in body["body"]


async def test_non_member_cannot_create_report(client, auth, people):
    make_dc(people, status="APP")
    make_user("fac", role="FAC")
    await auth.login("fac")
    body = await ppr_create(client, {"student": people["stu"].id, "acad_session": "2026-I",
                                   "note": "x"})
    assert body == {"status": "ERROR",
                    "body": "You must be a member of the student's approved DC!"}


@pytest.mark.parametrize("status", ["DRA", "SUB", "FTD"])
async def test_reports_are_written_only_on_an_approved_dc(client, auth, people, status):
    make_dc(people, status=status)
    await auth.login("mem")
    body = await ppr_create(client, {"student": people["stu"].id, "acad_session": "2026-I",
                                     "note": "x"})
    assert body["status"] == "ERROR"
    assert M.PhDProgressReport.select().count() == 0


async def test_one_report_per_member_and_session_across_dcs(client, auth, people):
    old = make_dc(people, status="APP", effective_from="2024-01-01")
    make_ppr(people, old)
    M.DcForStudent.update(effective_to="2025-12-31").where(M.DcForStudent.id == old.id).execute()
    make_dc(people, status="APP", effective_from="2026-01-01")
    await auth.login("mem")
    body = await ppr_create(client, {"student": people["stu"].id, "acad_session": "2026-I",
                                     "note": "again"})
    assert body["status"] == "ERROR"
    assert M.PhDProgressReport.select().count() == 1


async def test_chair_of_an_older_dc_cannot_approve(client, auth, people):
    old = make_dc(people, status="APP", effective_from="2024-01-01")
    M.DcForStudent.update(effective_to="2025-12-31").where(M.DcForStudent.id == old.id).execute()
    new = M.DcForStudent.create(student=people["stu"], status="APP", effective_from="2026-01-01")
    new_chair = make_user("cp2", role="FAC")
    for role, user in (("SU", people["sup"]), ("CP", new_chair), ("ME", people["mem"])):
        M.DcMember.create(dc=new, member=user, role=role)
    ppr = make_ppr(people, new, status="SUB")
    await auth.login("cp")
    body = await ppr_update(client, ppr.id, {"status": "APP", "txn_no": 1})
    assert body["status"] == "ERROR"
    assert M.PhDProgressReport.get_by_id(ppr.id).status == "SUB"
    await auth.logout()
    await auth.login("cp2")
    body = await ppr_update(client, ppr.id, {"status": "APP", "txn_no": 1})
    assert body["status"] == "OK", body


async def test_chair_cannot_approve_own_report(client, auth, people):
    dc = make_dc(people, status="APP")
    cp_member = M.DcMember.get((M.DcMember.dc == dc) & (M.DcMember.role == "CP"))
    ppr = M.PhDProgressReport.create(student=people["stu"], dc_member=cp_member,
                                     status="SUB", acad_session="2026-I", note="n")
    await auth.login("cp")
    body = await ppr_update(client, ppr.id, {"status": "APP", "txn_no": 1})
    assert body == {"status": "ERROR", "body": "The DC chair cannot approve their own report!"}


async def test_academic_section_edits_an_approved_report(client, auth, people):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc, status="APP")
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await ppr_update(client, ppr.id, {"status": "APP", "note": "corrected",
                                             "txn_no": 1})
    assert body["status"] == "OK", body
    assert M.PhDProgressReport.get_by_id(ppr.id).note == "corrected"


async def test_student_cannot_save_report(client, auth, people):
    make_dc(people, status="APP")
    await auth.login("stu")
    body = await ppr_create(client, {"student": people["stu"].id, "acad_session": "2026-I",
                                   "note": "x"})
    assert body["status"] == "ERROR"
    assert M.PhDProgressReport.select().count() == 0


@pytest.mark.parametrize("old,new,allowed", [
    ("DRA", "SUB", True), ("SUB", "DRA", False), ("DRA", "APP", False),
    ("APP", "DRA", False), ("DRA", "DRA", True),
])
async def test_member_status_transitions(client, auth, people, old, new, allowed):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc, status=old)
    await auth.login("mem")
    body = await ppr_update(client, ppr.id, {"student": people["stu"].id,
                                   "status": new, "txn_no": 1})
    assert (body["status"] == "OK") == allowed
    assert M.PhDProgressReport.get_by_id(ppr.id).status == (new if allowed else old)


async def test_chair_approves_submitted_report(client, auth, people):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc, status="SUB")
    await auth.login("cp")
    body = await ppr_update(client, ppr.id, {"student": people["stu"].id,
                                   "status": "APP", "txn_no": 1})
    assert body["status"] == "OK"
    assert M.PhDProgressReport.get_by_id(ppr.id).status == "APP"


async def test_non_chair_member_cannot_approve_report(client, auth, people):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc, status="SUB")
    await auth.login("mem")
    body = await ppr_update(client, ppr.id, {"student": people["stu"].id,
                                   "status": "APP", "txn_no": 1})
    assert body == {"status": "ERROR", "body": "Only DC chair can approve the report!"}
    assert M.PhDProgressReport.get_by_id(ppr.id).status == "SUB"


# ---- create vs update ----

async def test_create_rejects_an_existing_dc(client, auth, people):
    dc = make_dc(people)
    await auth.login("sup")
    _, body = await dc_create(client, dc_payload(people, id=dc.id, txn_no=1, status="SUB",
                                                effective_from="2027-01-01"))
    assert body["status"] == "ERROR"
    assert M.DcForStudent.get_by_id(dc.id).status == "DRA"
    assert M.DcForStudent.select().count() == 1


async def test_new_dc_cannot_start_approved(client, auth, people):
    make_user("aca", role="ACA")
    await auth.login("aca")
    _, body = await dc_create(client, dc_payload(people, status="APP"))
    assert body["status"] == "ERROR"
    assert M.DcForStudent.select().count() == 0


async def test_update_keeps_the_student(client, auth, people):
    dc = make_dc(people)
    other = make_user("stu2", role="STU", degree="PHD")
    await auth.login("sup")
    payload = dc_payload(people, txn_no=1, remarks="r", members=dc_members_payload(dc))
    payload["student"] = {"user_id": other.id}
    _, body = await dc_update(client, dc.id, payload)
    assert body["status"] == "OK", body
    dc = M.DcForStudent.get_by_id(dc.id)
    assert (dc.student_id, dc.remarks) == (people["stu"].id, "r")


async def test_update_cannot_touch_a_member_of_another_dc(client, auth, people):
    dc = make_dc(people)
    other_stu = make_user("stu2", role="STU", degree="PHD")
    other_dc = M.DcForStudent.create(student=other_stu, status="DRA", effective_from="2026-01-01")
    foreign = M.DcMember.create(dc=other_dc, member=people["cp"], role="ME")
    members = dc_members_payload(dc) + [{"id": foreign.id, "txn_no": 1, "role": "ME",
                                         "user_id": people["cp"].id, "is_deleted": True}]
    await auth.login("sup")
    _, body = await dc_update(client, dc.id, dc_payload(people, txn_no=1, members=members))
    assert body["status"] == "ERROR"
    assert M.DcMember.get_by_id(foreign.id).is_deleted is False


async def test_update_of_an_unknown_dc(client, auth, people):
    await auth.login("sup")
    _, body = await dc_update(client, 999, dc_payload(people, txn_no=1))
    assert body == {"status": "ERROR", "body": "No such DC!"}


async def test_member_expertise_is_saved(client, auth, people):
    payload = dc_payload(people)
    payload["members"][2]["expertise"] = "Graphs"
    await auth.login("sup")
    _, body = await dc_create(client, payload)
    assert [m["expertise"] for m in body["body"]["members"] if m["role"] == "ME"] == ["Graphs"]


async def test_dc_find_hides_deleted_dcs_unless_asked(client, auth, people):
    live = make_dc(people)
    gone = make_dc(people, status="DEL", effective_from="2020-01-01")
    make_user("aca", role="ACA")
    await auth.login("aca")
    for crit, found in (({}, [live.id]), ({"status": "DEL"}, [gone.id])):
        body = await (await client.post("/acadstack/dc_find", json={
            "student_id": people["stu"].id, **crit})).get_json()
        assert [d["id"] for d in body["body"]] == found


@pytest.mark.parametrize("who,role,status,can_edit,actions", [
    ("sup", None, "DRA", True, ["SUB", "DEL"]),
    ("sup", None, "SUB", False, []),
    ("mem", None, "DRA", False, []),
    ("hod", "HOD", "SUB", True, ["DRA", "FTD", "RTS"]),
    ("aca", "ACA", "FTD", True, ["DRA", "SUB", "RTS", "RTH", "APP", "DEL"]),
    ("stu", None, "DRA", False, []),
])
async def test_dc_view_tells_what_the_user_may_do(client, auth, people, who, role, status,
                                                  can_edit, actions):
    dc = make_dc(people, status=status)
    if role:
        make_user(who, role=role)
    await auth.login(who)
    body = (await (await client.get(f"/acadstack/dc_view/{dc.id}")).get_json())["body"]
    assert (body["can_edit"], body["actions"]) == (can_edit, actions)


# ---- progress report update / delete / view ----

async def test_other_member_cannot_change_a_report(client, auth, people):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc)
    await auth.login("sup")
    body = await ppr_update(client, ppr.id, {"note": "mine now", "txn_no": 1})
    assert body["status"] == "ERROR"
    assert M.PhDProgressReport.get_by_id(ppr.id).note == "n"


async def test_update_keeps_student_author_and_session(client, auth, people):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc)
    other = make_user("stu2", role="STU", degree="PHD")
    cp_member = M.DcMember.get((M.DcMember.dc == dc) & (M.DcMember.role == "CP"))
    await auth.login("mem")
    body = await ppr_update(client, ppr.id, {"student": other.id, "dc_member": cp_member.id,
                                             "acad_session": "2030-I", "note": "edited",
                                             "is_satisfactory": True, "txn_no": 1})
    assert body["status"] == "OK", body
    ppr = M.PhDProgressReport.get_by_id(ppr.id)
    assert (ppr.student_id, ppr.dc_member.member_id, ppr.acad_session) == \
        (people["stu"].id, people["mem"].id, "2026-I")
    assert (ppr.note, ppr.is_satisfactory) == ("edited", True)


async def test_author_resubmits_returned_report(client, auth, people):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc, status="RET")
    await auth.login("mem")
    body = await ppr_update(client, ppr.id, {"status": "SUB", "note": "fixed", "txn_no": 1})
    assert body["status"] == "OK", body
    assert M.PhDProgressReport.get_by_id(ppr.id).status == "SUB"


async def test_submitted_report_text_is_frozen_for_the_author(client, auth, people):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc, status="SUB")
    await auth.login("mem")
    body = await ppr_update(client, ppr.id, {"note": "late edit", "txn_no": 1})
    assert body["body"]["can_edit"] is False
    assert M.PhDProgressReport.get_by_id(ppr.id).note == "n"


@pytest.mark.parametrize("who,status,deleted", [
    ("mem", "DRA", True), ("mem", "SUB", False), ("cp", "DRA", False),
])
async def test_only_the_author_deletes_a_draft_report(client, auth, people, who, status, deleted):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc, status=status)
    await auth.login(who)
    body = await (await client.post(f"/acadstack/ppr_delete/{ppr.id}")).get_json()
    assert (body["status"] == "OK") == deleted
    assert M.PhDProgressReport.select().count() == (0 if deleted else 1)


async def test_ppr_get_tells_what_the_user_may_do(client, auth, people):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc, status="SUB")
    for who, expected in (("mem", (False, False, [])), ("cp", (False, False, ["APP"]))):
        await auth.login(who)
        body = (await (await client.get(f"/acadstack/ppr_get/{ppr.id}")).get_json())["body"]
        assert (body["can_edit"], body["can_delete"], body["actions"]) == expected, who
        await auth.logout()


async def test_student_reads_only_own_approved_reports(client, auth, people):
    dc = make_dc(people, status="APP")
    approved = make_ppr(people, dc, status="APP")
    draft = make_ppr(people, dc, status="DRA", acad_session="2026-II")
    await auth.login("stu")
    own = await (await client.get(f"/acadstack/student_pprs/{people['stu'].id}")).get_json()
    assert [r["id"] for r in own["body"]] == [approved.id]
    one = await (await client.get(f"/acadstack/ppr_get/{approved.id}")).get_json()
    assert one["body"]["id"] == approved.id
    hidden = await (await client.get(f"/acadstack/ppr_get/{draft.id}")).get_json()
    assert hidden == {"status": "ERROR", "body": "No such progress report!"}
    assert not M.User.get_by_id(people["stu"].id).is_locked


@pytest.mark.parametrize("url", ["ppr_get/{ppr}", "student_pprs/{stu}"])
async def test_student_reading_anothers_reports_is_reported_and_locked(client, auth, people, url):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc, status="APP")
    stu2 = make_user("stu2", role="STU", degree="PHD")
    await auth.login("stu2")
    path = url.format(ppr=ppr.id, stu=people["stu"].id)
    body = await (await client.get(f"/acadstack/{path}")).get_json()
    assert body["status"] == "ERROR" and "reported" in body["body"]
    assert M.User.get_by_id(stu2.id).is_locked


async def test_student_can_view_only_own_dc(client, auth, people):
    dc = make_dc(people)
    other = make_user("stu2", role="STU", degree="PHD")
    other_dc = M.DcForStudent.create(student=other, status="DRA", effective_from="2026-01-01")
    await auth.login("stu")
    own = await (await client.get(f"/acadstack/dc_view/{dc.id}")).get_json()
    assert own["body"]["id"] == dc.id
    body = await (await client.get(f"/acadstack/dc_view/{other_dc.id}")).get_json()
    assert body == {"status": "ERROR", "body": "No such DC, or you may not see it."}
    found = await (await client.post("/acadstack/dc_find",
                                     json={"student_id": other.id})).get_json()
    assert [d["id"] for d in found["body"]] == [dc.id]


async def test_academic_section_can_make_any_transition(client, auth, people):
    dc = make_dc(people, status="APP")
    ppr = make_ppr(people, dc, status="APP")
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await ppr_update(client, ppr.id, {"student": people["stu"].id,
                                   "status": "DRA", "txn_no": 1})
    assert body["status"] == "OK"
    assert M.PhDProgressReport.get_by_id(ppr.id).status == "DRA"


async def test_dc_search_by_supervisor(client, auth, people):
    dc = make_dc(people)
    make_user("aca", role="ACA")
    await auth.login("aca")
    for mem, found in (("sup", [dc.id]), ("mem", [])):
        body = await (await client.post("/acadstack/dc_find", json={
            "member_id": people[mem].id, "member_role": "SU"})).get_json()
        assert [d["id"] for d in body["body"]] == found


async def _advisees(client, advisor_id):
    res = await client.get(f"/acadstack/get_advisor_detail/{advisor_id}")
    return await res.get_json()


async def test_advisor_lists_own_advisees(client, auth):
    adv = make_user("adv", role="FAC")
    other = make_user("other", role="FAC")
    s1 = make_user("s1", role="STU", org_id="R2")
    s2 = make_user("s2", role="STU", org_id="R1")
    s3 = make_user("s3", role="STU", org_id="R3")
    for s in (s1, s2):
        M.StudentAdvisor.create(student=s, advisor=adv)
    M.StudentAdvisor.create(student=s3, advisor=other)
    await auth.login("adv")
    body = await _advisees(client, adv.id)
    assert body["status"] == "OK", body
    assert [(s["user_id"], s["org_id"]) for s in body["body"]] == [(s2.id, "R1"), (s1.id, "R2")]


async def test_advisor_cannot_list_another_advisors_students(client, auth):
    make_user("adv", role="FAC")
    other = make_user("other", role="FAC")
    M.StudentAdvisor.create(student=make_user("s1", role="STU"), advisor=other)
    await auth.login("adv")
    body = await _advisees(client, other.id)
    assert body["status"] == "ERROR"


async def test_academic_section_lists_any_advisors_students(client, auth):
    make_user("aca", role="ACA")
    adv = make_user("adv", role="FAC")
    M.StudentAdvisor.create(student=make_user("s1", role="STU"), advisor=adv)
    await auth.login("aca")
    body = await _advisees(client, adv.id)
    assert body["status"] == "OK" and len(body["body"]) == 1, body


async def test_advisor_without_advisees_gets_an_empty_list(client, auth):
    adv = make_user("adv", role="FAC")
    await auth.login("adv")
    assert await _advisees(client, adv.id) == {"status": "OK", "body": []}
