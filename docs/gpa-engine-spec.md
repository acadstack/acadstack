# Functional Specification: IIT/NIT SGPA & CGPA Calculation Engine

The product owner's specification for the SGPA/CGPA engine (`api_service/transcript.py`), kept
here as the reference for its design and reviews. The grade symbols are examples; a university
sets its own in the grading schemes (see [university_setup.md](university_setup.md)).

## 1. Purpose

Build a configurable calculation module that computes SGPA (Semester Grade Point Average) and
CGPA (Cumulative Grade Point Average) from a student's course history. Because IITs and NITs use
the same core credit-weighted math but differ in grade scales, repeat rules, and non-graded
symbols, all institute-specific behavior must live in a configurable Institute Policy rather than
hardcoded logic.

## 2. Inputs Needed

1. **Institute Policy (Ruleset).** The letter grades here are examples only.
   - **Grade Scale Table**: maps each grade symbol (e.g., S, A+, AA, B, F, W, NP) to its numeric
     grade points (0–10, or none) and its behavior category:
     - *Passing Grade*: earns points > 0 and counts toward GPA and earned credits.
     - *Failing Grade* (F, FF, FR): earns 0 points and counts in GPA denominator (unless exempted
       by policy), but earns 0 credits.
     - *Audit / Satisfactory-Unsatisfactory* (NP, NF, S, U): excluded completely from GPA math.
     - *Withdrawn / Incomplete* (W, DR, I): excluded completely from GPA math.
   - **Repeat Policy**: defines what happens when the same course is attempted more than once:
     - *Replace with Latest*: the newest attempt replaces older attempts in CGPA.
     - *Replace with Best*: the highest-scoring attempt is kept in CGPA.
     - *Cumulative (Keep All)*: every graded attempt stays in the CGPA numerator and denominator.
   - **Unresolved Fail Rule**: whether an active F grade counts in CGPA before being cleared (Yes
     for most IITs; No for institutes like NIT Trichy that compute CGPA only over passed courses).
   - **Historical SGPA Lock**: whether clearing a failed course updates the original semester's
     SGPA (No / frozen in most institutes; Yes in select NITs).
   - **Supplementary Grade Cap**: an optional maximum grade point limit (e.g., capped at 4 or 5
     points) when a course is cleared via a supplementary/re-exam rather than a full course repeat.
   - **Rounding Rule**: number of decimal places (usually 2) and rounding method (standard half-up
     vs. truncate).
2. **Student Transcript Records** (list of course attempts):
   - Course code (used to match repeat attempts of the same course) and optional "replaces course
     code" (for elective substitutions)
   - Semester number (1, 2, 3, ...)
   - Course credits
   - Earned grade symbol
   - Attempt type (Regular, Supplementary, or Full Repeat)
   - Optional flag for Minor / Honors / Additional courses (if excluded from core CGPA)

## 3. Step-by-Step Calculation Logic

### Step 1: Classify & Score Each Attempt

1. Look up the attempt's grade symbol in the Institute Policy.
2. If the grade is Audit, Withdrawn, or Incomplete, ignore it for all GPA calculations.
3. For Passing and Failing grades, assign the numeric grade points (0 for fails).
4. Apply Supplementary Cap: if the attempt is a Supplementary exam, the student passed, and the
   policy defines a supplementary grade cap, cap the earned points at that maximum value.
5. Inherit Credits if Missing: if a supplementary exam entry lists 0 registration credits on the
   transcript, copy the credit weight from the original regular attempt of that course.

### Step 2: Calculate SGPA (For a Single Semester)

1. Take all GPA-applicable core courses recorded in that semester.
2. (Only if Historical SGPA Lock is disabled): replace any failed courses in that semester with
   their later cleared grades.
3. Multiply each course's credits by its effective grade points and sum them up.
4. Divide that sum by the total registered GPA credits in that semester.
5. If a semester has zero GPA-applicable credits (e.g., only audit or incomplete courses), return
   N/A instead of dividing by zero.

### Step 3: Calculate CGPA (Cumulative Up to Semester N)

1. Gather all GPA-applicable core attempts from Semester 1 through Semester N.
2. Resolve Multiple Attempts of the Same Course:
   - Under Replace with Latest, keep only the most recent attempt per course.
   - Under Replace with Best, keep only the highest-point attempt per course.
   - Under Cumulative, keep all attempts.
3. Filter Unresolved Fails (if policy requires): if the policy excludes active fails from CGPA,
   remove any remaining courses whose kept grade is a Failing Grade.
4. Multiply each remaining course's credits by its effective grade points, sum them up, and divide
   by the sum of credits of those remaining courses.

### Step 4: Final Rounding

- Keep full floating-point precision during all intermediate sums and divisions.
- Apply the policy's rounding rule (2 decimal places) only as the final step when outputting SGPA
  and CGPA.

## 4. Outputs to Return (Per Semester)

For each semester, the module should output:

- SGPA and CGPA (rounded to policy precision)
- Semester Registered Credits (denominator of SGPA) and Semester Earned Credits (credits from
  passed courses only)
- Cumulative Registered Credits (denominator of CGPA) and Cumulative Earned Credits (total passed
  credits to date)
- Active Backlogs List: course codes whose most recent attempt is still a failing grade

## 5. Edge Cases to Verify

- Semesters with different credit loads (e.g., 18 vs. 24 credits) weight CGPA proportionally, not
  equally.
- An F grade lowers SGPA and CGPA immediately because its credits remain in the denominator with
  0 points.
- Dropping or withdrawing from a course (W) removes its credits from both numerator and
  denominator, leaving GPA unchanged.
- Clearing an F via a supplementary exam applies the grade cap (if configured) and replaces the
  0-point entry without double-counting the course's credits.
