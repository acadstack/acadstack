<!--
Component for the list of PhD progress reports on a student. DC members pick
one of their DC students, the academic section looks up any student, and a
student sees the reports on themself.

@author Balwinder Sodhi

-->
<template>
  <div class="container-fluid">
    <div class="row border-bottom border-info pb-2 align-items-center">
      <div class="col-md-3">
        <span class="h4">Progress Reports</span>
      </div>
      <div class="col-md-5">
        <div v-if="hasPermission('ppr.view:any')" class="input-group">
          <span class="input-group-text">For student:</span>
          <PersonLookupField personRole="STU" v-on:personSelected="onStudentSelect($event.user_id)"
            placeholder="Lookup by Roll No."/>
        </div>
        <my-dc-students v-else-if="hasPermission('ppr.edit')"
          v-on:student-selected="onStudentSelect" label="For student:" />
      </div>
      <div class="col-md-4 text-end">
        <select class="form-select d-inline-block w-auto me-2" v-model="fltSession"
          aria-label="Academic session">
          <option value="">All sessions</option>
          <option v-for="s in sessions" :key="s" :value="s">{{ s }}</option>
        </select>
        <select class="form-select d-inline-block w-auto me-2" v-model="fltStatus"
          aria-label="Status">
          <option value="">All statuses</option>
          <option v-for="s in SD.PPRStatuses" :key="s.id" :value="s.id">{{ s.value }}</option>
        </select>
        <button v-if="hasPermission('ppr.edit:own')" type="button" class="btn btn-primary"
          @click="$router.push({ name: 'ppr.new' })">New Report</button>
      </div>
    </div>
    <div class="mt-2">
      <div class="card mb-2" v-for="(r, idx) in shown" :key="r.id">
        <div class="card-header">
          <span class="me-2"><b>{{idx+1}}. </b></span>
          <span class="me-2"><b>DC member:</b> {{r.member}}</span>
          <span class="me-2"><b>Status: </b> {{labelFor(SD.PPRStatuses, r.status)}} <b>As on</b> {{r.upd_ts}}</span>
          <span class="me-2"><b>Academic session: </b> {{r.acad_session}}</span>
          <span :class="{'badge bg-danger': !r.is_satisfactory, 'badge bg-success': r.is_satisfactory}">{{r.is_satisfactory ? "Satisfactory" : "Unsatisfactory"}}</span>
          <a class="btn btn-sm btn-outline-primary ms-2" :href="'#/ppr/' + r.id">Open</a>
        </div>
        <div class="card-body">
          <p class="card-text">{{r.note}}</p>
        </div>
      </div>
      <p class="text-center mt-2" v-if="shown.length == 0" >Nothing to show yet!</p>
    </div>
  </div>
</template>

<script>
import MyDcStudents from "./MyDcStudents.vue";
import PersonLookupField from "./PersonLookupField.vue";
export default {
  name: "MyPhdProgressReports",
  components: {
    MyDcStudents: MyDcStudents,
    PersonLookupField: PersonLookupField
  },
  data: function () {
    return {
      reports: [],
      fltSession: "",
      fltStatus: "",
    };
  },
  computed: {
    sessions() {
      return [...new Set(this.reports.map((r) => r.acad_session))].sort();
    },
    shown() {
      return this.reports.filter((r) =>
        (!this.fltSession || r.acad_session === this.fltSession) &&
        (!this.fltStatus || r.status === this.fltStatus));
    },
  },
  async mounted() {
    // MyDcStudents follows the shared viewOnly flag
    this.viewOnly = false;
    if (this.isStudent) {
      await this.loadStudentReports(this.currentUser.id)
    }
  },
  methods: {
    async onStudentSelect(c) {
      if (c != undefined && c > 0) {
        await this.loadStudentReports(c)
      }
    },
    async loadStudentReports(stdId) {
      let vm = this;
      await vm.doHttp(true, `student_pprs/${stdId}`, null,
          (body)=>{vm.reports = body;}, vm.setStatusMessage);
    }
  },
};
</script>
