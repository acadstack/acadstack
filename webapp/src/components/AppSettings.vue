<!--
Application settings: one field per scalar setting, one address per line for
broadcast_emails, and hours separated by commas for summary_hours. The other settings whose value is a list or object are
edited on the Lists screen, grading_schemes on the Grading Scheme screen, and
degree_requirements on the Degree Requirements screen.
-->
<template>
  <div class="container-fluid">
    <div class="card">
      <div class="card-header">Settings</div>
      <div class="card-body">
        <div class="row mb-3" v-for="s in scalars" :key="s.key">
          <div class="col-md-3"><b>{{ s.key }}</b></div>
          <div class="col-md-3">
            <div v-if="typeof s.default == 'boolean'" class="form-check form-switch">
              <input class="form-check-input" type="checkbox" v-model="s.value" />
            </div>
            <textarea v-else-if="s.key == 'broadcast_emails'" rows="3" class="form-control" v-model="s.value" />
            <input v-else-if="typeof s.default == 'string' || s.key == 'summary_hours'" type="text" class="form-control" v-model.trim="s.value" />
            <input v-else type="number" step="any" class="form-control" v-model.number="s.value" />
          </div>
          <div class="col-md-1">
            <button type="button" class="btn btn-sm btn-outline-success" title="Save" @click="save(s)">
              <i class="bi bi-save"></i>
            </button>
          </div>
          <div class="col">
            <small class="text-muted">{{ s.description }} (Default: {{ s.default }})</small>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
const items = (text, separator) => text.split(separator).map(a => a.trim()).filter(a => a);

// The settings with a list value that are edited here, as text
const LISTS = {
  broadcast_emails: { joiner: "\n", parse: (text) => items(text, "\n") },
  summary_hours: { joiner: ", ", parse: (text) => items(text, ",").map(Number) },
};

export default {
  name: "AppSettings",
  data: function () {
    return { scalars: [] };
  },
  mounted: function () {
    this.load();
  },
  methods: {
    show(body) {
      this.scalars = body.filter(s => typeof s.default != "object" || s.key in LISTS)
        .map(s => s.key in LISTS ? { ...s, value: s.value.join(LISTS[s.key].joiner) } : s);
    },
    load() {
      return this.doHttp(true, "settings", null, this.show, this.setStatusMessage);
    },
    async save(s) {
      const value = s.key in LISTS ? LISTS[s.key].parse(s.value) : s.value;
      await this.doHttp(false, "setting_save", { key: s.key, value }, (body) => {
        this.show(body);
        this.setStatusMessage(`Saved ${s.key}.`);
      }, this.setStatusMessage);
    },
  },
};
</script>
