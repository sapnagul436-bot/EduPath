(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  await E.boot({ roles: ["student"], title: "nav_apps" });
  const ST = ["interested", "planning_to_apply", "applied", "under_review", "accepted", "rejected"];
  let page = 1, status = "";
  app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t("apps_title")) + "</h1><p>" + esc(t("apps_text")) + '</p></div></div><div class="panel small" role="note"><b>' + esc(t("tracker_honest_title")) + "</b> " + esc(t("tracker_honest")) +
    '</div><div id="tabs" class="d-flex gap-1 flex-wrap my-3"></div><div id="list"></div>';
  async function run() {
    const list = E.$("#list");
    E.load(list, async () => {
      const r = await E.apiFull("/applications", { query: { page, per_page: 8, status } });
      const c = r.meta.counts_by_status || {};
      E.$("#tabs").innerHTML = [""].concat(ST).map((s) => '<button class="btn btn-sm ' + (s === status ? "btn-primary" : "btn-outline-primary") + '" data-s="' + s + '">' + esc(s ? t("st_" + s) + " (" + (c[s] || 0) + ")" : t("all")) + "</button>").join("");
      E.$$("#tabs [data-s]").forEach((b) => (b.onclick = () => { status = b.dataset.s; page = 1; run(); }));
      if (!r.data.length) { list.innerHTML = E.empty(t("apps_none"), t("apps_none_text"), '<a class="btn btn-primary btn-sm" href="/opportunities">' + esc(t("browse")) + "</a>"); return; }
      list.innerHTML = r.data.map((a) => E.oppCard(a.opportunity, { unavailable: a.opportunity.availability === "unavailable", actions:
        '<select class="form-select form-select-sm w-auto" data-st="' + a.id + '" aria-label="' + esc(t("my_status")) + '">' + ST.map((s) => '<option value="' + s + '"' + (s === a.status ? " selected" : "") + ">" + esc(t("st_" + s)) + "</option>").join("") + "</select>" +
        '<button class="btn btn-outline-primary btn-sm" data-edit="' + a.id + '">' + esc(t("notes_dates")) + '</button><button class="btn btn-link btn-sm" data-hist="' + a.id + '">' + esc(t("history")) + '</button><button class="btn btn-link btn-sm text-danger" data-del="' + a.id + '">' + esc(t("remove")) + "</button>" +
        '<div class="w-100 small muted">' + (a.applied_on ? esc(t("applied_on")) + ": " + esc(E.fmtDate(a.applied_on)) + " · " : "") + (a.personal_deadline ? esc(t("my_deadline")) + ": " + esc(E.fmtDate(a.personal_deadline)) : "") + (a.notes ? "<br>" + esc(a.notes) : "") + '</div><div class="w-100" id="x' + a.id + '"></div>' })).join("") + E.pager(r.meta, "data-page");
      E.$$("[data-page]", list).forEach((b) => (b.onclick = () => { page = Number(b.dataset.page); run(); }));
      E.$$("[data-st]", list).forEach((s) => (s.onchange = async () => { try { await E.api("/applications/" + s.dataset.st, { method: "PATCH", body: { status: s.value } }); E.toast(t("status_updated"), "good"); run(); } catch (e) { E.fail(e); run(); } }));
      E.$$("[data-del]", list).forEach((b) => (b.onclick = async () => { if (!confirm(t("confirm_remove"))) return; try { await E.api("/applications/" + b.dataset.del, { method: "DELETE" }); E.toast(t("removed"), "good"); run(); } catch (e) { E.fail(e); } }));
      E.$$("[data-hist]", list).forEach((b) => (b.onclick = async () => { const box = E.$("#x" + b.dataset.hist); try { const d = await E.api("/applications/" + b.dataset.hist); box.innerHTML = '<ul class="small mt-2 mb-0">' + (d.history || []).map((h) => "<li>" + esc(E.fmtDateTime(h.changed_at || h.created_at)) + ": " + esc((h.from_status ? t("st_" + h.from_status) + " → " : "") + t("st_" + h.to_status)) + (h.note ? " — " + esc(h.note) : "") + "</li>").join("") + "</ul>"; } catch (e) { E.fail(e); } }));
      E.$$("[data-edit]", list).forEach((b) => (b.onclick = () => {
        const a = r.data.find((x) => String(x.id) === b.dataset.edit), box = E.$("#x" + a.id);
        box.innerHTML = '<form class="row g-2 mt-1" novalidate><div class="col-12"><label class="form-label small" for="n' + a.id + '">' + esc(t("notes")) + '</label><textarea class="form-control" id="n' + a.id + '" name="notes" rows="2" maxlength="2000">' + esc(a.notes || "") + '</textarea></div>' +
          '<div class="col-6"><label class="form-label small" for="d' + a.id + '">' + esc(t("my_deadline")) + '</label><input class="form-control" id="d' + a.id + '" name="personal_deadline" type="date" value="' + esc(a.personal_deadline || "") + '"></div>' +
          '<div class="col-6"><label class="form-label small" for="o' + a.id + '">' + esc(t("applied_on")) + '</label><input class="form-control" id="o' + a.id + '" name="applied_on" type="date" value="' + esc(a.applied_on || "") + '"></div><div class="col-12"><button class="btn btn-primary btn-sm" type="submit">' + esc(t("save_changes")) + "</button></div></form>";
        box.querySelector("form").onsubmit = (ev) => { ev.preventDefault(); const f = ev.target; E.submit(f, async (d) => { const body = { notes: d.notes || "", personal_deadline: d.personal_deadline || null, applied_on: d.applied_on || null }; await E.api("/applications/" + a.id, { method: "PATCH", body }); E.toast(t("saved_ok"), "good"); run(); }); };
      }));
    });
  }
  run();
})();
