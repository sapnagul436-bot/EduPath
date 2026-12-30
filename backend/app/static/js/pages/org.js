(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  await E.boot({ roles: ["organization"], title: "nav_org" });
  E.load(app, async () => {
    const org = await E.api("/organizations/me");
    const vs = org.verification_status;
    const msg = vs === "verified" ? ["ok", t("org_verified_msg")] : vs === "rejected" ? ["no", t("org_rejected_msg")] : ["maybe", t("org_pending_msg")];
    app.innerHTML = '<div class="pagehead"><div><h1>' + esc(org.name) + '</h1><p><span class="pill ' + msg[0] + '">' + esc(t("vs_" + vs)) + "</span> " + esc(msg[1]) + '</p></div></div><div data-pane><div class="panel"><div id="tbl"></div></div></div>' +
      (vs !== "verified" ? '<div class="panel mt-3"><h2 class="h5">' + esc(t("send_evidence")) + '</h2><form id="vf" class="row g-2" novalidate><div class="col-md-6"><label class="form-label" for="evidence_url">' + esc(t("evidence_url")) + '</label><input class="form-control" id="evidence_url" name="evidence_url" type="url"></div><div class="col-md-6"><label class="form-label" for="evidence_note">' + esc(t("notes")) + '</label><input class="form-control" id="evidence_note" name="evidence_note"></div><div class="col-12"><button class="btn btn-outline-primary" type="submit">' + esc(t("submit")) + "</button></div></form></div>" : "") +
      '<div class="panel mt-3" id="prof"></div><div class="panel mt-3" id="an"></div>';
    E.manage.table(E.$("#tbl"), { canCreate: true, onChange: loadStats });
    E.manage.orgProfile(E.$("#prof"), org, (r) => { if (r.verification_reset) location.reload(); });
    const vf = E.$("#vf"); if (vf) vf.onsubmit = (ev) => { ev.preventDefault(); E.submit(ev.target, async (d) => { await E.api("/organizations/me/verification", { method: "POST", body: d }); E.toast(t("evidence_sent"), "good"); }); };
    async function loadStats() { try { const d = await E.api("/analytics/overview"); E.$("#an").innerHTML = '<h2 class="h5">' + esc(t("an_your")) + '</h2><div class="row g-3">' + E.stat(d.opportunities.total, t("an_total")) + E.stat(d.opportunities.published, t("an_published")) + E.stat((d.review_queue.pending_review || 0) + (d.review_queue.under_review || 0), t("an_in_review")) + E.stat(d.opportunities.closing_in_7_days, t("an_closing")) + "</div>"; } catch (e) { /* optional */ } }
    loadStats();
  });
})();
