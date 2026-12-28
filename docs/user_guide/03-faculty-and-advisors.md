# 3. Faculty and advisors

This chapter is for faculty members. It covers creating and offering courses, approving students' enrolments (as an instructor, and as a batch advisor), attendance, grades, feedback and, for faculty who supervise doctoral students, doctoral committees and progress reports.

Read [chapter 1](01-getting-started.md) first if you have not signed in before.

## Contents

1. [What you can do](#what-you-can-do)
2. [My Work](#my-work)
3. [Creating a course](#creating-a-course)
4. [Offering a course](#offering-a-course)
5. [Approving enrolments](#approving-enrolments)
6. [Attendance](#attendance)
7. [Uploading grades](#uploading-grades)
8. [Feedback about your teaching](#feedback-about-your-teaching)
9. [Doctoral committees and progress reports](#doctoral-committees-and-progress-reports)
10. [Looking people up and reports](#looking-people-up-and-reports)

## What you can do

| Menu item | Use it to |
|---|---|
| *My Work → Courses Offered*, *Courses Created*, *Action Pending* | Your own offerings, your own courses, and the things waiting for your approval. |
| *My Work → My Advisees* | The students whose batch advisor you are. |
| *Courses → Create New Course* | Write a new course and send it for approval. |
| *Courses → Offer a Course For Enrolment* | Offer a course in a session. |
| *Courses → Courses Offered For Enrolment*, *Slotwise Courses*, *Courses Available For Offering* | Look at what is offered and the course catalogue. |
| *Courses → Mark Attendance*, *View Attendance* | Take attendance from a class photo, and see it. |
| *Courses → Upload Grades* | Submit the grades of a course you coordinate. |
| *PhD → ...* | Doctoral committees and progress reports. |
| *Users → Find User*, *Find Students* | Look people up. |
| *Reports → Check Total Credits*, *Check Category-wise Credits*, *Generate Course Enrolments* | Reports on credits and enrolments. |
| *University → Academic Events* | The dates of the session. |

A head of department sees the same screens with extra approval steps. Staff roles in the academic office have more, see [chapter 4](04-academic-office-hod-dean.md).

## My Work

![Courses Offered](../images/user_guide/faculty-courses-offered.png)

- *My Work → Courses Offered*: the offerings that name you as an instructor. Each shows its credits, status, session, enrolment, slot and instructors. Open the title to see or change the offering. The links **Mid-sem feedback** and **End-sem feedback** open the feedback your students gave you (see [Feedback about your teaching](#feedback-about-your-teaching)).
- *My Work → Courses Created*: the courses you wrote, with their approval status.
- *My Work → Action Pending*: your approval inbox. See [Approving enrolments](#approving-enrolments). If you are a batch advisor it also holds your advisor tasks.
- *My Work → My Advisees*: the students assigned to you as their batch advisor, by roll number, with their name, department, degree and entry year. The count is at the top right. Open a roll number to see the student's record. "No students are assigned to you." means the academic office has not made you anyone's advisor (see [chapter 4](04-academic-office-hod-dean.md#batch-advisors)).

![My Advisees](../images/user_guide/faculty-my-advisees.png)

## Creating a course

A course is the catalogue entry: code, title, credits, content and how it is taught and assessed. It exists once. You then **offer** it in each session.

1. Open *Courses → Create New Course*.
2. On the **Main** tab enter the **Code** and **Title**, and fill in the **Credits** boxes, one box per part of your university's credit structure. With the usual structure, **Credits (L-T-P-S-C)**, the boxes are lecture, tutorial and practical hours per week, self-study hours, and credits, for example `3`, `1`, `2`, `5`, `4`. The last box is always the credits. A box may hold a decimal, such as `1.5`. Fill in the **Frequency**, **Level**, **Has Lab**, **Needs Visiting Fac.**, **Prereqs**, **Supersedes** and **Overlaps** where they apply.
3. Fill in *Learning and Evaluation*: **Planned learning experience (% hours)** and **Course Evaluation Plan (% weight)**.
4. Fill in the other tabs: **Modules**, **Teaching/Learning Plan**, **TKP** and **TGAP**.
5. Press **Save**, and confirm. AcadStack says "Course ... created as a draft. Complete its details and submit it for approval when ready." You can come back to it from *My Work → Courses Created*.

![The Main tab of a new course](../images/user_guide/faculty-course-main.png)

A Draft may be incomplete, but every save needs the code, the title and a number in each **Credits** box, and percentages you have started to enter must add up to 100. To send the course for approval it must be complete:

| Tab | Rule |
|---|---|
| Main | Code, title and every **Credits** box entered. The planned learning experience adds up to **100**. The evaluation weights add up to **100**. |
| Modules | At least one module, with all three of its fields filled in. |
| Teaching/Learning Plan | At least one reference material and at least one teaching item, each with both fields filled in. |
| TKP | At least two items ticked. |
| TGAP | At least two items ticked. |

When you are ready press **Action → Submit**. If something is missing AcadStack says "The course was not saved. Please fix the fields marked in red and try again." The tabs that need work turn red, and a message under the field says what to fix, for example "Sum of Planned learning experience should be 100." Nothing is changed while there are errors, and the status stays as it was.

![A red tab shows what must be fixed](../images/user_guide/faculty-course-submit-errors.png)

### How a course is approved

| Step | Who | Actions | Resulting status |
|---|---|---|---|
| 1 | You (the author) | **Submit** or **Delete** | HoD Approval Pending |
| 2 | Head of department | **Forward** or **Return to Faculty** | Council Approval Pending, or HoD Rejected |
| 3 | Dean | **Approve** or **Return to Dept.** | Approved, or Council Rejected |

A course that is HoD Rejected or Council Rejected comes back to you to correct and submit again. Your daily summary email tells you when others change the status of your course or offering, or create an offering with you as an instructor. Only an **Approved** course can be offered, and only the dean's office can change it after that. The **Notes** tab holds comments that go with the course through these steps. The **Offerings** tab lists the sessions in which the course was offered, with the coordinator and class size. **Print** gives a printable version of the course.

## Offering a course

1. Open *Courses → Offer a Course For Enrolment*.
2. Press **Lookup** beside **Course** and type at least three characters of the title or code, then choose the course.
3. Choose the **Offering Department**, the **Academic Session**, the **Section** and the **Slot**.
4. Under **Instructor** look up the instructors by name. Tick **Is Coord.** for the coordinator. Only the coordinator can upload grades and attendance. There must be at least one instructor.
5. Under **Crediting Categorization** press **Add** for each programme the course counts for, and fill in the **Degree**, **Department**, **Category** and **For Entry Years** (for example `2019,2020`). Every field of a row is required. A student can enrol only if their degree, department and entry year match a row. Otherwise they see "Course ... is not offered for ...". Students repeating the course (for example after failing it) are of an earlier batch: add their entry year too, or they cannot enrol. A course counts under one category for a student: a row for their department wins over a row for `ALL` departments, so a course can be program core for one department and an open elective for all others. Two rows for the same degree and department may not share an entry year; such a save is refused.
6. Press **Save** and confirm.

![Offering a course](../images/user_guide/faculty-offer-course.png)

Use **Change Status** to move a saved offering along. What you see depends on your role:

| Who | Actions | Status after |
|---|---|---|
| You (the instructor) | **Propose**, **Cancel** | Proposed, Canceled |
| Head of department | **Enrolling**, **Return to Faculty** | Enrolling, Declined |
| Academic office | **Enrolling**, **Running**, **Return to Dept.**, **Cancel** | Enrolling, Running, Declined, Canceled |

Students can request enrolment while the offering is **Enrolling** or **Running**. **Stats** shows the grade distribution and attendance trend when there is data.

### The Enrollments tab

The **Enrollments** tab of an offering lists its students: roll number, name, the enrolment type they asked for, the status, the session and the attendance. It opens with **Show only Enrolled** ticked; untick it to see requests that are pending or have ended. Once grades are uploaded, the offering's instructors (and the academic office) also see a **Grade** column.

The **Action** menu on this tab has:

- **Approve Add/Drop** and **Reject Add/Drop**, for the requests you tick (see [Approving enrolments](#approving-enrolments));
- **Download Students List**, a CSV of the students;
- **Download Grades**, for those who may upload grades: the grades file, with the grades uploaded so far.

![The Enrollments tab of an offering](../images/user_guide/faculty-enrolments-tab.png)

### Evaluation components

On the **Main** tab of an offering, the **Evaluation Components** box lists the parts of the assessment (for example Quiz 1, Mid-sem). Press **Add** for each, give it a **Code (CSV column)**, a **Name** and a **Weight %**, then press **Save Components**. The codes become columns for scores in the grades file (see [Uploading grades](#uploading-grades)).

## Approving enrolments

A student's enrolment request goes through you and then the batch advisor:

1. The student requests. The request waits for the **course instructor**.
2. The instructor approves, and it moves to **Pending Advisor Approval**.
3. The student's **batch advisor** approves, and the student is **Enrolled**.

Either of you can reject instead.

**As an instructor**

1. Open *My Work → Action Pending*. The **Enrollments (for instructor)** tab lists requests for the courses you coordinate, with the student's roll number, name, course, requested enrolment type, status, session and attendance.
2. Tick the requests you want to act on. The box in the table header ticks them all.
3. Press **Action**, then **Approve Add/Drop** or **Reject Add/Drop**, and confirm.

AcadStack says how many requests it changed, for example "Approved 3 enrolment request(s)."

![Approving enrolment requests](../images/user_guide/faculty-approve-enrolment.png)

**As a batch advisor**

The academic office assigns you as the advisor of a group of students, usually a batch: the students of one programme and department who joined in one year (see [chapter 4](04-academic-office-hod-dean.md#batch-advisors)). The students can be from any department.

1. Open *My Work → Action Pending* (or *My Work → Pending Tasks* if you have that item) and press the **Enrollments (for advisor)** tab. It lists the requests that the instructors have approved for your students.
2. Tick the requests, then use **Action → Approve Add/Drop** or **Reject Add/Drop**.

![The advisor tab](../images/user_guide/faculty-advisor-tab.png)

**What to know**

- Your [daily summary email](01-getting-started.md#the-daily-summary-email) tells you how many requests wait for you, for each course you coordinate and as an advisor. It leaves out requests that you cannot approve or reject at the time, because the registration or add/drop dates (for an audit request, the withdrawal dates) are not open. There is no email for each request, so while enrolment is open, open *Action Pending* yourself every day.
- The other tabs on this page hold your course tasks: **New Courses Created** (courses you wrote that are not yet approved) and **Offered Courses** (offerings still **Proposed**). A head of department sees courses to forward, and a dean sees courses to approve.
- A student can drop or withdraw on their own, see [chapter 2](02-students.md#dropping-or-withdrawing-from-a-course).
- The student can also be changed by the academic office, which can enrol, reject or change a status directly.

## Attendance

Attendance is taken from photos of the class. AcadStack finds the faces of your enrolled students in them. A large room can take several shots: a student is present if found in any of them, so the shots may overlap.

**Before you start:** each student must have uploaded a profile photo (*Users → Profile Photo*, see [chapter 1](01-getting-started.md#your-profile-photo)). A student with no photo cannot be recognised and is left out. If none of your students has a photo, AcadStack says "None of the enrolled students have their photos in the database!".

1. Open *Courses → Mark Attendance*. On a phone you can take the shots from this page.
2. Choose the **Course**. The list shows your offerings that are running.
3. Check the **Date of class**. It is today unless you change it: to upload shots later, choose the day the class was held. It must be a day of the offering's session, and not a later day than today. A day other than today needs the session's start and end dates in the academic calendar.
4. Choose the **Class**: **Lecture**, **Tutorial** or **Lab**. Each has its own attendance, so a lecture and a lab on the same day are two classes.
5. Add the shots. **Take photo** opens the camera on a phone; take one shot each time and press it again for the next. **Choose photos** picks photos already on the device. Each shot shows as a small picture; press **✕** to drop one. Stand closer to the back rows rather than zooming out, so that every face is clear.
6. Press **Upload** and confirm.

![Taking attendance from a photo](../images/user_guide/faculty-mark-attendance.png)

The photos are made smaller on your device before they are sent, without losing the detail needed to recognise faces. One upload can hold up to 15 MB of photos. If the page says the shots are too much for one upload, upload the rest as a second upload for the same class.

AcadStack answers "Saved 3 photos for processing." The photos are processed in the background. **Recent uploads**, under the form, shows the course's uploads; press **Refresh** to see their latest status until each one is **Done** or **Failed**:

- **Done**: press **Details** to see, for each shot, the faces found and how many were recognised, then the students marked absent, those not found whose existing mark was kept (such as **L**, on leave), those not found who enrolled after the date of the class (they get no mark for it), and those left out for having no profile photo. The counts are of the class's marks as recorded, so a student found by an earlier upload for the same class counts as present. Faces that were not recognised are people who are not enrolled, students without a profile photo, or faces too small or unclear in that shot.
- **Failed**: no attendance was recorded from any of the shots, and the reason is shown, for example "Could not process photo 'IMG_0412.jpg': the face recognition service could not be reached." Press **Retry** to process the same photos again; you do not need to take them again.

Students recognised in any shot are marked **P** (present) for the date and class of the upload. The other enrolled students who have a profile photo are marked **A** (absent), unless they already have a mark for the class: photos never change an existing mark to absent, so a student marked **L** (on leave) stays on leave, and a second upload for the same class can only add students who were missed.

Only the coordinator of the course can take attendance. Otherwise AcadStack says "Insufficient privileges. Only the course coordinator can upload attendance."

### Viewing attendance

Open *Courses → View Attendance*, choose a **Course** and how to **Show results**:

- **Day-wise**: for each date and class (lecture, tutorial or lab), how many were present and absent. Open a date to see who and the photos.
- **Student-wise**: a list of the course's students with roll number, name, enrolment type, status and attendance percentage.

A student sees the same record for themselves from their Student Record.

## Uploading grades

Only the coordinator of an offering can upload its grades, and only while grade submission is open for the session (the **Grades submission** dates in *University → Academic Events*). At other times the page says "Grade uploading for 2026-I is not open at this time. Please contact the academic section for further details."

![Grade upload when the window is closed](../images/user_guide/faculty-grades-upload.png)

1. Open *Courses → Upload Grades* and choose the session under **For academic session**.
2. In the box, type at least three characters of the course name or code and pick the offering.
3. Press **Download Enrolled Students List**. You get a .csv file with a row for each enrolled student.
4. Fill in the **GRADE** column for every student, using the grades of your university's grading scheme. Keep the other columns as they are.
5. If you also want to upload scores, tick the evaluation components that you are including (see [Evaluation components](#evaluation-components)), download the list again so it has a column for each, and enter scores from 0 to 100. A blank cell keeps the score already saved.
6. Choose the file. The right side of the page shows its rows, with invalid grades in red. Check them, then press **Submit Grades**.

AcadStack answers "Grades processed successfully! Added/updated 25 records." The grades then show in the **Grade** column of the offering's [Enrollments tab](#the-enrollments-tab), and **Download Grades** on that tab gives them back as a file.

To correct a grade, upload the corrected file again while grade submission is open. Only the grades that changed are updated. A file that changes nothing gets "No changes were made: the grades in the file are the same as the ones already saved."

If your university has put up its own instructions for the session, they appear under **Additional Instructions Specific to This Session** at the bottom of the **GENERAL INSTRUCTIONS** box.

**Rules the file must meet**

- Use the downloaded file's header row. It starts with `FIRST_NAME,LAST_NAME,ROLL_NO,GRADE`. Otherwise AcadStack says "Invalid header row in CSV. The first four columns must be FIRST_NAME, LAST_NAME, ROLL_NO, GRADE ...".
- Every row needs at least those four columns. A shorter row is reported by its row number.
- Every enrolled student must be in the file, and no one who is not enrolled. Otherwise the message lists the missing or extra roll numbers.
- Each grade must be allowed for that student's programme and the enrolment type. An audited course accepts fewer grades than a credit course. A bad grade is reported with the row and the list of allowed grades.
- Scores must be numbers from 0 to 100 or blank, and a selected component must have a column.

If any check fails, nothing is saved. Fix the file and upload it again.

## Feedback about your teaching

Students give feedback anonymously, in the middle and at the end of the session. You can read your own results.

1. Open *My Work → Courses Offered*.
2. On an offering press **Mid-sem feedback** or **End-sem feedback**.

Each rated question shows the share of each answer and its score: the average points of its scored answers. Answers without points, such as "Not applicable", are counted but left out of the score. Your overall score is the average of the question scores, out of the highest points on the form's scale.

The results are shown only after the dates **Show feedback (midsem)** and **Show feedback (endsem)** in *University → Academic Events*. The academic office and the dean can see the feedback of every instructor.

## Doctoral committees and progress reports

Use this section if you supervise doctoral (PhD) students or serve on a doctoral committee (DC).

### Doctoral committees

*PhD → Doctoral Committees* lists committees. Search by status, department, entry year, student or member, then press **Open** on a committee to see it. Deleted committees are listed only when **DC Status** is set to Deleted.

To form a new committee, press **New DC** on that page.

1. Look up the **student** by roll number. The supervisor must be an instructor, and student and supervisor must be from the same department.
2. Enter the **From** and **To** dates of the committee. They must not overlap another committee of the same student; a deleted committee does not count. A committee with no **To** date runs indefinitely, so it must be given a **To** date before a later committee can be formed.
3. Press **Add Member** to add a member from the university, or **Add External Member** and enter the name and contact. Give each member a **Role**: Member, Supervisor, Co-Supervisor or Chairperson. A committee needs at least one Member, a Supervisor and a Chairperson, otherwise AcadStack says "At least one DC member, supervisor and the DC chairperson is required!" **Remove** takes out a row you have just added.
4. Press **Save as Draft** to keep it, or **Submit to HoD** to send it. The committee then opens as a saved committee.

![Doctoral committee form](../images/user_guide/faculty-dc-form.png)

On a saved committee, **Save** keeps your changes without changing the status, and **Action** moves it to the next step. Both appear only when the committee is at a step that is yours; otherwise the committee is read-only. The student never changes: to form a committee for another student, start a new one. To take a saved member off the committee, tick **Delete** on their row and save.

| Who | Actions | Status after |
|---|---|---|
| Supervisor | **Submit to HoD**, **Delete** on a draft; also **Save as Draft** on a committee returned to the supervisor | Submitted to HoD, Deleted, Draft |
| Head of department | **Forward to Dean**, **Return to Supervisor**, **Save as Draft** (on a submitted committee or one returned to the HoD) | Forwarded to Dean, Returned to Supervisor, Draft |
| Dean (and academic office) | **Approve**, **Return to HoD**, **Return to Supervisor**, **Save as Draft**, **Submit to HoD**, **Forward to Dean**, **Delete** | the status chosen |

### Progress reports

Each member of the student's approved doctoral committee writes a progress report on the student each session. The committee chair approves them. Reports cannot be written while the committee is still waiting for approval.

*PhD → Progress Reports* lists the reports on a student: the DC member, status (Draft, Returned to DC Member, Submitted to DC Chair, Approved), session, whether it is satisfactory, and the remarks. Choose a student at the top (the list holds the students whose committee you are on), and narrow the list by session or status. Press **Open** to see a report.

To write a report, press **New Report** on that page.

1. Choose the **Student** and the **Academic Session**.
2. Tick **Satisfactory** if the progress is satisfactory, and write your **Remarks**.
3. Press **Save as Draft** to keep it, or **Submit to DC Chair** to send it.

![Progress report](../images/user_guide/faculty-progress-report.png)

On your own report, **Save** keeps your changes while it is a draft or returned to you; **Action → Submit to DC Chair** sends it; **Delete** removes a draft. After you submit it you cannot change it unless the academic office returns it. Other members' reports are read-only to you.

The chair opens a submitted report and uses **Action → Approve as DC Chair**. Only the chair of the student's approved committee can approve, and not a report the chair wrote. A member can write one report per student per session.

## Looking people up and reports

- *Users → Find User* and *Users → Find Students* search for people and open their records.
- *Reports → Check Total Credits* and *Check Category-wise Credits* report the credits students have earned.
- *Reports → Generate Course Enrolments* downloads the enrolments of a department and entry year in a session.
