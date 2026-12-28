<!--
Component for Creating Feedback Form.
-->
<template>
  <div>
    <div class="card">
      <div class="card-header">
        <div class="row align-items-center">
          <div class="col-md-4"><h4>Form definition</h4></div>
          <div class="col">
            <label>Load existing form</label>
            <select
              class="form-select"
              v-model.trim="selectedForm"
            >
              <option v-for="n in feedback_forms" v-bind:value="n" :key="n.id">
                {{ n.form_name }}
              </option>
            </select>
          </div>
          <div class="col-auto">
            <button
              class="btn btn-outline-primary mt-4"
              @click="load"
              type="button"
            >
              Load
            </button>
          </div>
        </div>
      </div>
      <div class="card-body">
        <div class="row align-items-center pb-2">
          <div class="col">
            <label for="frm_nm">Form Name</label>
            <input
              id="frm_nm"
              type="text"
              class="form-control"
              minlength="5"
              v-model.trim="form.form_name"
            />
          </div>
          <div class="col">
            <label for="frm_typ">Form Type</label>
            <select class="form-select" id="frm_typ" 
            v-model.trim="form.form_type">
              <option
                v-for="cs in SD.FormTypes"
                v-bind:value="cs.id"
                :key="cs.id"
              >{{ cs.value }}</option>
            </select>
          </div>
          <div class="col">
            <label for="isActiv">Active</label>
            <input
              id="isActiv"
              type="checkbox"
              class="form-check-input"
              v-model.trim="form.is_active"
            />
          </div>
          <div class="col-md-4">
            <div class="mt-4 float-end">
              <button
                class="btn btn-outline-success me-2"
                type="button"
                @click="save"
              >
                Save
                <i class="bi bi-save"></i>
              </button>
              <button
                class="btn btn-outline-danger"
                type="button"
                @click="clear"
              >
                Clear
                <i class="bi bi-eraser"></i>
              </button>
            </div>
          </div>
        </div>
        <div class="card mb-2">
          <div class="card-body">
            <div class="row border-bottom border-info pb-1 align-items-center">
              <div class="col-md-2"><h4>Rating scale</h4></div>
              <div class="col">
                The answers to the rated questions, in the order shown to students.
                Leave the points blank for an answer that is not scored, such as
                "Not applicable": it is counted but left out of the score.
              </div>
              <div class="col-md-3">
                <select class="form-select" v-model="preset" @change="applyPreset">
                  <option value="">Start from a ready-made scale…</option>
                  <option v-for="p in scalePresets" :value="p.name" :key="p.name">{{ p.name }}</option>
                </select>
              </div>
              <div class="col-auto">
                <button class="btn btn-outline-primary" @click="addLevel" type="button">
                  Add level
                </button>
              </div>
            </div>
            <div class="row hdr-row">
              <div class="col-md-6">Answer</div>
              <div class="col-md-2">Points</div>
              <div class="col-md-1"></div>
            </div>
            <p v-if="form.rating_levels.length == 0">No rating scale yet.</p>
            <div class="row mt-1" v-for="(lv, i) in form.rating_levels" :key="'lv' + i">
              <div class="col-md-6">
                <input type="text" class="form-control" v-model.trim="lv.label"/>
              </div>
              <div class="col-md-2">
                <input type="number" step="any" class="form-control" v-model="lv.points"
                  placeholder="Not scored"/>
              </div>
              <div class="col-md-1">
                <button class="btn btn-outline-danger" @click="form.rating_levels.splice(i, 1)"
                  type="button">
                  <i class="bi bi-trash"></i>
                </button>
              </div>
            </div>
          </div>
        </div>
        <div class="card">
          <div class="card-body">
            <div class="row border-bottom border-info pb-1">
              <div class="col-md-2"><h4>Questions</h4></div>
              <div class="col">
                <button
                  class="btn btn-outline-primary float-end"
                  @click="addItem"
                  type="button"
                >
                  Add Question
                </button>
              </div>
            </div>
            <div class="row hdr-row">
              <div class="col-md-1">S#</div>
              <div class="col">Question</div>
              <div class="col-md-1">Optional?</div>
              <div class="col-md-1">Rated?</div>
              <div class="col-md-1">Is text?</div>
              <div class="col-md-1">Multiple answer?</div>
              <div class="col">Answer options (Comma-separated)</div>
              <div class="col-md-1"></div>
            </div>
            <p v-if="questions.length == 0">Nothing to show yet!</p>
            <div v-else class="row mt-2" v-for="(x, i) in questions" :key="x.id || 'new' + i">
              <div class="col-md-1">{{ i + 1 }}</div>
              <div class="col">
                <textarea
                  type="text"
                  class="form-control"
                  v-model.trim="x.question"
                  rows="2"
                ></textarea>
              </div>
              <div class="col-md-1">
                <input
                  class="form-check-input"
                  type="checkbox"
                  v-model="x.is_optional"
                />
              </div>
              <div class="col-md-1">
                <input
                  class="form-check-input"
                  type="checkbox"
                  v-model="x.is_rated"
                  @change="ratedChanged(x)"
                />
              </div>
              <template v-if="x.is_rated">
                <div class="col-md-2"></div>
                <div class="col text-muted">Answered on the rating scale</div>
              </template>
              <template v-else>
                <div class="col-md-1">
                  <input
                    class="form-check-input"
                    type="checkbox"
                    v-model="x.is_text"
                  />
                </div>
                <div class="col-md-1">
                  <input
                    class="form-check-input"
                    type="checkbox"
                    v-model="x.is_multianswer"
                  />
                </div>
                <div class="col">
                  <textarea
                    class="form-control"
                    v-model="x.ans_options"
                    rows="2"
                  ></textarea>
                </div>
              </template>
              <div class="col-md-1">
                <button
                  class="btn btn-outline-danger"
                  @click="removeItem(x)"
                  type="button"
                >
                  <i class="bi bi-trash"></i>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
/** Ready-made rating scales: they only fill the editable table. */
const SCALE_PRESETS = [
  { name: "5-point agreement", levels: [["Strongly agree", 5], ["Agree", 4],
    ["Neither agree nor disagree", 3], ["Disagree", 2], ["Strongly disagree", 1]] },
  { name: "4-point agreement (no neutral)", levels: [["Strongly agree", 4], ["Agree", 3],
    ["Disagree", 2], ["Strongly disagree", 1]] },
  { name: "5-point quality", levels: [["Excellent", 5], ["Very good", 4], ["Good", 3],
    ["Fair", 2], ["Poor", 1]] },
  { name: "1 to 10", levels: Array.from({ length: 10 }, (_, i) => [String(10 - i), 10 - i]) },
];

function emptyForm() {
  return { form_name: "", is_active: true, form_type: "", rating_levels: [],
    form_questions: [] };
}

export default {
  name: "CreateFeedbackForm",
  data: function () {
    return {
      form: emptyForm(),
      feedback_forms: [],
      selectedForm: {},
      scalePresets: SCALE_PRESETS,
      preset: "",
    };
  },
  computed: {
    /** The questions shown: those removed but not yet saved are hidden. */
    questions() {
      return this.form.form_questions.filter(q => !q.is_deleted);
    },
  },
  async created() {
    await this.getForms();
  },
  methods: {
    addItem() {
      console.log("Adding question.");
      this.form.form_questions.push({ question: "", is_optional: false, is_rated: false,
        is_text: false, is_multianswer: false, ans_options: "" });
    },
    addLevel() {
      this.form.rating_levels.push({ label: "", points: "" });
    },
    applyPreset() {
      const p = SCALE_PRESETS.find(s => s.name == this.preset);
      this.preset = "";
      if (!p || (this.form.rating_levels.length > 0
          && !confirm("Replace the current rating scale?"))) {
        return;
      }
      this.form.rating_levels = p.levels.map(([label, points]) => ({ label, points }));
    },
    ratedChanged(x) {
      if (x.is_rated) {
        x.is_text = false;
        x.is_multianswer = false;
      }
    },
    removeItem(x) {
      console.log("Removing question.");
      if (!x.id) {
        this.form.form_questions.splice(this.form.form_questions.indexOf(x), 1);
      } else if (confirm("Remove this question when the form is saved? If students "
          + "have answered it, their answers stay in the reports.")) {
        x.is_deleted = true;
      }
    },
    /** Shows a form from the server in the editor. */
    showForm(form) {
      form.rating_levels = form.rating_levels || [];
      for (const q of form.form_questions) {
        // Stored as a list; edited as comma-separated text.
        q.ans_options = (q.ans_options || []).join(", ");
      }
      this.form = form;
    },
    getForms() {
      let vm = this;
      return vm.$http
        .get("get_feedback_forms")
        .then(function (res) {
          if (res.data.status == "OK") {
            vm.feedback_forms = res.data.body;
          } else {
            vm.setStatusMessage(res.data.body);
          }
        })
        .catch(function (error) {
          console.log(error);
          vm.setStatusMessage("Error occurred when contacting the server.");
        });
    },
    save() {
      let vm = this;
      console.log(vm.form);
      vm.$http
        .post("form_save", vm.form)
        .then(function (res) {
          if (res.data.status == "OK") {
            vm.setStatusMessage(res.data.body.message);
            // The saved form carries the new ids, so saving again updates it.
            vm.showForm(res.data.body.form);
            vm.getForms();
          } else {
            vm.setStatusMessage(res.data.body);
          }
        })
        .catch(function (error) {
          console.log(error);
          vm.setStatusMessage("Error occurred when contacting the server.");
        });
    },
    load() {
      let vm = this;
      vm.$http
        .get("load_feedback_form/" + vm.selectedForm.id)
        .then(function (res) {
          if (res.data.status == "OK") {
            vm.showForm(res.data.body);
          } else {
            vm.setStatusMessage(res.data.body);
          }
        })
        .catch(function (error) {
          console.log(error);
          vm.setStatusMessage("Error occurred when contacting the server.");
        });
    },
    clear() {
      this.form = emptyForm();
      this.selectedForm = {};
    },
  },
};
</script>
