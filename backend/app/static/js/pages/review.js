(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  await E.boot({ roles: ["reviewer"], title: "nav_review" });
  app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t("review_title")) + "</h1><p>" + esc(t("review_text")) + '</p></div></div><div id="an">' + E.loading(1) + '</div><div class="panel"><h2 class="h4">' + esc(t("opportunities")) + '</h2><div data-pane><div id="tbl"></div></div></div><div class="panel"><h2 class="h4">' + esc(t("org_queue")) + '</h2><div id="orgs"></div></div>';
  async function stats() { try { const d = await E.api("/analytics/overview"); const q = d.review_queue; E.$("#an").innerHTML = '<div class="row g-3 mb-3">' + ["pending_review", "under_review", "verified", "approved"].map((s) => '<div class="col-6 col-md-3"><button class="stat w-100 text-start" data-q="' + s + '"><div class="v">' + q[s] + '</div><div class="l">' + esc(t("st_" + s)) + "</div></button></div>").join("") + "</div>"; E.$$("[data-q]").forEach((b) => (b.onclick = () => tbl.setStatus(b.dataset.q))); } catch (e) { E.$("#an").innerHTML = E.errorBox(e); } }
  const tbl = E.manage.table(E.$("#tbl"), { status: "pending_review", onChange: stats });
  // Only ask for the organization queue when the role has the permission; otherwise the probe logs a 403 on every visit.
  const perms = (E.user && E.user.permissions) || [];
  if (perms.includes("*") || perms.includes("organization.manage")) E.manage.orgQueue(E.$("#orgs"), stats);
  else E.$("#orgs").closest(".panel").remove();
  stats();
})();
