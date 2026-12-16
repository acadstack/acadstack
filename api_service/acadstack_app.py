"""Main entry script for the flask web application.

__author__ = "Balwinder Sodhi"
__copyright__ = "Copyright 2025"
__license__ = "MIT"
__version__ = "0.1"
__status__ = "Development"
"""

import os
import secrets
from bg_tasks import BgTasks
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

import api_attendance as apiAT
import api_auth as apiAU
import api_course_enrolment as apiCE
import api_course_offering as apiCO
import api_course as apiCR
import api_dc as apiDC
import api_documents as apiDO
import api_faces as apiFC
import api_fees as apiFE
import api_feedback as apiVF
import api_grades as apiVG
import api_reports as apiRP
import api_wflow as apiWF
import api_common as apiVC
import common as C
import migrate
import models as M

from quart import Quart


# Configure the logging first
rfh_info = RotatingFileHandler("server_acadstack.log", maxBytes=2000000, 
                               backupCount=10)
rfh_info.setLevel(logging.INFO)
rfh_error = RotatingFileHandler("server_acadstack_error.log", maxBytes=1000000, 
                                backupCount=10)
rfh_error.setLevel(logging.WARNING)
logging.basicConfig(level=logging.DEBUG, handlers=[rfh_info, rfh_error],
                    format='%(asctime)s %(levelname)s:: %(message)s',
                    datefmt='%d-%m-%Y@%I:%M:%S %p')


TS_FORMAT = "%Y%m%d_%H%M%S"

def _load_config_from_env():
    return {
        "host": os.environ.get('APP_HOST', "localhost"),
        "port": os.environ.get('APP_PORT'),
        "frec_port": os.environ.get('FREC_PORT'),
        "db_name": os.environ.get('POSTGRES_DB'),
        "db_args": {
            "user": os.environ.get('POSTGRES_USER'),
            "password": os.environ.get('POSTGRES_PASSWORD'),
            "host": os.environ.get('DB_HOST', "localhost"),
            "port": os.environ.get('DB_PORT', 5432),
        },
        "email": {
            "user": os.environ.get('EMAIL_USER'),
            "password": os.environ.get('EMAIL_PASSWORD'),
            "host": os.environ.get('EMAIL_HOST'),
            "port": os.environ.get('EMAIL_PORT'),
            "dryrun": os.environ.get('EMAIL_DRYRUN')
        },
        "oauth_client_id": os.environ.get('OAUTH_CLIENT_ID'),
        "oauth_domain": os.environ.get('OAUTH_DOMAIN'),
        "upload_folder": os.environ.get('UPLOAD_FOLDER', "./acadstack_upload")
    }


def setup_app_state(app):
    app.extensions['tasks'] = {}
    print("Added tasks holder to app extensions.")


def create_app(is_testing=False):
    myapp = Quart(__name__, static_folder="./app", static_url_path="/acadstack/")
    myapp.secret_key = os.environ.get("SECRET_KEY")
    if not myapp.secret_key:
        # Sessions signed with a per-process key do not survive a restart.
        logging.warning("SECRET_KEY is not set; using a random session key.")
        myapp.secret_key = secrets.token_hex(32)
    myapp.json_encoder = C.JSONEncoderWithDate
    myapp.active_users = {}
    myapp.prk_failures = {}

    cfg = _load_config_from_env()
    myapp.config.update(cfg)

    # The DB is initialised once, when serving starts, not per request:
    # re-initialising the shared DB object while other requests or scheduled
    # jobs use it resets their state.
    async def init_db():
        M.db.init(myapp.config['db_name'], **myapp.config['db_args'])
        if not is_testing:
            # Brings a new or older database up to date before any request.
            migrate.migrate()
    myapp.before_serving(init_db)
    if not is_testing:
        # After init_db, which brings the schema up to date
        myapp.before_serving(apiAT.resume_attendance_uploads)

    myapp.context_processor(C.add_user_to_session)
    myapp.before_request(C.init_db_connection)
    myapp.teardown_request(C.close_db_connection)
    myapp.before_request(apiVC.update_active_users)
    myapp.before_serving(lambda: setup_app_state(myapp))

    # Add custom filters
    myapp.add_template_filter(C.jinja2_filter_datefmt, "datefmt")

    logger = logging.getLogger('peewee')
    if "peewee_debug" in myapp.config and myapp.config["peewee_debug"]:
        logger.setLevel(logging.DEBUG)
    else:
        logger.setLevel(logging.INFO)

    # Initialize uploads folder
    uploads = myapp.config['upload_folder']
    Path(uploads).mkdir(parents=True, exist_ok=True)

    apiVC.vbp.add_url_rule('/', view_func=apiVC.index, methods=['GET'])
    apiVC.vbp.add_url_rule('/auc', view_func=apiVC.get_active_users, methods=['GET'])
    apiVC.vbp.add_url_rule('/get_static_data', view_func=apiVC.get_static_data, methods=['GET'])
    apiVC.vbp.add_url_rule('/settings', view_func=apiVC.get_settings, methods=['GET'])
    apiVC.vbp.add_url_rule('/setting_save', view_func=apiVC.save_setting, methods=['POST'])
    apiVC.vbp.add_url_rule('/vocab', view_func=apiVC.get_vocab, methods=['GET'])
    apiVC.vbp.add_url_rule('/vocab_save', view_func=apiVC.save_vocab, methods=['POST'])
    apiVC.vbp.add_url_rule('/vocab_seed_defaults', view_func=apiVC.seed_vocab_defaults, methods=['POST'])
    apiVC.vbp.add_url_rule('/perms', view_func=apiVC.get_permissions, methods=['GET'])
    apiVC.vbp.add_url_rule('/perms_save', view_func=apiVC.save_role_permissions, methods=['POST'])

    # Attendance related
    apiVC.vbp.add_url_rule('/kface_bulk_add', view_func=apiFC.kface_bulk_add, methods=['POST'])
    apiVC.vbp.add_url_rule('/face_add', view_func=apiFC.kface_add, methods=['POST'])
    apiVC.vbp.add_url_rule('/get_class_photo/<string:file_name>/<int:user_id>',
                       view_func=apiFC.get_class_photo, methods=['GET'])

    # Initialize the routes defines in each module
    apiAT.init_routes(apiVC.vbp)
    apiAU.init_routes(apiVC.vbp)
    apiCE.init_routes(apiVC.vbp)
    apiCO.init_routes(apiVC.vbp)
    apiCR.init_routes(apiVC.vbp)
    apiDC.init_routes(apiVC.vbp)
    apiDO.init_routes(apiVC.vbp)
    apiFE.init_routes(apiVC.vbp)
    apiRP.init_routes(apiVC.vbp)
    apiVF.init_routes(apiVC.vbp)
    apiVG.init_routes(apiVC.vbp)
    apiWF.init_routes(apiVC.vbp)

    # Register the blueprint for the application
    myapp.register_blueprint(apiVC.vbp, url_prefix='/acadstack')

    C.emailer.configure(myapp.config["email"])
    
    # Start the scheduler
    if not is_testing:
        bgt = BgTasks(myapp.config)
        # Courses status is updated every 6 hours
        bgt.add_job(apiCO.schedule_course_status,
            {"id": "CourseStatusUpdateTask",
            "trigger": "interval", "hours": 6
            })
        
        # Every 6hrs check for upcoming events and send alerts
        bgt.add_job(apiDC.schedule_event_alerts,
            {"id": "EventsAlertsTask",
            "trigger": "interval", "hours": 24
            })

        bgt.start()

    myapp.config['EXECUTOR_PROPAGATE_EXCEPTIONS'] = True
    return myapp

