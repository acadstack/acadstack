import numpy as np

from app.matching import assign_faces


def test_face_closest_to_two_people_goes_to_the_closer_one():
    # Both known faces are nearest to detected face 0; known face 1 is closer.
    d = [[0.40, 0.44],
         [0.30, 0.90]]
    assert sorted(assign_faces(d, 0.45)) == [(0, 1), (1, 0)]


def test_person_whose_only_match_is_taken_is_not_found():
    d = [[0.40, 0.90],
         [0.30, 0.90]]
    assert assign_faces(d, 0.45) == [(1, 0)]


def test_pairs_beyond_tolerance_never_match():
    assert assign_faces([[0.46, 0.5]], 0.45) == []


def test_each_face_and_person_used_once():
    rng = np.random.default_rng(1)
    for shape in ((5, 3), (3, 5)):
        pairs = assign_faces(rng.uniform(0, 0.6, shape), 0.45)
        assert len({k for k, _ in pairs}) == len({f for _, f in pairs}) == len(pairs)
        assert len(pairs) <= min(shape)


def test_no_faces_or_no_people():
    assert assign_faces([], 0.45) == []
    assert assign_faces(np.zeros((2, 0)), 0.45) == []
