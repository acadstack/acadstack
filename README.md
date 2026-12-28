# AcadStack

AcadStack is a web application for managing academics at a university: courses, enrolment, attendance, grades, fees, feedback and PhD workflows. Students, faculty, advisors, heads of department, deans and the academic office work in one system, and each role sees only what it needs.

**[Documentation](https://acadstack.github.io/)** · **[Install](https://acadstack.github.io/installation/)** · **[Try the demo](DEMO_DEPLOY.md)** · **[Release notes](CHANGELOG.md)**

![A faculty member's list of offered courses](docs/images/user_guide/faculty-courses-offered.png)

## What it does

- **Courses and enrolment.** Faculty create and offer courses. Students request enrolment, and the instructor and then the batch advisor approve it.
- **Attendance.** Instructors record attendance themselves, or upload classroom photos and let the face recognition service mark the students.
- **Grades and results.** AcadStack computes SGPA and CGPA by your university's grading scheme, checks degree requirements, and prints grade sheets and transcripts as PDF.
- **Feedback.** Students fill in mid-semester and end-semester forms that you design. Statistics are ready to download.
- **Fees and documents.** Students submit their fee payment details, and staff see them on the student's record.
- **PhD workflows.** Doctoral committees and progress reports go through their approvals online.
- **Your university's own rules.** Departments, degrees, roles, permissions, academic sessions and the grading scheme are set on screen, not in code.

| Academic sessions | Attendance from classroom photos |
|---|---|
| ![The list of academic sessions](docs/images/user_guide/staff-academic-sessions.png) | ![The page for uploading classroom photos](docs/images/user_guide/faculty-mark-attendance.png) |

The screenshots show made-up demo data.

## Where to start

| If you want to | Read |
|---|---|
| Try AcadStack on your own computer with Docker | [Demo](DEMO_DEPLOY.md) |
| Install it on a server for your university | [Installing AcadStack](docs/installation.md) |
| Set up roles, lists, sessions, the grading scheme and users | [Setting up your university](docs/university_setup.md) |
| Use it as a student, faculty member, advisor or office staff | [User guide](docs/user_guide/README.md) |
| Run it from source or change the code | [Developer guide](docs/development.md) |
| Understand how it is built | [Architecture](docs/architecture.md) |

## How it is built

| Part | Folder | Technology |
|---|---|---|
| Web application | [`webapp/`](webapp) | Vue 3, Vite |
| Backend API | [`api_service/`](api_service) | Python 3.13, Quart, PostgreSQL 17 |
| Face recognition service | [`frec_service/`](frec_service) | Python 3.13, Quart, `face_recognition` |

## Questions and contributions

Report a problem or suggest an improvement in the [issues](https://github.com/acadstack/acadstack/issues). [CONTRIBUTING.md](CONTRIBUTING.md) explains how to send a change and how to report a security vulnerability privately.

## Licence

AcadStack is source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE). You may use, change
and share it for any noncommercial purpose. Use by educational institutions, public research organizations,
charities and government institutions counts as noncommercial, however they are funded.

Any commercial use needs a separate licence. To ask for one, open an
[issue](https://github.com/acadstack/acadstack/issues).

This summary does not replace the licence text.
