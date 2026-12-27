(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  await E.boot({ roles: ["student", "organization", "reviewer", "university_admin", "super_admin"], title: "nav_notifications" });
  let page = 1, unread = false;
  app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t("notif_title")) + '</h1></div><div class="d-flex gap-2 flex-wrap"><button class="btn btn-outline-primary btn-sm" id="unreadBtn" aria-pressed="false">' + esc(t("only_unread")) + '</button><button class="btn btn-outline-primary btn-sm" id="readAll">' + esc(t("mark_all_read")) + '</button></div></div><div class="row g-3"><div class="col-lg-8"><div id="list"></div></div><div class="col-lg-4"><div class="panel" id="prefs">' + E.loading(1) + "</div></div></div>";
  async function run() {
    const list = E.$("#list");
    E.load(list, async () => {
      const r = await E.apiFull("/notifications", { query: { page, per_page: 10, unread: unread ? "true" : "", lang: E.lang } });
      E.refreshBell();
      if (!r.data.length) { list.innerHTML = E.empty(unread ? t("notif_none_unread") : t("notif_none"), t("notif_none_text")); return; }
      list.innerHTML = r.data.map((n) => '<div class="panel notif ' + (n.is_read ? "" : "unread") + '"><div class="d-flex justify-content-between gap-2"><b>' + esc(n.title) + '</b><span class="small muted text-nowrap">' + esc(E.fmtDateTime(n.created_at)) + "</span></div><p class=\"mb-1\">" + esc(n.body) + '</p><div class="d-flex gap-2 align-items-center small">' +
        (n.opportunity_id && n.opportunity_available ? '<a href="/opportunities/' + n.opportunity_id + '">' + esc(t("view_opportunity")) + "</a>" : (n.opportunity_id ? '<span class="muted">' + esc(t("no_longer_available")) + "</span>" : "")) +
        (n.is_read ? "" : '<button class="btn btn-link btn-sm p-0" data-read="' + n.id + '">' + esc(t("mark_read")) + "</button>") + "</div></div>").join("") + E.pager(r.meta, "data-page");
      E.$$("[data-page]", list).forEach((b) => (b.onclick = () => { page = Number(b.dataset.page); run(); }));
      E.$$("[data-read]", list).forEach((b) => (b.onclick = async () => { try { await E.api("/notifications/" + b.dataset.read + "/read", { method: "POST" }); run(); } catch (e) { E.fail(e); } }));
    });
  }
  E.$("#unreadBtn").onclick = (e) => { unread = !unread; e.target.setAttribute("aria-pressed", unread); e.target.classList.toggle("btn-primary", unread); page = 1; run(); };
  E.$("#readAll").onclick = async () => { try { await E.api("/notifications/read-all", { method: "POST", body: {} }); E.toast(t("all_read"), "good"); run(); } catch (e) { E.fail(e); } };
  E.load(E.$("#prefs"), async () => {
    const p = await E.api("/notifications/preferences");
    const sw = (k, l) => '<div class="form-check mb-1"><input class="form-check-input" type="checkbox" id="' + k + '" name="' + k + '"' + (p[k] ? " checked" : "") + '><label class="form-check-label" for="' + k + '">' + esc(t(l)) + "</label></div>";
    E.$("#prefs").innerHTML = '<h2 class="h5">' + esc(t("preferences")) + '</h2><form id="pf" novalidate>' + sw("application_updates", "pref_apps") + sw("deadline_reminders", "pref_deadlines") + sw("saved_opportunity_updates", "pref_saved") + sw("review_updates", "pref_review") + sw("email_notifications", "pref_email") +
      '<label class="form-label mt-2" for="reminder_days">' + esc(t("reminder_days")) + '</label><input class="form-control" id="reminder_days" name="reminder_days" data-list value="' + esc(p.reminder_days.join(", ")) + '"><div class="hint">' + esc(t("reminder_days_hint")) + '</div><button class="btn btn-primary btn-sm mt-3" type="submit">' + esc(t("save_changes")) + "</button></form>";
    E.$("#pf").onsubmit = (ev) => { ev.preventDefault(); E.submit(ev.target, async (d) => { d.reminder_days = (d.reminder_days || []).map(Number); await E.api("/notifications/preferences", { method: "PATCH", body: d }); E.toast(t("prefs_saved"), "good"); }); };
  });
  run();
})();
