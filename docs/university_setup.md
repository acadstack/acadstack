# Setting up AcadStack for your university

This guide is for the academic office staff who set AcadStack up for a university. You do everything on screen, from the **University** menu. You do not need to edit files, run SQL or change code.

Setting up means telling AcadStack about your university:

- your departments and programs, and the other lists the screens offer;
- the roles your staff and students have, and what each role may do;
- your academic sessions and their dates;
- your grading scheme;
- your course slot timings;
- your courses and users;
- the batch advisors.

The sections below follow the menu, top to bottom. Read **First login** and **Roles & Permissions** first, because a new administrator account cannot yet open every screen.

## Contents

1. [First login](#1-first-login)
2. [Roles & Permissions](#2-roles--permissions)
3. [Lists](#3-lists)
4. [Settings](#4-settings)
5. [Academic Events](#5-academic-events)
6. [Grading Scheme](#6-grading-scheme)
7. [Course Slot Timings](#7-course-slot-timings)
8. [Add Users](#8-add-users)
9. [Bulk Create Courses](#9-bulk-create-courses)
10. [Manage Batch Advisors](#10-manage-batch-advisors)
11. [A suggested order, and a final check](#11-a-suggested-order-and-a-final-check)

Screens save the row you edit when you press its save button, and show a short message in the middle of the screen. A message that does not start with "Saved" tells you what to fix.

## 1. First login

A new installation has one user: `admin`, with the role **Superuser**. The person who [installed AcadStack](installation.md) gets its password from the server's startup output, where it is printed once.

1. Open the application's address and log in as `admin`.
2. Click the key icon at the top right and change the password.
3. Open **Users → Find User**, open `admin`, and replace the email address `admin@localhost` with a real one. Save. Sign-in codes and password reset emails go to this address.
4. Do **Roles & Permissions** (section 2) before anything else.

Other people log in with the login id you give them. A user created from a file has a random password nobody knows, and AcadStack sends no email. Tell each person their login id. They sign in for the first time in one of these ways; the first two need the server's email settings to be working:

- On the login page they enter their login id, press **Email me a sign-in code**, and type the code from the email. They need no password.
- To set a password, they click **Password Reset**, enter their login id and the email address you registered for them, and follow the emailed key.
- Or you open the user (**Users → Find User**), press **Generate Password Reset Key**, and give the key to the person. It is valid for 30 minutes. They click **Password Reset** on the login page, enter their login id and email, press **Request Reset**, then enter a new password and the key.

**Register the right email address for each person.** Whoever reads that mailbox can sign in as that person.

## 2. Roles & Permissions

*University → Roles & Permissions*

A **role** is a kind of user, such as Student, Faculty or Academic Section. A **permission** is one thing a role may do. Everything a user can see or do comes from the permissions of their role. Each user has one role.

A new installation comes with nine roles: Student, Academic Section, Faculty, Head of Dept., Dean of Academics, Superuser, Guest, Placement Cell and Research Section. There is no separate advisor role: a batch advisor is a faculty member you assign to students (see [Manage Batch Advisors](#10-manage-batch-advisors)). You can change their permissions, rename them, and add your own.

The Superuser role holds every permission the setup screens need. If your office staff will do the setup, you can instead give them users with the **Academic Section** role, which holds them too.

### Change a role or add one

- To change a role, click it, tick or untick permissions, and press **Save**. The role's code cannot change; its label can.
- To add a role, press **New role**, enter a code of up to 4 characters and a label, tick its permissions, and press **Save**. Always tick `app.access`, which lets the role use the application at all.
- A permission such as `courses.edit` comes in several versions, for example `:own` (only the user's own records) and `:any` (every record). Tick the version you mean.

### The three "roster" permissions

Some screens need to find *a kind of person*, for example "the instructors" or "the students". AcadStack does not guess this from a role's name. It asks which roles hold one of these permissions:

| Permission | Tick it for roles whose users count as… | What it controls |
|---|---|---|
| `roster.student` | students | The student lookup by entry number, bulk enrolment, grade sheets and student lists find these users. |
| `roster.instructor` | instructors | These users are offered wherever you choose an instructor: course offerings, batch advisors and the supervisor of a doctoral committee. |
| `roster.acad_section` | the academic section | The daily summary of these users lists the offerings whose grades instructors entered or changed. |

Example:

- You add a role "Visiting Faculty" and want visiting faculty to be chosen as instructors. Tick `roster.instructor` on it.

The student lookup and bulk enrolment find only students marked **Registered**; see [Add Users](#8-add-users).

## 3. Lists

*University → Lists*

The drop-down lists on the screens differ between universities, so you define them here. A new installation has almost none. Fill them in before you add users or courses, because those use them.

### Standard defaults

To skip most of the typing, press **Add standard defaults** at the top of the *University lists* tab and confirm. It adds items common to IIT/NIT-type institutes:

- **Departments**: Academic Section and eleven common departments, such as CSE, EE, ME and HSS.
- **Degrees**: B.Tech, B.S., B.Tech-M.Tech Dual Degree, M.Tech, M.Sc, M.S. (Research), MBA, MCA and PhD, each with its `level` and `printed_name`.
- **CourseTypes**: Basic science, engineering science, HSS and programme cores; programme, open and HSS electives; project, internship, seminar and non-credit.
- **PersonCategories**: GEN, EWS, OBC, SC, ST, PWD.
- **DegreeType**: Regular, Honours, Degree with Minor.
- **CourseFreqs**: Odd, Even, Summer and Any semester.
- **CourseSlots**: lecture slots A to H and lab slots L1 to L5, with timings (see [Course Slot Timings](#7-course-slot-timings)).
- **CalendarEvents**: Orientation programme, Semester registration and fee payment, Mid-semester break.
- Two **feedback forms**, mid-semester and end-semester, each with eight questions rated on a 5-point agreement scale (Strongly agree 5 to Strongly disagree 1) and a comments box. Change the scale, its points or the questions in *Courses → Create Feedback*. A form is added only if no form of that type is active.

It adds only what is missing. An item whose code is already in a list is left as it is, even if hidden, so pressing the button again does nothing. After adding the defaults, change the labels and order, and hide what your university does not use. Nothing is added unless you press the button.

The screen has two tabs: **University lists** (this section) and **Workflow labels** (described at the end).

### Working with a list

1. Choose a list in the **List** box.
2. To add an item, press **Add item**, fill in the new row and press its save button.
3. To change an item, edit its label, order or attributes and press its save button.
4. To stop offering an item, tick **Hidden** and save. Hidden items disappear from the drop-downs. Items cannot be deleted.

Each item has:

- a **code**, which is what AcadStack stores. It cannot be changed after saving, and it must be unique within the list. The longest code allowed differs by list (see the table below);
- a **label**, which people see (up to 200 characters);
- an **order**, which sorts the item within the list (new items go last);
- for some lists, **attributes** (see below).

### The lists

| List | What it is | Longest code | Attributes |
|---|---|---|---|
| Departments | Departments and sections. `ALL` ("All Departments") is built in and cannot be hidden. | 4 | none |
| Degrees | Your programs, such as B.Sc., M.Sc., PhD. | 20 | `level`, `printed_name`, `specialisation` |
| CourseSlots | The names of your timetable slots, such as A, B, C. | 10 | none |
| CourseTypes | Kinds of course, such as core, elective, project. | 4 | `group` |
| MinorConcSpecialization | Minors, concentrations and specialisations a student can take. | 10 | none |
| PersonCategories | The category recorded for a person, such as General or SC. | 10 | none |
| DegreeType | The type of a student's degree, such as Regular or Honors. | 10 | none |
| CourseFreqs | How often a course runs, such as Odd semester or Any semester. | 1 | none |
| CalendarEvents | Extra dated events you want on *Academic Events*, such as Orientation week. | 20 | none |

Some details:

- **Degrees.**
  - `level` is `UG`, `PG` or `PHD`. It decides which grading scheme applies to the program's students, and a student sees the PhD menu only if the program's level is `PHD`. Give every program a level.
  - `printed_name` is the program's name as printed on grade sheets and degree certificates, for example "Bachelor of Science". If you leave it blank, the label is printed.
  - `specialisation` is an extra line printed under the degree name on the certificate. Leave it blank if you have none.
- **CourseTypes.** `group` is `CORE` or `ELECTIVE`. Reports that count core and elective credits use it. A type with no group is counted as neither.
- **CourseFreqs.** A course created from a file gets the frequency `A`. Add an item with the code `A` (for example "Any semester") so that these courses show a label.
- **CalendarEvents.** An event's code must not clash with a built-in event or with another event. For example, `CLASSES` is refused. Events you add here show on *Academic Events* as extra rows with optional start and end dates.

Messages you may meet:

- "A Departments code must be 1 to 4 characters." The code is too long for that list.
- "Departments already has the code MTH." Codes are unique within a list.
- "The list and code of a saved item can't change." Hide the item and add a new one.

### Workflow labels

The second tab, **Workflow labels**, is for the words the application itself uses: course statuses, enrolment statuses, attendance codes, class types (lecture, tutorial, lab), calendar event names and so on. AcadStack's logic depends on these codes, so you cannot add or remove one. You can change the label people see.

1. Click **Workflow labels**.
2. Edit the text next to a code, for example change "Credit for Minor" to "Credit towards Minor".
3. Press **Save** at the top. A label you changed gets a **Use default** button that puts the original back.

Under **EnrolTypes** you can also tick **Hidden** for an enrolment type your university does not use. Hidden types are not offered when students enrol. Credit (`C`) cannot be hidden.

## 4. Settings

*University → Settings*

Each setting is one row with its own save button. Press the button on the row you changed. A value that is not acceptable is refused with a message such as "Invalid value for help_email".

| Setting | What it does | Default |
|---|---|---|
| `max_credits` | The most credits a student may enrol for in one session (1 to 100). | 24 |
| `credit_structure` | The parts in which a course's credits are written, as labels joined by `-`, with no spaces. The course form shows one box per part, and the last part is always the credits. For example `L-T-P-C` for lecture, tutorial, practical and credits. | L-T-P-S-C |
| `face_match_tolerance` | How strictly photo attendance matches faces (above 0, up to 1). Lower is stricter. | 0.45 |
| `lockout_limit` | How many wrong password-reset keys, and how many keys issued, are allowed for a login before it is locked out (1 to 100). It does not apply to sign-in codes. | 5 |
| `signin_email_hourly_limit` | How many sign-in codes and password reset keys AcadStack emails per hour, in total, to browsers their users have not signed in from before (1 to 100000). It stops someone who guesses login ids from using up your email account's sending limit. Further emails to a login id that already got one within the hour use at most half of the limit, so that the rest stays free for other users. When the limit is used up, users get the usual reply but no email, and the server log has a warning. Browsers that users have signed in from, and keys that staff generate, do not count. Set it to about 5% of your number of users, and higher on days when many people sign in for the first time. | 250 |
| `page_size` | Rows per page in search results (1 to 500). | 25 |
| `fees_check_enabled` | When on, students must submit their fee payment details before they can enrol. | on |
| `results_need_feedback` | When on, a student sees a session's results (grades, SGPA, CGPA, grade sheet) only after submitting the end-semester feedback for every instructor of their credit courses that session. Applies only to sessions with **Course feedback** dates. A student who missed the feedback window keeps seeing NA until the window is reopened or this setting is turned off; *Students with Pending Feedback* lists who is affected. | off |
| `institute_name` | Your institute's name. Printed on degree certificates. | blank |
| `terms_per_year` | Regular sessions (semesters) in a year of study (1 to 12). Grade cards print the year of study from it. | 2 |
| `institute_place` | Your institute's place. Printed on certificates ("Given at …"). | blank |
| `app_url` | The web address of this application, starting with `http://` or `https://`. Given to users in emails. | blank |
| `terms_url` | The web address of your terms-of-use page, starting with `http://` or `https://`. Shown as a link on the login page. A blank value hides the link. | blank |
| `guide_url` | The web address of your user guide, starting with `http://` or `https://`. Shown as a link on the login page, the Home page and the Help page. A blank value hides the link. | blank |
| `grades_instructions_url` | The web address of a page with your extra instructions for grade submission this session, starting with `http://` or `https://`. Shown inside the *Upload Grades* screen, under "Additional Instructions Specific to This Session". The page must allow being shown inside another site. A blank value shows nothing. | blank |
| `help_email` | The address for help requests. It is also shown to users on the Help page and the login page, and receives access-violation alerts. | blank |
| `daily_summary_enabled` | When on, users get a daily summary email: students about decisions on their enrolments, staff about the tasks that wait for them. When off, nobody gets one, and AcadStack sends no other email about these changes; users see them on *Student Record* and under *My Work*. | on |
| `summary_hours` | The hours of the day at which the summaries are sent, 0 to 23 in the server's time zone, separated by commas. Emails go out a few minutes past the hour. A request can wait a day at each of its two approvals, so if students have less than about 3 days to enrol, use two hours, for example `6, 14`. | 6 |
| `broadcast_emails` | Addresses that receive the academic calendar alerts. Enter one address per line. | none |

Something printed or sent with a blank value leaves that part out. Set the institute name and place before you print any certificate.

Set `credit_structure` before you add courses. Every course must have one number per part: a course saved under another structure must be given a number for each new part the next time it is saved, and a course file is refused if its `ltp` has the wrong number of parts (see [Bulk Create Courses](#9-bulk-create-courses)).

A newly saved `help_email`, `terms_url` or `guide_url` appears on the login page at once, and on the Home and Help pages the next time a user logs in.

After you turn the summaries on or add an hour that has already passed today, the latest summary goes out within the hour. A summary reports nothing older than 7 days. If an email cannot be sent, AcadStack tries again every hour.

## 5. Academic Events

*University → Academic Events*

An **academic session** is a term, such as "Fall2026", with its calendar. The screen opens on the list of **Academic Sessions**, newest first, with each session's type, start and end dates and status (Upcoming, Current, Past or Closed). From the list you can open a session, create a new one with **New session**, or close one. You can filter the list by name, and hide closed sessions.

### Creating a session

1. Press **New session** on the list, then type the **Session name**: any text of up to 30 characters in your university's own style, for example `Fall2026`, `2026-I` or `Monsoon 2026-27`. The application orders sessions by their dates, never by their names.
2. Choose its **Type**:
   - **Regular**: a semester. Regular sessions are a student's semesters I, II, III, ...
   - **Additional term**: a term that runs alongside the regular ones, such as a summer term or a trimester. A course taken there is a full repeat.
   - **Supplementary exam**: a supplementary (re-)exam session for students who failed a course.

   Additional terms and supplementary exams are not semesters and have no grade card; their results appear on the card of the semester before them. They are never picked as the current session.
3. Enter the dates of each event in the list (below). The events are grouped by phase: Session, Registration, Teaching and exams, Feedback, Grades and results, and your own University events. Every built-in event, marked **\***, needs its dates unless you tick **Not held** on it. Tick it for an event this session doesn't have, such as mid-semester feedback. Its dates are then cleared, and the screen says what follows (for example "Students cannot withdraw from courses"; see the table below). Your own University events are always optional.
4. Press **Create session** and confirm. The session then opens on its own page, and appears in the list. **Cancel** returns to the list without creating anything.

To save typing, choose a session in **Fill the dates from another session** and press **Fill dates**, once you have entered this session's start date. Every date of that session, and its Not held ticks, are copied and moved by the gap between the two start dates. A session end date you have already entered is kept. Check the dates, then save; nothing is saved until you do.

The date pickers open within the session's dates.

Rules the screen enforces:

- A new session needs its **Academic session** start and end dates, because the application orders sessions and chooses the current one by them.
- A date outside the session's start and end dates is allowed, but its row warns "Outside the session", and saving lists those dates and asks you to confirm. A **Result declaration** after the session ends is not flagged. To enter such a date, type it, because the picker greys out days outside the session.
- An event marked **Not held** cannot have dates.
- Each event's start may not be after its end, and the events must come in this order (each date on or after the one before it):
  - **Course pre-registration** start, then **Course add/drop** start, then **Course withdrawal** start;
  - **Classes** start, then **Mid sem exams** start; **Mid sem exams** end, then **End sem exams** start;
  - **Midsem course feedback** start, then **Show feedback (midsem)**; **Course feedback** start, then **Show feedback (endsem)**;
  - **Grades submission** end, then **Result declaration**. So instructors cannot upload grades after the results are declared.

  A date that breaks a rule is reported on its row as you type, for example "Grades submission ends must not be after result declaration", and the screen does not save until you fix it. The server checks the same rules against the dates the session will have after the save, including those you didn't change.
- The session name is permanent, at most 30 characters, and cannot contain `/ \ ? # %` or be just `-`, because it goes into web addresses and file names.

To change a session later, click its name in the list, edit the dates and press **Save changes**. **Back** returns to the list, and asks first if you have unsaved changes. The list shows every session, including older ones. The pickers elsewhere in the application offer only the current session and the next two; to choose an older one there, tick **Other** and type its name. A user who may only view the calendar can open a session to look at its dates, and sees no **New session** button.

### What each event does

The event names can be relabelled on the **Workflow labels** tab of *Lists*. Their meaning stays the same.

An event with no dates, or marked **Not held**, does not happen: what the table says it opens stays closed. The exception is **Result declaration**: without it, students see their grades as soon as they are entered.

| Event | What it does |
|---|---|
| Academic session | Start and end of the term. |
| Course pre-registration | Students can add and drop courses between these dates. |
| Classes | On the start date, offerings that are still "Enrolling" become "Running". |
| Course add/drop | A second window in which students can add or drop courses. |
| Midsem course feedback | Students can submit mid-semester feedback between these dates. |
| Mid sem exams | Shown on the calendar. Nothing acts on these dates. |
| Course withdrawal | Students can withdraw from a course between these dates. |
| End sem exams | Shown on the calendar. Nothing acts on these dates. |
| Course feedback | Students can submit end-of-term feedback between these dates. |
| Grades submission | Instructors can submit grades between these dates. After the end date, running offerings become "Completed". |
| Show feedback (midsem), Show feedback (endsem) | The date from which the feedback results can be seen. |
| Result declaration | A single date. Students see their grades, and can download their grade sheets, only from this date. The academic section sees the grades before it. *Generate Students Credits Data* runs only from this date, and only for a regular session: it saves each student's core figures of that semester. After the results of an additional term or supplementary exam, generate the data of the semester before it again. |
| Session closed | Set only by closing the session (below). |

Any events you added under *Lists → CalendarEvents* appear below these as optional rows, with the same date-range rule.

### Closing a session

When a session is over and all its grades are in, press **Close** on its row in the list (the **Actions** column shows only for users with the `sessions.close` permission), or **Close session** in the *Close this session* box at the bottom of its page. A closed session opens read-only. This freezes the credits of its enrolments, so that later changes to courses do not change transcripts. After that, a grade change needs a reason, and the grading scheme cannot be changed in a way that alters the session's results (see [Grading Scheme](#6-grading-scheme)). **It cannot be undone.**

A session cannot be closed while an offering is still enrolling or running, or while grades are pending. The message names the courses. You need the `sessions.close` permission.

## 6. Grading Scheme

*University → Grading Scheme*

A grading scheme says which grades exist and how each one counts. A new installation has one 10-point scheme for each program level (UG, PG, PHD): A is 10 points, A- 9, B 8, B- 7, C 6, C- 5, D 4, E 2, F 0, plus NP, NF, I, W, S and U, which carry no points. Change these to match your university.

NA ("not graded yet") is built in. Do not add it.

### The screen

Choose a scheme in the **Scheme** box. For the chosen scheme you can set:

- **Name**, for your own reference.
- **Program level**: `UG`, `PG` or `PHD`. A program uses the schemes of its level (the `level` you set on the program in *Lists → Degrees*).
- **From session** and **Until session**: the sessions the scheme applies to. Leave **From** blank for "from the start" and **Until** blank for "no end". The names must be sessions that exist (see [Academic Events](#5-academic-events)); only the current and next two are suggested, so type the name of an earlier session.
- The **grade table**. For each grade:
  - **Grade**: 1 or 2 characters, in capitals.
  - **Points**: its grade points. A **Pass** or **Fail** grade has points (a fail usually 0); the other categories have none.
  - **Category**: what the grade does.
    - **Pass**: counts in the SGPA and CGPA and earns the course's credits.
    - **Fail**: counts in the SGPA with its points and earns no credit.
    - **Credit, no GPA**: earns the course's credits but stays out of the SGPA and CGPA.
    - **Left out**: earns nothing and stays out of the SGPA and CGPA.

    The default scheme makes A to C- **Pass**; D **Pass**, except **Fail** for PHD; E and F **Fail**; S and NP **Credit, no GPA**, except **Left out** for S at PHD and NP at PG and PHD; and NF, U, I and W **Left out**.
  - **Audit allowed**: the grade can be given to a student auditing the course.
- How the SGPA and CGPA are computed (see [SGPA and CGPA](#sgpa-and-cgpa) below).

Buttons: **Add grade**, **Copy scheme**, **Delete scheme** and, at the top, **Save**. Nothing is stored until you press **Save**.

### SGPA and CGPA

Student Academics, grade cards, transcripts and *Generate Students Credits Data* all take their figures from one computation, so they agree. Only a confirmed credit enrolment counts, and each attempt is scored with the grades of its own session's scheme. Regular sessions are a student's semesters. An additional term or supplementary exam belongs to the semester before it. The scheme of a semester's session decides that semester's SGPA, CGPA and rounding.

A semester's **SGPA** is the sum of points × credits over its Pass and Fail attempts, divided by their credits; those credits are its **registered credits**. Its **CGPA** does the same over every attempt up to that semester, with repeats resolved as the scheme says. A semester with no such credits shows **N/A**. **Earned credits** are those of Pass and Credit, no GPA attempts; the cumulative figure counts each course once. **Backlogs** are the courses whose last result is a Fail.

Each scheme has these settings. A new installation uses the values in brackets.

- **Repeated course in the CGPA** (latest attempt): the latest attempt replaces the earlier ones, the best one is kept (the later one on a tie), or every attempt counts.
- **Uncleared fails count in the CGPA** (on): when off, the CGPA leaves out a course whose kept attempt is a Fail.
- **SGPA lock** (on): when on, a semester's SGPA never changes. Results from an additional term or supplementary exam count in the CGPA only. When off, they count in the SGPA of the semester they belong to, and a later pass of a course failed in a semester takes the F's place in that semester's SGPA, earned credits and CGPA.
- **Pass by repeat in a later semester** (replaces the F in the original semester): applies with the SGPA lock off. It says whether a pass by full repeat in a later regular semester takes the F's place in the original semester, or counts in its own semester's SGPA beside the F.
- **Supplementary grade cap** (none): the most points a pass in a supplementary exam session earns. A supplementary attempt without credits takes the credits of the course's earlier attempt.
- **GPA decimals** and **Rounding** (2, half up): rounding is done once, at the end; **Truncate** drops the further digits.
- **Grade cards and transcripts print every attempt** (on): every attempt of a repeated course is printed, with a failed attempt marked *(replaced)* when a later pass took its place, and an attempt that counts in no SGPA marked *(not in SGPA)*. When off, each course is printed once, in the semester of its first attempt, with the attempt the CGPA keeps.

On Student Academics a regular session shows its semester's figures. An additional term or supplementary exam shows none, and a note under a grade says where it counts if not in that session's SGPA.

*Generate Students Credits Data* stores a copy of each student's figures, which the *CGPA and SGPA report* reads. A change that alters the figures deletes the copies it may have made out of date:

- A change to a student's grade, enrolment type or status, or a new enrolment, deletes that student's copies from the semester of their first attempt at the course onward. A later pass can change an earlier semester (with the SGPA lock off), and an additional term or supplementary exam counts in the semester before it.
- A change to a course's credits does the same for each graded enrolment in a session not closed yet.
- Cancelling an offering, or moving it to another session or course, or changing a session's result declaration date, deletes every copy of its students.
- Changing a student's program to one of another level deletes their copies.
- Saving the grading schemes with a change, changing a session's kind or start date, or changing a program's level, deletes every copy.

The copies count declared results only. A copy that leaves out results not declared yet, and would change once they are, goes out of date on their declaration date.

The report then says how many students with graded courses counting in the session have no stored figures, and how many have figures out of date; generate the data of the session again.

### Common changes

- **Change the grades for good from a session onward.** Press **Copy scheme**, name the copy, set **From session** to the first session it applies to, and change the grades. Then open the old scheme and set its **Until session** to the session before.
- **A one-off change in a single session.** Copy the scheme, and set both **From** and **Until** to that session.

If more than one scheme of a level covers a session, the one with the **narrowest** range applies. For that reason, two schemes of the same level must either not overlap, or one's range must lie wholly inside the other's. Otherwise the save is refused, for example: "Schemes UG Fall2026 only and UG Fall2026 only (copy) overlap; for the same level, one range must lie inside the other."

Every level needs at least one scheme. The screen refuses a save that leaves one without.

### Closed sessions are protected

A save is refused if it would change the grading rules that apply to a session that has been closed: its grades or any of the settings above. Renaming the scheme is fine. For example: "Session Fall2026 is closed, and this change alters the grading rules of its UG students." Adding rules for a period that is still open is fine.

### Degree requirements

*University → Degree Requirements*

A requirement set is a **curriculum**: the credits a degree requires. It holds a minimum in total, a minimum of audit credits, and a minimum for each course type you list (the codes of *Lists → CourseTypes*, such as program core, program elective or open elective). The regular transcript ends with a row that names the student's set, says whether they meet it, and shows their earned and required credits for each line. Minor and concentration transcripts have no such row. A new installation has no sets.

For each set you choose:

- **Name**, for your own reference, as the transcript prints it. You can change it at any time.
- **Code**, unique among the sets, up to 30 characters, such as `BTE-CSE-2024`. A student held to a set of their own names it by its code (see [A student on another curriculum](#a-student-on-another-curriculum)). **Copy set** leaves the code empty, so the copy needs its own.
- **Program** and **Department**. `ALL` makes the set apply to every department of the program. A set for the student's own department beats one for `ALL`, and the two may cover the same batches. For example, with one set for `ALL` and one for `CSE`, CSE students are held to the CSE set and the students of every other department to the `ALL` set. The two sets are not combined: the department's set applies alone, with its own minimums and course types. For a batch the department's set does not cover, its students are held to the `ALL` set if that covers it.
- **From batch** and **Until batch**: the entry years (`year_of_entry`) the set applies to. Leave either blank for no limit. A student is held to the set of their batch, so when the rules change, add a new set from the first batch they apply to and end the old one at the batch before. Two sets of the same program and department may not share a batch; such a save is refused.
- **Minimum total credits**, **Minimum audit credits**, and a minimum for each course type, with at most 2 decimals. Course types are optional. A set without any checks only the total and audit credits, and the transcript row shows only those two. A set without course types whose two minimums are 0 is met by every student it applies to.

Hiding a program, department or course type in *Lists* leaves the sets that already use it as they are, and they can still be saved. A new set cannot choose a hidden item.

How credits are counted:

- A credit course counts once, however often it was taken, when its grade earns credit under the grading scheme. The course counts under the course type its offering is categorised as for the student (the offering's *Crediting Categorization*). If the attempt that counts was in an offering not categorised for the student, such as a repeat in a summer term, the course keeps the type of the student's latest other attempt that has one. A course without a type counts only in the total, and so does a course of a type the set does not list. Credits beyond a type's minimum do not make up for another type.
- An audited course counts toward the audit credits when its grade earns credit (category **Pass** or **Credit, no GPA** in the grading scheme). In the default scheme, NP earns credit for UG programs only. An audited course whose credits are not known counts 0.
- A student's own copy counts only the results it shows.
- When the student's program has sets but none applies to their department and batch, the row says that degree requirements are not defined for their program, department and batch. A program with no set gets no row.

#### Two curricula at once

When a program's rules change, the old and the new curriculum run side by side until the last old batch graduates. Keep the old set and end its batch range at the last batch it applies to. Add the new set from the first batch the new rules apply to, for example `B.Tech CSE 2020` for batches 2020 to 2023 and `B.Tech CSE 2024` from 2024. Each student is held to the set of their batch.

#### A student on another curriculum

A student can be held to a set other than their batch's: a student moved to the new curriculum, a lateral entrant who joins an older batch's curriculum, or a re-admitted student. Choose the set under **Curriculum** on the student's record (*Users → Find User*), or give its code in the `curriculum` column of an upload (see [Add Users](#8-add-users)). **By batch (default)** returns them to the set of their batch.

- The set must be of the student's program, for their department or `ALL`. A save that chooses another set is refused, and so is a change of the student's program or department that their set does not fit: change or clear the curriculum first.
- A set that students are held to cannot be deleted, or moved to a program or department they are not of. The save names the set and how many students are held to it. Its name, batch range and minimums can change.
- Only students count. Deleting a user, or changing their role to one that is not a student's (by hand or in an upload), clears their curriculum.
- The course types still come from the offerings' *Crediting Categorization*, which matches students by their entry year. Usually both curricula use the same course types and differ only in their minimums, so nothing more is needed. If a course counts as one type in the old curriculum and another in the new, add a row for the moved student's entry year to that offering, as for a repeater.

Buttons: **New set**, **Copy set**, **Delete set**, **Add course type** and, at the top, **Save**. Nothing is stored until you press **Save**.

## 7. Course Slot Timings

*University → Course Slot Timings*

A **slot** is a named block of the weekly timetable. When you offer a course you choose a slot, and AcadStack uses the slot's times to warn a student whose courses clash. **A course offered in a slot that has no timings cannot be enrolled in**, so enter the timings of every slot you use.

The slot names come from *Lists → CourseSlots*; add them there first.

If you added the [standard defaults](#standard-defaults), slots A to H already have three 50-minute hours each, between 8:00 and 12:50 on Monday to Friday, with no two slots at the same time. Lab slots L1 to L5 run 14:00 to 16:50, one on each weekday. Change them to match your timetable.

1. Press **Add**. A new row appears.
2. Choose the **Slot** and the **Week day**.
3. Enter the **Start time** and **End time** as four-digit 24-hour numbers without a colon: `900` for 9:00 and `1450` for 2:50 pm.
4. Press the green save button on the row and confirm.

A slot with classes on several days has one row per day. Use the red button to delete a row.

Messages you may meet:

- "Start time should be before the end time!"
- "Cannot save duplicate record. Please make sure the slot data is unique." The same slot, day and start time already exists.

The times are not checked as clock times, so `975` would be accepted. Check what you type.

## 8. Add Users

*Users → Add Users*

Use this to create many users, students and staff, from a spreadsheet. For one user, use **Users → New User** instead.

Before you start, set up the lists the file refers to: departments and programs (section 3), and the roles (section 2).

### The file

Save the spreadsheet as **CSV** (comma separated values, UTF-8). The first row must be the column names below, spelled exactly. Use one row per person.

```
org_id,login_id,first_name,last_name,role,department,degree,year_of_entry,email
E101,asha.rao,Asha,Rao,FAC,PHY,,,asha.rao@riverside.example
S2601,s2601,Meera,Nair,STU,PHY,BSC,2026,meera.nair@riverside.example
```

| Column | What to enter |
|---|---|
| `org_id` | The person's roll number or employee number. Unique, up to 40 characters. |
| `login_id` | The id they log in with. Unique, up to 40 characters. |
| `first_name`, `last_name` | The name (up to 100 characters each). |
| `role` | A role code from **Roles & Permissions**, in capitals, such as `STU` or `FAC`. Required. |
| `department` | A department code from **Lists → Departments**. |
| `degree` | A program code from **Lists → Degrees**. Leave empty for staff. |
| `year_of_entry` | The four-digit year the student joined, such as `2026`. Leave empty for staff. |
| `email` | The person's email address. Unique, up to 150 characters. |
| `curriculum` | Optional column. The code of the degree requirement set the student is held to instead of their batch's (see [A student on another curriculum](#a-student-on-another-curriculum)). Leave the cell empty for the set of their batch. Without the column, an existing student keeps the set they have. |

### Upload

1. Press **Choose file** and select the file. The screen shows a preview. The preview reads the columns by their position, so keep them in the order above for it to look right; the upload itself goes by the column names.
2. Press **Upload** and confirm.

AcadStack answers with a count, for example: "Created 5 new users. Updated 0 users: []. Failed 0 records: []".

### What to know

- **Wrong rows are skipped; the others are saved.** The message lists each skipped row by its line number in the file, with the reason: an unknown role, department or degree code, a year that is not four digits, a `curriculum` that is not a set of the student's program and department (also an earlier one their new program or department does not fit), or an `org_id`, `login_id` or email address already used by someone else. Fix those rows and upload the file again; the rows already saved are then updated, not duplicated.
- **Superusers.** Only a superuser (a role that holds `permissions.manage`) can add or change one, or give a user such a role. For anyone else those rows are skipped.
- **A missing column refuses the whole file.** The message names the column.
- **A second upload updates.** A row whose `org_id` or `login_id` already exists updates that person's details and does not change their password. The message lists them under "Updated".
- **New students are marked Registered.** A new user whose role holds `roster.student` gets the status **Registered**, so the student lookup and bulk enrolment find them. An upload that updates an existing person leaves their status as it is.
- **Passwords.** Users start without a usable password; see [First login](#1-first-login) for how they sign in and set one.

## 9. Bulk Create Courses

*University → Bulk Create Courses* (also under *Courses*)

Use this to create your catalogue of courses from a spreadsheet. For a single course, use **Courses → Create New Course**.

### The file

Save as **CSV** (UTF-8), with this first row:

```
code,title,ltp,level,freq
PHY101,Mechanics,3-1-0-4-4,UG,A
PHY102,Optics Lab,0-0-3-3-1.5,UG,
MTH501,Real Analysis,3-0-0-6-3,PG,O
GEN100,Writing Skills,2-0-0-2-2,ALL,E
```

| Column | What to enter |
|---|---|
| `code` | The course code, in whatever format your university uses. Unique, up to 20 characters. |
| `title` | The course title, up to 200 characters. |
| `ltp` | The credits as numbers joined by dashes, one number for each part of the `credit_structure` setting (see [Settings](#4-settings)); the last number is the credits. With the default **L-T-P-S-C**: lecture, tutorial and practical hours, then self-study hours, then credits, for example `3-0-2-6-4`. A number may have decimals, such as `1.5`. Every part is required. |
| `level` | Who may take the course: `UG`, `PG` or `ALL` (open to all levels). Capitals or lower case both work. |
| `freq` | Optional. The semester frequency, one of the codes in *Lists → CourseFreqs*. Leave it blank (or omit the column) to leave it unset. |

AcadStack does not work out S or C for you; it stores what you give.

### Upload

1. Press **Choose File** and select the file. The screen previews the rows.
2. Press **Upload** and confirm. You get "Created new courses successfully!"

### What to know

- **The whole file is accepted or refused.** If one row is wrong, no course is created, and the message names the first problem, such as "Course PHY104: ltp must be in the L-T-P-S-C format, one number per part." or "Course PHY103: level must be one of UG, PG, ALL."
- **A course code that already exists refuses the file.** The message lists the codes. Remove those rows and upload again. To change an existing course, edit it under **Courses**.
- **New courses are created as Approved.** A blank `freq` column leaves the frequency unset; a value not in *Lists → CourseFreqs* refuses the file.
- The level also decides who may edit the course: a user with `courses.edit:pg` edits `PG` and `ALL` courses.

## 10. Manage Batch Advisors

*Users → Manage Batch Advisors*

A student's **batch advisor** is the faculty member who approves that student's course enrolments. Each student has at most one advisor. You can give the same advisor to a whole batch (one entry year, program and department), to a list of roll numbers, or to any other group of students you can find on this screen.

Any faculty member can be assigned, from any department. They must belong to a role that holds `roster.instructor` (see section 2). For a new installation, that is the Faculty role.

1. Fill in any of the search fields: **Entry Year**, **Dept.**, **Degree**, **Student name**, **Roll nos.** (separated by commas or spaces; a partial roll number such as `2026CS` matches every roll number that starts with it), **Current advisor**, or tick **Only students without an advisor**.
2. Press **Find**. The table lists the matching students with their current advisor.
3. Tick the students to change. The box in the table header ticks them all.
4. To assign or replace their advisor, start typing the faculty member's name (at least three letters) in the box above the table, pick them from the list, and press **Assign to selected**. To take the advisor away, press **Remove advisor of selected**. Confirm.

The table then shows each student's new advisor, and the status bar says how many students changed.

Newly added students have no advisor until you assign one. Tick **Only students without an advisor** to find them.

## 11. A suggested order, and a final check

A workable order for a new university:

1. First login and **Roles & Permissions**: add any roles of your own, with their roster permissions.
2. **Lists**: departments, programs (with their level and printed name), course types, slots, and the other lists. Add `A` to course frequencies.
3. **Settings**: institute name and place, web address, help email, the hourly limit of sign-in emails, the hours of the daily summaries, and the credit structure if yours is not L-T-P-S-C.
4. **Academic Events**: the current session, and the next one.
5. **Grading Scheme**: check the grades, and adjust them. Then add the **Degree Requirements** of each program.
6. **Course Slot Timings**: the times of every slot.
7. **Add Users**: staff first, then students.
8. **Bulk Create Courses**.
9. **Manage Batch Advisors**.

To check that it all hangs together, offer a course for enrolment under **Courses → Offer a Course For Enrolment** and see that:

- the session, department and slot you set up appear in the drop-downs;
- the instructor you search for can be chosen;
- when you enrol a test student, they are found by their roll number.

If something you set up does not appear, the usual causes are a hidden list item, a student who is not marked Registered, a role without the matching roster permission, or a slot with no timings.
