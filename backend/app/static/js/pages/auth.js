(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  const mode = app.dataset.mode;
  const user = await E.boot({ title: mode === "login" ? "login" : "register" });
  const next = () => { const n = E.param("next"); return n && n.startsWith("/") && !n.startsWith("//") ? n : null; };
  if (user) { location.href = next() || E.home(user); return; }

  if (mode === "login") {
    app.innerHTML = '<div class="panel mx-auto" style="max-width:440px"><h1 class="h2">' + esc(t("login_title")) + '</h1><form id="f" data-public novalidate>' +
      '<div class="mb-3"><label class="form-label" for="email">' + esc(t("email")) + '</label><input class="form-control" id="email" name="email" type="email" autocomplete="username" required></div>' +
      '<div class="mb-3"><label class="form-label" for="password">' + esc(t("password")) + '</label><input class="form-control" id="password" name="password" type="password" autocomplete="current-password" required></div>' +
      '<button class="btn btn-primary w-100" type="submit">' + esc(t("login")) + "</button></form>" +
      '<p class="small mt-3 mb-0">' + esc(t("no_account")) + ' <a href="/register">' + esc(t("register")) + '</a> · <a href="/register-organization">' + esc(t("register_org")) + "</a></p></div>";
    E.$("#f").onsubmit = (ev) => { ev.preventDefault(); E.submit(ev.target, async (d) => {
      const u = await E.api("/auth/login", { method: "POST", body: d }); location.href = next() || E.home(u.user || u);
    }, t("signing_in")); };
    return;
  }

  if (mode === "register-org") {
    app.innerHTML = '<div class="panel mx-auto" style="max-width:560px"><h1 class="h2">' + esc(t("register_org")) + '</h1><p class="muted">' + esc(t("org_intro")) + '</p><form id="f" data-public novalidate>' +
      [["contact_name", "contact_name", "text"], ["email", "email", "email"], ["password", "password", "password"], ["organization_name", "org_name", "text"], ["evidence_url", "evidence_url", "url"]]
        .map((f) => '<div class="mb-3"><label class="form-label" for="' + f[0] + '">' + esc(t(f[1])) + '</label><input class="form-control" id="' + f[0] + '" name="' + f[0] + '" type="' + f[2] + '" required></div>').join("") +
      '<p class="hint">' + esc(t("evidence_hint")) + '</p><button class="btn btn-primary" type="submit">' + esc(t("register")) + "</button></form></div>";
    E.$("#f").onsubmit = (ev) => { ev.preventDefault(); E.submit(ev.target, async (d) => {
      await E.api("/auth/register-organization", { method: "POST", body: d }); location.href = "/organization";
    }); };
    return;
  }

  // student registration
  app.innerHTML = '<div class="panel mx-auto" style="max-width:720px"><h1 class="h2">' + esc(t("register_title")) + '</h1><p class="muted">' + esc(t("register_intro")) + "</p>" + E.loading(2) + "</div>";
  let unis;
  try { unis = await E.ref.universities(); } catch (e) { app.innerHTML = E.errorBox(e); return; }
  app.firstElementChild.innerHTML = '<h1 class="h2">' + esc(t("register_title")) + '</h1><p class="muted">' + esc(t("register_intro")) + '</p><form id="f" data-public novalidate>' +
    '<div class="row g-3">' +
    '<div class="col-md-6"><label class="form-label" for="full_name">' + esc(t("full_name")) + '</label><input class="form-control" id="full_name" name="full_name" autocomplete="name" required></div>' +
    '<div class="col-md-6"><label class="form-label" for="email">' + esc(t("email")) + '</label><input class="form-control" id="email" name="email" type="email" autocomplete="email" required></div>' +
    '<div class="col-md-6"><label class="form-label" for="password">' + esc(t("password")) + '</label><input class="form-control" id="password" name="password" type="password" autocomplete="new-password" required><div class="hint">' + esc(t("password_hint")) + "</div></div>" +
    '<div class="col-md-6"><label class="form-label" for="university_id">' + esc(t("university")) + '</label><select class="form-select" id="university_id" name="university_id" data-num required>' + E.options(unis, "id", (u) => u.name, "", t("choose")) + "</select></div>" +
    '<div class="col-md-6"><label class="form-label" for="campus_id">' + esc(t("campus")) + '</label><select class="form-select" id="campus_id" name="campus_id" data-num required disabled></select></div>' +
    '<div class="col-md-6"><label class="form-label" for="department_id">' + esc(t("department")) + '</label><select class="form-select" id="department_id" name="department_id" data-num required disabled></select></div>' +
    '<div class="col-md-6"><label class="form-label" for="programme_id">' + esc(t("programme")) + '</label><select class="form-select" id="programme_id" name="programme_id" data-num required disabled></select></div>' +
    '<div class="col-md-3"><label class="form-label" for="degree_level">' + esc(t("degree_level")) + '</label><select class="form-select" id="degree_level" name="degree_level" required>' + E.options(E.levels.map((l) => ({ v: l })), "v", (r) => t("lvl_" + r.v), "bachelors") + "</select></div>" +
    '<div class="col-md-3"><label class="form-label" for="semester">' + esc(t("semester")) + '</label><input class="form-control" id="semester" name="semester" type="number" min="1" max="16" data-num required></div>' +
    '<div class="col-md-3"><label class="form-label" for="cgpa">' + esc(t("cgpa")) + '</label><input class="form-control" id="cgpa" name="cgpa" type="number" min="0" max="4" step="0.01" data-num><div class="hint">' + esc(t("optional")) + "</div></div>" +
    '<div class="col-12"><label class="form-label">' + esc(t("skills")) + '</label><div id="skills" data-label="' + esc(t("skills")) + '" data-placeholder="' + esc(t("tag_placeholder")) + '"></div></div>' +
    '<div class="col-12"><label class="form-label">' + esc(t("interests")) + '</label><div id="interests" data-label="' + esc(t("interests")) + '" data-placeholder="' + esc(t("tag_placeholder")) + '"></div></div>' +
    '</div><button class="btn btn-primary mt-3" type="submit">' + esc(t("create_account")) + '</button></form><p class="small mt-3 mb-0">' + esc(t("have_account")) + ' <a href="/login">' + esc(t("login")) + "</a></p>";
  const skills = E.tagInput(E.$("#skills")), interests = E.tagInput(E.$("#interests"));
  const sel = (id) => E.$("#" + id);
  let progs = [];
  async function fill(el, p, ph) { try { const rows = await p; el.innerHTML = E.options(rows, "id", (r) => r.name, "", ph); el.disabled = false; return rows; } catch (e) { E.toast(E.errText(e), "err"); return []; } }
  sel("university_id").onchange = async (ev) => {
    ["campus_id", "department_id", "programme_id"].forEach((i) => { sel(i).innerHTML = ""; sel(i).disabled = true; });
    if (!ev.target.value) return;
    const [c, d] = await Promise.all([fill(sel("campus_id"), E.ref.campuses(ev.target.value), t("choose")), fill(sel("department_id"), E.ref.departments(ev.target.value), t("choose"))]);
    if (c.length === 1) sel("campus_id").value = c[0].id;
  };
  sel("department_id").onchange = async (ev) => { sel("programme_id").innerHTML = ""; sel("programme_id").disabled = true; if (ev.target.value) progs = await fill(sel("programme_id"), E.ref.programmes(ev.target.value), t("choose")); };
  sel("programme_id").onchange = (ev) => { const p = progs.find((x) => String(x.id) === ev.target.value); if (p && E.levels.includes(p.degree_level)) sel("degree_level").value = p.degree_level; };
  E.$("#f").onsubmit = (ev) => { ev.preventDefault(); E.submit(ev.target, async (d) => {
    d.skills = skills.get(); d.interests = interests.get();
    await E.api("/auth/register", { method: "POST", body: d }); location.href = "/dashboard";
  }); };
})();
