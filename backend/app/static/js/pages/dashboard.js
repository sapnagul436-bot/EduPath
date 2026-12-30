(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  const user = await E.boot({ roles: ["student"], title: "nav_home" });
  app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t("welcome", { name: user.full_name.split(" ")[0] })) + "</h1><p>" + esc(t("dash_text")) + '</p></div></div><div id="top" class="row g-3 mb-3"></div><div class="row g-3"><div class="col-lg-7"><div class="panel"><h2 class="h4">' + esc(t("top_matches")) +
    '</h2><div id="recs">' + E.loading(2) + '</div><a href="/recommendations">' + esc(t("see_all")) + '</a></div></div><div class="col-lg-5"><div class="panel"><h2 class="h4">' + esc(t("closing_soon")) + '</h2><div id="soon">' + E.loading(2) +
    '</div></div><div class="panel"><h2 class="h4">' + esc(t("nav_apps")) + '</h2><div id="apps">' + E.loading(1) + "</div></div></div></div>";
  const [prof, apps, unread] = await Promise.all([E.api("/students/me").catch(() => null), E.apiFull("/applications", { query: { per_page: 1 } }).catch(() => null), E.api("/notifications/unread-count").catch(() => null)]);
  const pc = prof ? prof.completion : null;
  E.$("#top").innerHTML = (pc ? '<div class="col-md-6"><div class="stat"><div class="v">' + pc.percent + '%</div><div class="l">' + esc(t("profile_complete")) + (pc.missing.length ? " · " + esc(t("missing") + ": " + pc.missing.map(E.field).join(", ")) + ' · <a href="/profile">' + esc(t("complete_profile")) + "</a>" : "") + "</div></div></div>" : "") +
    '<div class="col-6 col-md-3"><div class="stat"><div class="v">' + (apps ? apps.meta.total : "–") + '</div><div class="l">' + esc(t("tracked")) + '</div></div></div><div class="col-6 col-md-3"><a class="text-decoration-none text-reset" href="/notifications"><div class="stat"><div class="v">' + (unread ? unread.unread : "–") + '</div><div class="l">' + esc(t("unread")) + "</div></div></a></div>";
  E.api("/recommendations", { query: { limit: 4, language: E.lang } }).then((r) => {
    E.$("#recs").innerHTML = r.length ? r.map((x) => E.oppCard(x.opportunity, { eligibility: x.eligibility_status, score: x.relevance_score, why: x.explanation })).join("") : E.empty(t("recs_none"), t("recs_none_text"), '<a class="btn btn-outline-primary btn-sm" href="/profile">' + esc(t("complete_profile")) + "</a>");
  }).catch((e) => (E.$("#recs").innerHTML = E.errorBox(e)));
  E.api("/recommendations", { query: { mode: "deadline", limit: 4, language: E.lang } }).then((r) => {
    E.$("#soon").innerHTML = r.length ? r.map((x) => E.oppCard(x.opportunity, { eligibility: x.eligibility_status })).join("") : '<p class="muted mb-0">' + esc(t("nothing_closing")) + "</p>";
  }).catch((e) => (E.$("#soon").innerHTML = E.errorBox(e)));
  if (apps) {
    const c = apps.meta.counts_by_status || {};
    E.$("#apps").innerHTML = apps.meta.total ? Object.keys(c).filter((k) => c[k]).map((k) => '<span class="pill plain me-1">' + esc(t("st_" + k) + ": " + c[k]) + "</span>").join("") + '<p class="hint mt-2 mb-0">' + esc(t("tracker_honest")) + "</p>" : E.empty(t("apps_none"), t("apps_none_text"));
  }
})();
