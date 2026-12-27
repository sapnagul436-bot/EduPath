(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  const oid = Number(location.pathname.split("/").pop());
  const user = await E.boot({ title: "nav_discover" });
  const isStudent = user && user.role === "student";
  E.load(app, async () => {
    const [o, state, rec] = await Promise.all([
      E.api("/opportunities/" + oid),
      isStudent ? E.api("/me/opportunity-state/" + oid).catch(() => null) : null,
      isStudent ? E.api("/recommendations/" + oid, { query: { language: E.lang } }).catch(() => null) : null,
    ]);
    const L = (k, v) => (v ? '<dt class="col-sm-4">' + esc(t(k)) + '</dt><dd class="col-sm-8">' + esc(v) + "</dd>" : "");
    const list = (a) => (a && a.length ? a.join(", ") : "");
    const open = E.daysLeft(o.deadline) === null || E.daysLeft(o.deadline) >= 0;
    document.title = o.title + " · EduPath";
    app.innerHTML = '<p class="small"><a href="/opportunities">' + esc(t("back_to_list")) + '</a></p><div class="row g-3"><div class="col-lg-8"><div class="panel">' +
      '<div class="d-flex gap-2 flex-wrap mb-2"><span class="pill info">' + esc(E.catName(o.category)) + "</span>" +
      (o.verified ? '<span class="pill ok">' + esc(t("verified")) + "</span>" : '<span class="pill maybe">' + esc(t("not_verified")) + "</span>") +
      (o.status !== "published" ? '<span class="pill plain">' + esc(t("st_" + o.status)) + "</span>" : "") + "</div>" +
      "<h1>" + esc(o.title) + '</h1><p class="muted">' + esc(o.provider_name || "") + "</p>" + (o.summary ? '<p class="fs-5">' + esc(o.summary) + "</p>" : "") +
      (o.description ? '<div style="white-space:pre-wrap">' + esc(o.description) + "</div>" : "") + "</div>" +
      '<div class="panel"><h2 class="h4">' + esc(t("eligibility")) + '</h2><dl class="row mb-0">' + L("deadline", o.deadline ? E.fmtDate(o.deadline) : "") + L("min_cgpa", o.min_cgpa != null ? o.min_cgpa : "") +
      L("degree_levels", list((o.eligible_degree_levels || []).map((l) => t("lvl_" + l)))) + L("semesters", list(o.eligible_semesters)) + L("required_skills", list(o.required_skills)) + L("preferred_skills", list(o.preferred_skills)) +
      L("eligibility_notes", o.eligibility_criteria) + L("documents", o.required_documents) + L("benefits", o.benefits) + L("financial_support", o.financial_support) + L("language_req", o.language_requirements) +
      L("location", [o.city, o.country, o.location_type && t("loc_" + o.location_type)].filter(Boolean).join(", ")) + "</dl></div></div>" +
      '<div class="col-lg-4"><div class="panel">' + E.tab(o.deadline, !open).replace('class="tab', 'class="tab mb-3 py-3 rounded') +
      (rec ? '<div class="mb-3">' + E.eligPill(rec.eligibility_status) + ' <span class="score ms-2">' + Math.round(rec.relevance_score) + '</span><span class="small muted">/100</span><p class="small mt-2 mb-0">' + esc(rec.explanation) + "</p></div>" : "") +
      '<div id="acts" class="d-grid gap-2"></div>' + ((o.application_url || o.source_url) ? '<hr><p class="small mb-1">' + esc(t("apply_on_site")) + '</p><a class="btn btn-outline-primary w-100" target="_blank" rel="noopener noreferrer" href="' + esc(o.application_url || o.source_url) + '">' + esc(t("open_official")) + '</a><p class="hint mt-2 mb-0">' + esc(t("tracker_honest")) + "</p>" : "") + "</div>" +
      '<div id="related" class="mt-3"></div></div></div>';
    if (isStudent && state) {
      const acts = E.$("#acts");
      const draw = () => {
        acts.innerHTML = '<button class="btn ' + (state.saved ? "btn-outline-primary" : "btn-primary") + '" id="saveBtn">' + esc(t(state.saved ? "unsave" : "save")) + "</button>" +
          (state.tracker_id ? '<label class="form-label mb-0 mt-2" for="trk">' + esc(t("my_status")) + '</label><select id="trk" class="form-select">' + ["interested", "planning_to_apply", "applied", "under_review", "accepted", "rejected"].map((s) => '<option value="' + s + '"' + (s === state.tracker_status ? " selected" : "") + ">" + esc(t("st_" + s)) + "</option>").join("") + '</select><a class="small" href="/applications">' + esc(t("nav_apps")) + "</a>"
            : '<button class="btn btn-outline-primary" id="trackBtn">' + esc(t("track_this")) + "</button>");
        E.$("#saveBtn").onclick = async () => { try { if (state.saved) await E.api("/saved/" + oid, { method: "DELETE" }); else await E.api("/saved", { method: "POST", body: { opportunity_id: oid } }); state.saved = !state.saved; E.toast(t(state.saved ? "saved_ok" : "unsaved_ok"), "good"); draw(); } catch (e) { E.fail(e); } };
        const tb = E.$("#trackBtn"); if (tb) tb.onclick = async () => { try { const r = await E.api("/applications", { method: "POST", body: { opportunity_id: oid, status: "interested" } }); state.tracker_id = r.id; state.tracker_status = r.status; E.toast(t("tracking_ok"), "good"); draw(); } catch (e) { E.fail(e); } };
        const ts = E.$("#trk"); if (ts) ts.onchange = async (ev) => { try { const r = await E.api("/applications/" + state.tracker_id, { method: "PATCH", body: { status: ev.target.value } }); state.tracker_status = r.status; E.toast(t("status_updated"), "good"); } catch (e) { E.fail(e); ev.target.value = state.tracker_status; } };
      };
      draw();
    }
    E.api("/opportunities/" + oid + "/related").then((rel) => { if (rel.length) E.$("#related").innerHTML = '<h2 class="h5">' + esc(t("related")) + "</h2>" + rel.slice(0, 3).map((r) => E.oppCard(r)).join(""); }).catch(() => {});
  });
})();
