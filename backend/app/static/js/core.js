/* EduPath web client core: API access, session, navigation, language, and shared UI pieces. No framework, no build step. */
(function () {
  "use strict";
  const E = (window.EduPath = {});
  const LANG = document.documentElement.lang === "ur" ? "ur" : "en";
  E.lang = LANG;

  // ---------------------------------------------------------------- i18n
  E.t = function (key, params) {
    const d = window.EDUPATH_I18N || {};
    let s = (d[LANG] && d[LANG][key]) || (d.en && d.en[key]) || key;
    if (params) for (const k in params) s = s.split("{" + k + "}").join(params[k]);
    return s;
  };
  E.hasKey = (key) => !!((window.EDUPATH_I18N || {}).en || {})[key];
  const t = E.t;
  E.setLang = function (l) {
    try { localStorage.setItem("edupath.lang", l); } catch (e) {}
    if (E.user && E.user.role === "student") E.api("/students/me", { method: "PATCH", body: { preferred_language: l } }).catch(() => {});
    location.reload();
  };

  // ---------------------------------------------------------------- helpers
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC[c]);
  E.esc = esc;
  E.$ = (sel, root) => (root || document).querySelector(sel);
  E.$$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  E.app = () => document.getElementById("app");
  E.fmtDate = (iso) => {
    if (!iso) return t("no_deadline");
    const d = new Date(iso.length <= 10 ? iso + "T00:00:00" : iso);
    return d.toLocaleDateString(LANG === "ur" ? "ur-PK" : "en-GB", { day: "numeric", month: "short", year: "numeric" });
  };
  E.fmtDateTime = (iso) => {
    const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
    return d.toLocaleString(LANG === "ur" ? "ur-PK" : "en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  };
  E.daysLeft = (iso) => {
    if (!iso) return null;
    const a = new Date(iso + "T00:00:00"), n = new Date();
    const b = new Date(n.getFullYear(), n.getMonth(), n.getDate());
    return Math.round((a - b) / 86400000);
  };
  E.qs = (obj) => {
    const p = new URLSearchParams();
    for (const k in obj) if (obj[k] !== "" && obj[k] != null && obj[k] !== false) p.set(k, obj[k]);
    const s = p.toString();
    return s ? "?" + s : "";
  };
  E.param = (name) => new URLSearchParams(location.search).get(name);
  E.debounce = (fn, ms) => { let h; return (...a) => { clearTimeout(h); h = setTimeout(() => fn(...a), ms); }; };

  E.toast = function (msg, kind) {
    let box = document.querySelector(".toast-box");
    if (!box) { box = document.createElement("div"); box.className = "toast-box"; box.setAttribute("role", "status"); box.setAttribute("aria-live", "polite"); document.body.appendChild(box); }
    const el = document.createElement("div");
    el.className = "toast-i " + (kind || ""); el.textContent = msg; box.appendChild(el);
    setTimeout(() => el.remove(), 4500);
  };

  // ---------------------------------------------------------------- API
  class ApiError extends Error {
    constructor(status, code, message, details) { super(message); this.status = status; this.code = code; this.details = details || []; }
  }
  E.ApiError = ApiError;
  let csrf = null;
  async function csrfToken(force) {
    if (csrf && !force) return csrf;
    const r = await fetch("/api/v1/auth/csrf", { credentials: "same-origin" });
    csrf = (await r.json()).data.csrf_token;
    return csrf;
  }
  E.apiFull = async function (path, opts) {
    opts = opts || {};
    const method = (opts.method || "GET").toUpperCase();
    const url = "/api/v1" + path + (opts.query ? E.qs(opts.query) : "");
    for (let attempt = 0; attempt < 2; attempt++) {
      const headers = { Accept: "application/json" };
      if (opts.body !== undefined) headers["Content-Type"] = "application/json";
      if (method !== "GET") headers["X-CSRFToken"] = await csrfToken(attempt > 0);
      let res;
      try {
        res = await fetch(url, { method, headers, credentials: "same-origin", body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined });
      } catch (e) { throw new ApiError(0, "network", t("err_network")); }
      let json = null;
      try { json = await res.json(); } catch (e) { /* non-JSON error page */ }
      if (res.ok && json) return json;
      const err = (json && json.error) || {};
      if (res.status === 400 && /csrf/i.test(err.message || json && json.message || "") && attempt === 0) continue;
      if (res.status === 400 && !json && attempt === 0) continue;  // CSRF failures from flask-wtf are HTML
      throw new ApiError(res.status, err.code || "error", err.message || t("err_generic"), err.details);
    }
  };
  E.api = async (path, opts) => (await E.apiFull(path, opts)).data;
  E.errText = (e) => {
    if (e.details && e.details.length) return e.details.map((d) => (d.field ? d.field + ": " : "") + d.message).join("; ");
    if (e.status === 429) return t("err_rate");
    return e.message || t("err_generic");
  };
  E.fail = (e) => { if (e.status === 401) { location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search); } else E.toast(E.errText(e), "err"); };

  // ---------------------------------------------------------------- states
  E.loading = (n) => '<div aria-busy="true" aria-label="' + esc(t("loading")) + '">' + '<div class="skeleton"></div>'.repeat(n || 3) + "</div>";
  E.empty = (title, text, cta) => '<div class="state"><h3>' + esc(title) + "</h3><p>" + esc(text || "") + "</p>" + (cta || "") + "</div>";
  E.errorBox = (e, retry) => '<div class="state" role="alert"><h3>' + esc(t("err_title")) + "</h3><p>" + esc(E.errText(e)) + "</p>" +
    (retry ? '<button class="btn btn-outline-primary btn-sm" data-retry>' + esc(t("retry")) + "</button>" : "") + "</div>";
  E.forbidden = () => { E.app().innerHTML = '<div class="panel state" role="alert"><h2>' + esc(t("forbidden_title")) + "</h2><p>" + esc(t("forbidden_text")) +
    '</p><a class="btn btn-primary" href="' + E.home(E.user) + '">' + esc(t("go_home")) + "</a></div>"; };
  /** Run an async renderer into a container with loading and error states. */
  E.load = async function (el, fn) {
    el.innerHTML = E.loading();
    try { await fn(); } catch (e) {
      if (e.status === 401) return E.fail(e);
      el.innerHTML = E.errorBox(e, true);
      const b = el.querySelector("[data-retry]"); if (b) b.onclick = () => E.load(el, fn);
    }
  };
  E.pager = (meta, attr) => {
    if (!meta || meta.pages <= 1) return "";
    const p = meta.page, n = meta.pages;
    return '<nav class="d-flex justify-content-center gap-2 mt-3 align-items-center" aria-label="' + esc(t("pagination")) + '">' +
      '<button class="btn btn-outline-primary btn-sm" ' + attr + '="' + (p - 1) + '"' + (p <= 1 ? " disabled" : "") + ">" + esc(t("prev")) + "</button>" +
      '<span class="small muted">' + esc(t("page_of", { p: p, n: n })) + "</span>" +
      '<button class="btn btn-outline-primary btn-sm" ' + attr + '="' + (p + 1) + '"' + (p >= n ? " disabled" : "") + ">" + esc(t("next")) + "</button></nav>";
  };

  // ---------------------------------------------------------------- domain widgets
  const ELIG = { "Eligible": ["ok", "elig_yes"], "Not Eligible": ["no", "elig_no"], "Possibly Eligible": ["maybe", "elig_maybe"], "Eligibility Unknown": ["plain", "elig_unknown"] };
  E.eligPill = (s) => { const m = ELIG[s]; return m ? '<span class="pill ' + m[0] + '">' + esc(t(m[1])) + "</span>" : ""; };
  E.catName = (c) => (c ? (LANG === "ur" && c.name_ur ? c.name_ur : c.name) : "");
  E.tab = function (deadline, unavailable) {
    const d = E.daysLeft(deadline);
    if (unavailable) return '<div class="tab closed"><span class="n">–</span><span class="u">' + esc(t("closed")) + "</span></div>";
    if (d === null) return '<div class="tab"><span class="n">∞</span><span class="u">' + esc(t("no_deadline")) + "</span></div>";
    if (d < 0) return '<div class="tab closed"><span class="n">–</span><span class="u">' + esc(t("closed")) + "</span></div>";
    if (d === 0) return '<div class="tab today"><span class="n">0</span><span class="u">' + esc(t("today")) + "</span></div>";
    return '<div class="tab ' + (d <= 7 ? "soon" : "") + '"><span class="n">' + d + '</span><span class="u">' + esc(t(d === 1 ? "day_left" : "days_left")) + "</span></div>";
  };
  /** One opportunity row. `o` is an opportunity summary; `extra` {eligibility, score, why, actions}. */
  E.oppCard = function (o, extra) {
    extra = extra || {};
    const meta = [o.provider_name, E.catName(o.category), [o.city, o.location_type && t("loc_" + o.location_type)].filter(Boolean).join(" · "), o.deadline ? t("deadline") + ": " + E.fmtDate(o.deadline) : ""].filter(Boolean);
    return '<article class="opp">' + E.tab(o.deadline, extra.unavailable) + '<div class="body"><h3><a href="/opportunities/' + o.id + '">' + esc(o.title) + "</a></h3>" +
      '<div class="meta">' + meta.map((m) => "<span>" + esc(m) + "</span>").join("") + "</div>" +
      (extra.eligibility || extra.score != null ? '<div class="mt-1">' + (extra.eligibility ? E.eligPill(extra.eligibility) : "") +
        (extra.score != null ? ' <span class="score ms-2">' + Math.round(extra.score) + '</span><span class="small muted">/100 ' + esc(t("match")) + "</span>" : "") + "</div>" : "") +
      (extra.why ? '<p class="why">' + esc(extra.why) + "</p>" : (o.summary ? '<p class="why muted">' + esc(o.summary) + "</p>" : "")) +
      (extra.actions ? '<div class="actions">' + extra.actions + "</div>" : "") + "</div></article>";
  };
  E.bars = function (rows, labelKey, valueKey) {
    const max = Math.max(1, ...rows.map((r) => r[valueKey]));
    return '<div class="bars">' + rows.map((r) => '<div class="row-bar"><span>' + esc(r[labelKey]) + '</span><span class="track"><span class="fill d-block" style="width:' + Math.round((r[valueKey] / max) * 100) + '%"></span></span><b>' + r[valueKey] + "</b></div>").join("") + "</div>";
  };
  E.stat = (v, l) => '<div class="col-6 col-md-3"><div class="stat"><div class="v">' + esc(v) + '</div><div class="l">' + esc(l) + "</div></div></div>";
  E.field = (k) => { const v = t("f_" + k); return v === "f_" + k ? k.replace(/_/g, " ") : v; };
  E.statusLabel = (s) => t("st_" + s);

  // ---------------------------------------------------------------- session & navigation
  E.home = (u) => !u ? "/" : ({ student: "/dashboard", organization: "/organization", reviewer: "/review", university_admin: "/admin", super_admin: "/superadmin" }[u.role] || "/");
  const NAV = {
    student: [["/dashboard", "nav_home"], ["/opportunities", "nav_discover"], ["/recommendations", "nav_recs"], ["/saved", "nav_saved"], ["/applications", "nav_apps"], ["/assistant", "nav_assistant"], ["/profile", "nav_profile"], ["/reports", "nav_reports"]],
    organization: [["/organization", "nav_org"], ["/opportunities", "nav_discover"], ["/reports", "nav_reports"]],
    reviewer: [["/review", "nav_review"], ["/opportunities", "nav_discover"], ["/reports", "nav_reports"]],
    university_admin: [["/admin", "nav_admin"], ["/opportunities", "nav_discover"], ["/reports", "nav_reports"]],
    super_admin: [["/superadmin", "nav_super"], ["/opportunities", "nav_discover"], ["/reports", "nav_reports"]],
  };
  E.me = async function () {
    try { return await E.api("/auth/me"); } catch (e) { if (e.status === 401) return null; throw e; }
  };
  E.logout = async function () { try { await E.api("/auth/logout", { method: "POST" }); } catch (e) { /* ignore */ } location.href = "/"; };

  function renderNav(user) {
    const path = location.pathname;
    const links = (user ? NAV[user.role] || [] : [["/opportunities", "nav_discover"]]);
    const cur = (h) => (path === h || (h !== "/" && path.startsWith(h + "/")) ? ' aria-current="page"' : "");
    let tools = '<button class="btn-tool" id="langBtn" type="button" lang="' + (LANG === "ur" ? "en" : "ur") + '">' + (LANG === "ur" ? "English" : "اردو") + "</button>";
    if (user) {
      tools = '<a class="btn-tool" href="/notifications" aria-label="' + esc(t("nav_notifications")) + '">' + esc(t("nav_notifications")) + '<span class="badge-dot" id="bell" hidden>0</span></a>' + tools +
        '<button class="btn-tool" id="logoutBtn" type="button">' + esc(t("logout")) + "</button>";
    } else {
      tools += '<a class="btn-tool" href="/login">' + esc(t("login")) + '</a><a class="btn-tool" href="/register">' + esc(t("register")) + "</a>";
    }
    document.getElementById("nav").innerHTML = '<a class="skip" href="#app">' + esc(t("skip")) + '</a><div class="topbar"><div class="inner"><a class="brand" href="' + (user ? E.home(user) : "/") + '">Edu<b>Path</b></a>' +
      '<nav class="navlinks" aria-label="' + esc(t("main_nav")) + '">' + links.map((l) => '<a href="' + l[0] + '"' + cur(l[0]) + ">" + esc(t(l[1])) + "</a>").join("") + "</nav>" +
      '<div class="tools">' + tools + "</div></div></div>";
    document.getElementById("langBtn").onclick = () => E.setLang(LANG === "ur" ? "en" : "ur");
    const lo = document.getElementById("logoutBtn"); if (lo) lo.onclick = E.logout;
  }
  E.refreshBell = async function () {
    try {
      const d = await E.api("/notifications/unread-count");
      const b = document.getElementById("bell"); if (!b) return;
      b.textContent = d.unread; b.hidden = !d.unread;
    } catch (e) { /* the bell is a convenience */ }
  };

  /** Start a page. opts.roles: allowed roles (omit = public page). Returns the user (or null on public pages). */
  E.boot = async function (opts) {
    opts = opts || {};
    let user = null;
    try { user = await E.me(); } catch (e) { /* offline: render as signed out */ }
    E.user = user;
    renderNav(user);
    document.title = (opts.title ? t(opts.title) + " · " : "") + "EduPath";
    if (opts.roles) {
      if (!user) { location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search); return new Promise(() => {}); }
      if (!opts.roles.includes(user.role)) { E.forbidden(); return new Promise(() => {}); }
    }
    if (user) { E.refreshBell(); setInterval(E.refreshBell, 60000); }
    return user;
  };
  document.addEventListener("DOMContentLoaded", () => { const f = document.getElementById("footer"); if (f) f.textContent = t("footer"); });
})();

/* ---- forms ---- */
(function () {
  const E = window.EduPath, esc = E.esc, t = E.t;
  /** Collect named fields; "" becomes undefined; number inputs become numbers; data-list fields become arrays. */
  E.formData = function (form) {
    const out = {};
    new FormData(form).forEach((v, k) => { v = typeof v === "string" ? v.trim() : v; if (v !== "") out[k] = v; });
    E.$$("[data-num]", form).forEach((i) => { if (out[i.name] !== undefined) out[i.name] = Number(out[i.name]); });
    E.$$("[data-list]", form).forEach((i) => { if (out[i.name] !== undefined) out[i.name] = out[i.name].split(",").map((s) => s.trim()).filter(Boolean); });
    E.$$("input[type=checkbox][name]", form).forEach((i) => { out[i.name] = i.checked; });
    return out;
  };
  E.clearErrors = (form) => { E.$$(".invalid-msg", form).forEach((n) => n.remove()); E.$$("[aria-invalid]", form).forEach((n) => n.removeAttribute("aria-invalid")); };
  /** Show server validation details next to their fields; returns true if anything was placed. */
  E.showErrors = function (form, err) {
    E.clearErrors(form);
    let placed = false;
    (err.details || []).forEach((d) => {
      const f = form.querySelector('[name="' + d.field + '"]');
      if (!f) return;
      f.setAttribute("aria-invalid", "true");
      const m = document.createElement("div"); m.className = "invalid-msg"; m.setAttribute("role", "alert"); m.textContent = d.message.replace(/^Value error, /, "");
      f.insertAdjacentElement("afterend", m); placed = true;
    });
    return placed;
  };
  E.submit = async function (form, fn, btnText) {
    const btn = form.querySelector("[type=submit]"); const old = btn.textContent;
    btn.disabled = true; btn.textContent = btnText || t("saving");
    E.clearErrors(form);
    try { await fn(E.formData(form)); }
    catch (e) { if (e.status === 401 && form.dataset.public === undefined) return E.fail(e); if (!E.showErrors(form, e) || !(e.details || []).length) E.toast(E.errText(e), "err"); else E.toast(t("fix_fields"), "err"); }
    finally { btn.disabled = false; btn.textContent = old; }
  };
  E.options = (rows, valueKey, labelFn, selected, placeholder) =>
    (placeholder !== undefined ? '<option value="">' + esc(placeholder) + "</option>" : "") +
    rows.map((r) => '<option value="' + esc(r[valueKey]) + '"' + (String(r[valueKey]) === String(selected) ? " selected" : "") + ">" + esc(labelFn(r)) + "</option>").join("");
  E.levels = ["diploma", "associate", "bachelors", "masters", "mphil", "phd", "other"];
  E.ref = {
    universities: () => E.api("/universities"),
    categories: () => E.api("/opportunity-categories"),
    departments: (uid) => E.api("/departments", { query: { university_id: uid } }),
    programmes: (did) => E.api("/programmes", { query: { department_id: did } }),
    campuses: (uid) => E.api("/campuses", { query: { university_id: uid } }),
  };
  /** Comma-separated tag input (skills, interests). */
  E.tagInput = function (root, initial) {
    let tags = (initial || []).slice();
    const draw = () => {
      root.innerHTML = '<div class="mb-1">' + tags.map((x, i) => '<span class="tag">' + esc(x) + '<button type="button" data-rm="' + i + '" aria-label="' + esc(t("remove")) + '">×</button></span>').join("") + "</div>" +
        '<input class="form-control" type="text" placeholder="' + esc(root.dataset.placeholder || "") + '" aria-label="' + esc(root.dataset.label || "") + '">';
      const inp = root.querySelector("input");
      const add = () => { inp.value.split(",").map((s) => s.trim()).filter(Boolean).forEach((s) => { if (!tags.some((x) => x.toLowerCase() === s.toLowerCase())) tags.push(s); }); draw(); root.querySelector("input").focus(); };
      inp.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === ",") { ev.preventDefault(); add(); } });
      // no blur handler: re-rendering on blur shifts the layout between mousedown and mouseup and swallows the click on a submit button
      root.querySelectorAll("[data-rm]").forEach((b) => (b.onclick = () => { tags.splice(Number(b.dataset.rm), 1); draw(); }));
    };
    draw();
    return { get: () => {   // also takes anything typed but not yet confirmed with Enter
      const i = root.querySelector("input");
      if (i) i.value.split(",").map((x) => x.trim()).filter(Boolean).forEach((x) => { if (!tags.some((y) => y.toLowerCase() === x.toLowerCase())) tags.push(x); });
      return tags.slice();
    } };
  };
})();
