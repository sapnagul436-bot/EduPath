(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  await E.boot({ roles: ["student"], title: "nav_recs" });
  const MODES = ["personalized", "deadline", "department", "cross_disciplinary", "saved", "latest"];
  let mode = E.param("mode") || "personalized", inc = false, cat = "";
  const cats = await E.ref.categories().catch(() => []);
  app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t("recs_title")) + "</h1><p>" + esc(t("recs_text")) + '</p></div></div><div class="panel d-flex flex-wrap gap-3 align-items-end">' +
    '<div><label class="form-label" for="mode">' + esc(t("rec_mode")) + '</label><select id="mode" class="form-select">' + E.options(MODES.map((v) => ({ v })), "v", (r) => t("mode_" + r.v), mode) + "</select></div>" +
    '<div><label class="form-label" for="cat">' + esc(t("category")) + '</label><select id="cat" class="form-select">' + E.options(cats, "slug", E.catName, "", t("all")) + "</select></div>" +
    '<div class="form-check mb-2"><input class="form-check-input" type="checkbox" id="inc"><label class="form-check-label" for="inc">' + esc(t("include_ineligible")) + '</label></div></div><div id="list" class="mt-3"></div>';
  async function run() {
    const list = E.$("#list");
    E.load(list, async () => {
      const r = await E.apiFull("/recommendations", { query: { mode, limit: 20, include_ineligible: inc ? "true" : "", category: cat, language: E.lang } });
      if (!r.data.length) { list.innerHTML = E.empty(t("recs_none"), mode === "saved" ? t("recs_none_saved") : t("recs_none_text"), '<a class="btn btn-outline-primary btn-sm" href="/profile">' + esc(t("complete_profile")) + "</a>"); return; }
      list.innerHTML = '<p class="hint">' + esc(t("recs_honest")) + "</p>" + r.data.map((x) => {
        const o = x.opportunity;
        const extras = [x.matching_skills.length ? t("matching_skills") + ": " + x.matching_skills.join(", ") : "", x.matching_interests.length ? t("matching_interests") + ": " + x.matching_interests.join(", ") : ""].filter(Boolean).join(" · ");
        return E.oppCard(o, { eligibility: x.eligibility_status, score: x.relevance_score, why: x.explanation + (extras ? "\n" + extras : "") });
      }).join("");
    });
  }
  E.$("#mode").onchange = (e) => { mode = e.target.value; run(); };
  E.$("#cat").onchange = (e) => { cat = e.target.value; run(); };
  E.$("#inc").onchange = (e) => { inc = e.target.checked; run(); };
  run();
})();
