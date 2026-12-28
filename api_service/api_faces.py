"""View functions for managing the face recognition tasks.

__author__ = "Balwinder Sodhi"
__copyright__ = "Copyright 2025"
__license__ = "PolyForm-Noncommercial-1.0.0"
__version__ = "0.1"
__status__ = "Development"
"""

import logging
import os
from zipfile import ZipFile

from quart import request, send_file, current_app as APP
from werkzeug.utils import secure_filename

import api_attendance as apiAT
import api_common as apiVC
import settings as ST
import models as DB
import common as C
import face_api_proxy as fapi
from validation_checks import check_own_or_any
import policy as P

def process_photos_zip(zip_file):
    # Runs as a background task on a worker thread, which needs its own
    # DB connection.
    with DB.db.connection_context():
        return __process_photos_zip(zip_file)


def __process_photos_zip(zip_file):
    recs = 0
    try:
        with ZipFile(zip_file) as myzip:
            zitems = [x for x in myzip.namelist()
                      if x.lower().endswith(".jpg") and "MACOSX" not in x]
            logging.info("ZIP file {0} contains {1} items.".format(
                zip_file, len(zitems)))
            for zn in zitems:
                try:
                    logging.debug("Extracting JPG from ZIP entry: " + str(zn))
                    with myzip.open(zn) as zf:
                        logging.debug("Processing ZIP entry: {}".format(zn))
                        photo = zf.read()
                        if not photo:
                            logging.warning(
                                "Photo not found in ZIP entry: {}".format(zn))
                            continue
                        # [LoginId].jpg
                        name_w_ext = zn.split("/")[-1]
                        name = name_w_ext[:name_w_ext.rindex(".")]
                        login_ = str(name)
                        logging.debug("Login ID in file name: {}".format(login_))
                        uq = DB.User.select().where(DB.User.login_id == login_)
                        if not uq.exists():
                            logging.error("User {} not found. Skipping photo.".format(login_))
                            continue

                        user_id = uq[0].id
                        __encode_and_save_face(photo, user_id)
                        recs += 1
                except Exception as ex:
                    logging.exception("Error when processing photo: {}.".format(zn))

    except Exception as ex:
        logging.exception("Error when processing ZIP file.")
    logging.info("Added {0} face photos.".format(recs))
    return recs


def __encode_and_save_face(photo_buff, user_id):
    kfq = DB.KnownFace.select().where(DB.KnownFace.user == user_id)
    kf = kfq[0] if kfq.exists() else DB.KnownFace()
    kf.user = user_id
    fenc = fapi.get_face_encoding(photo_buff)
    kf.face_enc = apiVC.np_to_json(fenc)
                        # Save the image to disk
    kf.photo = apiVC.save_file_to_uploads_folder("photos", photo_buff)
    if kfq.exists():
        apiVC.update_entity(DB.KnownFace, kf)
    else:
        apiVC.save_entity(kf)


@P.require("faces.bulk_add")
async def kface_bulk_add():
    try:
        zipf = (await request.files)['zip_file']
        if zipf.filename == '':
            return apiVC.error_json("No file supplied!")
        filename = secure_filename(zipf.filename)
        file_path = os.path.join(apiVC.get_upload_folder_for_user(), filename)
        await zipf.save(file_path)
        APP.add_background_task(process_photos_zip, file_path)
        return apiVC.ok_json("Submitted the photos for processing.")
    except Exception as ex:
        msg = "Error when handling ZIP file."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("faces.add")
async def kface_add():
    try:
        ph_file = (await request.files)['photo_file']
        if ph_file.filename == '':
            return apiVC.error_json("No file supplied!")
        photo = ph_file.read()
        cu = apiVC.logged_in_user()
        # The photo is the reference for attendance matching, so a user
        # without faces.replace (a student) may add only their first one.
        if not P.current_actor().can("faces.replace") and cu.known_faces.exists():
            return apiVC.error_json("Your photo is already on record. Please "
                                    "contact the academic section to change it.")
        __encode_and_save_face(photo, cu.id)
        return apiVC.ok_json("Photos processed.")
    except C.AcadStackException as ae:
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when processing face photo."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("students.academics")
async def get_class_photo(file_name, user_id):
    try:
        check_own_or_any("students.academics", "user_id", user_id,
            "Cannot access other's data! Your attempt has been reported.")
        file_name = secure_filename(file_name)
        gp = os.path.join(apiVC.get_upload_folder("photos"), file_name)
        # The person is matched against their whole class, with the faces
        # that attendance is marked with, so that the photo agrees with
        # their attendance.
        photo = DB.AttendancePhoto.get_or_none(DB.AttendancePhoto.file_name == file_name)
        if photo:
            face_encs, students, _ = apiAT.get_face_enc_and_user_info(photo.upload.offering)
            index = next((i for i, s in enumerate(students) if s["user_id"] == user_id), None)
            if index is not None:
                marked = fapi.mark_person_in_photo(gp, face_encs, index,
                                                   ST.get("face_match_tolerance"))
                if marked:
                    return await send_file(marked,
                             attachment_filename='marked_pic.jpg',
                             mimetype='image/jpg')

        img = fapi.write_text_on_image(gp, "User not found in photo.", (10, 50))
        return await send_file(img,
                     attachment_filename='marked_pic.jpg',
                     mimetype='image/jpg')
        # return "Person not found in photo."
    except C.AcadStackException as ae:
        logging.exception(ae)
        return apiVC.error_json(str(ae))
    except Exception as ex:
        msg = "Error when marking the person in photo."
        logging.exception(msg)
        return apiVC.error_json(msg)
