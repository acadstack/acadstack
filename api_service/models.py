"""Defines all the models used in this application.

__author__ = "Balwinder Sodhi"
__copyright__ = "Copyright 2025"
__license__ = "PolyForm-Noncommercial-1.0.0"
__version__ = "0.1"
__status__ = "Development"
"""

from datetime import datetime as DT

import peewee as ORM
from playhouse.postgres_ext import BinaryJSONField, JSONField, PooledPostgresqlExtDatabase

# Deferred initialization
# db = ORM.PostgresqlDatabase(None)
db = PooledPostgresqlExtDatabase(None)

class BaseModel(ORM.Model):
    id = ORM.BigAutoField()
    is_deleted = ORM.BooleanField(default=False)
    txn_no = ORM.IntegerField(default=1, index=True)
    ins_ts = ORM.DateTimeField(default=DT.now)
    upd_ts = ORM.DateTimeField(default=DT.now)
    txn_login_id = ORM.CharField(max_length=40, null=True)

    class Meta:
        database = db
        only_save_dirty = True


class PasswordResetKey(BaseModel):
    login_id = ORM.CharField(max_length=40)
    prk = ORM.CharField(max_length=40)


class WorkflowNote(BaseModel):
    entity_key = ORM.IntegerField()
    entity_name = ORM.CharField(max_length=50)
    note = ORM.TextField(null=True)


class Person(BaseModel):
    """Can represent a student or employee of the institute.
    It is meant to hold the general profile information of
    the user.

    Args:
        BaseModel (BaseModel): Extends the base model
    """
    # Roll No. for the student, employee ID for others
    org_id = ORM.CharField(max_length=40, unique=True)
    gender = ORM.FixedCharField(max_length=1, null=True)

    # Dept. code from the Departments list (VocabItem)
    dept_name = ORM.CharField(max_length=10)
    year_of_entry = ORM.CharField(max_length=4, null=True)  # yyyy
    degree = ORM.CharField(max_length=20, null=True)
    category = ORM.CharField(max_length=10, null=True) # SC, ST, OBC, EWS, GEN, PWD
    deg_type = ORM.CharField(max_length=10, null=True) # REG, DWM, DWC
    deg_type_spec = ORM.CharField(max_length=10, null=True)
    current_status = ORM.CharField(max_length=10, null=True) # REG, WTH, MDL
    # The code of the degree requirement set (curriculum) the student is held
    # to, for one other than their batch's; None: the set of their batch
    # (transcript.resolve_requirement).
    curriculum = ORM.CharField(max_length=30, null=True)


class User(BaseModel):
    login_id = ORM.CharField(max_length=40, unique=True)
    password_hashed = ORM.TextField()
    email = ORM.CharField(max_length=150, unique=True)
    first_name = ORM.CharField(max_length=100, null=True)
    last_name = ORM.CharField(max_length=100, null=True)
    is_locked = ORM.BooleanField(default=False)
    person = ORM.ForeignKeyField(Person, backref='users', unique=True, null=True)
    # Role codes are rows of the Role table.
    role = ORM.CharField(max_length=4, default="GUE")

    def get_role_label(self):
        r = Role.get_or_none(Role.code == self.role)
        return r.label if r else self.role

    def get_full_name(self):
        return "{0} {1}".format(self.first_name, self.last_name)


class StudentAdvisor(BaseModel):
    """The advisor who approves the student's course enrolments."""
    student = ORM.ForeignKeyField(User, backref='advisor_link', unique=True)
    advisor = ORM.ForeignKeyField(User, backref='advisees')


class SummaryEmail(BaseModel):
    """The latest daily summary emailed to the user (see daily_summary.py)."""
    user = ORM.ForeignKeyField(User, backref='summary_email', unique=True,
                               on_delete='CASCADE')
    # The time up to which it reported
    as_of = ORM.DateTimeField()


class AcademicSession(BaseModel):
    """A session created on Academic Events; its dates are in AcademicCalendar.
    Its kind (the SessionKinds list of static_data.json) is REG for a regular
    semester, ADDITIONAL for a term such as summer or a trimester (a course
    taken there is a full repeat), or SUPPLEMENTARY for a supplementary
    (re-)exam. Sessions that are not REG overlap the regular ones, have no
    grade card and are never picked as the current session."""
    code = ORM.CharField(max_length=30, unique=True)
    kind = ORM.CharField(max_length=13, default="REG")
    # Codes of the workflow events this session does not hold; they have no dates.
    not_held_events = BinaryJSONField(default=list)


class AcademicCalendar(BaseModel):
    # The AcademicSession code
    acad_session = ORM.CharField(max_length=30)

    # Descriptions and codes defined in static_data.json
    # E.g., session start date, mid-sem exam start/end dates etc.
    event_code = ORM.CharField(max_length=100)
    event_value = ORM.TextField()

    # DATE, INT, TEXT, FLOAT
    # event_value_type = ORM.CharField(max_length=10)
    class Meta:
        indexes = (
            # Unique index
            (('acad_session', 'event_code'), True),
        )

    """
    acad_session | event_code | event_value_type | event_value
    2020-W      | SESS_START_DT | DATE | 2020-12-30
    2020-W      | SESS_END_DT | DATE | 2021-03-30
    2020-W      | MID_SEM_START_DT | DATE | 2021-01-24
    2020-W      | MIN_ATTEND_REQD | INT | 60
    """


class KnownFace(BaseModel):
    user = ORM.ForeignKeyField(User, backref='known_faces', null=True)

    # Face encoding (a vector) for the photo
    face_enc = ORM.TextField()

    # Photo file (a UUID string)
    photo = ORM.TextField()


class UserDoc(BaseModel):
    DOC_CATS = [
        ("STU", "Student documents"),
        ("ACA", "Academic information"),
        ("GEN", "General documents"),
        ("FEETXN", "Registration fees transaction")
    ]
    user = ORM.ForeignKeyField(User, backref='user_docs', null=True)
    category = ORM.CharField(max_length=20, default="GEN",
                         choices=DOC_CATS)
    description = ORM.TextField()
    file_name = ORM.TextField()
    # File name (a UUID string)
    doc = ORM.TextField()


# ====== Courses related models =========

class Course(BaseModel):
    COURSE_STATUSES = [
        ("DRA", "Draft"),
        ("APP", "Approved"),
        ("HAP", "HoD Approval Pending"),
        ("HAR", "HoD Rejected"),
        ("CAP", "Council Approval Pending"),
        ("CAR", "Council Rejected"),
        ("RET", "Retired")
    ]
    code = ORM.CharField(max_length=20, unique=True)
    title = ORM.CharField(max_length=200)
    ltp = ORM.CharField(max_length=40, null=True)

    status = ORM.CharField(max_length=4, default="DRA",
                       choices=COURSE_STATUSES)

    author = ORM.ForeignKeyField(User, null=True,
                             backref='authored_courses',
                             on_delete='SET NULL')

    # E: Even, O: Odd, S: Summer, A: Any; null when a bulk upload leaves it unset
    freq = ORM.CharField(max_length=1, default="A", null=True)
    # The students a course is meant for: one of CourseLevels in static_data.json
    level = ORM.CharField(max_length=3, default="UG")
    has_lab = ORM.BooleanField(default=False)

    # Can be course numbers or arbitrary text
    prereqs = ORM.CharField(max_length=200, null=True)

    objectives = ORM.TextField(null=True)
    req_visiting_fac = ORM.BooleanField(default=False)

    # Course numbers
    course_supersedes = ORM.CharField(max_length=100, null=True)
    course_overlaps = ORM.CharField(max_length=100, null=True)

    # JSON array true/false
    tkp = JSONField(default=[])
    # JSON array true/false
    tgap = JSONField(default=[])

    # JSON fields
    modules = JSONField(default=[])
    teaching = JSONField(default=[])
    learning = JSONField(default={})
    evaluation = JSONField(default={})
    ref_material = JSONField(default=[])
    # When someone other than the author last changed the status; NULL once
    # the author changes it
    decided_at = ORM.DateTimeField(null=True)

    def get_status_label(self):
        return dict(self.COURSE_STATUSES)[self.status]


class CourseOffering(BaseModel):
    CO_STATUSES = [
        ("E", "Enrolling"),
        ("R", "Running"),
        ("F", "Finished"),
        ("P", "Proposed"),
        ("D", "Declined"),
        ("C", "Canceled")
    ]
    # Academic session start date in which course is floated
    acad_session = ORM.CharField(max_length=30)
    course = ORM.ForeignKeyField(Course, backref='offerings',
                             null=True, on_delete='SET NULL')
    status = ORM.CharField(max_length=2, choices=CO_STATUSES,
                       default="E")
    slot = ORM.CharField(max_length=10, null=True)
    section = ORM.CharField(max_length=2, default="A")
    # Dept. code from the Departments list (VocabItem)
    dept_name = ORM.CharField(max_length=10, null=True)
    # When someone other than its instructors created it or last changed the
    # status; NULL once an instructor changes it
    decided_at = ORM.DateTimeField(null=True)

    def get_status_label(self):
        return dict(self.CO_STATUSES)[self.status]

    class Meta:
        indexes = (
            # Unique index
            (('course', 'acad_session', 'status', 'section', 'dept_name'), True),
        )


class CourseCategory(BaseModel):
    offering = ORM.ForeignKeyField(CourseOffering, null=True,
                               backref='course_categories',
                               on_delete='SET NULL')
    degree = ORM.CharField(max_length=20, default="ALL")
    dept = ORM.CharField(max_length=4, null=True)
    category = ORM.CharField(max_length=4, null=True)
    for_entry_years = ORM.CharField(max_length=100, null=True)

    class Meta:
        indexes = (
            # Unique index
            (('offering', 'degree', 'dept', 'category'), True),
        )


class CourseInstructor(BaseModel):
    offering = ORM.ForeignKeyField(CourseOffering, null=True,
                               backref='instructors',
                               on_delete='SET NULL')
    instructor = ORM.ForeignKeyField(User, null=True,
                                 backref='course_instructors',
                                 on_delete='SET NULL')
    is_coordinator = ORM.BooleanField(default=False)

    class Meta:
        indexes = (
            # Unique index
            (('offering', 'instructor'), True),
        )


class CourseEnrollment(BaseModel):
    ENROL_STATUSES = [
        ("IPEN", 'Pending Instructor Approval'),
        ("IREJ", 'Instructor Rejected'),
        ("APEN", 'Pending Advisor Approval'),
        ("AREJ", 'Advisor Rejected'),
        ("ENRO", 'Enrolled'),
        ("DROP", 'Dropped by Student'),
        ("ASREJ", 'Academic section Rejected'),
        ("WDRAW", 'Withdrawn by Student')
    ]
    course_offering = ORM.ForeignKeyField(CourseOffering,
                                      backref='enrollments',
                                      on_delete='CASCADE')
    student = ORM.ForeignKeyField(User, backref='enrollments',
                              on_delete='CASCADE')
    # (C)redit, (A)udit, 
    # Credit for minor (CM), Credit for concentration (CC)
    enrol_type = ORM.CharField(max_length=20)
    enrol_status = ORM.CharField(max_length=10, choices=ENROL_STATUSES,
                             default="IPEN")
    grade = ORM.CharField(max_length=2, default="NA")
    current_score = ORM.FloatField(null=True)
    remarks = ORM.TextField(null=True)
    # The course's credits, copied when the session is closed; NULL while
    # it is open, when they are read from the course's L-T-P-S-C.
    credits = ORM.DecimalField(max_digits=6, decimal_places=2, null=True)
    # The day the enrolment last became ENRO (Enrolled). ins_ts cannot tell
    # it: a request is made before it is approved, and a student who enrols
    # again after dropping reuses the same row.
    enrolled_on = ORM.DateField(null=True)
    # When someone other than the student last decided on it; see note_change
    decided_at = ORM.DateTimeField(null=True)

    def get_status_label(self):
        return dict(self.ENROL_STATUSES)[self.enrol_status]

    def note_change(self, old_status, old_type, by_student):
        """Call after setting enrol_status and enrol_type, before saving; the
        old values are None for a new enrolment. Dates an enrolment that has
        just become ENRO, and a decision that the student's daily summary must
        report: any change made by someone else but the instructor's approval,
        after which the request still waits."""
        if (self.enrol_status, self.enrol_type) == (old_status, old_type):
            return
        if self.enrol_status == "ENRO" and old_status != "ENRO":
            self.enrolled_on = DT.now().date()
        if by_student:
            self.decided_at = None
        elif self.enrol_type != old_type or (old_status, self.enrol_status) != ("IPEN", "APEN"):
            self.decided_at = DT.now()

    def save(self, *args, **kwargs):
        # A new row may be enrolled outright (bulk enrolment, the academic
        # section); updates go through update_entity, so not through here.
        if self.enrol_status == "ENRO" and self.enrolled_on is None:
            self.enrolled_on = DT.now().date()
        return super().save(*args, **kwargs)

    class Meta:
        indexes = (
            # Unique index
            (('student', 'course_offering'), True),
        )


class GradeChange(BaseModel):
    """A change of an enrolment's grade; ins_ts is when it was made."""
    enrolment = ORM.ForeignKeyField(CourseEnrollment, backref='grade_changes',
                                    on_delete='CASCADE')
    old_grade = ORM.CharField(max_length=2)
    new_grade = ORM.CharField(max_length=2)
    changed_by = ORM.CharField(max_length=40)
    # Required once the session is closed
    reason = ORM.TextField(null=True)


class EvalComponent(BaseModel):
    """An evaluation component of an offering (e.g. mid-sem exam); its code
    is the column name of its scores in the grades CSV."""
    offering = ORM.ForeignKeyField(CourseOffering, backref='eval_components',
                                   on_delete='CASCADE')
    code = ORM.CharField(max_length=10)
    label = ORM.CharField(max_length=100)
    weight = ORM.DecimalField(max_digits=5, decimal_places=2, null=True)

    class Meta:
        indexes = (
            (('offering', 'code'), True),
        )


class EvalScore(BaseModel):
    """A student's score, scaled to 0-100, in an evaluation component."""
    enrolment = ORM.ForeignKeyField(CourseEnrollment, backref='eval_scores',
                                    on_delete='CASCADE')
    component = ORM.ForeignKeyField(EvalComponent, backref='scores',
                                    on_delete='CASCADE')
    score = ORM.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        indexes = (
            (('enrolment', 'component'), True),
        )


class StudentAttendance(BaseModel):
    ATT_STATUS = [
        ("A", 'Absent'),
        ("L", 'On Leave'),
        ("P", 'Present'),
    ]
    attend = ORM.CharField(max_length=2, choices=ATT_STATUS,
                       default="A")
    enrollment = ORM.ForeignKeyField(CourseEnrollment,
                                 backref="attendance",
                                 on_delete="CASCADE")
    attend_dt = ORM.DateField(default=DT.now)
    # A ClassTypes code of static_data.json: L(ecture), T(utorial) or P (lab)
    class_type = ORM.CharField(max_length=2, default="L")
    remarks = ORM.CharField(max_length=500, null=True)

    class Meta:
        indexes = (
            # One record per student, day and class type
            (('enrollment', 'attend_dt', 'class_type'), True),
        )


class FeedbackForm(BaseModel):
    form_name = ORM.CharField(max_length=50)
    is_active = ORM.BooleanField(default=True)
    # END_SEM_FB or MID_SEM_FB
    form_type = ORM.CharField(max_length=45)
    # The answer scale of the form's rated questions, as listed to the student:
    # [{"label": "Strongly agree", "points": 5}, ...]. Points None: an answer
    # that counts as a response but is not scored, such as "Not applicable".
    rating_levels = BinaryJSONField(default=list)

    class Meta:
        indexes = (
            # Unique index
            (('form_name', 'form_type', 'is_active'), True),
        )


class FeedbackQuestion(BaseModel):
    form = ORM.ForeignKeyField(FeedbackForm,
                           backref='form_questions',
                           on_delete='CASCADE')
    question = ORM.CharField(max_length=500)
    ans_options = JSONField(default=[], null=True)
    is_optional = ORM.BooleanField(default=False)
    is_multianswer = ORM.BooleanField(default=False)
    is_text = ORM.BooleanField(default=False)
    # Answered on the form's rating_levels, and scored; ans_options unused.
    is_rated = ORM.BooleanField(default=False)

    class Meta:
        indexes = (
            # Unique index
            (('form', 'question'), True),
        )


class CourseInstructorFeedback(BaseModel):
    instructor = ORM.ForeignKeyField(CourseInstructor,
                                 backref='instructor_feedbacks',
                                 on_delete='CASCADE')
    question = ORM.ForeignKeyField(FeedbackQuestion,
                               backref='instructor_feedbacks',
                               on_delete='CASCADE')
    feedback = ORM.TextField()
    # The points of the rating level answered, fixed at submission. None for
    # unrated questions and for unscored levels.
    points = ORM.DecimalField(max_digits=6, decimal_places=2, null=True)
    # It will be a uuid string
    submission_id = ORM.CharField(max_length=40)

    # YYYY-S
    acad_session = ORM.CharField(max_length=30)
    # class Meta:
    #     indexes = (
    #         # Unique index
    #         (('instructor', 'submission_id', 'question'), True),
    #     )


class StudentFeedbackStatus(BaseModel):
    feedback_form = ORM.ForeignKeyField(FeedbackForm,
                                    backref='student_feedbacks',
                                    on_delete='CASCADE')
    course_instructor = ORM.ForeignKeyField(CourseInstructor,
                                        backref='student_feedbacks',
                                        on_delete='CASCADE')
    student = ORM.ForeignKeyField(User,
                              backref='student_feedbacks',
                              on_delete='CASCADE')
    is_submitted = ORM.BooleanField()

    class Meta:
        indexes = (
            # Unique index
            (('course_instructor', 'student', 'feedback_form'), True),
        )


class StudentSupervisor(BaseModel):
    student = ORM.ForeignKeyField(User,
                              backref='user_students',
                              on_delete='CASCADE')
    supervisor = ORM.ForeignKeyField(User,
                                 backref='user_supervisors',
                                 on_delete='CASCADE')

    class Meta:
        indexes = (
            # Unique index
            (('student', 'supervisor'), True),
        )


class CourseSlotTiming(BaseModel):
    slot = ORM.CharField(max_length=40)
    week_day = ORM.SmallIntegerField()
    start_time = ORM.SmallIntegerField()
    end_time = ORM.SmallIntegerField()

    class Meta:
        indexes = (
            # Unique index
            (('slot', 'week_day', 'start_time'), True),
        )


class FeesTransaction(BaseModel):
    student = ORM.ForeignKeyField(User,
                              backref='student_fee_transactions',
                              on_delete='CASCADE')
    acad_session = ORM.CharField(max_length=30)
    fees_txn_amt = ORM.IntegerField()
    fees_txn_no = ORM.CharField(max_length=50)
    fees_txn_dt = ORM.DateField()
    fees_txn_bank = ORM.CharField(max_length=100)
    doc_file_name = ORM.CharField(max_length=100)

    class Meta:
        indexes = (
            # Unique index
            (
                ('student', 'acad_session', 'fees_txn_no',
                'fees_txn_bank', 'fees_txn_dt',
                'doc_file_name', 'is_deleted'), True),
        )


class StudentCredits(BaseModel):
    """A copy of a student's core (C) figures of the semester that is the
    session, saved by "Generate credits data" (transcript.student_record);
    an SGPA or CGPA of None is N/A. cred_registered_total is None in rows
    restored from a dump older than the column. outdated_from is the result
    declaration date (as AcademicCalendar.event_value) from which the figures
    are out of date, as results they leave out are declared; None if none."""
    student = ORM.ForeignKeyField(User, backref='student_credits')
    acad_session = ORM.CharField(max_length=30)
    cgpa = ORM.FloatField(null=True)
    sgpa = ORM.FloatField(null=True)
    cred_earned = ORM.FloatField()
    cred_registered = ORM.FloatField()
    cred_earned_total = ORM.FloatField()
    cred_registered_total = ORM.FloatField(null=True)
    outdated_from = ORM.TextField(null=True)
    
    class Meta:
        indexes = (
            # Unique index
            (('student', 'acad_session'), True),
        )


class ResultHold(BaseModel):
    """The student's result of the session is withheld: their grades of it are
    not released to them."""
    student = ORM.ForeignKeyField(User, backref='result_holds')
    acad_session = ORM.CharField(max_length=30)
    reason = ORM.TextField(null=True)

    class Meta:
        indexes = (
            # Unique index
            (('student', 'acad_session'), True),
        )


class DcForStudent(BaseModel):
 
    student = ORM.ForeignKeyField(User,
                              backref='student_dcs',
                              on_delete='CASCADE')
    # Status can be: Proposed, Returned, Approved
    status = ORM.CharField(max_length=40)
    effective_from = ORM.DateField(default=DT.now)
    effective_to = ORM.DateField(null=True)
    remarks = ORM.TextField(null=True)
    
    class Meta:
        indexes = (
            # Unique index
            (('student', 'status', 'effective_from'), True),
        )


class DcMember(BaseModel):
    DC_ROLES = [
        ("ME", 'Member'),
        ("SU", 'Supervisor'),
        ("CO", 'Co-Supervisor'),
        ("CP", 'Chairperson'),
    ]
    role = ORM.CharField(max_length=2, choices=DC_ROLES,
                       default="ME")
    member = ORM.ForeignKeyField(User, null=True,
                                 backref='dc_memberships',
                                 on_delete='CASCADE')
    dc = ORM.ForeignKeyField(DcForStudent,
                                 backref='dc_members',
                                 on_delete='CASCADE')
    is_external = ORM.BooleanField(default=False)
    ext_name = ORM.CharField(max_length=100, null=True)
    ext_contact = ORM.TextField(null=True)
    expertise = ORM.TextField(null=True)
    class Meta:
        indexes = (
            # Unique index
            (('role', 'member', 'dc', 'is_external', 'ext_name'), True),
        )


class PhDProgressReport(BaseModel):
    PPR_STATUSES = [
        ("DRA", 'Draft'),
        ("RET", 'Returned'),
        ("SUB", 'Submitted'),
        ("APP", 'Approved'),
    ]
    status = ORM.CharField(max_length=10, choices=PPR_STATUSES,
                       default="DRA")
    student = ORM.ForeignKeyField(User,
                              backref='phd_progress_reports',
                              on_delete='CASCADE')
    dc_member = ORM.ForeignKeyField(DcMember,
                                 backref='phd_progress_reports',
                                 on_delete='CASCADE')
    acad_session = ORM.CharField(max_length=30)
    is_satisfactory = ORM.BooleanField(default=False)
    note = ORM.TextField()

    class Meta:
        indexes = (
            # Unique index
            (('student', 'dc_member', 'acad_session'), True),
        )

class AcademicMilestone(BaseModel):
    student = ORM.ForeignKeyField(User,
                              backref='acad_milestones',
                              on_delete='CASCADE')
    dc = ORM.ForeignKeyField(DcForStudent,
                                 backref='acad_milestones',
                                 on_delete='CASCADE')
    # Joining -> DC formation -> Compre -> TP ->
    # Open Seminar 1 -> Open Seminar 2 -> Synop -> 
    # Thesis submit -> Defence -> Awarded
    milestone = ORM.CharField(max_length=40)
    status_dt = ORM.DateField(default=DT.now)
    remarks = ORM.TextField(null=True)

    class Meta:
        indexes = (
            # Unique index
            (('dc', 'student', 'milestone'), True),
        )

class AttendanceUpload(BaseModel):
    """One upload of classroom shots, which together mark one class.

    The row, not the in-memory task, holds the state of the work, so an
    accepted upload is finished after a restart or retried after a failure.
    The uploader is txn_login_id.
    """
    offering = ORM.ForeignKeyField(CourseOffering,
                                 backref="attendance_uploads",
                                 on_delete="CASCADE")
    attend_dt = ORM.DateField(default=DT.now)
    # A ClassTypes code, as StudentAttendance.class_type
    class_type = ORM.CharField(max_length=2, default="L")
    # PENDING -> PROCESSING -> DONE or ERROR
    status = ORM.CharField(max_length=15, default="PENDING")
    error = ORM.TextField(null=True)
    # JSON summary of the outcome, shown to the uploader
    result = ORM.TextField(null=True)


class AttendancePhoto(BaseModel):
    """One shot of an attendance upload."""
    upload = ORM.ForeignKeyField(AttendanceUpload, backref="photos",
                                 on_delete="CASCADE")
    # Name of the saved file in the photos upload folder
    file_name = ORM.CharField(max_length=200, unique=True)
    # Name of the file on the uploader's device, for messages
    original_name = ORM.CharField(max_length=200)

class VocabItem(BaseModel):
    """An entry of a list that differs between universities, such as the
    departments or degrees. The lists are served with the static data and are
    edited with /vocab_save; setting is_deleted hides an entry. attrs holds the
    facts the code needs about an entry (api_common.VOCAB_ATTRS)."""
    vocab = ORM.CharField(max_length=40)
    code = ORM.CharField(max_length=20)
    label = ORM.CharField(max_length=200)
    sort_order = ORM.IntegerField(default=0)
    attrs = BinaryJSONField(default=dict)

    class Meta:
        indexes = (
            (('vocab', 'code'), True),
        )


class Setting(BaseModel):
    """A value of one of the known settings in settings.py. A setting with no
    row here has its default value."""
    key = ORM.CharField(max_length=60, unique=True)
    value = JSONField()


class Role(BaseModel):
    """A named set of permissions; each user has one role."""
    code = ORM.CharField(max_length=4, unique=True)
    label = ORM.CharField(max_length=100)


class Permission(BaseModel):
    """A permission that the code checks; see policy.py for the naming."""
    code = ORM.CharField(max_length=60, unique=True)
    description = ORM.CharField(max_length=200)


class RolePermission(BaseModel):
    """Grants a permission to a role."""
    role = ORM.CharField(max_length=4)
    permission = ORM.CharField(max_length=60)

    class Meta:
        indexes = (
            (('role', 'permission'), True),
        )
