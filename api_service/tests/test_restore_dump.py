import shutil
import subprocess
from datetime import date

import pytest

import migrate
import models as M
import restore_dump
import settings
from conftest import _load_test_config, enrol, make_offering, make_user

pytestmark = pytest.mark.skipif(not (shutil.which("pg_dump") and shutil.which("psql")),
                                reason="needs the pg_dump and psql programs")

# Turns the freshly migrated test schema into an "older" one, before dumping it.
OLDER_SCHEMA = """
    ALTER TABLE public.studentattendance DROP COLUMN class_type;
    CREATE TABLE public.retired (id int);
    DELETE FROM public.rolepermission WHERE role = 'STU' AND permission = 'ppr.view:own';
    UPDATE public.role SET label = 'Learner' WHERE code = 'STU';
    UPDATE public.permission SET description = 'old text' WHERE code = 'ppr.view:own';
"""


@pytest.fixture
def old_dump(db, tmp_path):
    """Returns a function that dumps the test database, made to look older by
    ``OLDER_SCHEMA`` plus the given SQL. Rebuilds the test schema afterwards."""
    cfg = _load_test_config()
    student = make_user("stu1")
    enrolment = enrol(student, make_offering())
    db.execute_sql("INSERT INTO public.studentattendance "
                   "(is_deleted, txn_no, ins_ts, upd_ts, attend, enrollment_id, attend_dt, class_type) "
                   "VALUES (false, 1, now(), now(), 'P', %s, %s, 'L')", (enrolment.id, date(2026, 8, 3)))

    def make(extra_sql=""):
        db.execute_sql(OLDER_SCHEMA + extra_sql)
        path = tmp_path / "old.sql"
        subprocess.run(["pg_dump", "-f", str(path), cfg["db_name"]], env=restore_dump._pg_env(cfg), check=True)
        return cfg, str(path)

    yield make
    db.execute_sql("DROP SCHEMA IF EXISTS legacy CASCADE; DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    migrate.migrate()


def _attendance_columns():
    return {r[0] for r in M.db.execute_sql(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = 'studentattendance'")}


def _schemas():
    return {r[0] for r in M.db.execute_sql(
        "SELECT nspname FROM pg_namespace WHERE nspname IN ('public', 'legacy')")}


def test_restore_keeps_old_rows_and_adds_new_seeds(old_dump, monkeypatch):
    cfg, path = old_dump()
    student_id = M.User.get(M.User.login_id == "stu1").id
    monkeypatch.setattr(restore_dump, "FILL", {"studentattendance": {"class_type": "'L'"}})

    report = restore_dump.restore(cfg, path)

    assert _schemas() == {"public"}
    assert M.User.get(M.User.login_id == "stu1").id == student_id
    assert [(a.attend, a.class_type) for a in M.StudentAttendance.select()] == [("P", "L")]
    # Old rows win; seed rows the dump lacks are added; permissions come from the baseline.
    assert M.Role.get(M.Role.code == "STU").label == "Learner"
    assert M.RolePermission.select().where(M.RolePermission.role == "STU",
                                           M.RolePermission.permission == "ppr.view:own").exists()
    assert M.Permission.get(M.Permission.code == "ppr.view:own").description != "old text"
    assert ("retired", 0, "dropped", 0) in report
    assert ("rolepermission", M.RolePermission.select().count() - 1,
            M.RolePermission.select().count() - 1, 1) in report
    # New rows get ids after the restored ones.
    assert make_user("stu2").id > student_id


def test_restore_stops_rather_than_lose_data(old_dump):
    cfg, path = old_dump("ALTER TABLE public.course ADD COLUMN retired_note text;"
                         "UPDATE public.course SET retired_note = 'kept';")

    with pytest.raises(RuntimeError) as err:
        restore_dump.restore(cfg, path)

    assert "studentattendance.class_type: new NOT NULL column" in str(err.value)
    assert "course.retired_note: the column is gone" in str(err.value)
    # Rolled back: the database holds the dump as it was loaded.
    assert _schemas() == {"public"}
    assert "class_type" not in _attendance_columns()
    assert M.User.select().where(M.User.login_id == "stu1").exists()


def test_restore_carries_the_additional_flag_into_the_session_kind(old_dump, monkeypatch):
    M.AcademicSession.create(code="SUMMER 26")
    cfg, path = old_dump(
        "ALTER TABLE public.academicsession DROP COLUMN kind;"
        "ALTER TABLE public.academicsession ADD COLUMN is_additional boolean NOT NULL DEFAULT false;"
        "UPDATE public.academicsession SET is_additional = (code = 'SUMMER 26');")
    monkeypatch.setattr(restore_dump, "FILL", dict(restore_dump.FILL,
                                                   studentattendance={"class_type": "'L'"}))

    restore_dump.restore(cfg, path)

    kinds = {a.code: a.kind for a in M.AcademicSession.select()}
    assert kinds["SUMMER 26"] == "ADDITIONAL"
    assert set(kinds.values()) == {"REG", "ADDITIONAL"}


def _old(grade, points, earns, cgpa=False, wo_gpa=False, excl=False, audit=False):
    return {"grade": grade, "points": points, "earns_credit": earns, "in_cgpa": cgpa,
            "credit_without_gpa": wo_gpa, "excluded_from_gpa": excl, "allowed_for_audit": audit}


def test_restored_grading_schemes_get_categories(db):
    # The old flags, as a dump from before grade categories holds them
    old = [{"name": "UG", "level": "UG", "from_session": None, "until_session": None, "grades": [
        _old("A", 9, True, cgpa=True), _old("F", 0, False), _old("D", 4, False),
        _old("NP", None, True, wo_gpa=True, audit=True), _old("S", None, False, wo_gpa=True),
        _old("SA", None, False, wo_gpa=True, excl=True, audit=True)]}]
    M.Setting.create(key="grading_schemes", value=old)

    restore_dump.convert_grading_schemes()
    settings._cache.clear()

    converted = settings.get("grading_schemes")[0]
    # The scheme gets the default policy settings
    assert {k: converted[k] for k in settings.DEFAULT_POLICY} == settings.DEFAULT_POLICY
    grades = converted["grades"]
    assert [(g["grade"], g["points"], g["category"], g["allowed_for_audit"]) for g in grades] == [
        ("A", 9, "PASS", False), ("F", 0, "FAIL", False), ("D", 4, "FAIL", False),
        ("NP", None, "CREDIT_NO_GPA", True), ("S", None, "EXCLUDED", False),
        ("SA", None, "EXCLUDED", True)]


def test_a_scheme_from_before_the_policy_settings_gets_the_defaults(db):
    current = dict(settings.ten_point_scheme("UG"), sgpa_lock=False)
    old = {k: v for k, v in current.items() if k not in ("repeat_policy", "rounding")}
    M.Setting.create(key="grading_schemes", value=[old])

    restore_dump.convert_grading_schemes()
    settings._cache.clear()

    assert settings.get("grading_schemes") == [
        dict(current, repeat_policy="LATEST", rounding={"decimals": 2, "method": "HALF_UP"})]


def test_converting_leaves_grading_schemes_with_categories_alone(db):
    schemes = settings.SETTINGS["grading_schemes"][0]
    settings.save("grading_schemes", schemes)
    upd_ts = M.Setting.get(M.Setting.key == "grading_schemes").upd_ts

    restore_dump.convert_grading_schemes()

    row = M.Setting.get(M.Setting.key == "grading_schemes")
    assert row.value == schemes and row.upd_ts == upd_ts


@pytest.mark.parametrize("grade", [
    # Its credits counted in the CGPA, its points did not
    _old("P", 6, True),
    # Earned credit without points that stayed in the CGPA's credits
    _old("X", None, True, excl=True),
    # Flags the old check refused
    _old("Q", 6, False, cgpa=True), _old("R", 6, True, cgpa=True, wo_gpa=True),
    _old("T", None, True, cgpa=True, wo_gpa=True)])
def test_grades_whose_meaning_would_change_are_refused(db, grade):
    old = [{"name": "UG", "level": "UG", "from_session": None, "until_session": None,
            "grades": [_old("A", 9, True, cgpa=True), grade]}]
    M.Setting.create(key="grading_schemes", value=old)

    with pytest.raises(RuntimeError, match=f"UG, grade {grade['grade']}: points="):
        restore_dump.convert_grading_schemes()

    assert M.Setting.get(M.Setting.key == "grading_schemes").value == old
