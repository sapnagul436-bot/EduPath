(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  const sup = app.dataset.mode === "super";
  const user = await E.boot({ roles: [sup ? "super_admin" : "university_admin"], title: sup ? "nav_super" : "nav_admin" });
  app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t(sup ? "super_title" : "admin_title")) + "</h1><p>" + esc(t(sup ? "super_text" : "admin_text")) + '</p></div></div><div id="an">' + E.loading(2) + '</div><div class="panel mt-3"><h2 class="h4">' + esc(t("opportunities")) + '</h2><div data-pane><div id="tbl"></div></div></div>' +
    '<div class="panel"><h2 class="h4">' + esc(t(sup ? "orgs_title" : "org_queue")) + '</h2><div id="orgs"></div></div>' + '<div class="panel mt-3"><h2 class="h4">' + esc(t("cat_title")) + '</h2><p class="muted">' + esc(t("cat_text")) + '</p><div id="cats"></div></div>' + (sup ? '<div class="panel"><h2 class="h4">' + esc(t("universities")) + '</h2><div id="unis"></div></div>' : "");
  async function stats() { try { E.$("#an").innerHTML = E.manage.analytics(await E.api("/analytics/overview")); } catch (e) { E.$("#an").innerHTML = E.errorBox(e); } }
  E.manage.table(E.$("#tbl"), { canCreate: true, onChange: stats });
  if (sup) E.manage.orgTable(E.$("#orgs"), stats); else E.$("#orgs").closest(".panel").remove();
  E.manage.categories(E.$("#cats"), sup);
  if (sup) E.api("/universities").then((u) => (E.$("#unis").innerHTML = '<div class="table-responsive"><table class="tbl"><thead><tr><th>' + esc(t("university")) + "</th><th>" + esc(t("city")) + "</th><th>" + esc(t("status")) + "</th></tr></thead><tbody>" + u.map((x) => "<tr><td>" + esc(x.name) + " (" + esc(x.short_name) + ")</td><td>" + esc(x.city || "") + "</td><td>" + esc(x.status) + "</td></tr>").join("") + "</tbody></table></div>")).catch(() => {});
  stats();
})();
