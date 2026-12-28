"""Tests for the access-control and authentication fixes that the other test
modules do not cover.
"""

import asyncio
import base64
import builtins
import json
import os
import random
import re
from concurrent.futures import wait
from datetime import datetime, timedelta
from io import BytesIO

import pytest
from quart import Blueprint
from quart.datastructures import FileStorage

import api_auth as apiAU
import api_common as apiVC
import common as C
import face_api_proxy as fapi
import models as M
import settings
from acadstack_app import create_app
from conftest import TEST_PASSWORD, make_user
from test_auth import USERS_HEADER, bulk_add_users, lists  # noqa: F401 (lists is a fixture)


@pytest.fixture(autouse=True)
def no_signin_state(app):
    app.prk_failures.clear()
    app.login_codes.clear()
    app.signin_email_times.clear()


async def post(client, url, payload):
    return await (await client.post(f"/acadstack/{url}", json=payload)).get_json()


# ---- S1: user_save mass assignment ----

async def test_student_cannot_make_self_superuser(client, auth, db):
    stu = make_user("stu", role="STU", degree="BTE")
    await auth.login("stu")
    await post(client, "user_save", {"id": stu.id, "role": "SUP", "is_locked": False,
                                     "password_hashed": "x", "first_name": "New",
                                     "person": {"id": stu.person_id, "degree": "PHD"},
                                     "txn_no": 1})
    u = M.User.get_by_id(stu.id)
    assert (u.role, u.person.degree, u.first_name) == ("STU", "BTE", "New")
    assert u.password_hashed != "x"


async def test_academic_section_cannot_grant_superuser(client, auth, db):
    make_user("aca", role="ACA")
    fac = make_user("fac", role="FAC")
    await auth.login("aca")
    body = await post(client, "user_save", {"id": fac.id, "role": "SUP", "txn_no": 1})
    assert body["status"] == "ERROR"
    assert M.User.get_by_id(fac.id).role == "FAC"


async def test_academic_section_cannot_edit_superuser(client, auth, db):
    make_user("aca", role="ACA")
    sup = make_user("sup", role="SUP")
    await auth.login("aca")
    body = await post(client, "user_save", {"id": sup.id, "email": "x@example.com",
                                            "txn_no": 1})
    assert body["status"] == "ERROR"
    assert M.User.get_by_id(sup.id).email == "sup@example.com"


async def test_academic_section_cannot_make_or_change_a_superuser_by_csv(client, auth, lists):
    make_user("aca", role="ACA", dept_name="PHY")
    make_user("fac", role="FAC", dept_name="PHY")
    make_user("sup", role="SUP", dept_name="PHY")
    await auth.login("aca")
    body = await bulk_add_users(client, f"{USERS_HEADER}\n"
        "NEW,new,A,B,SUP,PHY,,,new@example.com\n"
        "FAC,fac,A,B,SUP,PHY,,,fac@example.com\n"
        "ACA,aca,A,B,SUP,PHY,,,aca@example.com\n"
        "SUP,sup,A,B,SUP,PHY,,,mine@example.com\n"
        "SUP,sup,A,B,FAC,PHY,,,sup@example.com\n"
        "OK,ok,A,B,FAC,PHY,,,ok@example.com\n")
    assert "Created 1 new users" in body["body"] and "Failed 5 records" in body["body"]
    for line in range(2, 7):
        assert f"line {line}: Only a permissions admin" in body["body"]
    assert {u.login_id: (u.role, u.email) for u in M.User.select()} == {
        i: (role, f"{i}@example.com")
        for i, role in (("aca", "ACA"), ("fac", "FAC"), ("sup", "SUP"), ("ok", "FAC"))}


async def test_superuser_makes_superusers_by_csv_but_keeps_the_own_role(client, auth, lists):
    make_user("sup", role="SUP", dept_name="PHY")
    await auth.login("sup")
    body = await bulk_add_users(client, f"{USERS_HEADER}\n"
        "NEW,new,A,B,SUP,PHY,,,new@example.com\n"
        "SUP,sup,A,B,FAC,PHY,,,sup@example.com\n")
    assert "Created 1 new users" in body["body"]
    assert "line 3: You cannot change your own role" in body["body"]
    assert {u.login_id: u.role for u in M.User.select()} == {"sup": "SUP", "new": "SUP"}


async def test_academic_section_cannot_get_a_reset_key_for_a_superuser(client, auth, db):
    make_user("aca", role="ACA")
    make_user("fac", role="FAC")
    ids = {i: M.User.get(M.User.login_id == i).id
           for i in ("fac", make_user("sup", role="SUP").login_id)}
    await request_key(client, "sup", "sup@example.com")
    old_key = latest_key("sup").prk
    await auth.login("aca")
    res = await post(client, "admin_gen_prk", {"id": ids["sup"]})
    assert res["status"] == "ERROR" and "permissions admin" in res["body"]
    # The key the superuser asked for is untouched
    assert [k.prk for k in M.PasswordResetKey.select()] == [old_key]
    assert (await post(client, "admin_gen_prk", {"id": ids["fac"]}))["status"] == "OK"
    await auth.login("sup")
    assert (await post(client, "admin_gen_prk", {"id": ids["sup"]}))["status"] == "OK"


async def test_academic_section_edits_user_and_person(client, auth, db):
    make_user("aca", role="ACA")
    stu = make_user("stu", role="STU", degree="BTE")
    other = make_user("other", role="STU")
    await auth.login("aca")
    body = await post(client, "user_save", {
        "id": stu.id, "role": "FAC", "first_name": "Renamed", "txn_no": 1,
        "password_hashed": "x",
        "person": {"id": other.person_id, "degree": "MTE", "txn_no": 1}})
    assert body["status"] == "OK"
    u = M.User.get_by_id(stu.id)
    assert (u.role, u.first_name, u.person_id, u.person.degree) == \
        ("FAC", "Renamed", stu.person_id, "MTE")
    assert u.password_hashed != "x"
    assert M.Person.get_by_id(other.person_id).degree is None


async def test_superuser_creates_user(client, auth, db):
    make_user("sup", role="SUP")
    await auth.login("sup")
    body = await post(client, "user_save", {
        "login_id": "new", "email": "new@example.com", "role": "FAC",
        "first_name": "New", "person": {"org_id": "NEW1", "dept_name": "CSE"}})
    assert body["status"] == "OK"
    u = M.User.get(M.User.login_id == "new")
    assert (u.role, u.person.org_id) == ("FAC", "NEW1")


async def test_user_save_rejects_unknown_role(client, auth, db):
    make_user("sup", role="SUP")
    fac = make_user("fac", role="FAC")
    await auth.login("sup")
    body = await post(client, "user_save", {"id": fac.id, "role": "XYZ", "txn_no": 1})
    assert body["status"] == "ERROR"


# ---- S9: face photos ----

PHOTO_B64 = apiVC.B64_HDR + base64.b64encode(b"\xff\xd8jpeg").decode()


async def test_user_save_does_not_delete_other_users_photo(client, auth, db, monkeypatch):
    monkeypatch.setattr(fapi, "get_face_encoding_b64", lambda b64: [0.0])
    make_user("aca", role="ACA")
    stu = make_user("stu", role="STU")
    other = make_user("other", role="STU")
    kf = M.KnownFace.create(user=other, face_enc="{}", photo="other.jpg")
    await auth.login("aca")
    body = await post(client, "user_save", {"id": stu.id, "txn_no": 1,
                                            "photo_new": PHOTO_B64,
                                            "known_faces": [{"id": kf.id}]})
    assert body["status"] == "OK"
    assert M.KnownFace.get_or_none(M.KnownFace.id == kf.id) is not None
    assert stu.known_faces.count() == 1


async def test_student_cannot_change_photo_through_user_save(client, auth, db):
    stu = make_user("stu", role="STU")
    await auth.login("stu")
    body = await post(client, "user_save", {"id": stu.id, "txn_no": 1,
                                            "photo_new": PHOTO_B64})
    assert body["status"] == "ERROR"
    assert stu.known_faces.count() == 0


async def upload_face(client):
    photo = FileStorage(BytesIO(b"\xff\xd8jpeg"), filename="p.jpg", content_type="image/jpeg")
    res = await client.post("/acadstack/face_add", files={"photo_file": photo})
    return await res.get_json()


async def test_student_adds_first_photo_but_cannot_replace_it(client, auth, db, monkeypatch):
    monkeypatch.setattr(fapi, "get_face_encoding", lambda buf: [0.0])
    stu = make_user("stu", role="STU")
    await auth.login("stu")
    assert (await upload_face(client))["status"] == "OK"
    photo = stu.known_faces.get().photo
    assert (await upload_face(client))["status"] == "ERROR"
    assert stu.known_faces.get().photo == photo


async def test_photo_without_one_face_shows_the_face_service_message(client, auth, db, monkeypatch):
    class NoFace:
        status_code = 422
        def json(self):
            return {"error": "The photo must show exactly one face, but 0 were found."}
    monkeypatch.setattr(fapi.requests, "post", lambda *a, **kw: NoFace())
    stu = make_user("stu", role="STU")
    await auth.login("stu")
    res = await upload_face(client)
    assert res == {"status": "ERROR",
                   "body": "The photo must show exactly one face, but 0 were found."}
    assert not stu.known_faces.exists()


async def test_student_can_fetch_only_own_photo(client, auth, app, db):
    stu = make_user("stu", role="STU")
    other = make_user("other", role="STU")
    photos = os.path.join(app.config["upload_folder"], "photos")
    os.makedirs(photos)
    for user, name in ((stu, "mine"), (other, "theirs")):
        M.KnownFace.create(user=user, face_enc="{}", photo=name)
        with open(os.path.join(photos, name), "wb") as f:
            f.write(b"\xff\xd8jpeg")
    await auth.login("stu")
    res = await client.get("/acadstack/get_image/theirs")
    assert (await res.get_json())["status"] == "ERROR"
    res = await client.get("/acadstack/get_image/mine")
    assert await res.get_data() == b"\xff\xd8jpeg"


# ---- S2: random values and the session secret ----

def test_random_strings_do_not_come_from_the_random_module():
    random.seed(1)
    a = C.get_rand_str(20)
    random.seed(1)
    assert C.get_rand_str(20) != a


def test_session_secret_is_read_from_environment(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    # create_app registers routes on the module-level blueprint; use a fresh one.
    monkeypatch.setattr(apiVC, "vbp", Blueprint("bp", "api_common"))
    # create_app configures the shared emailer from the environment; the tests
    # that follow must get the dry-run configuration back.
    monkeypatch.setattr(C.emailer, "config", C.emailer.config)
    assert create_app(is_testing=True).secret_key == "k" * 40


# ---- S3/S4: login and password reset ----

async def test_login_response_is_same_for_unknown_and_locked_users(client, auth, db):
    u = make_user("test")
    M.User.update(is_locked=True).where(M.User.id == u.id).execute()
    locked = await (await auth.login(password="wrong")).get_json()
    unknown = await (await auth.login(login_id="nobody", password="wrong")).get_json()
    assert locked == unknown == {"status": "ERROR", "body": "Invalid user/password."}


async def request_key(client, login_id="test", email="test@example.com"):
    return await post(client, "gen_prk", {"login_id": login_id, "email": email})


async def reset(client, key, login_id="test", email="test@example.com", password="newpass"):
    return await post(client, "reset_password", {"login_id": login_id, "email": email,
                                                 "key_code": key, "new_password": password})


def latest_key(login_id="test"):
    return M.PasswordResetKey.select().where(
        M.PasswordResetKey.login_id == login_id).order_by(-M.PasswordResetKey.id).get()


def age_keys(by):
    for k in M.PasswordResetKey.select():
        M.PasswordResetKey.update(ins_ts=k.ins_ts - by).where(
            M.PasswordResetKey.id == k.id).execute()


async def test_password_reset_with_valid_key(client, auth, db):
    make_user("test")
    assert (await request_key(client))["status"] == "OK"
    assert (await reset(client, latest_key().prk))["status"] == "OK"
    assert (await (await auth.login(password="newpass")).get_json())["status"] == "OK"
    assert M.PasswordResetKey.select().count() == 0


async def test_reset_key_request_response_does_not_reveal_account(client, db):
    make_user("test")
    known = await request_key(client)
    unknown = await request_key(client, login_id="nobody")
    wrong_email = await request_key(client, email="x@example.com")
    assert known == unknown == wrong_email
    assert M.PasswordResetKey.select().count() == 1


async def test_reset_response_does_not_reveal_account(client, db):
    u = make_user("test")
    wrong_key = await reset(client, "BADKEY")
    unknown = await reset(client, "BADKEY", login_id="nobody")
    M.User.update(is_locked=True).where(M.User.id == u.id).execute()
    locked = await reset(client, "BADKEY")
    assert wrong_key == unknown == locked == \
        {"status": "ERROR", "body": apiAU.PRK_INVALID_MSG}


async def test_expired_reset_key_is_rejected(client, db):
    make_user("test")
    await request_key(client)
    prk = latest_key()
    M.PasswordResetKey.update(ins_ts=datetime.now() - apiAU.PRK_TTL - timedelta(minutes=1)
                              ).where(M.PasswordResetKey.id == prk.id).execute()
    assert (await reset(client, prk.prk))["status"] == "ERROR"


async def test_wrong_keys_lock_out_password_reset(client, db):
    make_user("test")
    await request_key(client)
    key = latest_key().prk
    for _ in range(settings.get("lockout_limit")):
        assert (await reset(client, "BADKEY"))["status"] == "ERROR"
    # The correct key no longer works, and no new key is issued.
    assert (await reset(client, key))["status"] == "ERROR"
    await request_key(client)
    assert M.PasswordResetKey.select().count() == 0
    # The account itself is not locked.
    assert not M.User.get(M.User.login_id == "test").is_locked


async def test_repeated_key_requests_do_not_lock_account(client, db):
    make_user("test")
    settings.save("lockout_limit", 3)
    for _ in range(settings.get("lockout_limit") + 2):
        assert (await request_key(client))["status"] == "OK"
        # As if each request came after the time in which no other key is sent
        age_keys(apiAU.SIGNIN_EMAIL_GAP)
    assert M.PasswordResetKey.select().count() == settings.get("lockout_limit")
    assert not M.User.get(M.User.login_id == "test").is_locked
    assert (await reset(client, latest_key().prk))["status"] == "OK"


@pytest.mark.parametrize("change", [{"is_deleted": True}, {"is_locked": True}])
async def test_deleting_or_locking_a_user_ends_their_open_session(client, auth, app, db, change):
    u = make_user("test", role="ACA")
    make_user("other", role="ACA")
    other = app.test_client()
    await post(other, "login", {"login_id": "other", "password": TEST_PASSWORD})
    await auth.login()
    assert (await post(client, "user_find", {}))["status"] == "OK"
    M.User.update(**change).where(M.User.id == u.id).execute()
    assert await post(client, "user_find", {}) == \
        {"status": "ERROR", "body": "Login required to access this operation."}
    async with client.session_transaction() as sess:
        assert "user" not in sess
    assert not any("(test)" in name for name in app.active_users)
    # Others stay signed in
    assert (await post(other, "user_find", {}))["status"] == "OK"


# ---- Sign-in codes, and the limits they share with reset keys ----

@pytest.fixture
def mails(monkeypatch):
    """The (address, code or key) of each sign-in email, which is not sent."""
    out = []
    monkeypatch.setattr(apiAU.CM, "send_login_code",
                        lambda to, code, mins, on_failure=None: out.append((to, code)))
    monkeypatch.setattr(apiAU.CM, "send_password_reset_code",
                        lambda to, key, on_failure=None: out.append((to, key)))
    return out


async def request_code(client, login_id="test"):
    return await post(client, "send_login_code", {"login_id": login_id})


async def login_with(client, code, login_id="test"):
    return await post(client, "login_with_code", {"login_id": login_id, "code": code})


def age_codes(app, by):
    for login_id, codes in app.login_codes.items():
        app.login_codes[login_id] = [(c, sent - by) for c, sent in codes]


async def test_sign_in_with_an_emailed_code(client, db, mails):
    make_user("test")
    assert (await request_code(client))["status"] == "OK"
    (to, code), = mails
    assert to == "test@example.com" and len(code) == 8
    res = await login_with(client, f" {code.lower()} ")
    assert res["body"]["user"]["login_id"] == "test"
    current = await (await client.get("/acadstack/current_user")).get_json()
    assert current["body"]["user"]["login_id"] == "test"


async def test_code_and_password_logins_return_the_same(client, auth, db, mails):
    make_user("test", role="FAC")
    by_password = await (await auth.login()).get_json()
    await request_code(client)
    assert await login_with(client, mails[0][1]) == by_password


async def test_a_code_works_once(client, db, mails):
    make_user("test")
    await request_code(client)
    assert (await login_with(client, mails[0][1]))["status"] == "OK"
    assert await login_with(client, mails[0][1]) == \
        {"status": "ERROR", "body": apiAU.LOGIN_CODE_INVALID_MSG}


async def test_an_expired_code_is_rejected(client, app, db, mails):
    make_user("test")
    await request_code(client)
    age_codes(app, apiAU.LOGIN_CODE_TTL)
    assert (await login_with(client, mails[0][1]))["status"] == "ERROR"


@pytest.mark.parametrize("code", ["", None, "WRONG123", "é", "\ud800", ["x"]])
async def test_a_wrong_code_is_rejected(client, db, mails, code):
    make_user("test")
    make_user("other")
    await request_code(client)
    assert await login_with(client, code) == \
        {"status": "ERROR", "body": apiAU.LOGIN_CODE_INVALID_MSG}
    # A user's code is no use for another user
    assert (await login_with(client, mails[0][1], "other"))["status"] == "ERROR"


async def test_a_malformed_reset_key_is_refused_like_any_wrong_one(client, db, mails):
    make_user("test")
    await request_key(client)
    assert await reset(client, "\ud800") == await reset(client, "\ud800", login_id="nobody") == \
        {"status": "ERROR", "body": apiAU.PRK_INVALID_MSG}


@pytest.mark.parametrize("password", [None, 5, ["x"]])
async def test_a_malformed_password_does_not_reveal_accounts(client, auth, db, password):
    make_user("test")
    replies = [await (await auth.login(i, password)).get_json() for i in ("test", "nobody")]
    assert replies == [{"status": "ERROR", "body": "Invalid user/password."}] * 2


async def test_wrong_tries_do_not_stop_the_right_code(client, db, mails):
    make_user("test")
    await request_code(client)
    for _ in range(settings.get("lockout_limit") + 5):
        assert (await login_with(client, "WRONG123"))["status"] == "ERROR"
    assert (await login_with(client, mails[0][1]))["status"] == "OK"


async def test_code_request_does_not_reveal_accounts(client, db, mails):
    make_user("test")
    for login_id, change in (("locked", {"is_locked": True}), ("gone", {"is_deleted": True})):
        u = make_user(login_id)
        M.User.update(**change).where(M.User.id == u.id).execute()
    replies = [await request_code(client, i) for i in ("test", "nobody", "locked", "gone", None)]
    assert all(r == {"status": "OK", "body": apiAU.LOGIN_CODE_SENT_MSG} for r in replies)
    assert [to for to, _ in mails] == ["test@example.com"]


async def test_code_of_a_user_locked_meanwhile_is_refused(client, db, mails):
    u = make_user("test")
    await request_code(client)
    M.User.update(is_locked=True).where(M.User.id == u.id).execute()
    assert "locked" in (await login_with(client, mails[0][1]))["body"]


async def test_changing_the_address_ends_the_codes_and_keys_sent_to_the_old_one(
        client, auth, db, mails):
    u = make_user("test")
    make_user("sup", role="SUP")
    await request_code(client)
    await request_key(client)
    await auth.login("sup")
    res = await post(client, "user_save", {"id": u.id, "email": "new@example.com", "txn_no": 1})
    assert res["status"] == "OK"
    code, key = mails[0][1], mails[1][1]
    assert (await login_with(client, code))["status"] == "ERROR"
    assert (await reset(client, key, email="new@example.com"))["status"] == "ERROR"
    # The new address gets its own at once
    await request_code(client)
    await request_key(client, email="new@example.com")
    assert [to for to, _ in mails[2:]] == ["new@example.com"] * 2


async def test_changing_the_address_by_csv_ends_the_codes_and_keys_sent_to_the_old_one(
        client, auth, lists, mails):
    make_user("aca", role="ACA", dept_name="PHY")
    for i in ("moved", "same"):
        make_user(i, role="FAC", dept_name="PHY")
        await request_code(client, i)
        await request_key(client, i, f"{i}@example.com")
    (_, moved_code), (_, moved_key), (_, same_code), (_, same_key) = mails
    await auth.login("aca")
    body = await bulk_add_users(client, f"{USERS_HEADER}\n"
        "MOVED,moved,A,B,FAC,PHY,,,new@example.com\n"
        "SAME,same,A,B,FAC,PHY,,,same@example.com\n")
    assert "Updated 2 users" in body["body"]
    assert (await login_with(client, moved_code, "moved"))["status"] == "ERROR"
    assert (await reset(client, moved_key, "moved", "new@example.com"))["status"] == "ERROR"
    assert (await login_with(client, same_code, "same"))["status"] == "OK"
    assert (await reset(client, same_key, "same", "same@example.com"))["status"] == "OK"


async def test_password_and_reset_of_a_deleted_user_are_refused_like_an_unknown_one(
        client, auth, db, mails):
    u = make_user("gone")
    await request_key(client, "gone", "gone@example.com")
    key = mails.pop()[1]
    old_hash = u.password_hashed
    # Locked as well: the reply must not say so either
    for change in ({"is_deleted": True}, {"is_locked": True}):
        M.User.update(**change).where(M.User.id == u.id).execute()
        assert await (await auth.login("gone")).get_json() == \
            {"status": "ERROR", "body": "Invalid user/password."}
        assert await reset(client, key, "gone", "gone@example.com") == \
            {"status": "ERROR", "body": apiAU.PRK_INVALID_MSG}
    assert M.User.get(M.User.id == u.id).password_hashed == old_hash


async def test_no_reset_key_is_issued_to_a_deleted_user(client, auth, app, db, mails):
    u = make_user("gone")
    make_user("sup", role="SUP")
    await auth.login("gone")  # makes this browser known for "gone"
    await auth.logout()
    M.User.update(is_deleted=True).where(M.User.id == u.id).execute()
    assert await request_key(client, "gone", "gone@example.com") == \
        await request_key(client, "nobody", "nobody@example.com") == \
        {"status": "OK", "body": apiAU.PRK_SENT_MSG}
    # Nor does the used-up limit tell them apart
    settings.save("signin_email_hourly_limit", 1)
    app.signin_email_times.append((datetime.now(), "someone"))
    assert await request_key(client, "gone", "gone@example.com") == \
        await request_key(client, "nobody", "nobody@example.com")
    await auth.login("sup")
    assert await post(client, "admin_gen_prk", {"id": u.id}) == \
        await post(client, "admin_gen_prk", {"id": 0}) == \
        {"status": "ERROR", "body": "User not found."}
    assert mails == [] and M.PasswordResetKey.select().count() == 0


@pytest.mark.parametrize("ask", [request_code, request_key])
async def test_a_second_request_soon_after_sends_no_email(client, app, db, mails, ask):
    make_user("test")
    first = await ask(client)
    async with app.test_app() as other:  # another browser
        assert await ask(other.test_client()) == first
    assert len(mails) == 1
    age_codes(app, apiAU.SIGNIN_EMAIL_GAP)
    age_keys(apiAU.SIGNIN_EMAIL_GAP)
    await ask(client)
    assert len(mails) == 2
    # The first one still works
    if ask is request_code:
        assert (await login_with(client, mails[0][1]))["status"] == "OK"
    else:
        assert (await reset(client, mails[0][1]))["status"] == "OK"


async def test_hourly_limit_holds_for_unknown_browsers_only(client, auth, app, db, mails):
    settings.save("signin_email_hourly_limit", 2)
    for i in ("test", "a", "b", "c"):
        make_user(i)
    make_user("sup", role="SUP")
    stranger = app.test_client()
    await auth.login("test")  # makes this browser known for "test"
    await auth.logout()
    assert (await request_code(stranger, "a"))["status"] == "OK"
    assert (await request_key(stranger, "b", "b@example.com"))["status"] == "OK"
    # The usual replies, for users and unknown login ids: the limit must not
    # tell them apart. This browser is known for "test", not for "c".
    for browser in (stranger, client):
        for login_id in ("c", "nobody"):
            assert await request_code(browser, login_id) == \
                {"status": "OK", "body": apiAU.LOGIN_CODE_SENT_MSG}
            assert await request_key(browser, login_id, f"{login_id}@example.com") == \
                {"status": "OK", "body": apiAU.PRK_SENT_MSG}
    assert len(mails) == 2 and "c" not in app.login_codes
    assert not M.PasswordResetKey.select().where(M.PasswordResetKey.login_id == "c").exists()
    assert (await request_code(client))["status"] == "OK"
    assert (await request_key(client))["status"] == "OK"
    assert [to for to, _ in mails] == ["a@example.com", "b@example.com"] + ["test@example.com"] * 2
    # The academic office can still issue a key
    await auth.login("sup")
    uid = M.User.get(M.User.login_id == "c").id
    assert (await post(client, "admin_gen_prk", {"id": uid}))["status"] == "OK"
    # The limit is per hour
    sent, login_id = app.signin_email_times[0]
    app.signin_email_times[0] = (sent - timedelta(hours=1), login_id)
    mails.clear()
    await request_code(stranger, "c")
    assert [to for to, _ in mails] == ["c@example.com"]


async def test_repeated_requests_leave_half_of_the_hourly_limit_to_others(client, app, db, mails):
    settings.save("signin_email_hourly_limit", 10)
    for i in ("a", "b", "new"):
        make_user(i)
    for _ in range(12):
        for i in ("a", "b"):
            await request_code(client, i)
        age_codes(app, apiAU.SIGNIN_EMAIL_GAP)
    assert len(mails) == 2 + 5  # the first of each, and 5 repeats
    await request_code(client, "new")
    assert mails[-1][0] == "new@example.com"


@pytest.mark.parametrize("ask", [request_code, request_key])
async def test_after_a_failed_email_the_next_request_sends_again(client, db, monkeypatch, ask):
    make_user("test")
    tried, fails = [], []

    class MailServer:
        def __init__(self, *args, **kwargs):
            if fails.pop(0):
                raise ConnectionRefusedError

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def starttls(self):
            pass

        def login(self, *args):
            pass

        def send_message(self, msg):
            tried.append(msg.get_content())

    monkeypatch.setitem(C.emailer.config, "dryrun", False)
    monkeypatch.setattr("smtplib.SMTP", MailServer)

    async def ask_and_wait():
        res = await ask(client)
        await asyncio.to_thread(wait, list(C.emailer.pending_tasks))
        return res

    fails[:] = [True, False]
    assert await ask_and_wait() == await ask_and_wait()
    assert len(tried) == 1 and not fails
    # That one was sent, so a further request sends nothing, and it works
    await ask_and_wait()
    assert len(tried) == 1
    secret = re.search(r"\b[A-Z0-9]{8}\b", tried[0]).group()
    works = login_with if ask is request_code else reset
    assert (await works(client, secret))["status"] == "OK"


async def test_a_failed_email_ends_only_the_code_it_carried(client, app, db, monkeypatch):
    make_user("test")
    sent = []
    monkeypatch.setattr(apiAU.CM, "send_login_code",
                        lambda to, code, mins, on_failure: sent.append((code, on_failure)))
    await request_code(client)
    age_codes(app, apiAU.SIGNIN_EMAIL_GAP)
    await request_code(client)
    (first, _), (second, failed) = sent
    failed()
    assert (await login_with(client, second))["status"] == "ERROR"
    assert (await login_with(client, first))["status"] == "OK"


async def test_a_forged_known_browser_cookie_is_ignored(client, app, db, mails):
    u = make_user("test")
    settings.save("signin_email_hourly_limit", 1)
    app.signin_email_times.append((datetime.now(), "someone"))
    forged = apiAU.URLSafeTimedSerializer("guess", salt=apiAU.KNOWN_BROWSER_COOKIE).dumps([u.id])
    client.set_cookie("localhost", apiAU.KNOWN_BROWSER_COOKIE, forged, path="/acadstack")
    await request_code(client)
    assert mails == []


async def test_known_browser_cookie_signs_nobody_in(client, auth, db):
    make_user("test")
    res = await auth.login()
    cookie = next(c for c in res.headers.getlist("Set-Cookie")
                  if c.startswith(apiAU.KNOWN_BROWSER_COOKIE))
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    await auth.logout()
    assert (await (await client.get("/acadstack/current_user")).get_json())["status"] == "ERROR"


@pytest.mark.parametrize("url", ["login", "login_with_code"])
async def test_other_websites_cannot_sign_a_visitor_in(client, db, mails, url):
    make_user("test")
    await request_code(client)
    data = json.dumps({"login_id": "test", "password": TEST_PASSWORD, "code": mails[0][1]})
    res = await client.post(f"/acadstack/{url}", headers={"Content-Type": "text/plain"}, data=data)
    assert await res.get_json() == {"status": "ERROR", "body": apiAU.NOT_JSON_MSG}
    assert (await (await client.get("/acadstack/current_user")).get_json())["status"] == "ERROR"


@pytest.mark.parametrize("url", ["send_login_code", "gen_prk"])
async def test_other_websites_cannot_request_sign_in_emails(client, db, mails, url):
    make_user("test")
    # What a form of another website can send without the browser asking first
    res = await client.post(f"/acadstack/{url}", headers={"Content-Type": "text/plain"},
                            data='{"login_id": "test", "email": "test@example.com"}')
    assert (await res.get_json())["status"] == "ERROR"
    assert mails == []


# ---- S8: no deletes over GET ----

@pytest.mark.parametrize("url", ["delete_doc/1", "delete_fees_txn_data/1", "wfnote_delete/1"])
async def test_delete_routes_reject_get(client, auth, db, url):
    make_user("aca", role="ACA")
    await auth.login("aca")
    # No GET route matches, so the request falls through to the static files.
    assert (await client.get(f"/acadstack/{url}")).status_code == 404


async def test_workflow_note_deleted_over_post(client, auth, db):
    make_user("aca", role="ACA")
    note = M.WorkflowNote.create(entity_key=1, entity_name="offer", note="n",
                                 txn_login_id="aca")
    await auth.login("aca")
    body = await (await client.post(f"/acadstack/wfnote_delete/{note.id}")).get_json()
    assert body == {"status": "OK", "body": "Deleted 1 records."}


async def test_drop_withdraw_rejects_get(client, auth, db):
    make_user("stu", role="STU")
    await auth.login("stu")
    assert (await client.get("/acadstack/drop_withdraw_course/1/DROP")).status_code == 404


def make_fee(student):
    return M.FeesTransaction.create(student=student, acad_session="2026-I", fees_txn_amt=100,
                                    fees_txn_no="T1", fees_txn_dt="2026-07-01",
                                    fees_txn_bank="B", doc_file_name="f")


async def test_faculty_cannot_delete_student_fee_record(client, auth, db):
    fee = make_fee(make_user("stu", role="STU"))
    make_user("fac", role="FAC")
    await auth.login("fac")
    body = await (await client.post(f"/acadstack/delete_fees_txn_data/{fee.id}")).get_json()
    assert body["status"] == "ERROR"
    assert not M.FeesTransaction.get_by_id(fee.id).is_deleted


@pytest.mark.parametrize("login_id,role", [("stu", "STU"), ("aca", "ACA")])
async def test_owner_and_academic_section_delete_fee_record(client, auth, db, login_id, role):
    fee = make_fee(make_user("stu", role="STU"))
    if role != "STU":
        make_user(login_id, role=role)
    await auth.login(login_id)
    body = await (await client.post(f"/acadstack/delete_fees_txn_data/{fee.id}")).get_json()
    assert body["status"] == "OK"
    assert M.FeesTransaction.get_by_id(fee.id).is_deleted


DENIED = "You are not allowed to access others' data! This incident has been reported."


async def test_student_cannot_fetch_others_fee_proof(client, auth, db):
    make_fee(make_user("stu", role="STU"))
    make_user("stu2", role="STU")
    await auth.login("stu2")
    body = await (await client.get("/acadstack/get_fees_txn_file/f")).get_json()
    assert body == {"status": "ERROR", "body": DENIED}


async def test_unknown_fee_proof_not_found(client, auth, db):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await (await client.get("/acadstack/get_fees_txn_file/nope")).get_json()
    assert body["status"] == "ERROR" and body["body"] != DENIED


@pytest.mark.parametrize("login_id,role", [("stu", "STU"), ("aca", "ACA")])
async def test_owner_and_academic_section_pass_fee_proof_check(client, auth, db, login_id, role):
    make_fee(make_user("stu", role="STU"))
    if role != "STU":
        make_user(login_id, role=role)
    await auth.login(login_id)
    # The proof file is not on disk, so only the access check is exercised here.
    body = await (await client.get("/acadstack/get_fees_txn_file/f")).get_json()
    assert body["body"] != DENIED


# ---- Student documents: only the uploader deletes ----

def make_doc(student, uploader, category="STU"):
    return M.UserDoc.create(user=student, category=category, description="d",
                            file_name="a.pdf", doc="", txn_login_id=uploader)


async def delete_doc(client, doc):
    return await (await client.post(f"/acadstack/delete_doc/{doc.id}")).get_json()


async def test_student_cannot_delete_staff_doc(client, auth, db):
    stu = make_user("stu", role="STU")
    doc = make_doc(stu, "aca")
    await auth.login("stu")
    assert (await delete_doc(client, doc))["status"] == "ERROR"
    assert M.UserDoc.get_or_none(M.UserDoc.id == doc.id)


async def test_student_cannot_delete_own_fee_proof(client, auth, db):
    stu = make_user("stu", role="STU")
    doc = make_doc(stu, "stu", category="FEETXN")
    await auth.login("stu")
    assert (await delete_doc(client, doc))["status"] == "ERROR"
    assert M.UserDoc.get_or_none(M.UserDoc.id == doc.id)


async def test_other_staff_cannot_delete_uploaders_doc(client, auth, db):
    doc = make_doc(make_user("stu", role="STU"), "aca")
    make_user("dea", role="DEA")
    await auth.login("dea")
    assert (await delete_doc(client, doc))["status"] == "ERROR"
    assert M.UserDoc.get_or_none(M.UserDoc.id == doc.id)


async def test_uploader_deletes_own_doc(client, auth, db):
    doc = make_doc(make_user("stu", role="STU"), "aca")
    make_user("aca", role="ACA")
    await auth.login("aca")
    assert (await delete_doc(client, doc))["status"] == "OK"
    assert not M.UserDoc.get_or_none(M.UserDoc.id == doc.id)


async def test_student_docs_list_marks_ownership(client, auth, db):
    stu = make_user("stu", role="STU")
    own = make_doc(stu, "stu")
    staff = make_doc(stu, "aca")
    make_doc(stu, "stu", category="FEETXN")
    await auth.login("stu")
    body = await (await client.get(f"/acadstack/get_student_docs/{stu.id}")).get_json()
    got = {d["id"]: d["can_delete"] for d in body["body"]}
    assert got == {own.id: True, staff.id: False}


@pytest.mark.parametrize("login_id,role", [("fac", "FAC"), ("hod", "HOD")])
async def test_faculty_and_hod_see_student_docs(client, auth, db, login_id, role):
    stu = make_user("stu", role="STU")
    doc = make_doc(stu, "aca")
    make_user(login_id, role=role)
    await auth.login(login_id)
    body = await (await client.get(f"/acadstack/get_student_docs/{stu.id}")).get_json()
    assert [(d["id"], d["can_delete"]) for d in body["body"]] == [(doc.id, False)]


async def test_student_cannot_see_others_docs(client, auth, db):
    stu = make_user("stu", role="STU")
    make_doc(stu, "aca")
    make_user("stu2", role="STU")
    await auth.login("stu2")
    body = await (await client.get(f"/acadstack/get_student_docs/{stu.id}")).get_json()
    assert body["status"] == "ERROR"


# ---- course_save author ----

def make_course(author):
    return M.Course.create(code="CS300", title="Old", ltp="3-0-0-6-3", status="DRA",
                           author=author)


async def test_faculty_cannot_edit_others_course_by_claiming_authorship(client, auth, db):
    crs = make_course(make_user("fac1", role="FAC"))
    fac2 = make_user("fac2", role="FAC")
    await auth.login("fac2")
    body = await post(client, "cour_save", {"id": crs.id, "title": "New", "txn_no": 1,
                                            "author": {"id": fac2.id}})
    assert body["status"] == "ERROR"
    assert (M.Course.get_by_id(crs.id).title, M.Course.get_by_id(crs.id).author_id) == \
        ("Old", crs.author_id)


async def test_author_edits_course_but_cannot_reassign_it(client, auth, db):
    crs = make_course(make_user("fac1", role="FAC"))
    fac2 = make_user("fac2", role="FAC")
    await auth.login("fac1")
    body = await post(client, "cour_save", {"id": crs.id, "title": "New", "txn_no": 1,
                                            "author": {"id": fac2.id}})
    assert body["status"] == "OK"
    c = M.Course.get_by_id(crs.id)
    assert (c.title, c.author_id) == ("New", crs.author_id)


# ---- S10: background job results ----

async def test_job_status_only_for_the_job_owner(client, auth, app, db):
    make_user("aca1", role="ACA")
    make_user("aca2", role="ACA")
    app.extensions["tasks"]["job1"] = {"owner": "aca1", "status": "done",
                                       "result": "ok", "completed_at": None, "error": None}
    await auth.login("aca2")
    body = await (await client.get("/acadstack/job_status/job1")).get_json()
    assert body["status"] == "ERROR"
    await auth.logout()
    await auth.login("aca1")
    for _ in range(2):  # Polling does not remove the result.
        body = await (await client.get("/acadstack/job_status/job1")).get_json()
        assert body["body"]["result"] == "ok"
    assert "owner" not in body["body"]


async def test_bulk_grade_sheets_only_for_the_job_owner(client, auth, app, db):
    make_user("aca1", role="ACA")
    make_user("aca2", role="ACA")
    app.extensions["tasks"]["job2"] = {"owner": "aca1", "status": "done"}
    await auth.login("aca2")
    body = await (await client.get("/acadstack/get_gradesheets/job2")).get_json()
    assert body == {"status": "ERROR", "body": "Job info not found for job2"}


# ---- S11: parse_number ----

@pytest.mark.parametrize("sval,expected", [
    ("3", 3), (" -4 ", -4), ("2.345", 2.35), ("3.", 3.0), ("3/2", 1.5),
    ("4/2", 2.0), ("07", 7), ("x", None), ("1+1", None),
])
def test_parse_number(sval, expected, monkeypatch):
    def no_eval(*args):
        raise AssertionError("eval called")
    monkeypatch.setattr(builtins, "eval", no_eval)
    assert C.parse_number(sval) == expected


# ---- S12: no raw exception text in responses ----

async def test_course_save_error_does_not_leak_exception_text(client, auth, db):
    make_user("aca", role="ACA")
    await auth.login("aca")
    body = await post(client, "cour_save", {"id": 999, "author": {"id": 1}})
    assert body == {"status": "ERROR", "body": "The course could not be saved because of an unexpected error. Please try again; if it keeps failing, contact the administrator."}
