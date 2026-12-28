# 4. Academic office, HOD and Dean

This chapter is for the academic section (office) staff, heads of department (HoD) and the dean of academics. These roles have the most menu items. What you see still depends on the permissions of your role, so a head of department sees fewer items than the academic section. Faculty tasks, such as writing a course or approving an enrolment as an instructor, are in [chapter 3](03-faculty-and-advisors.md).

Setting AcadStack up for a university (lists, roles, settings, grading scheme) is in [Setting up AcadStack for your university](../university_setup.md). This chapter covers the work you do every semester.

## Contents

1. [What each role does](#what-each-role-does)
2. [Users](#users)
3. [Courses and offerings](#courses-and-offerings)
4. [Approvals](#approvals)
5. [Feedback forms and statistics](#feedback-forms-and-statistics)
6. [Reports](#reports)
7. [University menu: day-to-day items](#university-menu-day-to-day-items)
8. [Doctoral committees](#doctoral-committees)

## What each role does

| | Academic section | Head of department | Dean |
|---|---|---|---|
| Users: find, create, bulk add, upload photos, batch advisors | Yes | Find only | Find, batch advisors |
| Courses: offer, create, bulk create, bulk enrol, upload grades | Yes | Offer, create | Yes |
| Approve a course | Approve | Forward to the dean | Approve |
| Move an offering to Enrolling or Running | Yes | Enrolling | Yes |
| Feedback forms and statistics | Yes | | Yes |
| Reports | All | Credits and enrolments | All |
| Doctoral committees | Any | Of the department | Approve |

Open *My Work* to see what is waiting for you.

## Users

### Finding users and students

- *Users → Find User* searches by **Role**, **Department** and name. Open a result to see the record. A student's record shows their **Advisor**, and a faculty member's shows how many students they are the **Advisor Of**.
- *Users → Find Students* searches students by roll number, name and degree. Open a student's record to see the **Academics**, **Documents** and **Fees** tabs, as the student sees them (see [chapter 2](02-students.md#your-student-record)).

![Find User](../images/user_guide/staff-find-user.png)

### A student's documents and fees

On the **Documents** tab of a student's record, staff can keep files for the student, such as a certificate or a letter. Enter a **Document description**, choose the file and press **Upload**. The student, the academic section, the dean, heads of department and faculty can all see the student's documents. Only the person who uploaded a document can delete it; for anyone else its **Delete** button is greyed out. To replace a document, the uploader deletes the old one and uploads the new one.

The **Fees** tab shows the fee payment records the student has submitted, with the scanned proof. Only the student adds records. The academic section and the dean can delete a record; for other staff **Delete** is greyed out.

### Creating or changing one user

*Users → New User* creates a user. To change a user, open them from *Find User*.

![The user form](../images/user_guide/staff-new-user.png)

1. Enter the **Login ID**, **Role**, **Org. ID** (the roll number or employee number), **Email**, **First Name** and **Last Name**.
2. For students enter the **Year-of-entry**. Choose the **Category** and **Department**, and the gender. Leave **Curriculum** at **By batch (default)** unless the student follows another batch's degree requirements, for example after moving to the new curriculum, a lateral entry or re-admission (see [A student on another curriculum](../university_setup.md#a-student-on-another-curriculum)).
3. Press **Save**.

**What to know**

- Tick **Locked?** to stop a user from signing in. Untick it to let them back in.
- To help someone who has lost their password, open their record and press **Generate Password Reset Key**. Give the key to them in person. It works for 30 minutes. They use it on the login page under **[Password Reset]** (see [chapter 1](01-getting-started.md#if-you-forget-your-password)). You never see or set their password. Only a superuser can generate a key for a superuser.
- Do not change a person's Org. ID casually. Course enrolments, grades and reports are matched on it.

### Adding many users at once

*Users → Add Users* creates users from a CSV file. The columns, the checks and the way to read the preview are described in [Add Users](../university_setup.md#8-add-users).

### Photos for attendance

Faculty take attendance from class photos, and AcadStack recognises students from a photo of each student. A student can upload their own (see [chapter 1](01-getting-started.md#your-profile-photo)). To load many at once use *Users → Upload User Faces*.

![Uploading photos in bulk](../images/user_guide/staff-upload-faces.png)

1. Prepare a **ZIP** file of **.jpg** photos only.
2. Each photo shows **one face**.
3. Name each file with the person's Org. ID, for example `2018CSB1234.jpg`.
4. Choose the file and press **Upload**.

### Batch advisors

A batch advisor approves the course enrolments of the students assigned to them. *Users → Manage Batch Advisors* assigns the advisor: find students by entry year, department, degree, roll numbers or current advisor, tick them, look up any faculty member and press **Assign to selected**. The steps are in [Manage Batch Advisors](../university_setup.md#10-manage-batch-advisors).

Assign an advisor for every batch before students start to enrol. A request that the instructor has approved waits at the advisor step, and a batch without an advisor has nobody to approve it except staff with wider rights.

## Courses and offerings

These screens are the same as faculty use (see [Creating a course](03-faculty-and-advisors.md#creating-a-course) and [Offering a course](03-faculty-and-advisors.md#offering-a-course)). The differences for your role:

- The academic section and the dean can offer a course for any department and can set an offering to **Enrolling**, **Running**, **Return to Dept.** or **Cancel**. A head of department can set **Enrolling** or **Return to Faculty** for the department's offerings.
- *Courses → Bulk Create Courses* adds courses from a CSV file. See [Bulk Create Courses](../university_setup.md#9-bulk-create-courses).
- *Courses → Slotwise Courses* lists a session's courses by slot. Use it to check the timetable.

### Bulk enrolling students in a course

Use *Courses → Bulk Enrol in Course* to enrol a whole class at once, for example a compulsory first-year course.

![Bulk enrol](../images/user_guide/staff-bulk-enrol.png)

1. In **Entry number** type the first characters of the roll numbers, for example `2026CSB`.
2. In **Course to enrol** type at least three characters of the course name or code, and pick the offering.
3. Press **Enrol**. AcadStack asks, for example, "Enrol 25 students whose entry number starts with "2026CSB" in ME201 SOLID MECHANICS Sec. A (2026-I) : Electrical Engineering?" Check the number and the course, then confirm.

AcadStack enrols every **registered** student whose roll number starts with those characters, for **credit**, and marks them **Enrolled** at once. There is no instructor or advisor approval and none of the checks that a student's own request goes through (fee record, dates, slot clash, credit limit).

Students who already have an enrolment record in the offering, including a dropped or rejected one, are left as they are. The message says how many were skipped, for example "Enrolled 23 students in SOLID MECHANICS course. 2 already had an enrolment in it and were skipped." So you can run it again for the same class to add students who were registered later.

### Grades

Grades are uploaded by the coordinator of each offering, see [Uploading grades](03-faculty-and-advisors.md#uploading-grades). Use *Reports → Check the Submitted Grades* to see which offerings still have grades pending.

Before the session's **Result declaration** date students see their grades as NA, but you see the real grades, in a student's record and on grade sheets, so you can check them before releasing.

**Withholding a result.** To hold back one student's result of a session (for example for unpaid dues), open the student's record and press **Withhold result** in the session's bar, and give a reason. The student then sees NA for that session's grades, their other semesters' SGPA, CGPA and credits leave it out, and they cannot download its grade sheet, and *Bulk Download Grade Sheet* leaves the student out. You still see the grades, and the student's credits still count in *Generate Students Credits Data*. Press **Release result** to release it.

**Results waiting for feedback.** With the `results_need_feedback` setting on (see [Settings](../university_setup.md#4-settings)), a student who has not submitted the end-semester feedback for all their courses of a session sees NA for its results, the same as a withheld result. Their record shows *End-semester feedback pending* in the session's bar, and *Bulk Download Grade Sheet* leaves them out. Their results appear once the feedback is in; **Release result** does not apply to this.

## Approvals

*My Work → Action Pending* and *My Work → Pending Tasks* are the same inbox. The tabs you see depend on your role.

| Tab | Who sees it | What is in it |
|---|---|---|
| Enrollments (for advisor) | Head of department, and faculty who are batch advisors | Enrolment requests that the instructors approved. A head of department sees the requests of the department. |
| New Courses Created | Head of department, dean, academic section | Courses submitted for approval. The head of department sees those waiting for HoD approval, and those the dean returned. The dean and the academic section see those the HoD forwarded. |
| Offered Courses | Head of department | Offerings proposed by faculty of the department. |

The dean and the academic section see only **New Courses Created**.

The [daily summary email](01-getting-started.md#the-daily-summary-email) tells you how many of these wait for you; enrolment requests count only while the academic calendar lets you decide them. A head of department's summary also lists the department's offerings that someone else opened, returned or canceled. The academic section's summary also lists the offerings whose grades instructors entered or changed.

To approve or reject enrolments tick the requests and use **Action → Approve Add/Drop** or **Reject Add/Drop**. To act on a course open it from the list and use **Action**:

- Head of department: **Forward** (to the dean) or **Return to Faculty**.
- Dean or academic section: **Approve** or **Return to Dept.**

To act on an offering open it and set its status (see above). The academic section can also change an enrolment directly: open the enrolment from the offering's **Enrollments** tab to set its status, type or grade.

## Feedback forms and statistics

Students give feedback with a form that you define. There is one active form per type: **Mid-semester feedback** and **End-semester feedback**. If the superuser added the standard defaults (*University → Lists*), a form of each type already exists; edit it or replace it with your own.

### Creating a form

Open *Courses → Create Feedback*.

![Defining a feedback form](../images/user_guide/staff-create-feedback-form.png)

1. Enter a **Form Name** (at least five characters) and choose the **Form Type**.
2. Tick **Active** to make students see it. Only one form of a type should be active.
3. Under **Rating scale**, list the answers to the rated questions, in the order students should see them, each with its **Points**. To start from a common scale, such as 5-point agreement, Excellent to Poor or 1 to 10, choose it from the list and then change it as you need. Leave **Points** blank for an answer that is not scored, such as "Not applicable". At least two answers need points.
4. Press **Add Question** for each question. For each, enter the **Question** text and choose:
   - **Optional?**: students may leave it unanswered;
   - **Rated?**: answered on the rating scale and scored;
   - **Is text?**: a free-text answer;
   - **Multiple answer?**: students may tick more than one choice;
   - **Answer options**: for a question that is neither rated nor text, the choices, separated by commas. These answers are not scored.
5. Press **Save**.

**How scores are worked out.** A question's score is the average points of its scored answers. Unanswered optional questions, and answers without points such as "Not applicable", are left out of the average and counted apart. An instructor's score is the average of their rated questions' scores, out of the highest points on the scale. Each answer keeps the points it had when it was submitted, so changing the scale later does not change past results.

To change a form later pick it under **Load existing form** and press **Load**. A question you remove (the bin button, then **Save**) leaves the form; if students have already answered it, their answers stay in the results and reports. Adding the same question again brings it back with those answers. Students can submit only while the dates **Midsem course feedback** and **Course feedback** of the session are open (see [Academic Events](../university_setup.md#5-academic-events)).

### Statistics

All five reports are under *Courses*. Choose the **Form Type** and the **Academic Session**, then press the magnifier. Each can be downloaded as a CSV.

| Report | Shows |
|---|---|
| *Feedback Stats* | For each instructor and course, how many students were enrolled and how many gave feedback, and the percentage. |
| *Dept Wise Feedback Average* | The average score of each rated question for each department. |
| *Course Wise Faculty Feedback Score* | The score of each instructor in each course, with the number of students who responded. |
| *Question Wise Faculty Feedback Score* | The same, split by rated question, with the number of scored answers and of answers not scored. |
| *Students with Pending Feedback* | The students who have not submitted the feedback, each with the courses and instructors they owe it for. Can also be filtered by degree, department and entry year. The CSV has one row per course and instructor, for mail merges. |

![Feedback Stats](../images/user_guide/staff-feedback-stats.png)

Only offerings that are **Running** or **Completed** are counted. A course that is still **Enrolling** does not appear, even if students have given feedback.

Faculty see only their own results, from *My Work → Courses Offered*.

## Reports

All reports are under *Reports*. You see the ones your role may use. Most have a form of filters at the top and a table below; **Download CSV** saves the table.

| Report | What you give it | What you get |
|---|---|---|
| *Check Total Credits* | Degree, department, entry year, minimum and maximum credits, session, courses to exclude | Students whose earned credits fall in the range. Only courses whose grade earns credit under the grading scheme count, so failed and ungraded courses do not. |
| *Check Category-wise Credits* | Degree, department, entry year, course category, minimum and maximum credits | Students and their credits in that category. |
| *Generate Semester Grade* | A roll number, a session and an enrolment type | One student's grade card for the semester that is the session (see *Grade cards and transcripts* below), to check on screen and download as a PDF. |
| *Course Wise Grade Distribution* | A degree and a session | How many students got each grade in each course. |
| *Generation of CGPA and SGPA report* | A session, and optionally a degree and an entry year | Each student's CGPA, SGPA and credits, by department and highest CGPA first. Useful for a merit list, such as for a change of branch. It uses the stored credits data, so run *Generate Students Credits Data* for the session first. A warning above the list says how many students with graded courses counting in the session have no stored figures, or figures that results declared since have made out of date. |
| *Check the Submitted Grades* | Whether to list **Grades Submitted Till Date** or **Pending Grades**, and a session | The offerings and instructors concerned. |
| *Bulk Download Grade Sheet* | Degree, department, entry year, enrolment type, session | The semester grade cards of a whole batch, as a ZIP file. The session must be a regular one. The sheets are made in the background: the page shows the progress by itself, then how many sheets are ready, the students left out (no results, or results withheld) and a **Download** button. The result stays available for an hour, also after you leave the page and come back. |
| *Transcript* | A roll number and an enrolment type | One student's transcript of all semesters, as a PDF. |
| *Generate Degree Certificate* | A roll number, name in a second language, thesis title (PhD only), document serial number, convocation date | A degree certificate. |
| *Generate Course Enrolments* | Department, entry year, session | Every enrolment of the batch, as a CSV, by course and then roll number. Leave department and entry year empty for every registered student of the session, for example for exam seating. For one course, use **Action → Download Students List** on the offering's [Enrollments tab](03-faculty-and-advisors.md#the-enrollments-tab). |
| *Student Strength Degree/Course wise* | A course code and a session | How many students each course has, by programme. |
| *Fees Payment Report* | Degree, department, entry year | The fee payment records that students of the batch have submitted. |

**Grade cards and transcripts.** Both are A4 PDFs. Besides the two reports above, a student's record also has a **Grade sheet** button per session and a **Transcript** button. They are built the same way:

- The student's regular sessions in which they had a credit course are their semesters I, II, III, ... in date order. Additional terms (such as summer) and supplementary exams are not semesters and have no grade card.
- Each course appears once, in the semester it was first taken. If it was taken more than once, it shows the last attempt that earned credit (else the last attempt), marked `*`, and *Passed in* gives that attempt's session. A semester's SGPA counts that grade, so a semester's card changes when a backlog is cleared later. The record on screen and the other reports still count every attempt in its own session, so their SGPA and CGPA can differ from the card's.
- *Passed in* prints the session as it is named: name sessions as you want them printed, such as `2024-2025 (II REG)` or `SUMMER TERM 2026`.
- The year of study is the semester divided by the `terms_per_year` setting, rounded up.
- Audit courses are not listed. The top of each page is left blank for your letterhead; to change the layout, your administrator can put their own copy of `semester_grades.html` (grade card) or `transcript.html` (copied from `api_service/report_templates`) in the `report_templates` folder of the upload folder.
- A student's own copy leaves out the grades of sessions whose results are not declared, are withheld, or wait for their feedback.
- The transcript of the regular degree ends with whether the student meets the degree requirements (curriculum) of their program, department and batch, or the one chosen on their record, with the credits earned and required in total, in audit courses and for each course type. The administrator sets these up; see [Degree requirements](../university_setup.md#degree-requirements).

![A credits report](../images/user_guide/staff-credits-report.png)

**Notifying students about credits.** On the two credit reports, if your role has the right, an envelope button emails the students you have marked, to tell them about a shortfall in credits.

**Grades are provisional until confirmed.** Reports show the grades in the system. Records confirmed by the academic section take precedence over anything shown.

## University menu: day-to-day items

The **University** menu holds the dates and timetable that many other screens depend on. Everyone can see *Academic Events*. Changing things needs the right permission.

- *University → Academic Events*: the list of academic sessions, with each session's status (Upcoming, Current, Past or Closed). Press a session's name to see its dates. They decide when students can enrol, drop, withdraw and give feedback, when faculty can upload grades, and when results are declared. An event marked **Not held** does not happen in that session. Creating a session, setting its dates and closing it are described in [Academic Events](../university_setup.md#5-academic-events). When something is "not open", this is the first place to check.

    ![The list of academic sessions](../images/user_guide/staff-academic-sessions.png)

- *University → Course Slot Timings*: the weekly times of each slot. A course in a slot without timings cannot be enrolled in. See [Course Slot Timings](../university_setup.md#7-course-slot-timings).
- *University → Generate Students Credits Data*: calculates and stores the credits of every student enrolled in a session. Choose the **session** and press the magnifier. The work runs in the background, so press **Check Status** to see how it is going. It can run only from the session's **Result declaration** date, and grades of later sessions whose results are not declared yet do not count. A change to grades, enrolments, course credits, offerings, a student's program, a program's level, a session's kind, start date or result declaration date, or the grading schemes deletes the stored data it may have made out of date (see [SGPA and CGPA](../university_setup.md#sgpa-and-cgpa)), and the declaration of results it left out makes it out of date. *Generation of CGPA and SGPA report* then warns, so run it again. A student left with no graded course in the session loses their stored row.

![Generating the credits data](../images/user_guide/staff-credits-data.png)

The other items in this menu (*Lists*, *Settings*, *Roles & Permissions*, *Grading Scheme*, *Degree Requirements*) are for the administrator and are described in [Setting up AcadStack for your university](../university_setup.md).

## Doctoral committees

Doctoral committees (DC) are formed by the supervisor, forwarded by the head of department and approved by the dean (see [Doctoral committees and progress reports](03-faculty-and-advisors.md#doctoral-committees-and-progress-reports)). The academic section can make any change.

*PhD → Doctoral Committees* finds committees by status, department, entry year, student or member. Use it to see which committees wait for the head of department or the dean, and press **Open** to act on one: **Action** lists only the steps open to you at the committee's status. Deleted committees are listed only when **DC Status** is set to Deleted.

*PhD → Progress Reports* finds the progress reports on any student: look the student up by roll number, then narrow the list by session or status. Open a report to return it to the DC member (**Return to DC Member**) or to move it back to draft.
