"""functions related to sending mail.

__author__ = "Balwinder Sodhi"
__copyright__ = "Copyright 2025"
__license__ = "PolyForm-Noncommercial-1.0.0"
__version__ = "0.1"
__status__ = "Development"
"""

import logging
from jinja2 import Environment, FileSystemLoader
from common import emailer
import api_common as apiVC
import policy as P
import settings as ST


# Shared by all emails: it keeps the templates it has read
_env = Environment(loader=FileSystemLoader('email_templates'))


def __make_email_body(template_name, data_dict):
    tpl = _env.get_template(template_name)
    return tpl.render(data_dict)


def send_password_reset_code(email, code, on_failure=None):
    try:
        body = __make_email_body("password_reset_key.txt",
                                {"key": code})
        subject = "Password reset Key"
        emailer.send_mail(email, subject, body, urgent=True, on_failure=on_failure)
    except Exception as ex:
        msg = "Error when sending PRK."
        logging.exception(msg)


def send_login_code(email, code, valid_minutes, on_failure=None):
    try:
        body = __make_email_body("login_code.txt",
                                {"code": code, "valid_minutes": valid_minutes})
        subject = "AcadStack sign-in code"
        emailer.send_mail(email, subject, body, urgent=True, on_failure=on_failure)
    except Exception as ex:
        msg = "Error when sending the sign-in code."
        logging.exception(msg)


def send_password_changed_alert(email, name):
    try:
        body = __make_email_body("password_reset_notification.txt",
                                {"name": name})
        subject = "Your AcadStack password has been changed"
        emailer.send_mail(email, subject, body, urgent=True)
    except Exception as ex:
        msg = "Error when sending password change alert."
        logging.exception(msg)


def send_user_creation_email(email, login_id):
    try:
        body = __make_email_body("new_user.txt", {"login_id": login_id, "app_url": ST.get("app_url")})
        subject = "User Account created"
        emailer.send_mail(email, subject, body)

    except Exception as ex:
        msg = "Error when sending user creation alert."
        logging.exception(msg)


def daily_summary_body(name, sections, as_of, app_url):
    """sections: [(heading, lines)]; as_of: the time up to which it reports."""
    return __make_email_body("daily_summary.txt", {
        "name": name, "sections": sections, "as_of": as_of.strftime("%d-%m-%Y %H:%M"),
        "app_url": app_url})


def send_credit_violation_email(student_data):
    try:
        body = __make_email_body("send_credit_violation_email.txt",
                                 student_data)
        to = student_data["email"]
        subject = "Course credits violation"
        emailer.send_mail(to, subject, body)
    except Exception as ex:
        msg = "Error when creating template."
        logging.exception(msg)


def send_access_violation_alert(message_txt):
    try:
        to_list=[]
        # Lock the account of a user who may act only on their own records
        # (a student).
        actor = P.current_actor()
        if actor and actor.own_records_only:
            u = apiVC.logged_in_user()
            u.is_locked = True
            apiVC.save_entity(u)
            to_list.append(u.email)
            message_txt += " User's AcadStack account has been locked."
            apiVC.logout(send_response=False)
        body = __make_email_body("access_violation.txt",
                                {"message": message_txt})
        subject = "AcadStack access violation alert"
        if ST.get("help_email"):
            to_list.append(ST.get("help_email"))
        if to_list:
            emailer.send_mail(', '.join(to_list), subject, body)
    except Exception as ex:
        msg = "Error when sending access violation alert."
        logging.exception(msg)


def send_events_alert_email(events_today, events_tomorrow):
    try:
        data = {"events_today": events_today, 
                "events_tomorrow": events_tomorrow}
        body = __make_email_body("upcoming_events.txt", data)
        to = ",".join(ST.get("broadcast_emails"))
        if not to:
            logging.info("No broadcast_emails set; the events alert is not sent.")
            return
        subject = "Academic calendar event(s) alert"
        emailer.send_mail(to, subject, body)
    except Exception as ex:
        msg = "Error when creating template."
        logging.exception(msg)


