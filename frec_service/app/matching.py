"""Matching the faces detected in a photo to the known faces."""

import numpy as np


def assign_faces(distances, tolerance):
    """Pairs known faces with the faces detected in a photo, so that each
    detected face goes to at most one known face and each known face gets at
    most one detected face.

    The closest pairs are taken first, and a pair farther apart than the
    tolerance is never taken. Unlike an assignment that minimises the total
    distance, this never gives a person a worse match only to make room for
    someone else.

    Arguments:
        distances -- known faces x detected faces array of face distances.
        tolerance {float} -- the largest distance that is a match.

    Returns:
        A list of (known face index, detected face index) pairs.
    """
    d = np.asarray(distances, dtype=float)
    if d.size == 0:
        return []
    known, detected = np.nonzero(d <= tolerance)
    order = np.argsort(d[known, detected], kind="stable")
    known_taken, detected_taken, pairs = set(), set(), []
    for i in order:
        k, f = int(known[i]), int(detected[i])
        if k in known_taken or f in detected_taken:
            continue
        known_taken.add(k)
        detected_taken.add(f)
        pairs.append((k, f))
    return pairs
