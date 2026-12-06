<!--
Component for adding the academic event dates.

@author Balwinder Sodhi
-->
<template>
    <div class="container-fluid">

        <div class="row mb-2">
            <div class="col float-start">
                <acad-session v-bind:acad_session="session" label="Load for session"
                    v-on:update:acad_session='onAcadSessionChange' />
                <div v-if="!v$.session.required && v$.session.$dirty" class="text-danger">This is a required field</div>
            </div>
            <div v-if="!viewOnly" class="col">
                <acad-session label="Copy dates from" v-on:update:acad_session="(acs) => copyFrom = acs" />
                <button class="btn btn-outline-primary btn-sm mt-1" type="button" @click="copyDates">
                    Copy into the form
                    <i class="bi bi-copy"></i>
                </button>
                <small class="text-muted ms-2">Moves every date by the gap between the two session starts.</small>
            </div>
        </div>
        <div class="card">
            <div class="card-header">
                <span class="float-start">
                    Event dates for academic session:
                    <input :disabled="viewOnly" v-model.trim="acad_dates.session" maxlength="30" placeholder="Session name" />
                    <label class="ms-2">
                        <input type="checkbox" :disabled="viewOnly" v-model="acad_dates.is_additional" />
                        Additional session (overlaps the regular terms, e.g. summer)
                    </label>
                    <div v-if="!v$.acad_dates.session.required && v$.acad_dates.session.$dirty"
                        class="text-danger">Session name is required</div>
                </span>
                <div v-if="!viewOnly" class="float-end">
                    <button class="btn btn-outline-success me-2" type="button" @click="save">
                        Save
                        <i class="bi bi-save"></i>
                    </button>
                    <button class="btn btn-outline-danger" @click="reset" type="button">
                        Clear
                        <i class="bi bi-eraser"></i>
                    </button>
                </div>
                <div class="float-end me-2">
                    <span v-if="acad_dates.eventDates.SESSION_CLOSED" class="badge bg-secondary">
                        Closed on {{ acad_dates.eventDates.SESSION_CLOSED }}
                    </span>
                    <button v-else-if="hasPermission('sessions.close') && acad_dates.session"
                        class="btn btn-outline-warning" type="button" @click="closeSession">
                        Close session
                        <i class="bi bi-lock"></i>
                    </button>
                </div>
            </div>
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
        </div>
    </div>

</template>

<script>
import { useVuelidate } from '@vuelidate/core'
import { required } from '@vuelidate/validators'
import AcadSession from "./AcadSession.vue"
import DateInput from './DateInput.vue';

const DAY_MS = 24 * 60 * 60 * 1000;

// A YYYY-MM-DD date moved by a number of days; in UTC, so daylight saving
// changes can't shift it.
function addDays(iso, days) {
    return new Date(Date.parse(iso + "T00:00:00Z") + days * DAY_MS).toISOString().slice(0, 10);
}

// is_additional is left out until set, so that saving keeps the stored flag.
function emptyDates() {
    return { session: "", eventDates: {}, not_held: [] };
}

export default {
    name: "AddAcademicDates",
    components: {
        "AcadSession": AcadSession,
        "DateInput": DateInput
    },
    setup() {
        return { v$: useVuelidate() }
    },
    data: function () {
        return {
            session: "",
            copyFrom: "",
            viewOnly: !this.hasPermission('calendar.edit'),
            acad_dates: emptyDates(),
            // Date keys the session has on the server, so that emptying one clears it
            savedKeys: []
        }
    },
    computed: {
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
    methods: {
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
        onAcadSessionChange(acs) {
            this.session = acs;
            this.search();
        },
        async closeSession() {
            let vm = this;
            const acs = vm.acad_dates.session;
            if (!confirm(`Close session ${acs}? This freezes the credits of its enrolments, `
                + "and grade changes will need a reason. It cannot be undone.")) {
                vm.setStatusMessage("User canceled closing the session.");
                return;
            }
            await vm.doHttp(false, "close_session", {acad_session: acs}, (msg) => {
                vm.setStatusMessage(msg);
                vm.session = acs;
                vm.search();
            }, vm.setStatusMessage);
        },
        async save() {
            let vm = this;
            if (vm.viewOnly) {
                vm.setStatusMessage("You are not allowed to change academic calendar data!", 'error');
                return;
            }
            vm.v$.acad_dates.$touch()
            if (vm.v$.acad_dates.$invalid) {
                vm.setStatusMessage("Please enter the session name and every date marked *, "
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
                : "Confirm save?";
            if (!confirm(question)) {
                vm.setStatusMessage("User canceled save!");
                return;
            }
            const payload = vm.datesToSave();
            await vm.doHttp(false, "dates_save", payload, () => {
                vm.savedKeys = Object.keys(payload.eventDates).filter(k => payload.eventDates[k]);
                vm.setSuccessMessage("Saved successfully!");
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
            return { session: this.acad_dates.session, eventDates,
                is_additional: this.acad_dates.is_additional, not_held: this.acad_dates.not_held };
        },
        search() {
            let vm = this;
            vm.v$.session.$touch()
            if (vm.v$.session.$invalid) {
                return;
            }
            vm.doHttp(false, "dates_search", { session: vm.session }, (body) => {
                vm.acad_dates = body;
                vm.savedKeys = Object.keys(body.eventDates);
            }, vm.setStatusMessage);
        },
        // Fills the form with the dates of another session, each moved by the gap
        // between the two session starts. Nothing is saved until Save.
        copyDates() {
            let vm = this;
            const from = vm.copyFrom;
            const start = vm.acad_dates.eventDates.SESSION_S;
            if (!from) {
                vm.setStatusMessage("Choose the session to copy the dates from.", 'error');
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
                vm.setStatusMessage(`Copied the dates of ${from}, moved by ${shift} days. `
                    + "Check them, then press Save.");
            }, vm.setStatusMessage);
        },
        reset() {
            this.v$.$reset();
            this.session = "";
            this.acad_dates = emptyDates();
            this.savedKeys = [];
        }
    },
    validations() {
        return {
            session: {
                required
            },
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
