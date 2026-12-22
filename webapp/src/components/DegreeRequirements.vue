<!--
Degree Requirements screen: the credits a degree requires, in total, per course
type and in audit courses. Each set is a curriculum. A set applies to the
students of its program and department (ALL: every department) whose entry year
falls in its batch range (blank = no limit); a set for the department beats one
for ALL. A student can instead be held to a set of their own (its code, on the
user details screen). The regular transcript ends with how far the student
meets their set.
-->
<template>
  <div class="container-fluid">
    <div class="card">
      <div class="card-header">
        Degree requirements
        <button type="button" class="btn btn-outline-success float-end" :disabled="!loaded" @click="save">
          Save <i class="bi bi-save"></i>
        </button>
      </div>
      <div class="card-body">
        <div class="row mb-3">
          <div class="col-md-5">
            <label for="reqSel" class="form-label">Requirement set</label>
            <select id="reqSel" class="form-select" v-model.number="cur">
              <option v-for="(r, i) in reqs" :key="i" :value="i">
                {{ r.name }} [{{ r.code }}] ({{ r.degree }}, {{ r.dept }}, batches {{ r.from_year || "any" }} to {{ r.until_year || "any" }})
              </option>
            </select>
          </div>
          <div class="col align-self-end">
            <button type="button" class="btn btn-outline-primary me-2" :disabled="!loaded" @click="addSet">
              New set
            </button>
            <button type="button" class="btn btn-outline-primary me-2" :disabled="!req" @click="copySet">
              Copy set
            </button>
            <button type="button" class="btn btn-outline-danger" :disabled="!req" @click="removeSet">
              Delete set
            </button>
          </div>
        </div>

        <p v-if="loaded && !req" class="text-muted">
          No degree requirements yet. Transcripts of a program without a set say nothing about requirements.
        </p>

        <template v-if="req">
          <div class="row mb-3">
            <div class="col-md-4">
              <label for="reqName" class="form-label">Name</label>
              <input id="reqName" type="text" class="form-control" v-model="req.name" />
            </div>
            <div class="col-md-2">
              <label for="reqDegree" class="form-label">Program</label>
              <select id="reqDegree" class="form-select" v-model="req.degree">
                <option v-for="d in options('Degrees', req.degree)" :key="d.id" :value="d.id">{{ d.value }}</option>
              </select>
            </div>
            <div class="col-md-2">
              <label for="reqDept" class="form-label">Department</label>
              <select id="reqDept" class="form-select" v-model="req.dept">
                <option v-for="d in options('Departments', req.dept)" :key="d.id" :value="d.id">{{ d.value }}</option>
              </select>
            </div>
            <div class="col-md-2">
              <label for="reqFrom" class="form-label">From batch</label>
              <input id="reqFrom" type="text" class="form-control" maxlength="4" v-model.trim="req.from_year"
                placeholder="blank: any" />
            </div>
            <div class="col-md-2">
              <label for="reqUntil" class="form-label">Until batch</label>
              <input id="reqUntil" type="text" class="form-control" maxlength="4" v-model.trim="req.until_year"
                placeholder="blank: any" />
            </div>
          </div>
          <div class="row mb-3">
            <div class="col-md-3">
              <label for="reqCode" class="form-label">Code</label>
              <input id="reqCode" type="text" class="form-control" maxlength="30" v-model.trim="req.code"
                title="Students held to this set by name it with this code" />
            </div>
            <div class="col-md-3">
              <label for="reqTotal" class="form-label">Minimum total credits</label>
              <input id="reqTotal" type="number" step="0.01" min="0" class="form-control" v-model="req.min_total_credits" />
            </div>
            <div class="col-md-3">
              <label for="reqAudit" class="form-label">Minimum audit credits</label>
              <input id="reqAudit" type="number" step="0.01" min="0" class="form-control" v-model="req.min_audit_credits" />
            </div>
          </div>

          <div class="row hdr-row mb-2 border-info border-bottom">
            <div class="col-md-4">Course type</div>
            <div class="col-md-2">Minimum credits</div>
            <div class="col-md-1"></div>
          </div>
          <div class="row row-striped mb-1" v-for="(c, i) in req.categories" :key="i">
            <div class="col-md-4">
              <select class="form-select form-select-sm" v-model="c.category">
                <option v-for="t in options('CourseTypes', c.category)" :key="t.id" :value="t.id">{{ t.value }} ({{ t.id }})</option>
              </select>
            </div>
            <div class="col-md-2">
              <input type="number" step="0.01" min="0" class="form-control form-control-sm" v-model="c.min_credits" />
            </div>
            <div class="col-md-1">
              <button type="button" class="btn btn-sm btn-outline-danger" title="Remove course type"
                @click="req.categories.splice(i, 1)">
                <i class="bi bi-trash"></i>
              </button>
            </div>
          </div>
          <button type="button" class="btn btn-outline-primary mt-2" @click="req.categories.push({ category: '', min_credits: '' })">
            Add course type
          </button>
          <p class="text-muted mt-3 mb-0">
            A course counts when its grade earns credit, once however often it was taken, under the course type its
            offering is categorised as for the student; a repeat in an offering not categorised for them keeps the type
            of an earlier attempt. A course without a type counts only in the total. Audit credits are those of audited
            courses whose grade earns credit. Two sets of the same program and department may not share a batch.
            Credits have at most 2 decimals. Each set needs its own code; a set that students are held to by its code
            cannot be deleted or moved to a program or department they are not of.
          </p>
        </template>
      </div>
    </div>
  </div>
</template>

<script>
export default {
  name: "DegreeRequirements",
  data: function () {
    return { reqs: [], cur: 0, loaded: false };
  },
  computed: {
    req() {
      return this.reqs[this.cur];
    },
  },
  mounted: function () {
    this.doHttp(true, "settings", null, this.apply, this.setStatusMessage);
  },
  methods: {
    // The items of a list, without its -Select- entry.
    items(list) {
      return (this.SD[list] || []).filter(e => e.id);
    },
    // The items of a list, with the current value marked hidden if it has been
    // hidden in Lists since, so that a stored set still shows it.
    options(list, current) {
      const items = this.items(list);
      return current && !items.some(e => e.id == current)
        ? [{ id: current, value: `${current} (hidden)` }, ...items] : items;
    },
    apply(body) {
      const value = body.find(s => s.key == "degree_requirements").value;
      this.reqs = JSON.parse(JSON.stringify(value));
      if (this.cur >= this.reqs.length) this.cur = 0;
      this.loaded = true;
    },
    addSet() {
      this.reqs.push({
        code: "", name: "New set", degree: "", dept: "ALL", from_year: "", until_year: "",
        min_total_credits: 0, min_audit_credits: 0, categories: [],
      });
      this.cur = this.reqs.length - 1;
    },
    copySet() {
      const c = JSON.parse(JSON.stringify(this.req));
      c.name = `${c.name} (copy)`;
      c.code = "";
      this.reqs.push(c);
      this.cur = this.reqs.length - 1;
    },
    removeSet() {
      if (!confirm(`Delete the requirement set "${this.req.name}"?`)) return;
      this.reqs.splice(this.cur, 1);
      this.cur = Math.max(0, Math.min(this.cur, this.reqs.length - 1));
    },
    // The first problem the backend would reject for its shape
    // (settings._degree_requirements_valid); "" if none. The codes and batch
    // overlaps are checked when saving.
    problem(value) {
      const credits = n => Number.isFinite(n) && n >= 0 && Math.round(n * 100) / 100 === n;
      const codes = new Set();
      for (const r of value) {
        const at = `Set ${r.name.trim() || "(unnamed)"}`;
        if (!r.name.trim()) return "Every set needs a name.";
        if (!r.code) return `${at}: enter a code.`;
        if (codes.has(r.code)) return `${at}: code ${r.code} is used by another set.`;
        codes.add(r.code);
        if (!r.degree || !r.dept) return `${at}: choose a program and a department.`;
        for (const y of [r.from_year, r.until_year]) {
          if (y !== null && !/^\d{4}$/.test(y)) return `${at}: a batch is a 4-digit year.`;
        }
        if (!credits(r.min_total_credits) || !credits(r.min_audit_credits)) return `${at}: credits must be 0 or more, with at most 2 decimals.`;
        const seen = new Set();
        for (const c of r.categories) {
          if (!c.category) return `${at}: choose each course type.`;
          if (seen.has(c.category)) return `${at}: course type ${c.category} is listed twice.`;
          seen.add(c.category);
          if (!credits(c.min_credits)) return `${at}, ${c.category}: credits must be 0 or more, with at most 2 decimals.`;
        }
      }
      return "";
    },
    async save() {
      const num = v => v === "" || v === null ? NaN : Number(v);
      const value = this.reqs.map(r => ({
        ...r,
        from_year: r.from_year || null,
        until_year: r.until_year || null,
        min_total_credits: num(r.min_total_credits),
        min_audit_credits: num(r.min_audit_credits),
        categories: r.categories.map(c => ({ ...c, min_credits: num(c.min_credits) })),
      }));
      const problem = this.problem(value);
      if (problem) return this.setStatusMessage(problem);
      await this.doHttp(false, "setting_save", { key: "degree_requirements", value }, (body) => {
        this.apply(body);
        this.setStatusMessage("Saved the degree requirements.");
      }, this.setStatusMessage);
    },
  },
};
</script>
