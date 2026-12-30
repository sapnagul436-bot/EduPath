(async function () {
  const E = window.EduPath, t = E.t, esc = E.esc, app = E.app();
  await E.boot({ roles: null, title: "nav_reports" });
  app.innerHTML = '<div class="pagehead"><div><h1>' + esc(t("reports_title")) + "</h1><p>" + esc(t("reports_text")) + '</p></div></div>' +
    '<div class="panel mb-3"><div class="row g-2 align-items-end"><div class="col-6 col-md-3"><label class="form-label" for="rf">' + esc(t("rep_from")) + '</label><input class="form-control" type="date" id="rf"></div>' +
    '<div class="col-6 col-md-3"><label class="form-label" for="rt">' + esc(t("rep_to")) + '</label><input class="form-control" type="date" id="rt"></div></div><div class="small muted mt-2" id="rerr" role="alert"></div></div><div id="reps">' + E.loading(2) + "</div>";
  const key = (k) => k.replace(/-/g, "_");
  const name = (r) => (E.hasKey("rep_t_" + key(r.key)) ? t("rep_t_" + key(r.key)) : r.title);
  const desc = (r) => (E.hasKey("rep_d_" + key(r.key)) ? t("rep_d_" + key(r.key)) : r.description);
  const range = () => {
    const f = E.$("#rf").value, to = E.$("#rt").value; E.$("#rerr").textContent = "";
    if (f && to && f > to) { E.$("#rerr").textContent = t("rep_from") + " > " + t("rep_to"); return null; }
    return (f ? "&from=" + f : "") + (to ? "&to=" + to : "");
  };
  E.load(E.$("#reps"), async () => {
    const list = await E.api("/reports");
    if (!list.length) { E.$("#reps").innerHTML = E.empty(t("rep_none")); return; }
    E.$("#reps").innerHTML = list.map((r) => '<div class="panel mb-3" data-r="' + esc(r.key) + '"><h2 class="h5">' + esc(name(r)) + '</h2><p class="muted mb-2">' + esc(desc(r)) + '</p><p class="small muted">' + esc(t("rep_filter", { field: E.hasKey("rdf_" + r.date_filter.replace(/ /g, "_")) ? t("rdf_" + r.date_filter.replace(/ /g, "_")) : r.date_filter })) + '</p>' +
      '<div class="d-flex gap-2 flex-wrap"><a class="btn btn-primary btn-sm" data-f="csv" href="#">' + esc(t("rep_csv")) + '</a><a class="btn btn-outline-primary btn-sm" data-f="xlsx" href="#">' + esc(t("rep_excel")) + '</a><button class="btn btn-link btn-sm" data-prev type="button">' + esc(t("rep_preview")) + '</button></div><div class="mt-3" data-out></div></div>').join("");
    E.$$("[data-r]").forEach((card) => {
      const k = card.dataset.r;
      E.$$("[data-f]", card).forEach((a) => (a.onclick = (ev) => { const q = range(); if (q === null) { ev.preventDefault(); return; } a.href = "/api/v1/reports/" + encodeURIComponent(k) + "?format=" + a.dataset.f + q; }));
      card.querySelector("[data-prev]").onclick = async () => {
        const q = range(); if (q === null) return; const out = card.querySelector("[data-out]"); out.innerHTML = E.loading(1);
        try {
          const d = await E.api("/reports/" + encodeURIComponent(k), { query: Object.fromEntries(new URLSearchParams("format=json" + q)) });
          if (!d.rows.length) { out.innerHTML = '<p class="muted">' + esc(t("rep_nodata")) + "</p>"; return; }
          const rows = d.rows.slice(0, 20);
          out.innerHTML = '<p class="small muted">' + esc(t("rep_rows", { n: d.rows.length })) + (d.truncated ? " · " + esc(t("rep_truncated", { n: d.rows.length })) : "") + '</p><div class="table-responsive"><table class="tbl"><thead><tr>' +
            d.columns.map((c) => "<th>" + esc(c) + "</th>").join("") + "</tr></thead><tbody>" + rows.map((r) => "<tr>" + r.map((v) => "<td>" + esc(v === null ? "" : String(v)) + "</td>").join("") + "</tr>").join("") + "</tbody></table></div>";
        } catch (e) { out.innerHTML = E.errorBox(e); }
      };
    });
  });
})();
