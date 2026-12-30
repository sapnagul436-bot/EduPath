(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  await E.boot({ roles: ["student"], title: "nav_profile" });
  E.load(app, async () => {
    const p = await E.api("/students/me");
    const [deps, progs, camps] = await Promise.all([E.ref.departments(p.university_id), E.ref.programmes(p.department_id), E.ref.campuses(p.university_id)]);
    const g = (k) => (p[k] == null ? "" : p[k]);
    const inp = (name, label, type, extra) => '<div class="col-md-6"><label class="form-label" for="' + name + '">' + esc(t(label)) + '</label><input class="form-control" id="' + name + '" name="' + name + '" type="' + (type || "text") + '" value="' + esc(g(name)) + '" ' + (extra || "") + "></div>";
    app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t("profile_title")) + "</h1><p>" + esc(t("profile_text")) + '</p></div><div class="stat"><div class="v" id="pct">' + p.completion.percent + '%</div><div class="l">' + esc(t("profile_complete")) + "</div></div></div>" +
      '<form id="f" class="panel" novalidate><h2 class="h4">' + esc(t("academic")) + '</h2><div class="row g-3">' + inp("full_name", "full_name") + inp("phone", "phone", "tel") +
      '<div class="col-md-6"><label class="form-label" for="campus_id">' + esc(t("campus")) + '</label><select class="form-select" id="campus_id" name="campus_id" data-num>' + E.options(camps, "id", (c) => c.name, p.campus_id) + "</select></div>" +
      '<div class="col-md-6"><label class="form-label" for="department_id">' + esc(t("department")) + '</label><select class="form-select" id="department_id" name="department_id" data-num>' + E.options(deps, "id", (d) => d.name, p.department_id) + "</select></div>" +
      '<div class="col-md-6"><label class="form-label" for="programme_id">' + esc(t("programme")) + '</label><select class="form-select" id="programme_id" name="programme_id" data-num>' + E.options(progs, "id", (d) => d.name, p.programme_id) + "</select></div>" +
      '<div class="col-md-6"><label class="form-label" for="degree_level">' + esc(t("degree_level")) + '</label><select class="form-select" id="degree_level" name="degree_level">' + E.options(E.levels.map((l) => ({ v: l })), "v", (r) => t("lvl_" + r.v), p.degree_level) + "</select></div>" +
      inp("semester", "semester", "number", 'min="1" max="16" data-num') + inp("cgpa", "cgpa", "number", 'min="0" max="4" step="0.01" data-num') +
      '<div class="col-12"><label class="form-label" for="career_goals">' + esc(t("career_goals")) + '</label><textarea class="form-control" id="career_goals" name="career_goals" rows="3" maxlength="1000">' + esc(g("career_goals")) + "</textarea></div>" +
      inp("preferred_location", "preferred_location") + inp("linkedin_url", "linkedin", "url") + inp("github_url", "github", "url") + inp("portfolio_url", "portfolio", "url") +
      '<div class="col-12"><label class="form-label">' + esc(t("skills")) + '</label><div id="skills" data-placeholder="' + esc(t("tag_placeholder")) + '" data-label="' + esc(t("skills")) + '"></div></div>' +
      '<div class="col-12"><label class="form-label">' + esc(t("interests")) + '</label><div id="interests" data-placeholder="' + esc(t("tag_placeholder")) + '" data-label="' + esc(t("interests")) + '"></div></div>' +
      '<div class="col-12 form-check ms-2"><input class="form-check-input" type="checkbox" id="email_notifications" name="email_notifications"' + (p.email_notifications ? " checked" : "") + '><label class="form-check-label" for="email_notifications">' + esc(t("email_notifs")) + "</label></div></div>" +
      '<button class="btn btn-primary mt-3" type="submit">' + esc(t("save_changes")) + "</button></form>";
    const skills = E.tagInput(E.$("#skills"), p.skills), interests = E.tagInput(E.$("#interests"), p.interests);
    E.$("#department_id").onchange = async (ev) => { const r = await E.ref.programmes(ev.target.value); E.$("#programme_id").innerHTML = E.options(r, "id", (d) => d.name, "", t("choose")); };
    E.$("#programme_id").onchange = async (ev) => { const r = await E.ref.programmes(E.$("#department_id").value); const x = r.find((q) => String(q.id) === ev.target.value); if (x && E.levels.includes(x.degree_level)) E.$("#degree_level").value = x.degree_level; };
    E.$("#f").onsubmit = (ev) => { ev.preventDefault(); E.submit(ev.target, async (d) => {
      await E.api("/students/me", { method: "PATCH", body: d });
      await E.api("/students/me/skills", { method: "PUT", body: { names: skills.get() } });
      const r = await E.api("/students/me/interests", { method: "PUT", body: { names: interests.get() } });
      E.$("#pct").textContent = (r.completion ? r.completion.percent : p.completion.percent) + "%";
      E.toast(t("profile_saved"), "good");
    }); };
  });
})();
