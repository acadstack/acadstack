<!--
Component for Doctoral committee: a new DC (route dc.new) or an existing one
(route dc.edit). What the user may do to an existing DC comes from the server
(can_edit, actions).

@author Balwinder Sodhi

-->
<template>
  <div class="container-fluid">
    <div class="card" v-if="loaded">
      <div class="card-header">
        <div class="row mb-2 align-items-center">
          <div class="col-md-3">
            <a href="#/dc.find" class="me-2">&larr; Doctoral Committees</a>
            <span class="fw-bold">{{ isNew ? "New DC for student:" : "DC of student:" }}</span>
          </div>
          <div class="col">
            <PersonLookupField v-if="isNew" personRole="STU"
                v-on:personSelected="onStudentSelect"
                placeholder="Lookup by Roll No."/>
            <span v-else class="form-control">
              {{ doc_comm.student.first_name }} {{ doc_comm.student.last_name }}
              ({{ doc_comm.student.org_id }})
            </span>
          </div>
          <div class="col-md-4 text-end">
            <template v-if="isNew">
              <button type="button" class="btn btn-outline-primary me-2"
                @click="save('DRA')">Save as Draft</button>
              <button type="button" class="btn btn-primary"
                @click="save('SUB')">Submit to HoD</button>
            </template>
            <template v-else>
              <button v-if="doc_comm.can_edit" type="button"
                class="btn btn-outline-primary me-2"
                @click="save(doc_comm.status)">Save</button>
              <div class="dropdown d-inline-block" v-if="doc_comm.actions.length">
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
                    v-for="st in doc_comm.actions"
                    :key="st"
                    >{{ actionLabels[st] }}</a
                  >
                </div>
              </div>
            </template>
          </div>
        </div>
      </div>
      <div class="card-body">
        <div class="row mb-2">
          <div class="col-md-2">
            <label for="fromDt">From:</label>
            <input
              id="fromDt" :disabled="readOnly"
              class="form-control"
              type="date"
              v-model="doc_comm.effective_from"
            />
          </div>
          <div class="col-md-2">
            <label for="toDt">To:</label>
            <input
              id="toDt" :disabled="readOnly"
              class="form-control"
              type="date"
              v-model="doc_comm.effective_to"
            />
          </div>
          <div class="col-md-3">
            <label for="status">Status:</label>
            <span class="form-control">{{ isNew ? "New" : labelFor(SD.DcStatuses, doc_comm.status) }}</span>
          </div>
          <div class="col-md-5">
            <label for="rem">Remarks:</label>
            <textarea
              id="rem" :disabled="readOnly"
              class="form-control"
              v-model="doc_comm.remarks"
            />
          </div>
        </div>
        <div class="mt-2 mb-2">
          <span class="fw-bolder me-2">DC Members</span>
          <span class="float-end" v-if="!readOnly">
            <button
                type="button"
                @click="addMember(false)"
                class="btn btn-sm btn-outline-primary me-2"
              >
              Add Member
            </button>
            <button
                type="button"
                @click="addMember(true)"
                class="btn btn-sm btn-outline-primary"
              >
              Add External Member
            </button>
          </span>
        </div>
        <div class="row bg-secondary fw-bold mb-2">
          <div class="col-md-3">Role</div>
          <div class="col-md-4">Name</div>
          <div class="col-md-3">Expertise area</div>
          <div class="col-md-2">Delete</div>
        </div>
        <p v-if="doc_comm.members.length == 0">No DC members added yet!</p>
        <div class="row mb-2" v-for="(r, idx) in doc_comm.members" :key="r.id">
          <div class="col-md-3">
            <select
              class="form-select"
              v-model.trim="r.role"
              :disabled="readOnly"
              @change="checkDuplicateMember"
            >
              <option v-for="cs in SD.DcRoles" v-bind:value="cs.id" :key="cs.id">
                {{ cs.value }}
              </option>
            </select>
          </div>
          <div class="col-md-4">
            <PersonLookupField personRole="FAC" :person="r"
              v-on:personSelected="onMemberSelect($event, r.id)"
              :disabled="readOnly" :isView="r.id > 0"
              v-if="!r.is_external" placeholder="Lookup by name"/>
            <div class="input-group" v-else>
              <span class="input-group-text">Name and contact</span>
              <input type="text" aria-label="Name" class="form-control"
                v-model="r.ext_name" placeholder="Name" :disabled="readOnly">
              <input type="text" aria-label="Contact" class="form-control"
                v-model="r.ext_contact" placeholder="Contact info" :disabled="readOnly">
            </div>
          </div>
          <div class="col-md-3">
            <input
              :disabled="readOnly"
              type="text"
              class="form-control"
              v-model="r.expertise"
            />
          </div>
          <div class="col-md-2">
            <!-- A saved member is marked deleted on save; an unsaved row just goes -->
            <input
              v-if="r.id > 0"
              :disabled="readOnly"
              type="checkbox"
              class="form-check-input"
              v-model="r.is_deleted"
            />
            <button v-else type="button" class="btn btn-sm btn-outline-danger"
              @click="doc_comm.members.splice(idx, 1)">Remove</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import PersonLookupField from "./PersonLookupField.vue";

export default {
  name: "DcDetails",
  components: {
    PersonLookupField: PersonLookupField
  },
  data: function () {
    return {
      loaded: false,
      doc_comm: this.initDc(),
      // Ids of members not saved yet: 0, -1, -2, ... (the server saves id < 1 as new)
      nextTempId: 0,
      /** The label of the action that moves a DC to each status. */
      actionLabels: {
        DRA: "Save as Draft",
        SUB: "Submit to HoD",
        FTD: "Forward to Dean",
        RTS: "Return to Supervisor",
        RTH: "Return to HoD",
        APP: "Approve",
        DEL: "Delete",
      },
    };
  },
  computed: {
    isNew() {
      return this.$route.name === "dc.new";
    },
    readOnly() {
      return !this.isNew && !this.doc_comm.can_edit;
    },
  },
  async created() {
    if (this.isNew) {
      this.loaded = true;
    } else {
      await this.load();
    }
  },
  methods: {
    initDc() {
      return {
        student: {},
        members: [],
        status: "DRA",
        effective_from: "",
        effective_to: "",
        remarks: "",
        can_edit: true,
        actions: [],
      };
    },
    /** Warns when one person is on the DC twice. */
    checkDuplicateMember() {
      const seen = new Set();
      for (const m of this.doc_comm.members) {
        if (m.is_deleted) continue;
        const who = m.is_external ? `ext:${m.ext_name}` : m.user_id;
        if (who == undefined || who === "ext:" || who === "ext:undefined") continue;
        if (seen.has(who)) {
          this.setStatusMessage("Cannot have same DC member in two roles!");
          return false;
        }
        seen.add(who);
      }
      return true;
    },
    onMemberSelect(c, id) {
      let m = this.doc_comm.members.find((el) => el.id == id);
      if (m != undefined) {
        Object.assign(m, c);
        m.id = id;
        this.checkDuplicateMember();
      } else {
        console.error("Member not found!")
      }
    },
    onStudentSelect(c) {
      this.doc_comm.student = c;
    },
    async load() {
      let vm = this;
      await vm.doHttp(true, `dc_view/${vm.$route.params.dc_id}`, null,
        (b)=>{
          vm.doc_comm = b;
          vm.loaded = true;
        }, vm.setStatusMessage);
    },
    /** Saves the DC and moves it to the given status. */
    async save(status) {
      let vm = this;
      if (vm.isNew && !vm.doc_comm.student.user_id) {
        vm.setStatusMessage("Please select the student.");
        return;
      }
      if (!vm.checkDuplicateMember()) return;
      const prompt = status === "DEL" ? "Delete this DC?"
        : `${vm.isNew || status === vm.doc_comm.status ? "Save" : vm.actionLabels[status]}: confirm?`;
      if (!confirm(prompt)) return;
      const payload = { ...vm.doc_comm, status };
      if (vm.isNew) {
        await vm.doHttp(false, "dc_create", payload,
          (b)=>{
            vm.setSuccessMessage("DC saved successfully!");
            vm.$router.replace({ name: "dc.edit", params: { dc_id: b.id } });
          }, vm.setStatusMessage);
      } else {
        await vm.doHttp(false, `dc_update/${vm.doc_comm.id}`, payload,
          (b)=>{
            vm.doc_comm = b;
            vm.setSuccessMessage("DC saved successfully!");
          }, vm.setStatusMessage);
      }
    },
    addMember(isExternal) {
      this.doc_comm.members.push({ id: this.nextTempId--, role: "",
        is_external: isExternal });
    },
  },
};
</script>
