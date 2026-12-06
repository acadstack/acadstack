<!--
Academic Events: the list of academic sessions, and the page of one session
(opened, or being created). The address says which: no query for the list,
?session=<name> to open a session, ?new=1 to create one.

@author Balwinder Sodhi
-->
<template>
    <academic-session-list v-if="mode == 'list'" @open="open" @create="create" />
    <academic-dates-form v-else :key="mode + ':' + session" :session="session"
        @back="toList" @created="(s) => open(s, true)" />
</template>

<script>
import AcademicSessionList from "./AcademicSessionList.vue";
import AcademicDatesForm from "./AcademicDatesForm.vue";

export default {
    name: "AddAcademicDates",
    components: {
        "AcademicSessionList": AcademicSessionList,
        "AcademicDatesForm": AcademicDatesForm
    },
    computed: {
        session() {
            const s = this.$route.query.session;
            return typeof s == "string" ? s : "";
        },
        mode() {
            if (this.$route.query.new) return "create";
            return this.session ? "edit" : "list";
        }
    },
    methods: {
        toList() {
            this.$router.push({ name: "add.dates" });
        },
        create() {
            this.$router.push({ name: "add.dates", query: { new: "1" } });
        },
        // Replaces the address when a session was just created, so that Back
        // does not return to the empty creation form.
        open(session, replace) {
            const to = { name: "add.dates", query: { session } };
            if (replace) this.$router.replace(to);
            else this.$router.push(to);
        }
    }
};
</script>
