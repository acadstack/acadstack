<!--
The page of one academic session: its dates, opened for editing or being
created. Closing the session is a separate step at the bottom of the page.

@author Balwinder Sodhi
-->
<template>
    <div class="container-fluid">
        <div class="mb-3">
            <a href="#" @click.prevent="back"><i class="bi bi-arrow-left"></i> All sessions</a>
        </div>

        <div v-if="!loaded" class="text-muted">Loading the session...</div>
        <template v-else>
        <h5 class="mb-3">
            <template v-if="isCreate">New academic session</template>
            <template v-else>
                {{ acad_dates.session }}
                <span v-if="acad_dates.kind && acad_dates.kind != 'REG'" class="badge bg-info text-dark ms-2">{{ labelFor(SD.SessionKinds, acad_dates.kind) }}</span>
                <span v-if="closedOn" class="badge bg-secondary ms-2">Closed on {{ closedOn }}</span>
            </template>
        </h5>

        <div v-if="closedOn" class="alert alert-secondary py-2">
            This session is closed; its dates cannot change.
        </div>
        <div v-else-if="!canEdit" class="alert alert-secondary py-2">
            You can view the dates of this session but not change them.
        </div>

        <div class="card mb-3">
            <div class="card-header">Session</div>
            <div class="card-body">
                <div v-if="isCreate" class="mb-2">
                    <label for="session-name" class="form-label">Session name</label>
                    <input id="session-name" class="form-control w-auto" v-model.trim="acad_dates.session"
                        maxlength="30" placeholder="e.g. Fall 2027" />
                    <div v-if="!v$.acad_dates.session.required && v$.acad_dates.session.$dirty"
                        class="text-danger">Session name is required</div>
                </div>
                <label for="session-kind" class="form-label">Type</label>
                <select id="session-kind" class="form-select w-auto" :disabled="viewOnly" v-model="acad_dates.kind">
                    <option v-for="k in SD.SessionKinds" :key="k.id" :value="k.id">{{ k.value }}</option>
                </select>
                <div class="form-text">
                    A regular session is a semester. An additional term (e.g. summer) and a supplementary exam
                    overlap the regular sessions; a course taken in an additional term is a full repeat.
                </div>
                <div v-if="!viewOnly" class="mt-3">
                    <label for="copy-from" class="form-label mb-1">Fill the dates from another session (optional)</label>
                    <div class="input-group w-auto">
                        <select id="copy-from" class="form-select" v-model="copyFrom">
                            <option value="">Choose a session</option>
                            <option v-for="s in otherSessions" :key="s.session" :value="s.session">
                                {{ s.session }}{{ s.start ? ` (${s.start})` : "" }}
                            </option>
                        </select>
                        <button class="btn btn-outline-primary" type="button" @click="copyDates">
                            Fill dates
                            <i class="bi bi-copy"></i>
                        </button>
                    </div>
                    <small class="text-muted d-block">
                        Enter this session's start date below first. Every date moves by the gap between the
                        two session starts. Nothing is saved until you press
                        {{ isCreate ? "Create session" : "Save changes" }}.
                    </small>
                </div>
            </div>
        </div>

        <div class="card mb-3">
            <div class="card-header">Event dates</div>
            <div class="card-body">
                <div class="row hdr-row mb-2 border-info border-bottom">
                    <div class="col">Event <small class="text-muted">(* required unless ticked Not held)</small></div>
                    <div class="col-md-3">Start Date</div>
                    <div class="col-md-3">End Date</div>
                </div>
                <template v-for="g in eventGroups" :key="g.name">
                    <h6 class="mt-3 text-info">{{ g.name }}</h6>
                    <div class="row row-striped mb-2" v-for="r in g.rows" :key="r.code">
                        <div class="col">
                            {{ r.label }}<span v-if="isRequired(r)" class="text-danger"> *</span>
                            <label v-if="canSkip(r)" class="ms-3 small">
                                <input type="checkbox" class="form-check-input me-1" :disabled="viewOnly"
                                    :checked="isNotHeld(r)" @change="setNotHeld(r, $event.target.checked)" />
                                Not held
                            </label>
                            <div v-if="isNotHeld(r)" class="small text-muted">{{ r.hint }}</div>
                        </div>
                        <div class="col-md-3">
                            <date-input v-model.trim="acad_dates.eventDates[r.start]" :rule="rule(r.start)"
                                :disabled="viewOnly || isNotHeld(r)" :min="minDate(r)" :max="maxDate(r)"
                                :error="orderErrors[r.start]" :warning="outOfRange[r.start]" />
                        </div>
                        <div class="col-md-3">
                            <date-input v-if="r.end" v-model.trim="acad_dates.eventDates[r.end]" :rule="rule(r.end)"
                                :disabled="viewOnly || isNotHeld(r)" :min="minDate(r)" :max="maxDate(r)"
                                :error="orderErrors[r.end]" :warning="outOfRange[r.end]" />
                            <template v-else>N/A</template>
                        </div>
                    </div>
                </template>
            </div>
            <div class="card-footer">
                <template v-if="!viewOnly">
                    <button class="btn btn-success me-2" type="button" @click="save">
                        {{ isCreate ? "Create session" : "Save changes" }}
                        <i class="bi bi-save"></i>
                    </button>
                    <button class="btn btn-outline-secondary" type="button" @click="back">
                        {{ isCreate ? "Cancel" : "Back" }}
                    </button>
                </template>
                <button v-else class="btn btn-outline-secondary" type="button" @click="back">Back</button>
            </div>
        </div>

        <div v-if="canClose" class="card border-danger mb-3">
            <div class="card-header text-danger">Close this session</div>
            <div class="card-body">
                <p class="mb-2">
                    Closing freezes the credits of the session's enrolments, and later grade changes will
                    need a reason. Its dates can no longer change. It cannot be undone.
                </p>
                <button class="btn btn-outline-danger" type="button" @click="closeSession">
                    Close session
                    <i class="bi bi-lock"></i>
                </button>
            </div>
        </div>
        </template>
    </div>

</template>

<script>
import { useVuelidate } from '@vuelidate/core'
import { required } from '@vuelidate/validators'
import { closeAcademicSession } from "../closeSession.js"
import DateInput from './DateInput.vue';

const DAY_MS = 24 * 60 * 60 * 1000;

// A YYYY-MM-DD date moved by a number of days; in UTC, so daylight saving
// changes can't shift it.
function addDays(iso, days) {
    return new Date(Date.parse(iso + "T00:00:00Z") + days * DAY_MS).toISOString().slice(0, 10);
}

function emptyDates() {
    return { session: "", kind: "REG", eventDates: {}, not_held: [] };
}

export default {
    name: "AcademicDatesForm",
    components: {
        "DateInput": DateInput
    },
    // session: the session to open; "" to create a new one.
    props: { session: { type: String, default: "" } },
    emits: ["back", "created"],
    setup() {
        return { v$: useVuelidate() }
    },
    data: function () {
        return {
            copyFrom: "",
            canEdit: this.hasPermission('calendar.edit'),
            // False until an opened session is loaded
            loaded: !this.session,
            acad_dates: emptyDates(),
            // Every session, to copy the dates of one
            allSessions: [],
            // The form as loaded or last saved, to tell whether it has unsaved changes
            snapshot: "",
            // Date keys the session has on the server, so that emptying one clears it
            savedKeys: []
        }
    },
    computed: {
        isCreate() {
            return !this.session;
        },
        closedOn() {
            return this.acad_dates.eventDates.SESSION_CLOSED || "";
        },
        // A closed session's dates cannot change
        viewOnly() {
            return !this.canEdit || !!this.closedOn;
        },
        canClose() {
            return !this.isCreate && !this.closedOn && this.hasPermission('sessions.close');
        },
        otherSessions() {
            return this.allSessions.filter(s => s.session != this.acad_dates.session);
        },
        dirty() {
            return this.formState() != this.snapshot;
        },
        // One row per workflow event, then one per university-defined event.
        // SESSION_CLOSED is set only by closing the session.
        eventRows() {
            const rows = [];
            for (const e of this.SD.WorkflowEvents) {
                if (e.id == "SESSION_CLOSED") continue;
                const r = { code: e.id, label: e.value, group: e.group, hint: e.hint, builtIn: true };
                if (e.id == "RESULT_DECLARATION") {
                    r.start = e.id;
                } else if (e.id.startsWith("SHOW_")) {
                    r.start = e.id + "_S";
                } else {
                    r.start = e.id + "_S";
                    r.end = e.id + "_E";
                }
                rows.push(r);
            }
            for (const e of this.SD.CalendarEvents) {
                if (e.id)
                    rows.push({ code: e.id, label: e.value, group: "University events",
                                start: e.id + "_S", end: e.id + "_E", builtIn: false });
            }
            return rows;
        },
        // The rows under their group headings, in the order the groups first appear
        eventGroups() {
            const groups = [];
            for (const r of this.eventRows) {
                let g = groups.find(x => x.name == r.group);
                if (!g) groups.push(g = { name: r.group, rows: [] });
                g.rows.push(r);
            }
            return groups;
        },
        eventDateRules() {
            const rules = {};
            for (const r of this.eventRows) {
                if (!this.isRequired(r)) continue;
                rules[r.start] = { required };
                if (r.end) rules[r.end] = { required };
            }
            return rules;
        },
        // {date key: message} for the dates that break an ordering rule, shown
        // on the later date; the same rules dates_save enforces.
        orderErrors() {
            const d = this.acad_dates.eventDates;
            const pairs = this.eventRows.filter(r => r.end).map(r => [r.start, r.end])
                .concat(this.SD.CalendarDateOrder);
            const errors = {};
            for (const [a, b] of pairs) {
                if (d[a] && d[b] && d[a] > d[b]) {
                    const msg = `${this.keyLabel(a)} must not be after ${this.keyLabel(b).toLowerCase()}`;
                    errors[b] = errors[b] ? `${errors[b]}; ${msg}` : msg;
                }
            }
            return errors;
        },
        // {date key: warning} for dates outside the session. Allowed, as some
        // events (e.g. result declaration) may fall after the session ends.
        outOfRange() {
            const d = this.acad_dates.eventDates;
            const start = d.SESSION_S, end = d.SESSION_E;
            const warnings = {};
            for (const r of this.eventRows) {
                if (r.code == "SESSION") continue;
                for (const k of [r.start, r.end]) {
                    if (k && d[k] && ((start && d[k] < start) ||
                            (end && d[k] > end && k != "RESULT_DECLARATION")))
                        warnings[k] = `Outside the session (${start || "?"} to ${end || "?"})`;
                }
            }
            return warnings;
        }
    },
    mounted() {
        if (this.isCreate) {
            this.snapshot = this.formState();
        } else {
            this.load();
        }
        if (this.canEdit) this.loadSessionList();
    },
    methods: {
        formState() {
            const d = this.acad_dates;
            return JSON.stringify([d.session, d.eventDates, d.not_held, d.kind]);
        },
        loadSessionList() {
            this.doHttp(true, "sessions_list", null, (body) => this.allSessions = body,
                this.setStatusMessage);
        },
        // Leaves for the list, after asking when there are unsaved changes
        back() {
            if (this.dirty && !confirm("Discard the changes you have not saved?")) return;
            this.$emit("back");
        },
        rule(key) {
            return this.v$.acad_dates.eventDates[key] || {};
        },
        // A university's own events, and the session itself, can't be marked not held.
        canSkip(r) {
            return r.builtIn && r.code != "SESSION";
        },
        isNotHeld(r) {
            return this.acad_dates.not_held.includes(r.code);
        },
        isRequired(r) {
            return r.builtIn && !this.isNotHeld(r);
        },
        // A not-held event has no dates.
        setNotHeld(r, notHeld) {
            const others = this.acad_dates.not_held.filter(c => c != r.code);
            this.acad_dates.not_held = notHeld ? [...others, r.code] : others;
            if (notHeld) {
                for (const k of [r.start, r.end])
                    if (k) this.acad_dates.eventDates[k] = "";
            }
        },
        // The date pickers open inside the session; a date outside it can still be typed.
        minDate(r) {
            return r.code == "SESSION" ? undefined : this.acad_dates.eventDates.SESSION_S || undefined;
        },
        maxDate(r) {
            return r.code == "SESSION" || r.code == "RESULT_DECLARATION" ? undefined
                : this.acad_dates.eventDates.SESSION_E || undefined;
        },
        // Label of a date key, as the server words it (api_common.calendar_entry_label)
        keyLabel(key) {
            const r = this.eventRows.find(x => x.start == key || x.end == key);
            if (!r) return key;
            return r.end ? `${r.label} ${key == r.start ? "starts" : "ends"}` : r.label;
        },
        closeSession() {
            if (this.dirty && !confirm("Close the session without saving the changes you made?")) return;
            closeAcademicSession(this, this.acad_dates.session, this.load);
        },
        async save() {
            let vm = this;
            if (vm.viewOnly) {
                vm.setStatusMessage("You are not allowed to change academic calendar data!", 'error');
                return;
            }
            vm.v$.acad_dates.$touch()
            if (vm.v$.acad_dates.$invalid) {
                vm.setStatusMessage((vm.isCreate ? "Please enter the session name and every date marked *, "
                    : "Please enter every date marked *, ")
                    + "or tick Not held for the events this session does not have.", 'error');
                return;
            }
            if (Object.keys(vm.orderErrors).length) {
                vm.setStatusMessage("Some dates are in the wrong order; see the messages in red.", 'error');
                return;
            }
            const outside = Object.keys(vm.outOfRange).map(vm.keyLabel);
            const d = vm.acad_dates.eventDates;
            const question = outside.length
                ? `These dates are outside the session (${d.SESSION_S} to ${d.SESSION_E}):\n`
                  + `- ${outside.join("\n- ")}\n\nSave anyway?`
                : vm.isCreate ? `Create session ${vm.acad_dates.session}?` : "Confirm save?";
            if (!confirm(question)) {
                vm.setStatusMessage("User canceled save!");
                return;
            }
            const payload = vm.datesToSave();
            await vm.doHttp(false, "dates_save", payload, () => {
                vm.savedKeys = Object.keys(payload.eventDates).filter(k => payload.eventDates[k]);
                vm.snapshot = vm.formState();
                if (vm.isCreate) {
                    vm.setSuccessMessage(`Created session ${payload.session}.`);
                    vm.$emit("created", payload.session);
                } else {
                    vm.setSuccessMessage("Saved successfully!");
                }
            }, vm.setStatusMessage);
        },
        // Every date on the form, and "" for a saved date that was emptied, so
        // that the server clears it.
        datesToSave() {
            const eventDates = {};
            for (const r of this.eventRows) {
                for (const k of [r.start, r.end]) {
                    const v = k && this.acad_dates.eventDates[k];
                    if (v) eventDates[k] = v;
                    else if (this.savedKeys.includes(k)) eventDates[k] = "";
                }
            }
            return { session: this.acad_dates.session, eventDates, create: this.isCreate,
                kind: this.acad_dates.kind, not_held: this.acad_dates.not_held };
        },
        // Loads the session being opened. A session that can't be loaded sends the user back to the list.
        load() {
            let vm = this;
            vm.doHttp(false, "dates_search", { session: vm.session }, (body) => {
                vm.acad_dates = { ...emptyDates(), ...body };
                vm.savedKeys = Object.keys(body.eventDates);
                vm.snapshot = vm.formState();
                vm.loaded = true;
            }, (msg) => {
                vm.setStatusMessage(msg);
                vm.$emit("back");
            });
        },
        // Fills the form with the dates of another session, each moved by the gap
        // between the two session starts. Nothing is saved until Save.
        copyDates() {
            let vm = this;
            const from = vm.copyFrom;
            const start = vm.acad_dates.eventDates.SESSION_S;
            if (!from) {
                vm.setStatusMessage("Choose the session to fill the dates from.", 'error');
                return;
            }
            if (!start) {
                vm.setStatusMessage("Enter this session's start date first; the copied dates move with it.", 'error');
                return;
            }
            vm.doHttp(false, "dates_search", { session: from }, (body) => {
                const fromStart = body.eventDates.SESSION_S;
                if (!fromStart) {
                    vm.setStatusMessage(`Session ${from} has no start date to copy from.`, 'error');
                    return;
                }
                const d = vm.acad_dates.eventDates;
                const hasDates = vm.eventRows.some(r => r.code != "SESSION" && (d[r.start] || (r.end && d[r.end])));
                if (hasDates && !confirm(`Replace the dates on this form with those of ${from}?`)) {
                    vm.setStatusMessage("User canceled copying the dates.");
                    return;
                }
                const shift = Math.round((Date.parse(start) - Date.parse(fromStart)) / DAY_MS);
                const keys = vm.eventRows.flatMap(r => [r.start, r.end]).filter(k => k);
                const dates = {};
                for (const k of keys) {
                    if (body.eventDates[k]) dates[k] = addDays(body.eventDates[k], shift);
                }
                // Keep the dates of this session that were already entered
                dates.SESSION_S = start;
                if (d.SESSION_E) dates.SESSION_E = d.SESSION_E;
                vm.acad_dates.eventDates = dates;
                vm.acad_dates.not_held = (body.not_held || []).slice();
                vm.setStatusMessage(`Filled in the dates of ${from}, moved by ${shift} days. `
                    + `Check them, then press ${vm.isCreate ? "Create session" : "Save changes"}.`);
            }, vm.setStatusMessage);
        }
    },
    validations() {
        return {
            acad_dates: {
                session: {
                    required
                },
                eventDates: this.eventDateRules
            }
        }
    }
};
</script>
<style scoped>
.box {
    border: 1px;
    background: grey;
}
</style>
