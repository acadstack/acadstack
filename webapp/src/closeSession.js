// Closing an academic session, shared by the session list and the session page.

// Asks to confirm, closes the session on the server, and calls onDone after it
// is closed. vm is the calling component, for the app-wide doHttp helpers.
export async function closeAcademicSession(vm, session, onDone) {
    if (!confirm(`Close session ${session}? This freezes the credits of its enrolments, `
        + "and grade changes will need a reason. It cannot be undone.")) {
        vm.setStatusMessage("User canceled closing the session.");
        return;
    }
    await vm.doHttp(false, "close_session", { acad_session: session }, (msg) => {
        vm.setStatusMessage(msg);
        onDone();
    }, vm.setStatusMessage);
}
