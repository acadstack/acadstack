<!--
The landing page of Academic Events: every academic session, newest first,
with a way to open one, create one, or close one.
-->
<template>
    <div class="container-fluid">
        <div class="row align-items-center mb-3">
            <div class="col">
                <h5 class="mb-0">Academic Sessions</h5>
            </div>
            <div v-if="canEdit" class="col-auto">
                <button class="btn btn-primary" type="button" @click="$emit('create')">
                    <i class="bi bi-plus-lg"></i>
                    New session
                </button>
            </div>
        </div>

        <div class="row align-items-center mb-2">
            <div class="col-md-3">
                <input class="form-control form-control-sm" type="search" v-model.trim="filter"
                    placeholder="Filter by session name" aria-label="Filter sessions" />
            </div>
            <div class="col-md-3">
                <label class="small">
                    <input type="checkbox" class="form-check-input me-1" v-model="hideClosed" />
                    Hide closed sessions
                </label>
            </div>
        </div>

        <div class="row hdr-row mb-2 border-info border-bottom">
            <div class="col-md-2">Session</div>
            <div class="col-md-2">Type</div>
            <div class="col-md-2">Start</div>
            <div class="col-md-2">End</div>
            <div class="col">Status</div>
            <div v-if="canClose" class="col-md-2 text-end">Actions</div>
        </div>
        <div class="row row-striped align-items-center mb-2" v-for="s in shown" :key="s.session">
            <div class="col-md-2">
                <a href="#" :title="openTitle(s)" @click.prevent="$emit('open', s.session)">{{ s.session }}</a>
            </div>
            <div class="col-md-2">{{ s.is_additional ? "Additional" : "Regular" }}</div>
            <div class="col-md-2">{{ s.start || "-" }}</div>
            <div class="col-md-2">{{ s.end || "-" }}</div>
            <div class="col">
                <span class="badge" :class="badgeClass(s.status)">{{ statusText(s) }}</span>
            </div>
            <div v-if="canClose" class="col-md-2 text-end">
                <button v-if="s.status != 'Closed'" class="btn btn-outline-warning btn-sm" type="button"
                    @click="close(s.session)">
                    Close
                    <i class="bi bi-lock"></i>
                </button>
            </div>
        </div>
        <div v-if="!loaded" class="row">
            <div class="col text-muted">Loading sessions...</div>
        </div>
        <div v-else-if="!sessions.length" class="row">
            <div class="col text-muted">
                No academic sessions yet.
                <span v-if="canEdit">Use <b>New session</b> to add the first one.</span>
            </div>
        </div>
        <div v-else-if="!shown.length" class="row">
            <div class="col text-muted">No session matches the filter.</div>
        </div>
    </div>
</template>

<script>
import { closeAcademicSession } from "../closeSession.js";

const BADGES = {
    Current: "bg-success",
    Upcoming: "bg-info text-dark",
    Past: "bg-light text-dark border",
    Closed: "bg-secondary",
    "": "bg-warning text-dark"
};

export default {
    name: "AcademicSessionList",
    emits: ["open", "create"],
    data: function () {
        return {
            sessions: [],
            loaded: false,
            filter: "",
            hideClosed: false,
            canEdit: this.hasPermission('calendar.edit'),
            canClose: this.hasPermission('sessions.close')
        }
    },
    computed: {
        shown() {
            const f = this.filter.toLowerCase();
            return this.sessions.filter(s =>
                (!f || s.session.toLowerCase().includes(f)) &&
                !(this.hideClosed && s.status == "Closed"));
        }
    },
    mounted() {
        this.load();
    },
    methods: {
        load() {
            this.doHttp(true, "sessions_list", null, (body) => {
                this.sessions = body;
                this.loaded = true;
            }, (msg) => {
                this.loaded = true;
                this.setStatusMessage(msg);
            });
        },
        openTitle(s) {
            return this.canEdit && s.status != "Closed" ? "Open and edit this session" : "View this session";
        },
        badgeClass(status) {
            return BADGES[status] || BADGES[""];
        },
        statusText(s) {
            if (s.status == "Closed") return `Closed on ${s.closed}`;
            return s.status || "No dates yet";
        },
        close(session) {
            closeAcademicSession(this, session, this.load);
        }
    }
};
</script>
