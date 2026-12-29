/* Shared staff tools: opportunity table with workflow actions, the opportunity editor, review history. */
(function () {
  const E = window.EduPath, t = E.t, esc = E.esc;
  const M = (E.manage = {});
  const NOTE_REQUIRED = { reject: true };
  const ACTION_STYLE = { submit: "btn-primary", publish: "btn-primary", approve: "btn-primary", verify: "btn-primary", start_review: "btn-outline-primary", withdraw: "btn-outline-primary", reject: "btn-outline-danger", archive: "btn-outline-danger" };

  /** Render a managed-opportunity list into `box`. opts: {status, q, mine, onChange, canCreate, extraActions}. */
  M.table = function (box, opts) {
    opts = opts || {};
    let page = 1, status = opts.status || "", q = "";
    const STATUSES = ["draft", "pending_review", "under_review", "verified", "approved", "published", "archived", "rejected"];
    async function run() {
      E.load(box.querySelector("[data-list]"), async () => {
        const r = await E.apiFull("/opportunities/manage", { query: { page, per_page: 8, status, q, sort: "latest" } });
        const list = box.querySelector("[data-list]");
        if (!r.data.length) { list.innerHTML = E.empty(t("manage_none"), t("manage_none_text")); return; }
        list.innerHTML = '<div class="table-responsive"><table class="tbl"><thead><tr><th>' + esc(t("title")) + "</th><th>" + esc(t("status")) + "</th><th>" + esc(t("deadline")) + "</th><th>" + esc(t("actions")) + "</th></tr></thead><tbody>" +
          r.data.map((o) => "<tr><td><a href=\"/opportunities/" + o.id + '">' + esc(o.title) + '</a><div class="small muted">' + esc(o.provider_name || "") + " · " + esc(E.catName(o.category)) + "</div></td><td><span class=\"pill " + (o.status === "published" ? "ok" : o.status === "archived" || o.status === "rejected" ? "plain" : "maybe") + '">' + esc(t("st_" + o.status)) + "</span>" +
            '<div class="small muted">' + esc(o.verification_status ? t("vs_" + o.verification_status) : "") + "</div></td><td>" + esc(o.deadline ? E.fmtDate(o.deadline) : "–") + '</td><td class="d-flex gap-1 flex-wrap">' +
            (o.allowed_actions || []).map((a) => '<button class="btn btn-sm ' + (ACTION_STYLE[a] || "btn-outline-primary") + '" data-act="' + a + '" data-id="' + o.id + '">' + esc(t("act_" + a)) + "</button>").join("") +
            (o.can_edit ? '<button class="btn btn-sm btn-outline-primary" data-edit="' + o.id + '">' + esc(t("edit")) + "</button>" : "") +
            '<button class="btn btn-sm btn-link" data-hist="' + o.id + '">' + esc(t("history")) + "</button>" + (o.status === "draft" && o.can_edit ? '<button class="btn btn-sm btn-link text-danger" data-del="' + o.id + '">' + esc(t("delete")) + "</button>" : "") +
            '<div class="w-100" id="h' + o.id + '"></div></td></tr>').join("") + "</tbody></table></div>" + E.pager(r.meta, "data-page");
        E.$$("[data-page]", list).forEach((b) => (b.onclick = () => { page = Number(b.dataset.page); run(); }));
        E.$$("[data-act]", list).forEach((b) => (b.onclick = async () => {
          const a = b.dataset.act; let note;
          if (NOTE_REQUIRED[a] || a === "withdraw") { note = prompt(t(NOTE_REQUIRED[a] ? "note_required" : "note_optional")); if (note === null || (NOTE_REQUIRED[a] && note.trim().length < 3)) return; }
          b.disabled = true;
          try { const res = await E.api("/opportunities/" + b.dataset.id + "/" + a, { method: "POST", body: note ? { note } : {} }); E.toast(t("act_done_" + a), "good"); if (status && res && res.status && res.status !== status) { status = res.status; page = 1; const sel = box.querySelector("#ms"); if (sel) sel.value = status; } if (opts.onChange) opts.onChange(); run(); } catch (e) { b.disabled = false; E.toast(E.errText(e), "err"); }
        }));
        E.$$("[data-edit]", list).forEach((b) => (b.onclick = () => M.editor(box, Number(b.dataset.edit), () => { mount(); if (opts.onChange) opts.onChange(); })));
        E.$$("[data-del]", list).forEach((b) => (b.onclick = async () => { if (!confirm(t("confirm_delete"))) return; try { await E.api("/opportunities/" + b.dataset.del, { method: "DELETE" }); E.toast(t("removed"), "good"); if (opts.onChange) opts.onChange(); run(); } catch (e) { E.fail(e); } }));
        E.$$("[data-hist]", list).forEach((b) => (b.onclick = async () => { const el = E.$("#h" + b.dataset.hist); if (el.innerHTML) { el.innerHTML = ""; return; } try { const h = await E.api("/opportunities/" + b.dataset.hist + "/history"); el.innerHTML = '<ul class="small mt-2 mb-0">' + h.map((x) => "<li>" + esc(E.fmtDateTime(x.created_at)) + ": " + esc((x.from_status ? t("st_" + x.from_status) + " → " : "") + t("st_" + x.to_status)) + (x.actor_name ? " (" + esc(x.actor_name) + ")" : "") + (x.note ? " — " + esc(x.note) : "") + "</li>").join("") + "</ul>"; } catch (e) { E.fail(e); } }));
      });
    }
    function mount() {
      box.innerHTML = '<div class="d-flex gap-2 flex-wrap align-items-end mb-3"><div><label class="form-label" for="mq">' + esc(t("search")) + '</label><input class="form-control" id="mq" type="search"></div><div><label class="form-label" for="ms">' + esc(t("status")) + '</label><select class="form-select" id="ms">' +
        E.options(STATUSES.map((v) => ({ v })), "v", (r) => t("st_" + r.v), status, t("all")) + "</select></div>" + (opts.canCreate ? '<button class="btn btn-primary ms-auto" id="newOpp">' + esc(t("new_opportunity")) + "</button>" : "") + '</div><div data-list></div>';
      box.querySelector("#mq").oninput = E.debounce((e) => { q = e.target.value; page = 1; run(); }, 300);
      box.querySelector("#ms").onchange = (e) => { status = e.target.value; page = 1; run(); };
      const nb = box.querySelector("#newOpp"); if (nb) nb.onclick = () => M.editor(box, null, () => { mount(); if (opts.onChange) opts.onChange(); });
      run();
    }
    mount();
    return { reload: run, setStatus: (s) => { status = s; page = 1; const sel = box.querySelector("#ms"); if (sel) sel.value = s; run(); } };
  };

  /** Create or edit an opportunity in `pane`; `back()` restores the list. */
  M.editor = async function (pane, id, onSaved) {
    pane.innerHTML = E.loading(2);
    try {
      const [cats, unis, o] = await Promise.all([E.ref.categories(), E.ref.universities(), id ? E.api("/opportunities/" + id) : null]);
      const v = (k) => (o && o[k] != null ? o[k] : "");
      const lst = (k) => (o && o[k] ? o[k].join(", ") : "");
      const f = (name, label, type, extra) => '<div class="col-md-6"><label class="form-label" for="' + name + '">' + esc(t(label)) + '</label><input class="form-control" id="' + name + '" name="' + name + '" type="' + (type || "text") + '" value="' + esc(v(name)) + '" ' + (extra || "") + "></div>";
      const fl = (name, label, hint) => '<div class="col-md-6"><label class="form-label" for="' + name + '">' + esc(t(label)) + '</label><input class="form-control" id="' + name + '" name="' + name + '" data-list value="' + esc(lst(name)) + '"><div class="hint">' + esc(t(hint || "comma_hint")) + "</div></div>";
      const ta = (name, label, rows) => '<div class="col-12"><label class="form-label" for="' + name + '">' + esc(t(label)) + '</label><textarea class="form-control" id="' + name + '" name="' + name + '" rows="' + (rows || 3) + '">' + esc(v(name)) + "</textarea></div>";
      const lv = (o && o.eligible_degree_levels) || [];
      const selUnis = (o && o.eligible_university_ids) || [];
      pane.innerHTML = '<div class="panel"><div class="d-flex justify-content-between"><h2>' + esc(t(id ? "edit_opportunity" : "new_opportunity")) + '</h2><button class="btn btn-link" id="back">' + esc(t("back")) + '</button></div><div class="hint mb-2">' + esc(t("editor_hint")) + '</div><form id="ef" novalidate><div class="row g-3">' +
        f("title", "title") + '<div class="col-md-6"><label class="form-label" for="category">' + esc(t("category")) + '</label><select class="form-select" id="category" name="category">' + E.options(cats, "slug", E.catName, o && o.category ? o.category.slug : "", t("choose")) + "</select></div>" +
        f("provider_name", "provider") + f("deadline", "deadline", "date") + ta("summary", "summary", 2) + ta("description", "description", 5) + f("source_url", "source_url", "url") + f("application_url", "application_url", "url") +
        '<div class="col-md-4"><label class="form-label" for="location_type">' + esc(t("location")) + '</label><select class="form-select" id="location_type" name="location_type">' + E.options(["online", "onsite", "hybrid"].map((x) => ({ x })), "x", (r) => t("loc_" + r.x), v("location_type"), t("choose")) + "</select></div>" +
        '<div class="col-md-4">' + f("city", "city").replace('col-md-6', 'w-100') + '</div><div class="col-md-4">' + f("country", "country").replace('col-md-6', 'w-100') + "</div>" +
        '<div class="col-12"><h3 class="h5 mb-0">' + esc(t("eligibility")) + "</h3></div>" + f("min_cgpa", "min_cgpa", "number", 'min="0" max="4" step="0.01" data-num') + fl("eligible_semesters", "semesters") + fl("required_skills", "required_skills") + fl("related_interests", "interests") +
        '<div class="col-12"><label class="form-label d-block">' + esc(t("degree_levels")) + "</label>" + E.levels.map((l) => '<div class="form-check form-check-inline"><input class="form-check-input" type="checkbox" data-lvl="' + l + '" id="lv_' + l + '"' + (lv.includes(l) ? " checked" : "") + '><label class="form-check-label" for="lv_' + l + '">' + esc(t("lvl_" + l)) + "</label></div>").join("") + '<div class="hint">' + esc(t("leave_empty_all")) + "</div></div>" +
        '<div class="col-12"><label class="form-label" for="eligible_university_ids">' + esc(t("universities_open")) + '</label><select class="form-select" id="eligible_university_ids" multiple size="5">' + unis.map((u) => '<option value="' + u.id + '"' + (selUnis.includes(u.id) ? " selected" : "") + ">" + esc(u.name) + "</option>").join("") + '</select><div class="hint">' + esc(t("leave_empty_all")) + "</div></div>" +
        ta("eligibility_criteria", "eligibility_notes", 2) + ta("required_documents", "documents", 2) + ta("benefits", "benefits", 2) + "</div>" +
        '<button class="btn btn-primary mt-3" type="submit">' + esc(t("save_draft")) + "</button></form></div>";
      E.$("#back", pane).onclick = () => onSaved();
      E.$("#ef", pane).onsubmit = (ev) => { ev.preventDefault(); const form = ev.target; E.submit(form, async (d) => {
        d.eligible_degree_levels = E.$$("[data-lvl]", form).filter((c) => c.checked).map((c) => c.dataset.lvl);
        d.eligible_university_ids = Array.from(E.$("#eligible_university_ids", form).selectedOptions).map((x) => Number(x.value));
        if (d.eligible_semesters) d.eligible_semesters = d.eligible_semesters.map(Number);
        Object.keys(d).forEach((k) => { if (/^(eligible_|required_skills|related_interests)/.test(k) && Array.isArray(d[k]) && !d[k].length && !o) delete d[k]; });
        delete d.undefined;
        const r = await E.api(id ? "/opportunities/" + id : "/opportunities", { method: id ? "PATCH" : "POST", body: d });
        E.toast(t("saved_ok"), "good"); onSaved();
      }); };
    } catch (e) { onSaved(); E.fail(e); }
  };


  /** Organization profile form (the signed-in organization edits its own record). */
  M.orgProfile = function (box, org, onSaved) {
    const types = ["company", "ngo", "government", "university", "foundation", "other"];
    box.innerHTML = '<h2 class="h5">' + esc(t("org_profile")) + '</h2>' + (org.verification_status === "verified" ? '<p class="small muted">' + esc(t("org_profile_hint")) + "</p>" : "") +
      '<form id="pf" class="row g-2" novalidate>' +
      '<div class="col-md-6"><label class="form-label" for="pf_name">' + esc(t("of_name")) + '</label><input class="form-control" id="pf_name" name="name" maxlength="200" value="' + esc(org.name) + '"></div>' +
      '<div class="col-md-6"><label class="form-label" for="pf_type">' + esc(t("of_type")) + '</label><select class="form-select" id="pf_type" name="org_type"><option value="">' + esc(t("ot_none")) + "</option>" +
        types.map((x) => '<option value="' + x + '"' + (org.org_type === x ? " selected" : "") + ">" + esc(t("ot_" + x)) + "</option>").join("") + "</select></div>" +
      '<div class="col-md-6"><label class="form-label" for="pf_web">' + esc(t("of_website")) + '</label><input class="form-control" id="pf_web" name="website" type="url" maxlength="255" placeholder="https://" value="' + esc(org.website || "") + '"></div>' +
      '<div class="col-md-6"><label class="form-label" for="pf_mail">' + esc(t("of_email")) + '</label><input class="form-control" id="pf_mail" name="contact_email" type="email" maxlength="255" value="' + esc(org.contact_email || "") + '"></div>' +
      '<div class="col-md-6"><label class="form-label" for="pf_country">' + esc(t("of_country")) + '</label><input class="form-control" id="pf_country" name="country" maxlength="80" value="' + esc(org.country || "") + '"></div>' +
      '<div class="col-md-6"><label class="form-label" for="pf_city">' + esc(t("of_city")) + '</label><input class="form-control" id="pf_city" name="city" maxlength="80" value="' + esc(org.city || "") + '"></div>' +
      '<div class="col-12"><label class="form-label" for="pf_desc">' + esc(t("of_desc")) + '</label><textarea class="form-control" id="pf_desc" name="description" rows="3" maxlength="5000">' + esc(org.description || "") + "</textarea></div>" +
      '<div class="col-12"><button class="btn btn-primary" type="submit">' + esc(t("save")) + "</button></div></form>";
    const f = box.querySelector("#pf");
    f.onsubmit = (ev) => { ev.preventDefault(); E.submit(f, async (d) => {
      const r = await E.api("/organizations/me", { method: "PATCH", body: d });
      E.toast(r.verification_reset ? t("org_reset") : r.changed.length ? t("org_saved") : t("org_nochange"), r.verification_reset ? "err" : "good");
      if (onSaved) onSaved(r);
    }); };
  };

  /** Category management (university admins: create/edit; super admins also activate/deactivate). */
  M.categories = function (box, sup) {
    async function run() {
      E.load(box, async () => {
        const rows = await E.api("/admin/categories");
        box.innerHTML = '<details class="mb-3"><summary class="btn btn-outline-primary btn-sm">' + esc(t("cat_new")) + '</summary><form id="cf" class="row g-2 mt-2" novalidate>' +
          '<div class="col-md-4"><label class="form-label" for="cn">' + esc(t("cat_name")) + '</label><input class="form-control" id="cn" name="name" maxlength="120" required></div>' +
          '<div class="col-md-4"><label class="form-label" for="cu">' + esc(t("cat_name_ur")) + '</label><input class="form-control" id="cu" name="name_ur" maxlength="120" dir="rtl"></div>' +
          '<div class="col-md-4"><label class="form-label" for="cs">' + esc(t("cat_slug")) + '</label><input class="form-control" id="cs" name="slug" maxlength="60" pattern="[a-z0-9]+(-[a-z0-9]+)*" placeholder="research-grants" aria-describedby="csh"><div class="form-text" id="csh">' + esc(t("cat_slug_hint")) + "</div></div>" +
          '<div class="col-12"><label class="form-label" for="cd">' + esc(t("cat_desc")) + '</label><input class="form-control" id="cd" name="description" maxlength="255"></div>' +
          '<div class="col-12"><button class="btn btn-primary" type="submit">' + esc(t("save")) + "</button></div></form></details>" +
          (sup ? "" : '<p class="small muted">' + esc(t("cat_super_only")) + "</p>") +
          '<div class="table-responsive"><table class="tbl"><thead><tr><th>' + esc(t("cat_name")) + "</th><th>" + esc(t("cat_slug")) + "</th><th>" + esc(t("status")) + "</th><th>" + esc(t("actions")) + "</th></tr></thead><tbody>" +
          rows.map((c) => '<tr data-c="' + c.id + '"><td>' + esc(c.name) + '<div class="small muted" dir="rtl">' + esc(c.name_ur || "") + '</div><div class="small muted">' + esc(t("cat_used", { n: c.opportunity_count, p: c.published_count })) + "</div></td><td><code>" + esc(c.slug) + '</code></td><td><span class="pill ' + (c.is_active ? "ok" : "plain") + '">' + esc(t(c.is_active ? "cat_active" : "cat_inactive")) + '</span></td><td class="d-flex gap-1 flex-wrap">' +
            '<button class="btn btn-sm btn-outline-primary" data-edit="' + c.id + '">' + esc(t("edit")) + "</button>" +
            (sup ? '<button class="btn btn-sm ' + (c.is_active ? "btn-outline-danger" : "btn-primary") + '" data-tog="' + c.id + '" data-to="' + (c.is_active ? "0" : "1") + '">' + esc(t(c.is_active ? "cat_deactivate" : "cat_activate")) + "</button>" : "") +
            '<div class="w-100" data-form></div></td></tr>').join("") + "</tbody></table></div>";
        const cf = box.querySelector("#cf");
        cf.onsubmit = (ev) => { ev.preventDefault(); E.submit(cf, async (d) => { Object.keys(d).forEach((k) => { if (d[k] === "") delete d[k]; }); await E.api("/admin/categories", { method: "POST", body: d }); E.toast(t("cat_created"), "good"); run(); }); };
        E.$$("[data-tog]", box).forEach((b) => (b.onclick = async () => {
          const on = b.dataset.to === "1"; if (!on && !confirm(t("cat_confirm_off"))) return; b.disabled = true;
          try { await E.api("/admin/categories/" + b.dataset.tog, { method: "PATCH", body: { is_active: on } }); E.toast(t("cat_saved"), "good"); run(); } catch (e) { b.disabled = false; E.toast(E.errText(e), "err"); }
        }));
        E.$$("[data-edit]", box).forEach((b) => (b.onclick = () => {
          const c = rows.find((x) => String(x.id) === b.dataset.edit); const slot = b.closest("tr").querySelector("[data-form]");
          if (slot.innerHTML) { slot.innerHTML = ""; return; }
          slot.innerHTML = '<form class="row g-2 mt-1" novalidate><div class="col-md-4"><label class="form-label">' + esc(t("cat_name")) + '<input class="form-control" name="name" maxlength="120" value="' + esc(c.name) + '"></label></div>' +
            '<div class="col-md-4"><label class="form-label">' + esc(t("cat_name_ur")) + '<input class="form-control" name="name_ur" maxlength="120" dir="rtl" value="' + esc(c.name_ur || "") + '"></label></div>' +
            '<div class="col-md-4"><label class="form-label">' + esc(t("cat_desc")) + '<input class="form-control" name="description" maxlength="255" value="' + esc(c.description || "") + '"></label></div>' +
            '<div class="col-12 d-flex gap-2"><button class="btn btn-primary btn-sm" type="submit">' + esc(t("save")) + '</button><button class="btn btn-outline-secondary btn-sm" type="button" data-x>' + esc(t("cancel")) + "</button></div></form>";
          const f = slot.querySelector("form"); f.querySelector("[data-x]").onclick = () => (slot.innerHTML = "");
          f.onsubmit = (ev) => { ev.preventDefault(); E.submit(f, async (d) => { await E.api("/admin/categories/" + c.id, { method: "PATCH", body: d }); E.toast(t("cat_saved"), "good"); run(); }); };
        }));
      });
    }
    run();
  };

  /** All organizations (super administrators): verify, reject, suspend, reactivate. */
  M.orgTable = function (box, onChange) {
    let q = "";
    box.innerHTML = '<label class="visually-hidden" for="oq">' + esc(t("org_search")) + '</label><input class="form-control mb-3" id="oq" type="search" placeholder="' + esc(t("org_search")) + '"><div data-list></div>';
    box.querySelector("#oq").oninput = E.debounce((e) => { q = e.target.value; run(); }, 350);
    async function act(id, path, body) { try { await E.api("/organizations/" + id + path, { method: path ? "POST" : "PATCH", body }); E.toast(t("org_done"), "good"); if (onChange) onChange(); run(); } catch (e) { E.toast(E.errText(e), "err"); } }
    function run() {
      E.load(box.querySelector("[data-list]"), async () => {
        const rows = await E.api("/organizations", { query: q ? { q } : {} });
        const list = box.querySelector("[data-list]");
        if (!rows.length) { list.innerHTML = E.empty(t("manage_none"), ""); return; }
        list.innerHTML = '<div class="table-responsive"><table class="tbl"><thead><tr><th>' + esc(t("of_name")) + "</th><th>" + esc(t("of_type")) + "</th><th>" + esc(t("status")) + "</th><th>" + esc(t("actions")) + "</th></tr></thead><tbody>" +
          rows.map((o) => "<tr><td>" + esc(o.name) + '<div class="small muted">' + esc(o.contact_email) + " · " + esc(t("org_count", { n: o.opportunity_count })) + "</div></td><td>" + esc(o.org_type ? t("ot_" + o.org_type) : "–") + '</td><td><span class="pill ' + (o.verification_status === "verified" ? "ok" : o.verification_status === "rejected" ? "no" : "maybe") + '">' + esc(t("vs_" + o.verification_status)) + '</span> <span class="pill ' + (o.status === "active" ? "plain" : "no") + '">' + esc(t("org_st_" + o.status)) + '</span></td><td class="d-flex gap-1 flex-wrap">' +
            (o.verification_status !== "verified" ? '<button class="btn btn-sm btn-primary" data-v="' + o.id + '">' + esc(t("act_verify")) + "</button>" : "") +
            (o.verification_status !== "rejected" ? '<button class="btn btn-sm btn-outline-danger" data-r="' + o.id + '">' + esc(t("act_reject")) + "</button>" : "") +
            (o.status === "active" ? '<button class="btn btn-sm btn-outline-danger" data-s="' + o.id + '" data-to="suspended">' + esc(t("org_suspend")) + "</button>" : '<button class="btn btn-sm btn-outline-primary" data-s="' + o.id + '" data-to="active">' + esc(t("org_reactivate")) + "</button>") + "</td></tr>").join("") + "</tbody></table></div>";
        E.$$("[data-v]", list).forEach((b) => (b.onclick = () => act(b.dataset.v, "/verify", {})));
        E.$$("[data-r]", list).forEach((b) => (b.onclick = () => { const n = prompt(t("note_required")); if (n && n.trim().length >= 3) act(b.dataset.r, "/reject", { note: n }); }));
        E.$$("[data-s]", list).forEach((b) => (b.onclick = () => { if (b.dataset.to === "suspended" && !confirm(t("org_confirm_suspend"))) return; act(b.dataset.s, "", { status: b.dataset.to }); }));
      });
    }
    run();
  };

  /** Organization verification queue (reviewers and super admins). */
  M.orgQueue = async function (box, onChange) {
    E.load(box, async () => {
      const rows = await E.api("/organizations", { query: { verification_status: "unverified" } });
      box.innerHTML = rows.length ? '<div class="table-responsive"><table class="tbl"><thead><tr><th>' + esc(t("organization")) + "</th><th>" + esc(t("contact")) + "</th><th>" + esc(t("actions")) + "</th></tr></thead><tbody>" +
        rows.map((o) => "<tr><td>" + esc(o.name) + '<div class="small muted">' + esc(o.website || "") + "</div></td><td>" + esc(o.contact_email) + '</td><td class="d-flex gap-1"><button class="btn btn-sm btn-primary" data-v="' + o.id + '">' + esc(t("act_verify")) + '</button><button class="btn btn-sm btn-outline-danger" data-r="' + o.id + '">' + esc(t("act_reject")) + "</button></td></tr>").join("") + "</tbody></table></div>" : E.empty(t("orgs_none"), t("orgs_none_text"));
      E.$$("[data-v]", box).forEach((b) => (b.onclick = async () => { try { await E.api("/organizations/" + b.dataset.v + "/verify", { method: "POST", body: {} }); E.toast(t("act_done_verify"), "good"); if (onChange) onChange(); M.orgQueue(box, onChange); } catch (e) { E.fail(e); } }));
      E.$$("[data-r]", box).forEach((b) => (b.onclick = async () => { const n = prompt(t("note_required")); if (!n || n.trim().length < 3) return; try { await E.api("/organizations/" + b.dataset.r + "/reject", { method: "POST", body: { note: n } }); E.toast(t("act_done_reject"), "good"); if (onChange) onChange(); M.orgQueue(box, onChange); } catch (e) { E.fail(e); } }));
    });
  };

  /** Analytics panels (role-aware: only what the API returned). */
  M.analytics = function (d) {
    const o = d.opportunities, parts = [];
    parts.push('<div class="row g-3 mb-3">' + E.stat(o.total, t("an_total")) + E.stat(o.published, t("an_published")) + E.stat(o.closing_in_7_days, t("an_closing")) + E.stat((d.review_queue.pending_review || 0) + (d.review_queue.under_review || 0), t("an_in_review")) + "</div>");
    if (d.students) parts.push('<div class="row g-3 mb-3">' + E.stat(d.students.total, t("an_students")) + (d.engagement ? E.stat(d.engagement.saved_total, t("an_saved")) + E.stat(d.engagement.tracked_total, t("an_tracked")) + E.stat(d.engagement.assistant_conversations, t("an_chats")) : "") + "</div>");
    const half = [];
    if (o.by_category.length) half.push('<div class="col-lg-6"><div class="panel"><h3>' + esc(t("an_by_category")) + "</h3>" + E.bars(o.by_category.slice(0, 8), "name", "count") + "</div></div>");
    if (d.students && d.students.by_department.length) half.push('<div class="col-lg-6"><div class="panel"><h3>' + esc(t("an_by_department")) + "</h3>" + E.bars(d.students.by_department, "department", "count") + "</div></div>");
    if (d.engagement) {
      const s = d.engagement.recommendation_requests_14d, max = Math.max(1, ...s.map((x) => x.count));
      half.push('<div class="col-lg-6"><div class="panel"><h3>' + esc(t("an_recs_14d")) + '</h3><div class="spark" role="img" aria-label="' + esc(t("an_recs_14d")) + '">' + s.map((x) => '<i title="' + esc(x.date + ": " + x.count) + '" style="height:' + Math.round((x.count / max) * 100) + '%"></i>').join("") + "</div></div></div>");
      const tb = Object.keys(d.engagement.tracked_by_status).map((k) => ({ s: t("st_" + k), c: d.engagement.tracked_by_status[k] }));
      half.push('<div class="col-lg-6"><div class="panel"><h3>' + esc(t("an_tracked_status")) + "</h3>" + (tb.length ? E.bars(tb, "s", "c") : '<p class="muted mb-0">' + esc(t("an_nothing")) + "</p>") + '<p class="hint mt-2 mb-0">' + esc(t("tracker_honest")) + "</p></div></div>");
      if (d.engagement.top_saved.length) half.push('<div class="col-lg-6"><div class="panel"><h3>' + esc(t("an_top_saved")) + "</h3>" + E.bars(d.engagement.top_saved, "title", "saves") + "</div></div>");
    }
    if (d.users) half.push('<div class="col-lg-6"><div class="panel"><h3>' + esc(t("an_users")) + "</h3>" + E.bars(Object.keys(d.users.by_role).map((k) => ({ r: t("role_" + k), c: d.users.by_role[k] })), "r", "c") + "</div></div>");
    if (d.organizations) half.push('<div class="col-lg-6"><div class="panel"><h3>' + esc(t("organizations")) + "</h3>" + E.bars(Object.keys(d.organizations).map((k) => ({ r: t("vs_" + k), c: d.organizations[k] })), "r", "c") + "</div></div>");
    parts.push('<div class="row g-3">' + half.join("") + "</div>");
    return parts.join("");
  };
})();
