"""Tests for students submitting course feedback."""

import pytest

import models as M
from conftest import enrol, make_offering, make_user, set_event_window

SESSION = "2026-I"


@pytest.fixture
def setup(db):
    ins = make_user("ins", role="FAC")
    co = make_offering(acad_session=SESSION, status="R", instructor=ins)
    # Others first, so that no enrolment has the student's user id.
    for i in range(3):
        enrol(make_user(f"other{i}", role="STU"), co)
    stu = make_user("stu", role="STU")
    ce = enrol(stu, co)
    form = M.FeedbackForm.create(form_name="End sem", form_type="END_SEM_FB")
    q = M.FeedbackQuestion.create(form=form, question="Clear?", ans_options=["agree"])
    set_event_window(SESSION, "SESSION")
    set_event_window(SESSION, "FEEDBACK")
    return {"stu": stu, "ce": ce, "form": form, "q": q,
            "ci": M.CourseInstructor.get(M.CourseInstructor.offering == co)}


async def submit(client, s):
    res = await client.post("/acadstack/save_course_instructor_feedback", json={
        "form": {"id": s["form"].id,
                 "form_questions": [{"id": s["q"].id, "is_optional": False,
                                     "answer": "agree"}]},
        "enrolment_id": s["ce"].id, "ci_id": s["ci"].id})
    return await res.get_json()


async def pending_feedback(client):
    res = await client.get("/acadstack/student_enrolments_for_fb/END_SEM_FB")
    return await res.get_json()


async def test_c15_plain_function_views_respond(client, auth, setup):
    await auth.login("stu")
    body = await (await client.get("/acadstack/get_feedback_forms")).get_json()
    assert body["status"] == "OK"
    assert [f["id"] for f in body["body"]] == [setup["form"].id]
    body = await (await client.get("/acadstack/get_active_feedback_form/END_SEM_FB")).get_json()
    assert [q["id"] for q in body["body"]["form_questions"]] == [setup["q"].id]


async def test_c16_submission_is_recorded_against_the_student(client, auth, setup):
    assert not M.CourseEnrollment.select().where(
        M.CourseEnrollment.id == setup["stu"].id).exists()
    await auth.login("stu")
    assert (await submit(client, setup))["status"] == "OK"
    sfs = M.StudentFeedbackStatus.get()
    assert (sfs.student_id, sfs.is_submitted) == (setup["stu"].id, True)
    assert M.CourseInstructorFeedback.get().feedback == "agree"

    again = await submit(client, setup)
    assert again["status"] == "ERROR"
    assert "already submitted" in again["body"]


async def test_pending_feedback_lists_course_until_submitted(client, auth, setup):
    await auth.login("stu")
    body = await pending_feedback(client)
    assert body["status"] == "OK"
    assert [r["enrolment_id"] for r in body["body"]] == [setup["ce"].id]
    await submit(client, setup)
    assert (await pending_feedback(client))["body"] == []


async def test_instructor_feedback_without_scaled_answers(client, auth, setup):
    set_event_window(SESSION, "SHOW_ENDSEM_FB")
    M.CourseInstructorFeedback.create(acad_session=SESSION, submission_id="s1",
                                      instructor=setup["ci"], question=setup["q"],
                                      feedback="yes")
    await auth.login("ins")
    co_id = setup["ce"].course_offering_id
    res = await client.get(f"/acadstack/get_instructor_feedback/{co_id}/"
                           f"{setup['ci'].instructor_id}/END_SEM_FB")
    body = await res.get_json()
    assert body["status"] == "OK"
    assert body["body"]["score"] == "No scored answers to rated questions."


# ---- Rated questions and scores ----

LEVELS = [{"label": "Strongly agree", "points": 5}, {"label": "Agree", "points": 4},
          {"label": "Disagree", "points": 2}, {"label": "Not applicable", "points": None}]


@pytest.fixture
def rated(setup):
    """setup's form with a rating scale, a mandatory and an optional rated question."""
    form = setup["form"]
    form.rating_levels = LEVELS
    form.save()
    q1 = M.FeedbackQuestion.create(form=form, question="Prepared?", is_rated=True)
    q2 = M.FeedbackQuestion.create(form=form, question="Fair?", is_rated=True,
                                   is_optional=True)
    return {**setup, "q1": q1, "q2": q2}


async def submit_answers(client, s, answers):
    """answers: question -> answer; a question left out is unanswered."""
    res = await client.post("/acadstack/save_course_instructor_feedback", json={
        "form": {"id": s["form"].id,
                 "form_questions": [{"id": q.id, "answer": a} for q, a in answers.items()]},
        "enrolment_id": s["ce"].id, "ci_id": s["ci"].id})
    return await res.get_json()


def recorded():
    """question id -> points of the responses recorded."""
    return {r.question_id: r.points for r in M.CourseInstructorFeedback.select()}


async def test_rated_answer_records_its_points(client, auth, rated):
    await auth.login("stu")
    body = await submit_answers(client, rated, {rated["q"]: "agree", rated["q1"]: "Agree",
                                                rated["q2"]: "Not applicable"})
    assert body["status"] == "OK"
    assert recorded() == {rated["q"].id: None, rated["q1"].id: 4, rated["q2"].id: None}


async def test_unanswered_optional_question_records_nothing(client, auth, rated):
    await auth.login("stu")
    body = await submit_answers(client, rated, {rated["q"]: "agree", rated["q1"]: "Agree",
                                                rated["q2"]: ""})
    assert body["status"] == "OK"
    assert set(recorded()) == {rated["q"].id, rated["q1"].id}


@pytest.mark.parametrize("answers, error", [
    ({"q1": "agree"}, "not an answer on the rating scale"),
    ({"q1": ""}, "answer all mandatory questions"),
])
async def test_rated_answer_must_be_on_the_scale(client, auth, rated, answers, error):
    await auth.login("stu")
    body = await submit_answers(client, rated, {rated["q"]: "agree",
                                                **{rated[k]: a for k, a in answers.items()}})
    assert body["status"] == "ERROR"
    assert error in body["body"]
    assert not M.CourseInstructorFeedback.select().exists()
    assert not M.StudentFeedbackStatus.select().exists()


async def test_answer_to_another_forms_question_is_rejected(client, auth, rated):
    other = M.FeedbackForm.create(form_name="Mid sem", form_type="MID_SEM_FB")
    stray = M.FeedbackQuestion.create(form=other, question="Clear?", ans_options=["agree"])
    await auth.login("stu")
    body = await submit_answers(client, rated, {rated["q"]: "agree", rated["q1"]: "Agree",
                                                stray: "agree"})
    assert body["status"] == "ERROR"
    assert "form has changed" in body["body"]
    assert not M.CourseInstructorFeedback.select().exists()


def responses(s, *submissions):
    """Records submissions, each a {question: answer}, as students' responses."""
    points = {lv["label"]: lv["points"] for lv in s["form"].rating_levels}
    for i, answers in enumerate(submissions):
        for q, a in answers.items():
            M.CourseInstructorFeedback.create(
                acad_session=SESSION, submission_id=f"s{i}", instructor=s["ci"], question=q,
                feedback=a, points=points.get(a) if q.is_rated else None)


async def instructor_view(client, auth, s):
    set_event_window(SESSION, "SHOW_ENDSEM_FB")
    await auth.login("ins")
    res = await client.get(f"/acadstack/get_instructor_feedback/{s['ce'].course_offering_id}/"
                           f"{s['ci'].instructor_id}/END_SEM_FB")
    body = await res.get_json()
    assert body["status"] == "OK", body
    return body["body"]


async def test_score_leaves_out_unscored_and_skipped_answers(client, auth, rated):
    q, q1, q2 = rated["q"], rated["q1"], rated["q2"]
    responses(rated,
              {q: "agree", q1: "Strongly agree", q2: "Agree"},
              {q: "agree", q1: "Strongly agree", q2: "Disagree"},
              {q: "agree", q1: "Not applicable"})
    view = await instructor_view(client, auth, rated)
    assert view["score"] == "Avg(5.0 + 3.0) = 4.0 (out of 5)"
    by_q = {x["question"]: x for x in view["questions_data"]}
    assert (by_q["Prepared?"]["score"], by_q["Prepared?"]["scored"],
            by_q["Prepared?"]["not_scored"]) == (5.0, 2, 1)
    assert by_q["Prepared?"]["chartdata"]["labels"] == ["Strongly agree", "Not applicable"]
    assert (by_q["Fair?"]["score"], by_q["Fair?"]["scored"]) == (3.0, 2)
    assert by_q["Fair?"]["chartdata"]["labels"] == ["Agree", "Disagree"]
    assert by_q["Clear?"]["score"] is None

    # The reports give the same scores.
    make_user("aca", role="ACA")
    await auth.login("aca")
    crit = {"form_type": "END_SEM_FB", "acad_session": SESSION}
    course = await (await client.post("/acadstack/coursewise.facultyscore", json=crit)).get_json()
    assert [(r["faculty_score"], r["responses"]) for r in course["body"]["data"]] == [(4.0, 3)]
    ques = await (await client.post("/acadstack/queswise.facscore", json=crit)).get_json()
    assert [(r["question"], r["q_score"], r["scored"], r["not_scored"])
            for r in ques["body"]["data"]] == [("Prepared?", 5.0, 2, 1), ("Fair?", 3.0, 2, 0)]
    dept = await (await client.post("/acadstack/dept.wiseavg", json=crit)).get_json()
    assert {r["question"]: r["avg_score"] for r in dept["body"]["data"]} == \
        {"Prepared?": 5.0, "Fair?": 3.0}
    res = await client.get(f"/acadstack/download_course_wise_faculty_score/END_SEM_FB/{SESSION}")
    assert "4.00" in await res.get_data(as_text=True)


async def test_score_is_out_of_the_forms_top_points(client, auth, rated):
    form = rated["form"]
    form.rating_levels = [{"label": str(p), "points": p} for p in range(10, 0, -1)]
    form.save()
    responses(rated, {rated["q1"]: "8"}, {rated["q1"]: "9"})
    view = await instructor_view(client, auth, rated)
    assert view["score"] == "Avg(8.5) = 8.5 (out of 10)"


# ---- Saving a form ----

async def save_form(client, **form):
    res = await client.post("/acadstack/form_save", json={
        "form_name": "New form", "form_type": "MID_SEM_FB", "is_active": True, **form})
    return await res.get_json()


async def test_form_saves_its_rating_scale_and_options(client, auth, db):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await save_form(client, rating_levels=[
        {"label": " Yes ", "points": "1"}, {"label": "No", "points": 0},
        {"label": "N/A", "points": ""}], form_questions=[
        {"question": "Useful?", "is_rated": True},
        {"question": "Mode?", "ans_options": "Online, Offline,", "is_optional": True}])
    assert body["status"] == "OK", body
    form = M.FeedbackForm.get(M.FeedbackForm.form_name == "New form")
    assert form.rating_levels == [{"label": "Yes", "points": 1}, {"label": "No", "points": 0},
                                  {"label": "N/A", "points": None}]
    assert {q.question: (q.is_rated, q.ans_options) for q in form.form_questions} == \
        {"Useful?": (True, []), "Mode?": (False, ["Online", "Offline"])}


async def test_saving_a_new_form_twice_changes_the_same_form(client, auth, db):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await save_form(client, form_questions=[{"question": "Mode?", "ans_options": "A, B"}])
    saved = body["body"]["form"]
    assert body["body"]["message"] == "Form saved."
    assert [q["question"] for q in saved["form_questions"]] == ["Mode?"]

    saved["form_questions"].append({"question": "Pace?", "ans_options": "Fast, Slow"})
    body = await save_form(client, **saved)
    assert body["status"] == "OK", body
    assert M.FeedbackForm.select().count() == 1
    assert [q.question for q in M.FeedbackQuestion.select().order_by(M.FeedbackQuestion.id)] \
        == ["Mode?", "Pace?"]


def editor_form(s, *questions):
    """setup's form as the editor would save it, with these question dicts."""
    return {"id": s["form"].id, "form_name": "End sem", "form_type": "END_SEM_FB",
            "rating_levels": LEVELS, "form_questions": list(questions)}


async def test_removed_question_without_answers_is_deleted(client, auth, rated):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await save_form(client, **editor_form(rated, {"id": rated["q2"].id, "is_deleted": True}))
    assert body["status"] == "OK", body
    assert M.FeedbackQuestion.get_or_none(M.FeedbackQuestion.id == rated["q2"].id) is None
    assert [q["question"] for q in body["body"]["form"]["form_questions"]] == ["Clear?", "Prepared?"]


async def test_removed_question_with_answers_is_retired(client, auth, rated):
    q, q1, q2 = rated["q"], rated["q1"], rated["q2"]
    responses(rated, {q: "agree", q1: "Agree", q2: "Agree"})
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await save_form(client, **editor_form(rated, {"id": q2.id, "is_deleted": True}))
    assert body["status"] == "OK", body
    assert M.FeedbackQuestion.get_by_id(q2.id).is_deleted
    assert M.CourseInstructorFeedback.select().where(
        M.CourseInstructorFeedback.question == q2).count() == 1

    # Students no longer see it, and may not answer it ...
    await auth.login("stu")
    form = await (await client.get("/acadstack/get_active_feedback_form/END_SEM_FB")).get_json()
    assert [x["question"] for x in form["body"]["form_questions"]] == ["Clear?", "Prepared?"]
    body = await submit_answers(client, rated, {q: "agree", q1: "Agree", q2: "Agree"})
    assert "form has changed" in body["body"]
    assert (await submit_answers(client, rated, {q: "agree", q1: "Agree"}))["status"] == "OK"

    # ... but its answers stay in the results.
    view = await instructor_view(client, auth, rated)
    assert "Fair?" in [x["question"] for x in view["questions_data"]]


async def test_adding_a_retired_question_again_brings_it_back(client, auth, rated):
    q2 = rated["q2"]
    responses(rated, {q2: "Agree"})
    make_user("aca", role="ACA")
    await auth.login("aca")
    await save_form(client, **editor_form(rated, {"id": q2.id, "is_deleted": True}))
    body = await save_form(client, **editor_form(rated, {"question": "Fair?", "is_rated": True}))
    assert body["status"] == "OK", body
    assert M.FeedbackQuestion.select().where(M.FeedbackQuestion.question == "Fair?").count() == 1
    assert not M.FeedbackQuestion.get_by_id(q2.id).is_deleted


async def test_question_of_another_form_is_not_changed(client, auth, rated):
    other = M.FeedbackForm.create(form_name="Mid sem", form_type="MID_SEM_FB")
    stray = M.FeedbackQuestion.create(form=other, question="Clear?", ans_options=["agree"])
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await save_form(client, **editor_form(rated, {"id": stray.id, "is_deleted": True}))
    assert body["status"] == "ERROR"
    assert "not on this form" in body["body"]
    assert M.FeedbackQuestion.get_or_none(M.FeedbackQuestion.id == stray.id)


@pytest.mark.parametrize("form, error", [
    ({"rating_levels": [{"label": "Yes", "points": 1}, {"label": "N/A", "points": None}]},
     "at least two rating levels"),
    ({"rating_levels": [{"label": "Yes", "points": 1}, {"label": "yes", "points": 0}]},
     "listed twice"),
    ({"rating_levels": [{"label": "Yes", "points": "x"}, {"label": "No", "points": 0}]},
     "must be a number"),
    ({"rating_levels": LEVELS, "form_questions": [
        {"question": "Useful?", "is_rated": True, "is_text": True}]}, "cannot be a text"),
    ({"form_questions": [{"question": "Mode?", "ans_options": " , "}]}, "answer options"),
    ({"rating_levels": LEVELS, "form_questions": [{"question": "Useful?", "is_rated": True},
                                                  {"question": "Useful? ", "is_rated": True}]},
     "question twice"),
    ({"form_questions": [{"question": " ", "is_text": True}]}, "needs its text"),
])
async def test_form_with_a_bad_scale_is_refused(client, auth, db, form, error):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await save_form(client, **{"form_questions": [
        {"question": "Useful?", "is_rated": True}], **form})
    assert body["status"] == "ERROR"
    assert error in body["body"]
    assert not M.FeedbackForm.select().exists()


# ---- Students with pending feedback (report) ----

@pytest.fixture
def two_students(db):
    """stu1 and stu2 in a course of SESSION; only stu1 has given feedback."""
    ins = make_user("ins", role="FAC")
    co = make_offering(acad_session=SESSION, status="R", instructor=ins)
    M.Course.update(title="Data, Structures").execute()
    stu1 = make_user("stu1", role="STU", degree="BTE", year_of_entry="2024")
    stu2 = make_user("stu2", role="STU", degree="BTE", year_of_entry="2025")
    enrol(stu1, co)
    enrol(stu2, co)
    form = M.FeedbackForm.create(form_name="End sem", form_type="END_SEM_FB")
    M.StudentFeedbackStatus.create(
        feedback_form=form, student=stu1, is_submitted=True,
        course_instructor=M.CourseInstructor.get(M.CourseInstructor.offering == co))
    make_user("aca", role="ACA")


async def pending_report(client, **crit):
    res = await client.post("/acadstack/feedback_pending", json={
        "form_type": "END_SEM_FB", "acad_session": SESSION, **crit})
    return await res.get_json()


async def test_report_lists_the_students_who_owe_feedback(client, auth, two_students):
    await auth.login("aca")
    body = await pending_report(client)
    assert body["status"] == "OK"
    assert [(s["org_id"], s["pending"]) for s in body["body"]] == \
        [("STU2", ["CS101 Data, Structures (Ins User)"])]
    assert (await pending_report(client, form_type="MID_SEM_FB"))["body"].__len__() == 2


async def test_report_filters_by_entry_year(client, auth, two_students):
    await auth.login("aca")
    assert (await pending_report(client, entry_year="2024"))["body"] == []
    assert len((await pending_report(client, entry_year="2025", degree="BTE",
                                     dept_name="CSE"))["body"]) == 1


async def test_report_needs_a_feedback_type_and_session(client, auth, two_students):
    await auth.login("aca")
    assert (await pending_report(client, form_type="X"))["status"] == "ERROR"
    assert (await pending_report(client, acad_session="nope"))["status"] == "ERROR"


async def test_report_downloads_as_csv(client, auth, two_students):
    await auth.login("aca")
    res = await client.get(f"/acadstack/download_feedback_pending/END_SEM_FB/{SESSION}/-/-/-")
    lines = (await res.get_data(as_text=True)).splitlines()
    assert lines[0].startswith("org_id,first_name")
    assert lines[1:] == ['STU2,Stu2,User,stu2@example.com,BTE,CSE,2025,2026-I,CS101,'
                         '"Data, Structures",Ins User']
