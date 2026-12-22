"""View functions for managing the users and authentication tasks.

__author__ = "Balwinder Sodhi"
__copyright__ = "Copyright 2025"
__license__ = "MIT"
__version__ = "0.1"
__status__ = "Development"
"""

import asyncio
import base64
import csv
import hmac
import logging
import os
import create_email as CM
import models as DB
import common as C
import api_common as apiVC
import settings as ST
import face_api_proxy as fapi
import policy as P

from datetime import datetime as DT, timedelta
from quart import Blueprint, request, current_app as APP
from quart.helpers import send_file
from google.auth.transport import requests
from google.oauth2 import id_token
from werkzeug.utils import secure_filename

def init_routes(bp:Blueprint):
    bp.add_url_rule('/oauth/<string:token>', view_func=oauth_verify, methods=['GET'])
    bp.add_url_rule('/login', view_func=login, methods=['POST'])
    bp.add_url_rule('/logout', view_func=apiVC.logout, methods=['GET', 'POST'])
    bp.add_url_rule('/current_user', view_func=apiVC.get_current_user_and_nav, methods=['GET'])
    bp.add_url_rule('/reset_password', view_func=reset_password, methods=['POST'])
    bp.add_url_rule('/gen_prk', view_func=gen_prk, methods=['POST'])
    bp.add_url_rule('/change_password', view_func=change_password, methods=['POST'])
    bp.add_url_rule('/admin_gen_prk', view_func=admin_gen_prk, methods=['POST'])
    bp.add_url_rule('/add_users', view_func=bulk_add_users, methods=['POST'])
    bp.add_url_rule('/user_find', view_func=user_find, methods=['POST'])
    bp.add_url_rule('/user/<int:my_id>', view_func=user_view, methods=['GET'])
    bp.add_url_rule('/user_save', view_func=user_save, methods=['POST'])
    bp.add_url_rule('/curricula', view_func=curricula, methods=['GET'])
    bp.add_url_rule('/user_delete', view_func=user_delete, methods=['POST'])
    bp.add_url_rule('/instructor_lookup/<string:query_str>', view_func=instructor_lookup, methods=['GET'])
    bp.add_url_rule('/student_lookup/<path:query_str>', view_func=student_lookup, methods=['GET'])
    bp.add_url_rule('/students_find', view_func=find_students, methods=['POST'])
    bp.add_url_rule('/my_photo', view_func=get_my_photo, methods=['GET'])
    bp.add_url_rule('/get_image/<string:file_name>', view_func=get_image, methods=['GET'])
    bp.add_url_rule('/find_advisor', view_func=find_advisor, methods=['POST'])
    bp.add_url_rule('/assign_advisor', view_func=assign_advisor, methods=['POST'])


def __encode_face_to_json(photo_str):
    if photo_str.startswith(apiVC.B64_HDR):
        photo_b64 = photo_str[len(apiVC.B64_HDR):]
        face_enc = fapi.get_face_encoding_b64(photo_b64)
        return apiVC.np_to_json(face_enc)
    else:
        raise Exception(
            "Please supply a JPG format image. Mere renaming to .jpg won't work!")


# A reset key is valid for PRK_TTL. After the lockout_limit setting's number
# of wrong keys the outstanding keys are discarded and resets for that login
# are refused for PRK_TTL. At most that many keys are issued per login within
# PRK_TTL.
PRK_TTL = timedelta(minutes=30)
PRK_SENT_MSG = ("If the login id and email match an account, a password "
                "reset key has been emailed to it.")
PRK_INVALID_MSG = "Invalid or expired reset key."

# Verified against when the login id is unknown, so that the response takes
# about as long as for a known login id.
_DUMMY_HASH = C.hash_password(C.get_rand_str(16))


def __prk_locked_out(login_id):
    count, since = APP.prk_failures.get(login_id, (0, None))
    if count < ST.get("lockout_limit"):
        return False
    if DT.now() - since < PRK_TTL:
        return True
    APP.prk_failures.pop(login_id, None)
    return False


def __record_wrong_prk(login_id):
    count, _ = APP.prk_failures.get(login_id, (0, None))
    APP.prk_failures[login_id] = (count + 1, DT.now())
    if count + 1 >= ST.get("lockout_limit"):
        logging.warning(f"Too many wrong reset keys for {login_id}; "
                        "password reset locked out.")
        __clear_prk_for_user(login_id)


def __issue_prk(login_id):
    """Creates a fresh reset key for login_id, unless too many were issued
    recently (within PRK_TTL). Returns the key, or None if rate-limited."""
    recent = DB.PasswordResetKey.select().where(
        (DB.PasswordResetKey.login_id == login_id) &
        (DB.PasswordResetKey.ins_ts > DT.now() - PRK_TTL)).count()
    if recent >= ST.get("lockout_limit"):
        logging.warning(f"Too many password reset key requests for {login_id}.")
        return None
    prk_str = C.get_rand_str(size=8)
    apiVC.save_entity(DB.PasswordResetKey(login_id=login_id, prk=prk_str))
    return prk_str


async def gen_prk():
    try:
        lf = await request.get_json(force=True)
        login_id = lf.get("login_id")
        email = lf.get("email")
        logging.debug(
            "Received password reset key request for user {}".format(login_id))

        u = DB.User.get_or_none((DB.User.login_id == login_id)
                             & (DB.User.email == email))

        if not u:
            logging.warning(
                "Attempted to initiate password reset for non-existent user {}".format(login_id))
        elif u.is_locked or __prk_locked_out(login_id):
            logging.warning(f"Password reset key not issued to {login_id}: "
                            "account or password reset locked.")
        else:
            prk_str = __issue_prk(login_id)
            if prk_str:
                CM.send_password_reset_code(email, prk_str)
        return apiVC.ok_json(PRK_SENT_MSG)

    except Exception as ex:
        msg = "Error when generating password reset key."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("users.edit")
async def admin_gen_prk():
    """Lets an admin (users.edit:any) issue a password reset key for another
    user, e.g. for onboarding or when the user's email is unreachable. The
    key is returned in the response so the admin can relay it out of band;
    the user still sets their own new password via the existing reset-key
    screen, so the admin never sees or sets the actual password."""
    try:
        actor = P.current_actor()
        if not actor.has("users.edit:any"):
            return apiVC.error_json("Insufficient privileges to perform the operation!")

        fd = await request.get_json(force=True)
        u = DB.User.get_or_none(DB.User.id == int(fd.get("id") or 0))
        if not u:
            return apiVC.error_json("User not found.")

        # Clear stale keys and lockout state before issuing a fresh key -
        # doing this after would delete the key just issued below.
        __clear_prk_for_user(u.login_id)
        APP.prk_failures.pop(u.login_id, None)

        prk_str = __issue_prk(u.login_id)
        if not prk_str:
            return apiVC.error_json(
                "Too many reset keys were issued recently for this user. Please try again later.")

        CM.send_password_reset_code(u.email, prk_str)
        logging.info(f"{actor.login_id} issued a password reset key for {u.login_id}.")
        return apiVC.ok_json({"login_id": u.login_id, "key_code": prk_str})

    except Exception as ex:
        msg = "Error when generating password reset key for user."
        logging.exception(msg)
        return apiVC.error_json(msg)


async def reset_password():
    try:
        lf = await request.get_json(force=True)
        login_id = lf.get("login_id")
        email = lf.get("email")
        new_password = lf.get("new_password")
        key_code = lf.get("key_code")

        logging.debug("Password reset key for user {}".format(login_id))

        u = DB.User.get_or_none((DB.User.login_id == login_id)
                             & (DB.User.email == email))

        if not u:
            logging.warning(
                "Attempted to reset password for non-existent user {}".format(login_id))
            return apiVC.error_json(PRK_INVALID_MSG)
        if u.is_locked or __prk_locked_out(login_id):
            logging.warning(f"Password reset refused for locked user {login_id}.")
            return apiVC.error_json(PRK_INVALID_MSG)

        # Several outstanding keys can be valid at once (e.g. one an admin
        # issued and one the user requested themselves), so any unexpired
        # key for this login should work, not just the most recently issued.
        candidates = DB.PasswordResetKey.select().where(
            (DB.PasswordResetKey.login_id == login_id) &
            (DB.PasswordResetKey.ins_ts > DT.now() - PRK_TTL))
        matched = key_code and any(hmac.compare_digest(
            c.prk.encode(), str(key_code).encode()) for c in candidates)
        if matched:
            u.password_hashed = C.hash_password(new_password)
            apiVC.save_entity(u)
            __clear_prk_for_user(login_id)
            APP.prk_failures.pop(login_id, None)
            CM.send_password_changed_alert(u.email, u.first_name)
            return apiVC.ok_json("Your password has been changed!")

        __record_wrong_prk(login_id)
        return apiVC.error_json(PRK_INVALID_MSG)

    except Exception as ex:
        msg = "Error when resetting password."
        logging.exception(msg)
        return apiVC.error_json(msg)


async def change_password():
    try:
        u = apiVC.logged_in_user()
        if not u:
            return apiVC.error_json("User not logged in.")

        lf = await request.get_json(force=True)
        old_password = lf.get("old_password")
        new_password = lf.get("new_password")

        if not C.verify_password(old_password, u.password_hashed):
            logging.warning(
                "Wrong current password given while changing password for {}".format(u.login_id))
            return apiVC.error_json("Current password is incorrect.")

        u.password_hashed = C.hash_password(new_password)
        apiVC.save_entity(u)
        CM.send_password_changed_alert(u.email, u.first_name)
        return apiVC.ok_json("Your password has been changed!")

    except Exception as ex:
        msg = "Error when changing password."
        logging.exception(msg)
        return apiVC.error_json(msg)


def __clear_prk_for_user(login_id):
    DB.PasswordResetKey.delete().where(
        DB.PasswordResetKey.login_id == login_id).execute()


@P.require("users.view")
async def get_my_photo():
    try:
        cu = apiVC.logged_in_user()
        if cu.known_faces.exists():
            photo = cu.known_faces.order_by(-DB.KnownFace.ins_ts)[0].photo
            return apiVC.ok_json(photo)
        # No photo uploaded yet is normal, not an error: the page shows a placeholder.
        return apiVC.ok_json("")
    except Exception as ex:
        msg = "Error when fetching your photo."
        logging.exception(msg)
        return apiVC.error_json(msg)


async def login():
    try:
        lf = await request.get_json(force=True)
        login_id = lf.get("login_id")
        plain_pass = lf.get("password")
        logging.debug("Received login request for user {}".format(login_id))

        u = DB.User.get_or_none(DB.User.login_id == login_id)
        valid = False
        if u:
            logging.info("Got user: {0}, {1}".format(u.login_id, u.first_name))
            valid = C.verify_password(plain_pass, u.password_hashed)
            if valid and u.is_locked:
                return apiVC.error_json("Your account is locked. Please contact the administrator.")
            if valid and C.password_needs_rehash(u.password_hashed):
                DB.User.update(password_hashed=C.hash_password(plain_pass)).where(
                    DB.User.id == u.id).execute()
        else:
            C.verify_password(str(plain_pass), _DUMMY_HASH)

        if not valid:
            return apiVC.error_json("Invalid user/password.")
        else:
            user_obj = {"id": u.id, "login_id": login_id,
                        "first_name": u.first_name, "last_name": u.last_name,
                        "category": u.person.category, "degree": u.person.degree,
                        "degree_level": apiVC.degree_level(u.person.degree),
                        "deg_type": u.person.deg_type, "role_name": u.get_role_label(),
                        "role": u.role, "dept": u.person.dept_name,
                        "deg_type_spec": u.person.deg_type_spec, 
                        "current_status": u.person.current_status}
            apiVC.session['user'] = user_obj
            actor = P.current_actor()
            nav = apiVC.init_navbar_items(actor, user_obj["degree_level"])
            APP.active_users[C.this_user_name_login_id()] = DT.now()
            return apiVC.ok_json({"user": {**user_obj, "perms": sorted(actor.perms)},
                                  "nav": nav, "institute": apiVC.institute_info()})
    except Exception as ex:
        msg = "Error when authenticating."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("users.find")
async def user_find():
    try:
        fd = await request.get_json(force=True)
        dept_name, org_id, fname, lname, role = fd.get("dept_name"), \
                                                fd.get("org_id"), fd.get("first_name"), fd.get("last_name"), \
                                                fd.get("role")

        pg_no = int(fd.get('pg_no', 1))
        query = DB.User.select(DB.User.id, DB.Person.id, DB.Person.dept_name,
                               DB.Person.org_id, DB.User.role, 
                               DB.User.first_name, DB.User.last_name
                            ).join(DB.Person, DB.ORM.JOIN.LEFT_OUTER)
        # TODO: Fetch faces
        query = query.where(DB.User.is_deleted != True)
        if dept_name:
            query = query.where(DB.Person.dept_name.contains(dept_name))
        if org_id:
            query = query.where(DB.Person.org_id.contains(org_id))
        if role:
            query = query.where(DB.User.role == role)
        if fname:
            query = query.where(DB.User.first_name.contains(fname))
        if lname:
            query = query.where(DB.User.last_name.contains(lname))

        users = query.order_by(-DB.User.id).paginate(pg_no, ST.get("page_size"))
        serialized = []
        for r in users:
            uobj = apiVC.model_to_dict(r, exclude=[DB.User.password_hashed])
            uobj["photo"] = r.known_faces[0].photo if r.known_faces else ""
            serialized.append(uobj)

        has_next = len(users) >= ST.get("page_size")
        res = {"users": serialized, "pg_no": pg_no, "pg_size": ST.get("page_size"),
               "has_next": has_next}
        return apiVC.ok_json(res)

    except Exception as ex:
        msg = "Error when finding users."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("users.view")
async def user_view(my_id):
    try:
        actor = P.current_actor()
        if not actor.allowed("users.view", own=lambda: my_id == actor.id):
            return apiVC.error_json("You cannot access other users' information!")

        res = DB.User.select(DB.User, DB.Person).join(DB.Person, DB.ORM.JOIN.LEFT_OUTER).where(DB.User.id == my_id)
        if res:
            user = res[0]
            obj = apiVC.model_to_dict(user, exclude=[DB.User.password_hashed])
            link = DB.StudentAdvisor.get_or_none(DB.StudentAdvisor.student == my_id)
            if link:
                obj["advisor_name"] = link.advisor.get_full_name()
            obj["advisee_count"] = DB.StudentAdvisor.select().where(
                DB.StudentAdvisor.advisor == my_id).count()
            obj["known_faces"] = [apiVC.model_to_dict(kf) for kf in user.known_faces]
            return apiVC.ok_json(obj)
        else:
            return apiVC.error_json("Record not found for ID {}".format(my_id))
    except Exception as ex:
        msg = "Error when fetching User details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("users.edit")
async def curricula():
    """The degree requirement sets (curricula) a student can be held to, for
    choosing one on the user details screen. Only those who edit any user
    (users.edit:any) set a student's curriculum."""
    if not P.current_actor().has("users.edit:any"):
        return apiVC.error_json("Insufficient privileges to perform the operation!")
    return apiVC.ok_json([{k: r[k] for k in ("code", "name", "degree", "dept", "from_year",
                                             "until_year")}
                          for r in ST.get("degree_requirements")])


# Request fields that user_save copies onto the user and person records.
# Users without users.edit:any may edit only their own names.
USER_ADMIN_FIELDS = ["login_id", "email", "first_name", "last_name", "role",
                     "is_locked", "txn_no"]
USER_SELF_FIELDS = ["first_name", "last_name", "txn_no"]
PERSON_EXCLUDED_FIELDS = ["id", "is_deleted", "ins_ts", "upd_ts", "txn_login_id"]


def _check_curriculum(per, role):
    """Raises AcadStackException unless the person's curriculum (the degree
    requirement set they are held to, blank for the set of their batch) fits
    their program and department; blank is stored as None. A user whose role
    is not a student's is held to none: the Curriculum field is not shown
    for them, so a set kept would be out of reach."""
    per.curriculum = per.curriculum or None
    if role not in P.roles_with("roster.student"):
        per.curriculum = None
    if per.curriculum:
        error = apiVC.curriculum_error(ST.get("degree_requirements"), per.degree,
                                       per.dept_name, per.curriculum)
        if error:
            raise C.AcadStackException(f"Curriculum of {per.org_id}: {error}")


@P.require("users.edit")
async def user_save():
    try:
        fd = await request.get_json(force=True)

        logging.info("Saving user details: {}".format(
            {k: v for k, v in fd.items() if k != "photo_new"}))
        cid = int(fd.get("id") or 0)
        actor = P.current_actor()
        is_admin = actor.has("users.edit:any")
        if (not is_admin) and cid != actor.id:
            return apiVC.error_json("Insufficient privileges to perform the operation!")
        if not is_admin and "photo_new" in fd:
            return apiVC.error_json("Only the academic section can change the photo!")

        user_fd = {k: v for k, v in fd.items()
                   if k in (USER_ADMIN_FIELDS if is_admin else USER_SELF_FIELDS)}
        has_person = is_admin and "person" in fd
        person_fd = {k: v for k, v in (fd.get("person") or {}).items()
                     if k not in PERSON_EXCLUDED_FIELDS} if has_person else {}
        if "role" in user_fd and not DB.Role.get_or_none(DB.Role.code == user_fd["role"]):
            return apiVC.error_json("Invalid role!")

        user_mod = DB.User.get_by_id(cid) if cid else DB.User()
        # Only a permissions admin may edit one, or grant a role that makes one.
        if (not actor.has(P.ADMIN_PERM)
                and any(P.ADMIN_PERM in P.perms_of(r) for r in (user_mod.role, user_fd.get("role")) if r)):
            return apiVC.error_json("Only a permissions admin can edit a permissions admin or grant that role!")
        if (cid == actor.id and actor.has(P.ADMIN_PERM) and "role" in user_fd
                and P.ADMIN_PERM not in P.perms_of(user_fd["role"])):
            return apiVC.error_json(f"You cannot change your own role to one without {P.ADMIN_PERM}!")

        # Call the face service before opening the transaction, and off the
        # event loop.
        if "photo_new" in fd:
            img_data_b64 = fd["photo_new"]
            if not img_data_b64.startswith(apiVC.B64_HDR):
                raise C.AcadStackException("Expected JPEG images only!")
            face_enc = await asyncio.to_thread(__encode_face_to_json, img_data_b64)

        with DB.db.atomic() as txn:
            if cid:
                if user_mod.is_locked and not fd.get("is_locked"):
                    __clear_prk_for_user(user_mod.login_id)
                    APP.prk_failures.pop(user_mod.login_id, None)

                C.update_model_skip_unknown(user_mod, user_fd)
                if has_person and user_mod.person_id:
                    per = user_mod.person
                    old_degree = per.degree
                    C.update_model_skip_unknown(per, person_fd)
                    _check_curriculum(per, user_mod.role)
                    if 1 != apiVC.update_entity(DB.Person, per):
                        return apiVC.error_json("Could not update. Please try again.")
                    apiVC.clear_credits_data_of_person(per, old_degree)
                elif has_person:
                    per = DB.Person()
                    C.update_model_skip_unknown(per, person_fd)
                    _check_curriculum(per, user_mod.role)
                    apiVC.save_entity(per)
                    user_mod.person = per
                elif user_mod.person_id and \
                        user_mod.role not in P.roles_with("roster.student"):
                    # A role change without the person record (_check_curriculum)
                    DB.Person.update(curriculum=None).where(
                        DB.Person.id == user_mod.person_id).execute()
                if apiVC.update_entity(DB.User, user_mod) != 1:
                    return apiVC.error_json("Could not update. Please try again.")
                logging.debug("Updated DB.User details: {}".format(user_mod))
            else:
                per = DB.Person()
                C.update_model_skip_unknown(per, person_fd)
                _check_curriculum(per, user_fd.get("role"))
                apiVC.save_entity(per)
                logging.debug("Inserted Person: {}".format(per))
                user_mod.person = per
                user_mod.password_hashed = C.hash_password(C.get_rand_str())
                C.update_model_skip_unknown(user_mod, user_fd)
                apiVC.save_entity(user_mod)
                logging.debug("Inserted DB.User: {}".format(user_mod))

            # Save the photos
            if "photo_new" in fd:
                kf_mod = DB.KnownFace()
                img_data = base64.b64decode(img_data_b64[len(apiVC.B64_HDR):])
                # Save the image to disk
                kf_mod.photo = apiVC.save_file_to_uploads_folder("photos", img_data)
                kf_mod.user = user_mod
                kf_mod.face_enc = face_enc
                apiVC.save_entity(kf_mod)

                # Delete the old photo, if it belongs to this user
                if "known_faces" in fd and fd["known_faces"]:
                    kfid = fd["known_faces"][0]["id"]
                    DB.KnownFace.delete().where((DB.KnownFace.id == kfid) &
                        (DB.KnownFace.user == user_mod.id)).execute()

            txn.commit()
        if not cid:
            CM.send_user_creation_email(fd.get("email"), fd.get("login_id"))
        return await user_view(my_id=user_mod.id)

    except Exception as ex:
        msg = "Error when saving DB.User details."
        logging.exception(msg)
        return apiVC.error_json(str(ex) if isinstance(ex, C.AcadStackException) else msg)


@P.require("users.lookup")
async def instructor_lookup(query_str):
    try:
        query = DB.User.select(DB.User.id, DB.Person.id, DB.Person.dept_name,
                               DB.Person.org_id, DB.User.role,
                               DB.User.first_name, DB.User.last_name
                            ).join(DB.Person, DB.ORM.JOIN.LEFT_OUTER)
        query = query.where(DB.User.is_deleted != True)
        query = query.where(DB.User.role.in_(P.roles_with("roster.instructor")) & 
                            (DB.User.first_name.contains(query_str)
                             | DB.User.last_name.contains(query_str)))
        users = query.order_by(-DB.User.id).limit(15)
        serialized = [{"user_id": r.id, "first_name": r.first_name,
                       "last_name": r.last_name,
                       "dept_name": r.person.dept_name, 
                       "org_id": r.person.org_id} for r in users]

        return apiVC.ok_json(serialized)

    except Exception as ex:
        msg = "Error when looking up instructors."
        logging.exception(msg)
        return apiVC.error_json(msg)


def __format_row(row):
    return "{0}, {1}, {2}".format(row["org_id"], row["login_id"], row["email"])


USER_CSV_COLUMNS = ("org_id", "login_id", "first_name", "last_name", "role",
                    "department", "degree", "year_of_entry", "email")
# Optional: the code of the degree requirement set the student is held to,
# blank for the set of their batch. Without the column a user keeps theirs.
CURRICULUM_COLUMN = "curriculum"


def __user_row_error(row, codes):
    """Why the user CSV row can't be saved, or None. ``codes`` holds the
    valid codes of each list the row refers to."""
    if not row["org_id"] or not row["login_id"]:
        return "org_id and login_id are required"
    for col, lst in (("role", "UserRoles"), ("department", "Departments")):
        if row[col] not in codes[lst]:
            return f"unknown {col} '{row[col]}'"
    if row["degree"] and row["degree"] not in codes["Degrees"]:
        return f"unknown degree '{row['degree']}'"
    if row["year_of_entry"] and not (len(row["year_of_entry"]) == 4
                                     and row["year_of_entry"].isdigit()):
        return f"year_of_entry '{row['year_of_entry']}' is not a 4-digit year"
    return None


@P.require("users.bulk_add")
async def bulk_add_users():
    try:
        users_file = (await request.files)['users_file']
        if users_file.filename == '':
            return apiVC.error_json("No file supplied!")
        local_file_nm = C.get_rand_str(4) + "_" + secure_filename(users_file.filename)
        file_path = os.path.join(apiVC.get_upload_folder_for_user(), local_file_nm)
        await users_file.save(file_path)
        sd = apiVC.static_data_dict()
        codes = {lst: {x["id"] for x in sd[lst] if x["id"]}
                 for lst in ("UserRoles", "Departments", "Degrees")}
        student_roles = set(P.roles_with("roster.student"))
        updated = []
        failed = []
        created = 0
        try:
            with open(file_path, newline='') as csvfile:
                reader = csv.DictReader(csvfile)
                missing = [c for c in USER_CSV_COLUMNS if c not in (reader.fieldnames or [])]
                if missing:
                    return apiVC.error_json(f"The file has no column {', '.join(missing)}.")
                has_curriculum = CURRICULUM_COLUMN in reader.fieldnames
                # Line 1 is the header
                for line_no, row in enumerate(reader, start=2):
                    row = {c: (row[c] or "").strip() for c in USER_CSV_COLUMNS +
                           ((CURRICULUM_COLUMN,) if has_curriculum else ())}
                    err = __user_row_error(row, codes)
                    if err:
                        failed.append(f"line {line_no}: {err}")
                        continue
                    try:
                        # A savepoint, so that a failed row leaves the others saved
                        with DB.db.atomic():
                            p = DB.Person.get_or_none(DB.Person.org_id == row["org_id"])
                            existing = p is not None
                            if not p:
                                p = DB.Person()
                                # Student lookup and bulk enrolment find registered students only
                                if row["role"] in student_roles:
                                    p.current_status = "REG"

                            u = DB.User.get_or_none(DB.User.login_id == row["login_id"])
                            creating = u is None
                            if creating:
                                # Generate random password, user will reset it later
                                u = DB.User(password_hashed=C.hash_password(C.get_rand_str(8)))

                            old_degree = p.degree
                            p.org_id = row["org_id"]
                            p.dept_name = row["department"]
                            p.year_of_entry = row["year_of_entry"] or None
                            p.degree = row["degree"] or None
                            if has_curriculum:
                                p.curriculum = row[CURRICULUM_COLUMN]
                            _check_curriculum(p, row["role"])
                            p.save()
                            if existing:
                                apiVC.clear_credits_data_of_person(p, old_degree)

                            u.login_id = row["login_id"]
                            u.first_name = row["first_name"]
                            u.last_name = row["last_name"]
                            u.email = row["email"]
                            u.role = row["role"]
                            u.person = p.id
                            u.save()
                        if creating:
                            created += 1
                        if existing:
                            updated.append(__format_row(row))
                    except DB.ORM.IntegrityError as ierr:
                        logging.error(f"Skipping to next. {ierr}")
                        failed.append(f"line {line_no}: org_id, login_id or email "
                                      f"already used by another user ({__format_row(row)})")
                    except DB.ORM.DataError as derr:
                        logging.error(f"Skipping to next. {derr}")
                        failed.append(f"line {line_no}: a value is too long")
                    except C.AcadStackException as aerr:
                        failed.append(f"line {line_no}: {aerr}")
        finally:
            os.remove(file_path)  # Cleanup

        return apiVC.ok_json("Created {0} new users. Updated {1} users: {2}. Failed {3} records: {4}"
                       .format(created, len(updated), str(updated), len(failed), str(failed)))

    except Exception as ex:
        msg = "Error when handling bulk user creation."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("users.view")
async def get_image(file_name):
    try:
        actor = P.current_actor()
        if not actor.allowed("users.view", own=lambda: DB.KnownFace.select().where(
                (DB.KnownFace.photo == file_name) &
                (DB.KnownFace.user == actor.id)).exists()):
            return apiVC.error_json("Access to the image not allowed!")
        fp = os.path.join(apiVC.get_upload_folder(),
                          "photos", secure_filename(file_name))
        return await send_file(fp)
    except Exception as ex:
        msg = "Error when loading image."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("users.lookup")
async def student_lookup(query_str):
    try:
        if not query_str.strip():
            return apiVC.error_json("Entry number pattern is required!")

        query = DB.User.select(DB.User.id, DB.Person.id, DB.Person.dept_name,
                               DB.Person.org_id, DB.User.role,
                               DB.User.first_name, DB.User.last_name
                            ).join(DB.Person, DB.ORM.JOIN.LEFT_OUTER)

        query = query.where(DB.User.is_deleted != True)
        query = query.where(DB.User.role.in_(P.roles_with("roster.student")) & 
                            (DB.Person.org_id.startswith(query_str) &
                             (DB.Person.current_status == 'REG')))
        users = query.order_by(DB.Person.org_id)
        serialized = [{"user_id": r.id,"first_name": r.first_name,
                       "last_name": r.last_name,
                       "dept_name": r.person.dept_name, "org_id": r.person.org_id} for r in users]

        return apiVC.ok_json(serialized)

    except Exception as ex:
        msg = "Error when looking up students."
        logging.exception(msg)
        return apiVC.error_json(msg)


def oauth_verify(token):
    """
    Validate the OAuth token with Google OAuth
    """
    try:
        # Specify the CLIENT_ID of the app that accesses the backend
        CLIENT_ID = C.app_config("oauth_client_id")
        oauth_domain = C.app_config("oauth_domain")
        idinfo = id_token.verify_oauth2_token(token,
                                              requests.Request(), CLIENT_ID)

        # If auth request is from a G Suite domain:
        if idinfo['hd'] != oauth_domain:
            raise C.AcadStackException(f'Login allowed with only {oauth_domain} accounts!')

        # ID token is valid. Get the user's Google Account ID from the decoded token.
        email_id = idinfo['email']
        u = DB.User.get_or_none(DB.User.email == email_id)
        if u:
            if u.is_locked:
                return apiVC.error_json("Your account is locked. Please contact the administrator.")
        else:
            return apiVC.error_json(f"The user with email {email_id} not found!")

        logging.info(f"Got user: {u.login_id}, {u.first_name}")
        user_obj = {"id": u.id, "login_id": u.login_id,
                    "first_name": u.first_name, "last_name": u.last_name,
                    "role_name": u.get_role_label(), "role": u.role,
                    "category": u.person.category,"degree": u.person.degree,
                    "degree_level": apiVC.degree_level(u.person.degree),
                    "deg_type": u.person.deg_type,"dept": u.person.dept_name,
                    "deg_type_spec": u.person.deg_type_spec, 
                    "current_status": u.person.current_status,"is_oauth": True}
            
        C.session['user'] = user_obj
        return apiVC.ok_json("Login successful.")

    except Exception as ex:
        # Invalid token
        msg = str(ex) if isinstance(ex, C.AcadStackException) else "Error when authenticating."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("users.delete")
async def user_delete():
    fd = await request.get_json(force=True)
    user_ids = fd.get("ids")
    if user_ids:
        with DB.db.atomic():
            q = (DB.User.update({DB.User.is_deleted: True})
                 .where(DB.User.id.in_(user_ids)))
            rc = q.execute()
            # A deleted user is out of reach of the user details screen, and
            # saving the sets no longer checks them, so a set kept could go
            # missing (check_degree_requirements)
            DB.Person.update(curriculum=None).where(DB.Person.id.in_(
                DB.User.select(DB.User.person).where(DB.User.id.in_(user_ids)))).execute()
        return apiVC.ok_json("Deleted {0} users!".format(rc))
    else:
        return apiVC.error_json("No user specified! Nothing to delete.")


@P.require("students.find")
async def find_students():
    try:
        fd = await request.get_json(force=True)
        fname, lname, email = fd.get("first_name"), \
            fd.get("last_name"),  fd.get("email")
        org_id, degree, year_of_entry, dept_name = fd.get("org_id"), \
            fd.get("degree"), fd.get("year_of_entry"), fd.get("dept_name")

        query = DB.User.select(DB.User.id, DB.Person.dept_name,
                               DB.Person.year_of_entry, DB.Person.dept_name, 
                               DB.Person.org_id, DB.Person.degree, DB.User.email,
                               DB.User.first_name, DB.User.last_name
                            ).join(DB.Person, DB.ORM.JOIN.LEFT_OUTER)
        query = query.where(DB.User.is_deleted != True)
        query = query.where(DB.User.role.in_(P.roles_with("roster.student")))
        if email:
            query = query.where(DB.User.email.contains(email))
        if org_id:
            query = query.where(DB.Person.org_id.contains(org_id))
        if fname:
            query = query.where(DB.User.first_name.contains(fname))
        if lname:
            query = query.where(DB.User.last_name.contains(lname))
        if degree:
            query = query.where(DB.Person.degree == degree)
        if year_of_entry:
            query = query.where(DB.Person.year_of_entry == year_of_entry)
        if dept_name:
            query = query.where(DB.Person.dept_name == dept_name)

        students = query.order_by(-DB.User.id)
        data = []
        for r in students:
            obj = {"id": r.id, "org_id": r.person.org_id,
                    "first_name": r.first_name,
                    "last_name": r.last_name,
                    "degree": r.person.degree, 
                    "dept_name": r.person.dept_name,
                    "year_of_entry": r.person.year_of_entry,
                    "dept_name": r.person.dept_name}
            data.append(obj)
        
        return apiVC.ok_json(data)

    except Exception as ex:
        msg = "Error when finding students."
        logging.exception(msg)
        return apiVC.error_json(msg)


ADVISOR_FILTERS = ("dept_name", "degree", "year_of_entry", "roll_nos", "name",
                   "advisor_id", "unassigned")


@P.require("advisors.view")
async def find_advisor():
    """The students matching the filters, each with their advisor."""
    try:
        fd = await request.get_json(force=True)
        if not any(fd.get(k) for k in ADVISOR_FILTERS):
            return apiVC.error_json("Please specify at least one search field!")

        Adv = DB.User.alias()
        query = (DB.User.select(DB.User.id, DB.User.first_name, DB.User.last_name,
                                DB.Person.org_id, DB.Person.dept_name, DB.Person.degree,
                                DB.Person.year_of_entry, Adv.id.alias("advisor_id"),
                                Adv.first_name.alias("adv_first"),
                                Adv.last_name.alias("adv_last"))
                 .join(DB.Person)
                 .switch(DB.User)
                 .join(DB.StudentAdvisor, DB.ORM.JOIN.LEFT_OUTER,
                       on=(DB.StudentAdvisor.student == DB.User.id))
                 .join(Adv, DB.ORM.JOIN.LEFT_OUTER, on=(Adv.id == DB.StudentAdvisor.advisor))
                 .where((DB.User.is_deleted != True) &
                        DB.User.role.in_(P.roles_with("roster.student"))))
        if fd.get("dept_name"):
            query = query.where(DB.Person.dept_name == fd["dept_name"])
        if fd.get("degree"):
            query = query.where(DB.Person.degree == fd["degree"])
        if fd.get("year_of_entry"):
            query = query.where(DB.Person.year_of_entry == str(fd["year_of_entry"]))
        # Roll numbers, or their prefixes, separated by commas or spaces
        roll_nos = (fd.get("roll_nos") or "").replace(",", " ").split()
        if roll_nos:
            cond = DB.Person.org_id.startswith(roll_nos[0])
            for r in roll_nos[1:]:
                cond |= DB.Person.org_id.startswith(r)
            query = query.where(cond)
        if fd.get("name"):
            query = query.where(DB.User.first_name.contains(fd["name"]) |
                                DB.User.last_name.contains(fd["name"]))
        if fd.get("advisor_id"):
            query = query.where(DB.StudentAdvisor.advisor == fd["advisor_id"])
        if fd.get("unassigned"):
            query = query.where(DB.StudentAdvisor.id.is_null())

        data = [{"id": r["id"], "org_id": r["org_id"],
                 "first_name": r["first_name"], "last_name": r["last_name"],
                 "dept_name": r["dept_name"], "degree": r["degree"],
                 "year_of_entry": r["year_of_entry"], "advisor_id": r["advisor_id"],
                 "advisor_name": f"{r['adv_first']} {r['adv_last']}" if r["advisor_id"] else None}
                for r in query.order_by(DB.Person.org_id).dicts()]
        return apiVC.ok_json(data)

    except Exception as ex:
        msg = "Error when finding advisors."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("advisors.assign")
async def assign_advisor():
    """Makes user_id the advisor of the students student_ids; no user_id
    removes their advisor."""
    try:
        fd = await request.get_json(force=True)
        student_ids = [int(x) for x in fd.get("student_ids") or []]
        user_id = fd.get("user_id")
        if not student_ids:
            raise C.AcadStackException("No student selected!")
        students = DB.User.select(DB.User.id).where(
            DB.User.id.in_(student_ids) & (DB.User.is_deleted != True) &
            DB.User.role.in_(P.roles_with("roster.student")))
        if len(students) != len(set(student_ids)):
            raise C.AcadStackException("Only students can be assigned an advisor.")
        adv = None
        if user_id:
            adv = DB.User.get_or_none(DB.User.id == user_id)
            if (not adv or adv.is_deleted
                    or adv.role not in P.roles_with("roster.instructor")):
                raise C.AcadStackException("The advisor must be an instructor!")

        with DB.db.atomic():
            DB.StudentAdvisor.delete().where(
                DB.StudentAdvisor.student.in_(student_ids)).execute()
            if adv:
                login_id = apiVC.logged_in_user().login_id
                DB.StudentAdvisor.insert_many(
                    [{"student": s, "advisor": adv.id, "txn_login_id": login_id}
                     for s in set(student_ids)]).execute()

        n = len(set(student_ids))
        if adv:
            return apiVC.ok_json(f"Assigned {adv.get_full_name()} as the advisor of {n} students.")
        return apiVC.ok_json(f"Removed the advisor of {n} students.")

    except Exception as ex:
        msg = "Error when assigning advisor."
        logging.exception(msg)
        return apiVC.error_json(str(ex) if isinstance(ex, C.AcadStackException) else msg)

def get_user_by_org_id(org_id):
    stu = DB.User.select().join(DB.Person, on=(DB.Person.id==DB.User.person)
            ).where(DB.Person.org_id == org_id)
    if stu.exists():
        return stu[0]
