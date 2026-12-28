<!--
Component for PhD progress report: a new report (route ppr.new) or an
existing one (route ppr.edit). What the user may do to an existing report
comes from the server (can_edit, can_delete, actions).

@author Balwinder Sodhi

-->
<template>
  <div class="container-fluid">
    <div class="card" v-if="loaded">
      <div class="card-header d-flex justify-content-between align-items-center">
        <span>
          <a href="#/ppr.find" class="me-2">&larr; Progress Reports</a>
          <span class="fw-bold">{{ isNew ? "New progress report" : "Progress report" }}</span>
        </span>
        <span>
          <template v-if="isNew">
            <button type="button" class="btn btn-outline-primary me-2"
              @click="save('DRA')">Save as Draft</button>
            <button type="button" class="btn btn-primary"
              @click="save('SUB')">Submit to DC Chair</button>
          </template>
          <template v-else>
            <button v-if="ppr.can_delete" type="button" class="btn btn-outline-danger me-2"
              @click="remove">Delete</button>
            <button v-if="ppr.can_edit" type="button" class="btn btn-outline-primary me-2"
              @click="save(ppr.status)">Save</button>
            <div class="dropdown d-inline-block" v-if="ppr.actions.length">
              <button
                type="button"
                class="btn btn-primary dropdown-toggle"
                data-bs-toggle="dropdown"
                aria-expanded="false"
              >
                Action
              </button>
              <div class="dropdown-menu">
                <a
                  class="dropdown-item"
                  href="#"
                  @click.prevent="save(st)"
                  v-for="st in ppr.actions"
                  :key="st"
                  >{{ actionLabels[st] }}</a
                >
              </div>
            </div>
          </template>
        </span>
      </div>
      <div class="card-body">
        <div class="row mb-2">
          <div class="col-md-4">
            <label for="studt">Student:</label>
            <my-dc-students v-if="isNew" v-on:student-selected="ppr.student=$event"/>
            <span v-else id="studt" class="form-control">
              {{ ppr.student_name }} ({{ ppr.student_org_id }})</span>
          </div>
          <div class="col-md-3">
            <acad-session v-if="isNew" :acad_session="ppr.acad_session"
                  label="Academic Session"
                  v-on:update:acad_session="ppr.acad_session = $event"/>
            <template v-else>
              <label for="sess">Academic Session:</label>
              <span id="sess" class="form-control">{{ ppr.acad_session }}</span>
            </template>
          </div>
          <div class="col-md-3">
            <label for="status">Status:</label>
            <span id="status" class="form-control">
              {{ isNew ? "New" : labelFor(SD.PPRStatuses, ppr.status) }}</span>
          </div>
          <div class="col-md-2">
            <div class="form-check form-check-inline mt-4">
              <input class="form-check-input" type="checkbox"
              v-model="ppr.is_satisfactory" :disabled="readOnly" id="ccb">
              <label class="form-check-label" for="ccb">Satisfactory</label>
            </div>
          </div>
        </div>
        <div class="row mb-2" v-if="!isNew">
          <div class="col-md-12">
            <b>Written by:</b> {{ ppr.member }}
          </div>
        </div>
        <div class="row mb-2">
          <div class="col-md-12">
            <label for="rem">Remarks:</label>
            <textarea
              id="rem" :disabled="readOnly"
              class="form-control"
              v-model="ppr.note"
            />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import AcadSession from "./AcadSession.vue";
import MyDcStudents from "./MyDcStudents.vue";
export default {
  name: "PhdProgressReport",
  components: {
    AcadSession: AcadSession,
    MyDcStudents: MyDcStudents
  },
  data: function () {
    return {
      loaded: false,
      ppr: { student: 0, acad_session: "", is_satisfactory: false, note: "",
             can_edit: true, actions: [] },
      /** The label of the action that moves a report to each status. */
      actionLabels: {
        DRA: "Back to Draft",
        SUB: "Submit to DC Chair",
        RET: "Return to DC Member",
        APP: "Approve as DC Chair",
      },
    };
  },
  computed: {
    isNew() {
      return this.$route.name === "ppr.new";
    },
    readOnly() {
      return !this.isNew && !this.ppr.can_edit;
    },
  },
  async created() {
    if (this.isNew) {
      // MyDcStudents follows the shared viewOnly flag
      this.viewOnly = false;
      this.loaded = true;
    } else {
      await this.load();
    }
  },
  methods: {
    async load() {
      let vm = this;
      await vm.doHttp(true, `ppr_get/${vm.$route.params.ppr_id}`, null,
        (body)=>{
          vm.ppr = body;
          vm.loaded = true;
        }, vm.setStatusMessage);
    },
    /** Saves the report and moves it to the given status. */
    async save(status) {
      let vm = this;
      if (vm.isNew && !(vm.ppr.student > 0 && vm.ppr.acad_session)) {
        vm.setStatusMessage("Please select the student and the academic session.");
        return;
      }
      const what = vm.isNew || status === vm.ppr.status ? "Save" : vm.actionLabels[status];
      if (!confirm(`${what}: confirm?`)) return;
      if (vm.isNew) {
        const { student, acad_session, is_satisfactory, note } = vm.ppr;
        await vm.doHttp(false, "ppr_create",
          { student, acad_session, is_satisfactory, note, status },
          (body)=>{
            vm.setSuccessMessage("Progress report saved successfully!");
            vm.$router.replace({ name: "ppr.edit", params: { ppr_id: body.id } });
          }, vm.setStatusMessage);
      } else {
        const { is_satisfactory, note, txn_no } = vm.ppr;
        await vm.doHttp(false, `ppr_update/${vm.ppr.id}`,
          { is_satisfactory, note, txn_no, status },
          (body)=>{
            vm.ppr = body;
            vm.setSuccessMessage("Progress report saved successfully!");
          }, vm.setStatusMessage);
      }
    },
    async remove() {
      let vm = this;
      if (!confirm("Delete this draft report?")) return;
      await vm.doHttp(false, `ppr_delete/${vm.ppr.id}`, null,
        ()=>{
          vm.setSuccessMessage("Progress report deleted.");
          vm.$router.push({ name: "ppr.find" });
        }, vm.setStatusMessage);
    },
  },
};
</script>
