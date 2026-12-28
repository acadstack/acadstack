"""View functions for managing the workflow specific tasks.

__author__ = "Balwinder Sodhi"
__copyright__ = "Copyright 2025"
__license__ = "PolyForm-Noncommercial-1.0.0"
__version__ = "0.1"
__status__ = "Development"
"""

import logging
from datetime import date

from quart import Blueprint
from quart.views import request
import playhouse.shortcuts as PS

import models as M
import api_common as apiVC
import common as C
import policy as P
import validation_checks as VAL

def init_routes(bp: Blueprint):
    bp.add_url_rule('/wfnote_find/<string:entity_name>/<int:entity_key>', 
                        view_func=wfnote_find, methods=['GET'])
    bp.add_url_rule('/wfnote_delete/<int:my_id>', 
                        view_func=wfnote_delete, methods=['POST'])
    bp.add_url_rule('/wfnote_save', view_func=wfnote_save, methods=['POST'])
    bp.add_url_rule('/dates_save', view_func=dates_save, methods=['POST'])
    bp.add_url_rule('/dates_search', view_func=dates_search, methods=['POST'])
    bp.add_url_rule('/sessions_list', view_func=sessions_list, methods=['GET'])


@P.require("wfnotes.edit")
async def wfnote_save():
    """Save the workflow note. Expects the JSON request from
    client in an HTTP POST.

    Returns:
        [quart.Response]: quart.Response object containing the 
        JSONified data result of this operation.
    """
    try:
        fd = await request.get_json(force=True)
        logging.debug(f"Saving workflow note details: {fd}")
        wfn = M.WorkflowNote()
        C.update_model_skip_unknown(wfn, fd)
        if wfn.entity_name and wfn.entity_key and wfn.note:
            apiVC.save_entity(wfn)
            logging.debug(f"Inserted workflow notes: {wfn}")
            return apiVC.ok_json(PS.model_to_dict(wfn))
        else:
            return apiVC.error_json("Please supply the required data!")

    except Exception as ex:
        msg = "Error when saving workflow note details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("wfnotes.view")
async def wfnote_find(entity_name, entity_key):
    try:
        logging.info(f"Loading workflow note details for {entity_name}, "
                     f"Key: {entity_key}")
        query = M.WorkflowNote.select().where(
            (M.WorkflowNote.entity_name == entity_name) &
            (M.WorkflowNote.entity_key == entity_key)
        )
        res = query.order_by(-M.WorkflowNote.ins_ts).execute()
        return apiVC.ok_json([PS.model_to_dict(r) for r in res])

    except Exception as ex:
        msg = "Error when finding workflow note details."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("wfnotes.edit")
async def wfnote_delete(my_id):
    try:
        note = M.WorkflowNote.get_or_none(int(my_id))
        if note and note.txn_login_id != apiVC.logged_in_user().login_id:
            return apiVC.error_json("Cannot delete notes of others!")

        rc = M.WorkflowNote.delete().where(M.WorkflowNote.id == my_id).execute()
        return apiVC.ok_json(f"Deleted {rc} records.")
    except Exception as ex:
        msg = "Error occurred when deleting Workflow Note."
        logging.exception(msg)
        return apiVC.error_json(msg)


def _is_iso_date(v):
    """Whether v is a real date written as YYYY-MM-DD, the form in which the
    calendar queries cast event values to a date."""
    try:
        return isinstance(v, str) and date.fromisoformat(v).isoformat() == v
    except ValueError:
        return False


# Session names go into web addresses and file names, where these characters
# break; "-" alone stands for "any session" in report addresses.
_SESSION_NAME_FORBIDDEN = '/\\?#%'


def _session_name_error(name):
    """Why a session may not have this name, or None if it may."""
    if any(ch in _SESSION_NAME_FORBIDDEN or not ch.isprintable() for ch in name):
        return (f"A session name cannot contain {' '.join(_SESSION_NAME_FORBIDDEN)} "
                "or control characters.")
    if name == "-":
        return 'A session name cannot be just "-".'
    return None


# Workflow events a session may mark as not held: all but the session itself
# and its closing, which only closing the session sets.
def _skippable_events():
    return {e["id"] for e in C.static_data_json()["WorkflowEvents"]} - {"SESSION", "SESSION_CLOSED"}


def _not_held_error(not_held, dates, labels):
    """Why the session can't mark these events as not held, given the dates
    ({event_code: ISO date}) it will have after the save; None if it can."""
    if type(not_held) is not list or not all(type(c) is str for c in not_held):
        return "not_held must be a list of event codes."
    unknown = sorted(set(not_held) - _skippable_events())
    if unknown:
        return f"These events cannot be marked not held: {', '.join(unknown)}."
    dated = [labels[c] for c in sorted(set(not_held)) if {c, f"{c}_S", f"{c}_E"} & set(dates)]
    if dated:
        return f"Events marked not held cannot have dates: {', '.join(dated)}. Nothing was saved."
    return None


def _date_order_errors(dates, labels):
    """The broken ordering rules among the session's dates ({event_code: ISO
    date}): an event's start after its end, or a pair of CALENDAR_DATE_ORDER."""
    pairs = [(f"{c}_S", f"{c}_E") for c in labels] + apiVC.CALENDAR_DATE_ORDER
    return [f"{apiVC.calendar_entry_label(a, labels)} must not be after "
            f"{apiVC.calendar_entry_label(b, labels).lower()}"
            for a, b in pairs if dates.get(a) and dates.get(b) and dates[a] > dates[b]]


@P.require("calendar.edit")
async def dates_save():
    try:
        fd = await request.get_json(force=True)
        logging.info(f"Saving academic dates : {fd}")
        session = (fd.get("session") or "").strip()
        eventdates = fd.get("eventDates")
        max_len = M.AcademicSession.code.max_length
        if not session or len(session) > max_len:
            return apiVC.error_json(f"Session name must have 1 to {max_len} characters.")
        bad_name = _session_name_error(session)
        if bad_name:
            return apiVC.error_json(bad_name)
        if not isinstance(eventdates, dict):
            return apiVC.error_json("eventDates must be an object.")
        # Leaving kind out keeps the session's kind (REG for a new session).
        kinds = {e["id"] for e in C.static_data_json()["SessionKinds"]}
        if "kind" in fd and not (isinstance(fd["kind"], str) and fd["kind"] in kinds):
            return apiVC.error_json(f"Session kind must be one of {', '.join(sorted(kinds))}.")
        # An event has a date under its own code, or a start and an end date
        # under <code>_S and <code>_E.
        allowed = {k for c in apiVC.calendar_event_labels()
                   for k in (c, f"{c}_S", f"{c}_E")}
        unknown = sorted(set(eventdates) - allowed)
        if unknown:
            return apiVC.error_json(f"Unknown calendar events: {', '.join(unknown)}")
        # An emptied date removes the event's date; any other value must be a date.
        cleared = {k for k, v in eventdates.items() if v in (None, "")}
        invalid = sorted(k for k, v in eventdates.items()
                         if k not in cleared and k != "SESSION_CLOSED" and not _is_iso_date(v))
        if invalid:
            return apiVC.error_json(
                f"Not a valid date (use the format YYYY-MM-DD) for: {', '.join(invalid)}. "
                "Nothing was saved.")
        acs = M.AcademicSession.get_or_none(M.AcademicSession.code == session)
        # The New session form sends create, so that it cannot change a session
        # that already has the name.
        if fd.get("create") and (acs or M.AcademicCalendar.select().where(
                M.AcademicCalendar.acad_session == session).exists()):
            return apiVC.error_json(f"Session {session} already exists. Open it from the list "
                                    "of sessions to change it. Nothing was saved.")
        # A closed session's dates also decide its grading rules, which closing froze
        if acs and VAL.is_session_closed(session):
            return apiVC.error_json(f"Session {session} is closed; its dates cannot change.")
        # A session is ordered and picked as current by its start and end dates.
        if not acs and not {"SESSION_S", "SESSION_E"} <= set(eventdates) - cleared:
            return apiVC.error_json("A new session needs its start and end dates.")
        old_dates = {r.event_code: r.event_value for r in M.AcademicCalendar.select().where(
            M.AcademicCalendar.acad_session == session)}
        # The rules apply to the dates the session will have after this save
        dates = {k: v for k, v in old_dates.items() if k not in cleared}
        dates.update({k: v for k, v in eventdates.items() if k not in cleared})
        labels = apiVC.calendar_event_labels()
        broken = _date_order_errors(dates, labels)
        if broken:
            return apiVC.error_json(f"{'; '.join(broken)}. Nothing was saved.")
        # Leaving not_held out keeps what the session has.
        not_held = fd["not_held"] if "not_held" in fd else (acs.not_held_events if acs else [])
        bad_not_held = _not_held_error(not_held, dates, labels)
        if bad_not_held:
            return apiVC.error_json(bad_not_held)
        not_held = sorted(set(not_held))
        with M.db.atomic():
            # A session's kind and start date decide which sessions are each
            # student's semesters and which semester an extra session counts
            # in: saved credits data computed before is stale.
            if acs and (fd.get("kind", acs.kind) != acs.kind or
                        dates.get("SESSION_S") != old_dates.get("SESSION_S")):
                apiVC.delete_credits_data()
            elif dates.get("RESULT_DECLARATION") != old_dates.get("RESULT_DECLARATION"):
                # Saved figures count declared results only, and go out of
                # date on the declaration dates still to come: those of the
                # session's students may count its results wrongly.
                apiVC.delete_credits_data(M.StudentCredits.student << (
                    M.CourseEnrollment.select(M.CourseEnrollment.student)
                    .join(M.CourseOffering)
                    .where(M.CourseOffering.acad_session == session)))
            if not acs:
                apiVC.save_entity(M.AcademicSession(
                    code=session, kind=fd.get("kind", "REG"), not_held_events=not_held))
            elif "kind" in fd or "not_held" in fd:
                acs.kind = fd.get("kind", acs.kind)
                acs.not_held_events = not_held
                apiVC.update_entity(M.AcademicSession, acs)
            ac = M.AcademicCalendar()
            for x in eventdates:
                # Only closing the session marks it closed, as that also freezes
                # its credits.
                if x == "SESSION_CLOSED":
                    continue
                if x in cleared:
                    M.AcademicCalendar.delete().where(
                        (M.AcademicCalendar.acad_session == session) &
                        (M.AcademicCalendar.event_code == x)).execute()
                    continue
                (ac.insert(acad_session=session, event_code=x, \
                           event_value=eventdates[x]) \
                .on_conflict(
                    conflict_target=[M.AcademicCalendar.acad_session, M.AcademicCalendar.event_code],
                    update={M.AcademicCalendar.event_value: eventdates[x]}
                ).execute())
                logging.debug(f"Inserted AcademicCalendar: {ac}")
        return apiVC.ok_json("inserted successfully")

    except Exception as ex:
        msg = "Error when saving academic dates."
        logging.exception(msg)
        return apiVC.error_json(msg)


def _session_status(start, end, closed, today):
    """Closed, Upcoming, Current or Past; "" for a session with no start and end dates."""
    if closed:
        return "Closed"
    if not (start and end):
        return ""
    if today < start:
        return "Upcoming"
    return "Current" if today <= end else "Past"


@P.require("calendar.view")
async def sessions_list():
    """Every academic session, newest first, with its dates and status."""
    try:
        dates = {}
        for r in M.AcademicCalendar.select().where(M.AcademicCalendar.event_code.in_(
                ["SESSION_S", "SESSION_E", "SESSION_CLOSED"])):
            dates.setdefault(r.acad_session, {})[r.event_code] = r.event_value
        today = date.today().isoformat()
        rows = []
        for acs in M.AcademicSession.select():
            d = dates.get(acs.code, {})
            rows.append({
                "session": acs.code, "kind": acs.kind,
                "start": d.get("SESSION_S", ""), "end": d.get("SESSION_E", ""),
                "closed": d.get("SESSION_CLOSED", ""),
                "status": _session_status(d.get("SESSION_S"), d.get("SESSION_E"),
                                          d.get("SESSION_CLOSED"), today)})
        # Newest first; sessions without a start date go last
        rows.sort(key=lambda x: (x["start"] != "", x["start"], x["session"]), reverse=True)
        return apiVC.ok_json(rows)

    except Exception as ex:
        msg = "Error when listing academic sessions."
        logging.exception(msg)
        return apiVC.error_json(msg)


@P.require("calendar.view")
async def dates_search():
    try:
        fd = await request.get_json(force=True)
        session = fd.get("session")
        acs = M.AcademicSession.get_or_none(M.AcademicSession.code == session)
        res = M.AcademicCalendar.select().where(
            M.AcademicCalendar.acad_session == session).execute()
        # A session with no dates yet is still a session, to open with an empty form
        if not res and not acs:
            return apiVC.error_json(f"No data for {session} session.")
        obj = {"session": session, "eventDates": {r.event_code: r.event_value for r in res},
               "kind": acs.kind if acs else "REG",
               "not_held": acs.not_held_events if acs else []}
        return apiVC.ok_json(obj)

    except Exception as ex:
        msg = "Error when loading academic dates."
        logging.exception(msg)
        return apiVC.error_json(msg)
