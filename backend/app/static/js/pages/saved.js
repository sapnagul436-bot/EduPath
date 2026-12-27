(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  await E.boot({ roles: ["student"], title: "nav_saved" });
  let page = 1, avail = "all";
  app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t("saved_title")) + "</h1><p>" + esc(t("saved_text")) + '</p></div><div><label class="form-label" for="av">' + esc(t("availability")) + '</label><select id="av" class="form-select">' +
    E.options(["all", "open", "closed", "unavailable"].map((v) => ({ v })), "v", (r) => t("av_" + r.v), "all") + '</select></div></div><div id="list"></div>';
  async function run() {
    const list = E.$("#list");
    E.load(list, async () => {
      const r = await E.apiFull("/saved", { query: { page, per_page: 10, availability: avail } });
      if (!r.data.length) { list.innerHTML = E.empty(t("saved_none"), t("saved_none_text"), '<a class="btn btn-primary btn-sm" href="/opportunities">' + esc(t("browse")) + "</a>"); return; }
      list.innerHTML = r.data.map((s) => E.oppCard(s.opportunity, { unavailable: s.opportunity.availability === "unavailable",
        actions: '<button class="btn btn-outline-primary btn-sm" data-unsave="' + s.opportunity.id + '">' + esc(t("unsave")) + "</button>" + (s.application ? '<span class="pill info">' + esc(t("st_" + s.application.status)) + "</span>" : "") +
          (s.opportunity.availability !== "open" ? '<span class="pill plain">' + esc(t("av_" + s.opportunity.availability)) + "</span>" : "") })).join("") + E.pager(r.meta, "data-page");
      E.$$("[data-page]", list).forEach((b) => (b.onclick = () => { page = Number(b.dataset.page); run(); }));
      E.$$("[data-unsave]", list).forEach((b) => (b.onclick = async () => { try { await E.api("/saved/" + b.dataset.unsave, { method: "DELETE" }); E.toast(t("unsaved_ok"), "good"); run(); } catch (e) { E.fail(e); } }));
    });
  }
  E.$("#av").onchange = (e) => { avail = e.target.value; page = 1; run(); };
  run();
})();
