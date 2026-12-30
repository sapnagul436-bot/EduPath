(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  const user = await E.boot({ title: "nav_discover" });
  const isStudent = user && user.role === "student";
  const [cats, unis] = await Promise.all([E.ref.categories().catch(() => []), E.ref.universities().catch(() => [])]);
  const F = ["q", "category", "university_id", "department_id", "degree_level", "semester", "location_type", "sort"];
  const init = {}; F.forEach((k) => (init[k] = E.param(k) || ""));
  app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t("discover_title")) + "</h1><p>" + esc(t("discover_text")) + '</p></div></div><div class="row g-3"><div class="col-lg-3"><form id="f" class="panel" role="search">' +
    '<div class="mb-2"><label class="form-label" for="q">' + esc(t("search")) + '</label><input class="form-control" id="q" name="q" type="search" value="' + esc(init.q) + '"></div>' +
    '<div class="mb-2"><label class="form-label" for="category">' + esc(t("category")) + '</label><select class="form-select" id="category" name="category">' + E.options(cats, "slug", E.catName, init.category, t("all")) + "</select></div>" +
    '<div class="mb-2"><label class="form-label" for="university_id">' + esc(t("university")) + '</label><select class="form-select" id="university_id" name="university_id">' + E.options(unis, "id", (u) => u.name, init.university_id, t("all")) + "</select></div>" +
    '<div class="mb-2"><label class="form-label" for="department_id">' + esc(t("department")) + '</label><select class="form-select" id="department_id" name="department_id"><option value="">' + esc(t("all")) + "</option></select></div>" +
    '<div class="mb-2"><label class="form-label" for="degree_level">' + esc(t("degree_level")) + '</label><select class="form-select" id="degree_level" name="degree_level">' + E.options(E.levels.map((l) => ({ v: l })), "v", (r) => t("lvl_" + r.v), init.degree_level, t("all")) + "</select></div>" +
    '<div class="mb-2"><label class="form-label" for="semester">' + esc(t("semester")) + '</label><input class="form-control" id="semester" name="semester" type="number" min="1" max="16" value="' + esc(init.semester) + '"></div>' +
    '<div class="mb-2"><label class="form-label" for="location_type">' + esc(t("location")) + '</label><select class="form-select" id="location_type" name="location_type">' + E.options(["online", "onsite", "hybrid"].map((v) => ({ v })), "v", (r) => t("loc_" + r.v), init.location_type, t("all")) + "</select></div>" +
    '<div class="mb-3"><label class="form-label" for="sort">' + esc(t("sort")) + '</label><select class="form-select" id="sort" name="sort">' + E.options([{ v: "latest" }, { v: "deadline" }].concat(isStudent ? [{ v: "relevance" }] : []), "v", (r) => t("sort_" + r.v), init.sort || "latest") + "</select></div>" +
    '<button class="btn btn-primary w-100" type="submit">' + esc(t("apply_filters")) + '</button><button class="btn btn-link w-100 mt-1" type="button" id="reset">' + esc(t("reset")) + '</button></form></div>' +
    '<div class="col-lg-9"><div id="count" class="small muted mb-2" aria-live="polite"></div><div id="list"></div></div></div>';
  const form = E.$("#f");
  async function loadDepts(uid, keep) {
    const el = E.$("#department_id");
    el.innerHTML = '<option value="">' + esc(t("all")) + "</option>";
    if (!uid) return;
    try { el.innerHTML = E.options(await E.ref.departments(uid), "id", (d) => d.name, keep, t("all")); } catch (e) { /* filter stays empty */ }
  }
  await loadDepts(init.university_id, init.department_id);
  E.$("#university_id").onchange = (ev) => loadDepts(ev.target.value, "");

  let page = 1;
  async function run() {
    const q = {}; new FormData(form).forEach((v, k) => { if (v) q[k] = v; });
    history.replaceState(null, "", location.pathname + E.qs(q));
    const list = E.$("#list");
    E.load(list, async () => {
      const r = await E.apiFull("/opportunities", { query: Object.assign({ page, per_page: 10 }, q) });
      E.$("#count").textContent = r.meta.total ? t("results_count", { n: r.meta.total }) : "";
      const fell = r.meta.sort_fallback || r.meta.relevance_note;
      list.innerHTML = (fell ? '<p class="hint">' + esc(typeof fell === "string" ? fell : t("relevance_fallback")) + "</p>" : "") +
        (r.data.length ? r.data.map((o) => E.oppCard(o, { score: o.relevance_score, eligibility: o.eligibility_status })).join("") + E.pager(r.meta, "data-page")
          : E.empty(t("no_results"), t("no_results_text"), '<button class="btn btn-outline-primary btn-sm" id="reset2">' + esc(t("reset")) + "</button>"));
      E.$$("[data-page]", list).forEach((b) => (b.onclick = () => { page = Number(b.dataset.page); run(); window.scrollTo({ top: 0 }); }));
      const r2 = E.$("#reset2"); if (r2) r2.onclick = reset;
    });
  }
  function reset() { form.reset(); E.$$("select,input", form).forEach((i) => { if (i.type !== "submit") i.value = ""; }); E.$("#sort").value = "latest"; loadDepts("", ""); page = 1; run(); }
  form.onsubmit = (ev) => { ev.preventDefault(); page = 1; run(); };
  E.$("#reset").onclick = reset;
  run();
})();
