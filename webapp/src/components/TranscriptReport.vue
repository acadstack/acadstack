<!--
Downloads the transcript of a student, for the academic section.
-->
<template>
  <div class="container-fluid">
    <span class="sec-hdr">Transcript</span>
    <div class="row mb-2">
      <div class="col-md-3">
        <label for="entry_no" class="form-label mt-2">Roll number</label>
        <input id="entry_no" class="form-control" type="text" v-model.trim="entryNo" />
      </div>
      <div class="col-md-3">
        <label for="enrol_type" class="form-label mt-2">Enrolment type</label>
        <select class="form-select" id="enrol_type" v-model="enrolType">
          <option v-for="cs in SD.EnrolTypes" :value="cs.id" :key="cs.id">{{ cs.value }}</option>
        </select>
      </div>
      <div class="col-md-3">
        <a class="btn btn-outline-success me-2 mt-5" :class="{disabled: !entryNo || !enrolType}"
          :href="`download_transcript/${encodeURIComponent(entryNo)}/${enrolType}`">
          <i class="bi bi-filetype-pdf"></i> Download transcript</a>
        <button class="btn btn-outline-danger mt-5" @click="reset" type="reset">
          <i class="bi bi-eraser"></i>
        </button>
      </div>
    </div>
  </div>
</template>

<script>
export default {
  name: "TranscriptReport",
  data: function () {
    return {entryNo: "", enrolType: "C"};
  },
  methods: {
    reset() {
      this.entryNo = "";
      this.enrolType = "C";
    }
  }
};
</script>
