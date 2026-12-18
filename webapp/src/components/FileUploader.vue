<template>
  <div>
    <form @submit.prevent="save">
      <div class="input-group">
        <input id="uploadFile" class="form-control" type="file" @change="handleFile" />
        <div v-if="destination">
          <button class="btn btn-outline-primary me-1" type="submit">{{save_label}}</button>
          <button class="btn btn-outline-danger" @click="reset" type="reset">Clear</button>
        </div>
      </div>
    </form>
  </div>
</template>

<script>
export default {
  name: "FileUploader",
  /**
   * 'destination' is the URL of remote service to which to POST.
   * 'upload_form_data' is an object whose enties will be POSTed.
   * 'file_key' is the form field name under which the file will
   * be stored in the form.
   * 'save_button_label' if supplied will be used as the label for
   * save button. Default label will be "Upload".
   * 'max_file_size_mb' is the max. file size allowed (in MB);
   * none if not supplied.
   * 'prepare_file', if supplied, is an async function that turns the
   * selected file into the Blob to upload (e.g. a smaller image). The size
   * limit applies to that Blob.
   */
  props: ["destination", "upload_form_data", "file_key", 
    "save_button_label", "max_file_size_mb", "prepare_file"],
  emits: ["fu-file-uploaded", "fu-file-upload-error",
    "fu-file-reset", "fu-file-selected"],
  data: function() {
    // selection counts the files picked, so that a file still being
    // prepared when another is picked is dropped
    return { data_file: "", file_name: "", save_label: "Upload", selection: 0,
             preparing: false };
  },
  async created() {
    if (this.save_button_label != undefined) {
      this.save_label = this.save_button_label;
    }
  },
  methods: {
    save() {
      let vm = this;
      if (!vm.destination) {
        console.debug("No upload destination specified. Ignoring save.");
        return;
      }
      if (vm.preparing) {
        vm.setStatusMessage("Please wait: the file is still being prepared.", 'error');
        return;
      }
      if (vm.data_file == "" || vm.file_name == "") {
        vm.setStatusMessage("Please select a file first.", 'error');
        return;
      }
      if (!confirm("Confirm save?")) {
        return;
      }
      /** Prepare the form payload to POST. */ 
      const payload = new FormData();
      if (vm.upload_form_data != undefined) {
        /** Add all entries as form properties. */
        for (const [key, value] of Object.entries(vm.upload_form_data)) {
          payload.set(key, value);
        }
      }
      payload.set(vm.file_key, vm.data_file, vm.file_name);

      console.log("Uploading file.");
      vm.$http
        .post(vm.destination, payload, {
          headers: {
            "Content-Type": "multipart/form-data"
          }
        })
        .then(function(res) {
          if (res.data.status == "OK") {
            vm.$emit("fu-file-uploaded", res.data.body);
          } else {
            vm.data_file = ""
            vm.file_name = ""
            vm.setStatusMessage(res.data.body, 'error');
            vm.$emit("fu-file-upload-error", res.data.body);
          }
        })
        .catch(function(error) {
          console.log(error);
          const msg = vm.httpErrorMessage(error);
          vm.setStatusMessage(msg, 'error');
          vm.$emit("fu-file-upload-error", msg);
        });
    },
    reset() {
      this.selection++;
      this.preparing = false;
      this.data_file = ""
      this.file_name = ""
      this.$emit("fu-file-reset");
      console.log("Clearing upload.");
    },
    async handleFile(e) {
      let files = e.target.files || e.dataTransfer.files;
      let errMsg = undefined;
      let file = files[0];
      const selection = ++this.selection;
      // Until the new file is ready, the earlier one must not be uploaded
      this.data_file = "";
      this.file_name = "";
      this.preparing = false;
      if (file && this.prepare_file) {
        this.preparing = true;
        try {
          file = await this.prepare_file(file);
        } catch (err) {
          console.log(err);
          errMsg = "Could not read the selected file.";
        }
        if (selection != this.selection) return;
        this.preparing = false;
      }
      if (!files.length) {
        errMsg = "No file selected!";
      } else if (errMsg == undefined && this.max_file_size_mb != undefined &&
          file.size > 1000000 * this.max_file_size_mb) {
        errMsg = `Please select a file smaller than the max. allowed file size ${this.max_file_size_mb}MB`;
      }
      if (errMsg != undefined) {
        console.debug(errMsg);
        this.setStatusMessage(errMsg);
        this.$emit("fu-file-upload-error", errMsg);
        return;
      }
      this.data_file = file;
      this.file_name = files[0].name;
      /**
       * A listener can react to this event, e.g., to display
       * the contents of the selected file before uploading.
       */
      this.$emit("fu-file-selected", file);
    }
  }
};
</script>
