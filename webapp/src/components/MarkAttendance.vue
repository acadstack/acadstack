<!--
Component for marking attendance by uploading photos of the class. A large
room may need several shots; a student is present if found in any of them.
On a phone, the shots can be taken with the camera from this page.

@author Balwinder Sodhi
-->
<template>
  <div class="container-fluid">
    <p class="h6">Upload Classroom Photos</p>
    <p class="text-muted small mb-2">
      Take as many shots as needed to cover the room; overlaps are fine.
      Move closer to the back rows rather than zooming out.
    </p>
    <form @submit.prevent="save">
      <div class="row mb-2 g-2">
        <div class="col-md-5">
          <label for="codet">Course:</label>
          <select class="form-select" id="codet" required v-model="co_id">
            <option v-for="cs in RunningCourses" v-bind:value="cs.id"
              :key="cs.id">{{ cs.value }}</option>
          </select>
        </div>
        <div class="col-md-2">
          <label for="attdt">Date of class:</label>
          <input type="date" class="form-control" id="attdt" required
            v-model="attend_dt" :max="today"/>
        </div>
        <div class="col-md-5">
          <label>Class:</label>
          <div class="btn-group w-100" role="group" aria-label="Type of class">
            <template v-for="ct in ClassTypes" :key="ct.id">
              <input type="radio" class="btn-check" name="classType" :id="'ct' + ct.id"
                :value="ct.id" v-model="class_type" autocomplete="off"/>
              <label class="btn btn-outline-primary" :for="'ct' + ct.id">{{ ct.value }}</label>
            </template>
          </div>
        </div>
      </div>

      <!-- A file input with capture opens the camera on a phone; on a
           computer it is an ordinary file picker. -->
      <input ref="camera" class="d-none" type="file" accept="image/*"
        capture="environment" @change="addFiles"/>
      <input ref="gallery" class="d-none" type="file" accept="image/*"
        multiple @change="addFiles"/>
      <div class="d-grid gap-2 d-md-block mb-2">
        <button class="btn btn-outline-primary me-md-2" type="button"
          @click="$refs.camera.click()" :disabled="uploading">
          <i class="bi bi-camera"></i> Take photo
        </button>
        <button class="btn btn-outline-primary" type="button"
          @click="$refs.gallery.click()" :disabled="uploading">
          <i class="bi bi-images"></i> Choose photos
        </button>
      </div>

      <p v-if="preparing" class="small text-muted">Preparing {{ preparing }} photo(s)…</p>
      <div v-if="shots.length" class="row g-2 mb-2">
        <div class="col-6 col-sm-4 col-md-3 col-lg-2" v-for="(s, i) in shots" :key="s.key">
          <div class="card h-100">
            <img :src="s.url" class="card-img-top shot-thumb" :alt="s.name"/>
            <div class="card-body p-1 d-flex align-items-center">
              <small class="text-truncate me-1" :title="s.name">
                {{ i + 1 }}. {{ fmtSize(s.blob.size) }}
              </small>
              <button type="button" class="btn btn-sm btn-outline-danger ms-auto"
                @click="removeShot(i)" :disabled="uploading" :aria-label="'Remove ' + s.name">
                <i class="bi bi-x-lg"></i>
              </button>
            </div>
          </div>
        </div>
      </div>
      <p v-if="shots.length" class="small" :class="{ 'text-danger': tooLarge }">
        {{ shots.length }} shot(s), {{ fmtSize(totalBytes) }} in all.
        <span v-if="tooLarge">That is too much for one upload: upload some of the shots
          now and the rest as a second upload for the same class.</span>
      </p>

      <div v-if="uploading" class="progress mb-2" role="progressbar"
        :aria-valuenow="progress" aria-valuemin="0" aria-valuemax="100">
        <div class="progress-bar" :style="{ width: progress + '%' }">{{ progress }}%</div>
      </div>
      <div class="d-grid gap-2 d-md-block">
        <button class="btn btn-outline-success me-md-2" type="submit" :disabled="!canUpload">
          Upload <i class="bi bi-cloud-upload"></i>
        </button>
        <button class="btn btn-outline-danger" @click="reset" type="button" :disabled="uploading">
          Clear <i class="bi bi-eraser"></i>
        </button>
      </div>
    </form>

    <hr/>
    <div class="d-flex align-items-center mb-2">
      <h4 class="mb-0">Recent uploads</h4>
      <button v-if="co_id" type="button" class="btn btn-sm btn-outline-secondary ms-auto"
        @click="loadUploads" :disabled="loadingUploads">
        <i class="bi bi-arrow-clockwise"></i> Refresh
      </button>
    </div>
    <p v-if="co_id && hasUnfinished" class="small text-muted">
      Photos are processed in the background; use Refresh to see the latest status.
    </p>
    <p v-if="!co_id">Select a course to see its uploads.</p>
    <p v-else-if="uploads.length == 0">Nothing to show yet!</p>
    <div v-else class="table-responsive">
      <table class="table table-sm align-middle">
        <thead>
          <tr><th>Date</th><th>Class</th><th>Shots</th><th>By</th><th>Status</th><th></th></tr>
        </thead>
        <tbody>
          <template v-for="u in uploads" :key="u.id">
            <tr>
              <td>{{ u.attend_dt }}</td>
              <td>{{ labelFor(ClassTypes, u.class_type) }}</td>
              <td>{{ u.photos.length }}</td>
              <td>{{ u.uploaded_by }}<br/><small class="text-muted">{{ u.uploaded_at }}</small></td>
              <td><span class="badge" :class="statusBadge[u.status]">{{ statusLabel[u.status] }}</span></td>
              <td class="text-end">
                <button v-if="u.status == 'DONE'" type="button" class="btn btn-sm btn-outline-secondary"
                  @click="expanded = expanded == u.id ? null : u.id">
                  {{ expanded == u.id ? 'Hide' : 'Details' }}
                </button>
                <button v-if="u.status == 'ERROR'" type="button" class="btn btn-sm btn-outline-primary"
                  @click="retry(u)">Retry</button>
              </td>
            </tr>
            <tr v-if="u.status == 'ERROR'">
              <td colspan="6" class="text-danger small border-top-0">{{ u.error }}</td>
            </tr>
            <tr v-if="u.status == 'DONE' && expanded == u.id">
              <td colspan="6">
                <p class="mb-1">
                  Present: <b>{{ u.result.present.length }}</b>,
                  absent: <b>{{ u.result.absent.length }}</b>
                  <span v-if="u.result.no_registered_photo.length">,
                    no registered photo: <b>{{ u.result.no_registered_photo.length }}</b></span>
                </p>
                <table class="table table-sm mb-2">
                  <thead><tr><th>Shot</th><th>Faces</th><th>Matched</th><th>Not recognised</th></tr></thead>
                  <tbody>
                    <tr v-for="ph in u.result.photos" :key="ph.name">
                      <td class="text-break">{{ ph.name }}</td>
                      <td>{{ ph.faces_detected }}</td>
                      <td>{{ ph.matched }}</td>
                      <td>{{ ph.faces_detected - ph.matched }}</td>
                    </tr>
                  </tbody>
                </table>
                <div v-if="u.result.absent.length" class="mb-2">
                  <b>Absent (not found in any shot):</b>
                  <div class="small" v-for="s in u.result.absent" :key="s.roll_no">
                    {{ s.roll_no }} {{ s.name }}</div>
                </div>
                <div v-if="u.result.other_mark.length" class="mb-2">
                  <b>Not found in any shot, existing mark kept:</b>
                  <div class="small" v-for="s in u.result.other_mark" :key="s.roll_no">
                    {{ s.roll_no }} {{ s.name }} ({{ labelFor(AttendCodes, s.attend) }})</div>
                </div>
                <div v-if="u.result.enrolled_after_class && u.result.enrolled_after_class.length"
                  class="mb-2">
                  <b>Not marked (not found, and enrolled after the class):</b>
                  <div class="small" v-for="s in u.result.enrolled_after_class" :key="s.roll_no">
                    {{ s.roll_no }} {{ s.name }}</div>
                </div>
                <div v-if="u.result.no_registered_photo.length">
                  <b>Not marked (no registered photo):</b>
                  <div class="small" v-for="s in u.result.no_registered_photo" :key="s.roll_no">
                    {{ s.roll_no }} {{ s.name }}</div>
                </div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script>
import { compress } from "../imageCompress.js";

// A shot keeps the full resolution of a 12 MP phone photo (4032 px long
// edge): in a classroom the back-row faces are only ~40-50 px wide at that
// size, near the smallest face the backend's detector finds, so a smaller
// image would lose them. Only larger (48 MP and up) photos are scaled down.
// The upload is made smaller by re-encoding instead: phones save JPEGs at a
// quality of ~0.92-0.95, and 0.85 takes a 3-6 MB photo to about 1-2.5 MB
// without hurting face detection.
const MAX_LONG_EDGE = 4032;
const JPEG_QUALITY = 0.85;
// The server accepts up to 16 MiB in one request.
const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;

// Today as YYYY-MM-DD in the browser's time zone, as a date input wants it
function localToday() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

export default {
  name: "MarkAttendance",
  data: function() {
    return {
      RunningCourses: [],
      co_id: "",
      class_type: "L",
      // The server refuses a day outside the offering's session
      today: localToday(),
      attend_dt: localToday(),
      // {key, name, blob, url}: the compressed shots to upload
      shots: [],
      preparing: 0,
      uploading: false,
      progress: 0,
      uploads: [],
      expanded: null,
      loadingUploads: false,
      statusLabel: { PENDING: "Waiting", PROCESSING: "Processing", DONE: "Done", ERROR: "Failed" },
      statusBadge: { PENDING: "bg-secondary", PROCESSING: "bg-info", DONE: "bg-success",
                     ERROR: "bg-danger" },
    };
  },
  computed: {
    ClassTypes() {
      return (this.SD && this.SD.ClassTypes) || [];
    },
    AttendCodes() {
      return (this.SD && this.SD.AttendCodes) || [];
    },
    hasUnfinished() {
      return this.uploads.some(u => u.status == "PENDING" || u.status == "PROCESSING");
    },
    totalBytes() {
      return this.shots.reduce((n, s) => n + s.blob.size, 0);
    },
    tooLarge() {
      return this.totalBytes > MAX_UPLOAD_BYTES;
    },
    canUpload() {
      return this.co_id && this.class_type && this.attend_dt && this.shots.length > 0 &&
        !this.preparing && !this.uploading && !this.tooLarge;
    },
  },
  watch: {
    co_id() {
      this.expanded = null;
      this.uploads = [];
      this.loadUploads();
    },
  },
  async mounted() {
    let vm = this
    await vm.doHttp(true, `running_courses`, null,
        (b)=>{vm.RunningCourses = b}, vm.setStatusMessage)
  },
  beforeUnmount() {
    this.clearShots();
  },
  methods: {
    fmtSize(bytes) {
      return (bytes / (1024 * 1024)).toFixed(1) + " MB";
    },
    /** A page left open past midnight moves on to the new day, and so does
     * the class date if it was left at the old day's default. */
    refreshToday() {
      const t = localToday();
      if (t == this.today) return;
      if (this.attend_dt == this.today) this.attend_dt = t;
      this.today = t;
    },
    async addFiles(e) {
      this.refreshToday();
      const files = Array.from(e.target.files || []);
      // Lets the same file be picked again after it is removed
      e.target.value = "";
      const failed = [];
      // One at a time, so a phone holds one full-size image in memory
      for (const f of files) {
        const key = `${f.name}|${f.size}|${f.lastModified}`;
        if (this.shots.some(s => s.key == key)) continue;
        this.preparing++;
        try {
          const blob = await compress(f, { maxEdge: MAX_LONG_EDGE, quality: JPEG_QUALITY });
          this.shots.push({ key, name: f.name, blob, url: URL.createObjectURL(blob) });
        } catch (err) {
          console.log(err);
          failed.push(f.name);
        } finally {
          this.preparing--;
        }
      }
      if (failed.length) {
        this.setStatusMessage(`Could not read ${failed.join(", ")}. Please use JPEG photos.`,
                              "error");
      }
    },
    removeShot(i) {
      URL.revokeObjectURL(this.shots[i].url);
      this.shots.splice(i, 1);
    },
    clearShots() {
      this.shots.forEach(s => URL.revokeObjectURL(s.url));
      this.shots = [];
    },
    async save() {
      let vm = this;
      vm.refreshToday();
      if (!confirm(`Upload ${vm.shots.length} shot(s) to mark the attendance of the class on ${vm.attend_dt}?`)) {
        vm.setStatusMessage("User canceled action!");
        return;
      }
      let formData = new FormData();
      formData.append("course_offering", vm.co_id);
      formData.append("class_type", vm.class_type);
      formData.append("attend_dt", vm.attend_dt);
      // The server's clock may be on another time zone than the uploader
      formData.append("tz_offset", new Date().getTimezoneOffset());
      vm.shots.forEach(s => formData.append("group_photos", s.blob, s.name));

      vm.uploading = true;
      vm.progress = 0;
      try {
        // axios sets the multipart Content-Type, with its boundary, itself.
        const res = await vm.$http.post("mark_attendance", formData, {
          onUploadProgress: (ev) => {
            if (ev.total) vm.progress = Math.round(100 * ev.loaded / ev.total);
          }
        });
        if (res.data.status == "OK") {
          vm.setSuccessMessage(res.data.body.message);
          vm.clearShots();
          await vm.loadUploads();
        } else {
          vm.setStatusMessage(res.data.body, "error");
        }
      } catch (error) {
        console.log(error);
        vm.setStatusMessage(vm.httpErrorMessage(error), "error");
      } finally {
        vm.uploading = false;
      }
    },
    async loadUploads() {
      let vm = this;
      const co_id = vm.co_id;
      if (!co_id) return;
      vm.loadingUploads = true;
      try {
        await vm.doHttp(true, `attendance_uploads/${co_id}`, null, (b) => {
          // Skips the answer to an earlier request, for a course no longer selected
          if (vm.co_id == co_id) vm.uploads = b;
        }, vm.setStatusMessage);
      } finally {
        if (vm.co_id == co_id) vm.loadingUploads = false;
      }
    },
    async retry(u) {
      let vm = this;
      await vm.doHttp(false, `attendance_upload_retry/${u.id}`, null, (b) => {
        vm.setSuccessMessage(b);
        vm.loadUploads();
      }, vm.setStatusMessage);
    },
    reset() {
      this.clearShots();
      this.class_type = "L";
      this.progress = 0;
    },
  }
};
</script>

<style scoped>
.shot-thumb {
  height: 110px;
  object-fit: cover;
}
</style>
