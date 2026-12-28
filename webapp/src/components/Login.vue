<!--
Component for login screen.

@author Balwinder Sodhi
-->
<template>
  <div class="container-fluid">
    <div class="row mb-2">
      <div class="col-md-4">
        <div class="card shadow-lg rounded">
          <div class="card-header">Login</div>
          <div class="card-body">
            <form @submit.prevent="codeAsked ? signInWithCode() : authenticate()">
              <div class="mb-2">
                <label for="login">Login ID:</label>
                <input type="text" class="form-control" v-model.trim="user.login_id"
                  id="login" placeholder="Your login ID" autocomplete="username"
                  :readonly="codeAsked" />
              </div>
              <template v-if="!codeAsked">
                <div class="mb-2">
                  <label for="passwd">Password:</label>
                  <input type="password" class="form-control" v-model="user.password"
                    id="passwd" placeholder="Your password" autocomplete="current-password" />
                </div>
                <div class="mb-2">
                  <button type="submit" class="btn btn-outline-primary me-4">Submit</button>
                  <button type="reset" class="btn btn-outline-danger me-4">Cancel</button>
                </div>
                <hr />
                <div class="mb-2">
                  <button type="button" class="btn btn-outline-primary" @click="requestCode">
                    Email me a sign-in code</button>
                  <div class="form-text">No password needed. The code goes to the email
                    address registered for your login ID.</div>
                </div>
                <div class="mb-2">
                  <a href="#/pass.reset">[Password Reset]</a>
                </div>
              </template>
              <template v-else>
                <div class="mb-2">
                  <label for="code">Sign-in code:</label>
                  <input type="text" class="form-control" v-model.trim="code" id="code"
                    ref="code" placeholder="The code from the email"
                    autocomplete="one-time-code" autocapitalize="characters" spellcheck="false" />
                  <div class="form-text">{{ codeNote }}</div>
                </div>
                <div class="mb-2">
                  <button type="submit" class="btn btn-outline-primary me-4">Sign in</button>
                  <button type="button" class="btn btn-outline-secondary" @click="usePassword">
                    Back</button>
                </div>
              </template>
            </form>
          </div>
        </div>
      </div>
      <div class="col-md-8">
        <p class="lead">A System For Managing Academic Information</p>
        <p class="text-center fw-bold text-danger" v-if="info.terms_url">
            By proceeding with the login you agree to the
            <a :href="info.terms_url" target="_blank">terms of use</a> of this service.
        </p>
        <p v-if="info.guide_url"><a :href="info.guide_url" target="_blank">User Guide</a></p>
        <p v-if="info.help_email">Contact us at:
          <a :href="'mailto:' + info.help_email">{{ info.help_email }}</a></p>
      </div>
    </div>
  </div>
</template>

<script>

export default {
  name: "Login",
  data: function() {
    return { user: {}, codeAsked: false, code: "", codeNote: "", info: {} };
  },
  mounted: function() {
    console.log("Clearing the local session storage.");
    sessionStorage.clear();
    localStorage.clear();
    this.doHttp(true, "login_info", null, (body) => { this.info = body; }, this.setStatusMessage);
  },
  methods: {
    authenticate() {
      return this.signIn("login", this.user);
    },
    signInWithCode() {
      return this.signIn("login_with_code", { login_id: this.user.login_id, code: this.code });
    },
    signIn(url, data) {
      return this.doHttp(false, url, data, (body) => this.$emit("user-logged-in", body),
        this.setStatusMessage);
    },
    async requestCode() {
      if (!this.user.login_id) {
        this.setStatusMessage("Enter your login ID first.");
        return;
      }
      // A code sent earlier may still work when no new one can be sent, so
      // the code can be entered either way.
      const showCode = (body) => {
        this.codeNote = body;
        this.code = "";
        this.codeAsked = true;
        this.$nextTick(() => this.$refs.code.focus());
      };
      await this.doHttp(false, "send_login_code", { login_id: this.user.login_id },
        showCode, showCode);
    },
    usePassword() {
      this.codeAsked = false;
    }
  }
};
</script>
