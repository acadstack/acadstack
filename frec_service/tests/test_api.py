"""Requests to the service's routes. Skipped where the face recognition
library is not installed; run it in the service's Docker image."""

import asyncio
import io
import json

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("face_recognition")

from quart.datastructures import FileStorage

from app.api import app

STUDENTS = 1000
PHOTO_SIZE = 15 * 1024 * 1024


def _post(path, **form):
    photo = io.BytesIO()
    Image.new("RGB", (64, 64)).save(photo, "JPEG")
    photo.write(bytes(PHOTO_SIZE - photo.tell()))  # ignored by image readers
    photo.seek(0)
    encodings = np.random.default_rng(1).normal(0, 0.1, (STUDENTS, 128)).tolist()

    async def post():
        response = await app.test_client().post(
            path, form={"known_encodings": json.dumps(encodings), **form},
            files={"group_photo": FileStorage(photo, "group.jpg")})
        return response.status_code, await response.get_json()
    return asyncio.run(post())


def test_attendance_of_a_large_class():
    status, result = _post("/find_persons_in_photo",
                           known_names=json.dumps(list(range(STUDENTS))))
    assert status == 200, result
    assert len(result["missing"]) == STUDENTS


def test_marking_a_student_of_a_large_class():
    status, result = _post("/mark_person_in_photo", person_index="0")
    assert status == 200, result
    assert result["marked_image"] is None
