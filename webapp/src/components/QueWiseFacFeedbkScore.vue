<!--
Component for Creating  Question wise faculty scores.
-->
<template>
  <div class="container-fluid">
      <span class="sec-hdr">  Question Wise Faculty Feedback Scores: </span>
    <div class="row mb-2">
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
        <div>
          <acad-session v-bind:acad_session="form.acad_session"
                label="Academic Session"
                v-on:update:acad_session='form.acad_session=$event'/>
        </div>
      </div>
            <div class="col">
        <button class="btn btn-outline-success me-2 mt-3"
          @click="search" type="submit">
          <i class="bi bi-search"></i>
        </button>
        <button class="btn btn-outline-danger me-2 mt-3" @click="reset" type="reset">
          <i class="bi bi-eraser"></i>
        </button>                
      </div>         
        </div>
    <div class="card">
            <div class="card-header">
                <div class="row hdr-row">
                <div class="col-md-1">S#</div>
                <div class="col-md-1">Instructor Name</div>
                <div class="col-md-1">Acad Session</div>    
                <div class="col-md-1">Course Code</div>
                <div class="col-md-2">Department Name</div>
                <div class="col-md-2">Question</div>
                <div class="col-md-1">Faculty Score</div>
                <div class="col-md-1">Scored answers</div>
                <div class="col-md-1">Not scored</div>
                 <div class="col-md-1" v-if="hasPermission('feedback.reports')">
                     <a class="btn btn-outline-success" :href="`download_quewise_facfeedbk_score/${form.form_type}/${form.acad_session}`">Download CSV</a>
                </div>
                </div>
            </div>
        <div class="card-body">
            <p v-if="quewisefacscore.length == 0">Nothing to show yet!</p>
            <div class="row row-striped" v-for="(s, i) in quewisefacscore" :key="s.id">
            <div class="col-md-1">{{ i + 1 }}</div>
            <div class="col-md-1">{{s.first_name}} {{s.last_name}}</div>
            <div class="col-md-1">{{s.acad_session}}</div>
            <div class="col-md-1">{{s.course_code}}</div>  
            <div class="col-md-2">{{labelFor(SD.Departments, s.dept_name)}}</div>
            <div class="col-md-2">{{s.question}}</div>
            <div class="col-md-1">{{s.q_score ?? "-"}}</div>
            <div class="col-md-1">{{s.scored}}</div>
            <div class="col-md-1">{{s.not_scored}}</div>
           
            </div>
        </div>
    </div>
      </div> 
</template>

<script>
import AcadSession from "./AcadSession.vue";
export default {
  name: "QueWiseFacFeedbkScore",
  components: {
    "AcadSession": AcadSession
  },
  data: function () {
    return {
      form: {
            form_type: "" ,
            acad_session: "",
            },
          quewisefacscore:[],        
    };
  },
  methods: {    
       search() {
            let vm = this;
            console.log("Searching Course wise Faculty Score");
            vm.$http
                .post("queswise.facscore", vm.form)
                .then(function(res) {
                if (res.data.status == "OK") {
                    vm.quewisefacscore = res.data.body.data;
                    if(vm.$router.currentRoute.name=='queswise.facscore') {
                    let dd = {quewisefacscore: vm.quewisefacscore, form: vm.form};
                    sessionStorage.GenerateCourseEnrolments = JSON.stringify(dd);
                    }
                    vm.setStatusMessage("Found "+vm.quewisefacscore.length+" records");
                } else {
                    vm.setStatusMessage(res.data.body);
                }
                })
                .catch(function(error) {
                console.log(error);
                vm.setStatusMessage("Error occurred when contacting the server.");
                });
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
    reset() {
      this.form = { 
            form_type: "",
            acad_session: ""
         };
        this.quewisefacscore = [];
    },
  },
};
</script>

