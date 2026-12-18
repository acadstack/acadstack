<!--
Grading Scheme screen: the grading schemes of each program level. A scheme
applies to the sessions in its range (blank = no limit); where the ranges of
a level overlap, the narrowest one wins. For a change in one session, copy a
scheme and set both ends of its range to that session. A scheme also sets how
SGPAs and CGPAs are computed (transcript.student_record); the scheme of a
semester's session decides that semester's figures.
-->
<template>
  <div class="container-fluid">
    <div class="card">
      <div class="card-header">
        Grading schemes
        <button type="button" class="btn btn-outline-success float-end" :disabled="!loaded" @click="save">
          Save <i class="bi bi-save"></i>
        </button>
      </div>
      <div class="card-body">
        <div class="row mb-3">
          <div class="col-md-5">
            <label for="schemeSel" class="form-label">Scheme</label>
            <select id="schemeSel" class="form-select" v-model.number="cur">
              <option v-for="(s, i) in schemes" :key="i" :value="i">
                {{ s.name }} ({{ s.level }}, {{ s.from_session || "start" }} to {{ s.until_session || "no end" }})
              </option>
            </select>
          </div>
          <div class="col align-self-end">
            <button type="button" class="btn btn-outline-primary me-2" :disabled="!scheme" @click="copyScheme">
              Copy scheme
            </button>
            <button type="button" class="btn btn-outline-danger" :disabled="!scheme" @click="removeScheme">
              Delete scheme
            </button>
          </div>
        </div>

        <template v-if="scheme">
          <div class="row mb-3">
            <div class="col-md-4">
              <label for="schName" class="form-label">Name</label>
              <input id="schName" type="text" class="form-control" v-model="scheme.name" />
            </div>
            <div class="col-md-2">
              <label for="schLevel" class="form-label">Program level</label>
              <select id="schLevel" class="form-select" v-model="scheme.level">
                <option v-for="l in levels" :key="l" :value="l">{{ l }}</option>
              </select>
            </div>
            <div class="col-md-3">
              <label for="schFrom" class="form-label">From session</label>
              <input id="schFrom" type="text" class="form-control" list="sessionList" v-model.trim="scheme.from_session"
                placeholder="blank: from the start" />
            </div>
            <div class="col-md-3">
              <label for="schUntil" class="form-label">Until session</label>
              <input id="schUntil" type="text" class="form-control" list="sessionList" v-model.trim="scheme.until_session"
                placeholder="blank: no end" />
            </div>
            <datalist id="sessionList">
              <option v-for="a in SD.AcademicSessions" :key="a.id" :value="a.id">{{ a.value }}</option>
            </datalist>
            <div class="form-text">Only the current and next two sessions are suggested; type the code of an earlier one.</div>
          </div>

          <div class="row mb-3">
            <div class="col-md-3">
              <label for="schRepeat" class="form-label">Repeated course in the CGPA</label>
              <select id="schRepeat" class="form-select" v-model="scheme.repeat_policy">
                <option value="LATEST">Latest attempt replaces earlier ones</option>
                <option value="BEST">Best attempt is kept</option>
                <option value="CUMULATIVE">Every attempt counts</option>
              </select>
            </div>
            <div class="col-md-3">
              <label for="schFullRepeat" class="form-label">Pass by repeat in a later semester</label>
              <select id="schFullRepeat" class="form-select" v-model="scheme.full_repeat_sgpa" :disabled="scheme.sgpa_lock"
                title="Applies with the SGPA lock off; with it on, the pass counts in its own semester's SGPA">
                <option value="ORIGINAL">Replaces the F in the original semester's SGPA</option>
                <option value="OWN">Counts in its own semester's SGPA</option>
              </select>
            </div>
            <div class="col-md-2">
              <label for="schCap" class="form-label">Supplementary grade cap</label>
              <input id="schCap" type="number" step="any" min="0" class="form-control" v-model="scheme.supplementary_cap"
                placeholder="blank: no cap" title="Most points a pass in a supplementary exam session earns" />
            </div>
            <div class="col-md-2">
              <label for="schDecimals" class="form-label">GPA decimals</label>
              <input id="schDecimals" type="number" step="1" min="0" max="4" class="form-control"
                v-model.number="scheme.rounding.decimals" />
            </div>
            <div class="col-md-2">
              <label for="schRounding" class="form-label">Rounding</label>
              <select id="schRounding" class="form-select" v-model="scheme.rounding.method">
                <option value="HALF_UP">Half up</option>
                <option value="TRUNCATE">Truncate</option>
              </select>
            </div>
          </div>
          <div class="row mb-3">
            <div class="col-md-4 form-check ms-3">
              <input id="schLock" type="checkbox" class="form-check-input" v-model="scheme.sgpa_lock" />
              <label for="schLock" class="form-check-label"
                title="On: a semester's SGPA never changes; results of summer terms and supplementary exams count in the CGPA only">
                SGPA lock: a later pass leaves the semester's SGPA as it was</label>
            </div>
            <div class="col-md-3 form-check">
              <input id="schFails" type="checkbox" class="form-check-input" v-model="scheme.fails_in_cgpa" />
              <label for="schFails" class="form-check-label">Uncleared fails count in the CGPA</label>
            </div>
            <div class="col-md-4 form-check">
              <input id="schAll" type="checkbox" class="form-check-input" v-model="scheme.show_all_attempts" />
              <label for="schAll" class="form-check-label"
                title="Off: each course is printed once, with the attempt that counts in the CGPA">
                Grade cards and transcripts print every attempt</label>
            </div>
          </div>

          <div class="row hdr-row mb-2 border-info border-bottom">
            <div class="col-md-1">Grade</div>
            <div class="col-md-1">Points</div>
            <div class="col-md-4">Category</div>
            <div class="col-md-2" title="Can be given to a student auditing the course">Audit allowed</div>
            <div class="col-md-1"></div>
          </div>
          <div class="row row-striped mb-1" v-for="(g, i) in scheme.grades" :key="i">
            <div class="col-md-1">
              <input type="text" class="form-control form-control-sm" maxlength="2" v-model.trim="g.grade" />
            </div>
            <div class="col-md-1">
              <input type="number" step="any" min="0" class="form-control form-control-sm" v-model="g.points" />
            </div>
            <div class="col-md-4">
              <select class="form-select form-select-sm" v-model="g.category" :title="categoryHint(g.category)">
                <option v-for="c in CATEGORIES" :key="c.key" :value="c.key" :title="c.hint">{{ c.label }}</option>
              </select>
            </div>
            <div class="col-md-2">
              <input type="checkbox" class="form-check-input" v-model="g.allowed_for_audit" />
            </div>
            <div class="col-md-1">
              <button type="button" class="btn btn-sm btn-outline-danger" title="Remove grade"
                @click="scheme.grades.splice(i, 1)">
                <i class="bi bi-trash"></i>
              </button>
            </div>
          </div>
          <button type="button" class="btn btn-outline-primary mt-2" @click="addGrade">Add grade</button>
          <p class="text-muted mt-3 mb-0">
            Pass and Fail grades have points (a fail usually 0); Credit, no GPA and Left out grades have none.
            NA (not graded yet) is built in and is not listed here.
          </p>
        </template>
      </div>
    </div>
  </div>
</template>

<script>
// The categories of transcript.GRADE_CATEGORIES
const CATEGORIES = [
  { key: "PASS", label: "Pass", hint: "Has points, counts in the SGPA and CGPA, and earns the course credits" },
  { key: "FAIL", label: "Fail", hint: "Has points (usually 0), counts in the SGPA and earns no credit" },
  { key: "CREDIT_NO_GPA", label: "Credit, no GPA", hint: "No points; earns the course credits but stays out of the SGPA and CGPA (e.g. S, NP)" },
  { key: "EXCLUDED", label: "Left out", hint: "No points; earns nothing and stays out of the SGPA and CGPA (e.g. U, NF, I, W)" },
];
const GRADED = ["PASS", "FAIL"];

export default {
  name: "GradingScheme",
  data: function () {
    return { CATEGORIES, levels: [], schemes: [], cur: 0, loaded: false };
  },
  computed: {
    scheme() {
      return this.schemes[this.cur];
    },
  },
  mounted: function () {
    this.doHttp(true, "vocab", null, (body) => { this.levels = body.attrs.Degrees.level; }, this.setStatusMessage);
    this.doHttp(true, "settings", null, this.apply, this.setStatusMessage);
  },
  methods: {
    categoryHint(key) {
      return (CATEGORIES.find(c => c.key == key) || {}).hint || "";
    },
    apply(body) {
      const value = body.find(s => s.key == "grading_schemes").value;
      this.schemes = JSON.parse(JSON.stringify(value));
      if (this.cur >= this.schemes.length) this.cur = 0;
      this.loaded = true;
    },
    copyScheme() {
      const c = JSON.parse(JSON.stringify(this.scheme));
      c.name = `${c.name} (copy)`;
      this.schemes.push(c);
      this.cur = this.schemes.length - 1;
    },
    removeScheme() {
      if (!confirm(`Delete the scheme "${this.scheme.name}" and all its grades?`)) return;
      this.schemes.splice(this.cur, 1);
      this.cur = Math.max(0, Math.min(this.cur, this.schemes.length - 1));
    },
    addGrade() {
      this.scheme.grades.push({
        grade: "", points: "", category: "PASS", allowed_for_audit: false,
      });
    },
    // The first problem the backend would reject (settings._grading_schemes_valid),
    // or one that would leave a level without a scheme; "" if none.
    problem(value) {
      for (const l of this.levels) {
        if (!value.some(s => s.level == l)) return `No grading scheme is left for ${l}.`;
      }
      for (const s of value) {
        const name = s.name.trim() || "(unnamed)";
        if (!s.name.trim()) return "Every scheme needs a name.";
        if (!s.grades.length) return `Scheme ${name} has no grades.`;
        if (s.supplementary_cap !== null && !(Number.isFinite(s.supplementary_cap) && s.supplementary_cap >= 0))
          return `Scheme ${name}: the supplementary grade cap must be 0 or more, or blank.`;
        if (!(Number.isInteger(s.rounding.decimals) && s.rounding.decimals >= 0 && s.rounding.decimals <= 4))
          return `Scheme ${name}: GPA decimals must be a whole number from 0 to 4.`;
        const seen = new Set();
        for (const g of s.grades) {
          const at = `Scheme ${name}, grade ${g.grade || "(blank)"}`;
          if (!g.grade || g.grade.length > 2) return `${at}: a grade is 1 or 2 characters.`;
          if (g.grade == "NA") return `${at}: NA is built in.`;
          if (seen.has(g.grade)) return `${at}: listed twice.`;
          seen.add(g.grade);
          if (!CATEGORIES.some(c => c.key == g.category)) return `${at}: choose a category.`;
          if (g.points !== null && !(Number.isFinite(g.points) && g.points >= 0)) return `${at}: points must be 0 or more.`;
          if (GRADED.includes(g.category) && g.points === null) return `${at}: a Pass or Fail grade needs points.`;
          if (!GRADED.includes(g.category) && g.points !== null) return `${at}: a grade kept out of the GPA has no points; clear them.`;
        }
      }
      return "";
    },
    async save() {
      const value = this.schemes.map(s => ({
        ...s,
        from_session: s.from_session || null,
        until_session: s.until_session || null,
        supplementary_cap: s.supplementary_cap === "" || s.supplementary_cap === null ? null : Number(s.supplementary_cap),
        grades: s.grades.map(g => ({
          ...g,
          grade: g.grade.trim().toUpperCase(),
          points: g.points === "" || g.points === null ? null : Number(g.points),
        })),
      }));
      const problem = this.problem(value);
      if (problem) return this.setStatusMessage(problem);
      await this.doHttp(false, "setting_save", { key: "grading_schemes", value }, async (body) => {
        this.apply(body);
        // The grades offered elsewhere (SD.CourseGrades) come from this setting.
        await this.doHttp(true, "get_static_data", null, this.setStaticData, this.setStatusMessage);
        this.setStatusMessage("Saved the grading schemes.");
      }, this.setStatusMessage);
    },
  },
};
</script>
