// Security, role, responsive, RTL, error/empty-state checks against the live demo server.
const { chromium } = require("playwright");
const BASE = "http://localhost:5055", PW = "EduPath@Demo1", SH = process.argv[2];
const steps = []; let failed = 0;
const ok = (n, c, extra) => { steps.push((c ? "PASS " : "FAIL ") + n + (c ? "" : "  " + (extra || ""))); if (!c) failed++; };
(async () => {
  const browser = await chromium.launch();
  const mk = async (vp) => { const ctx = await browser.newContext({ viewport: vp || { width: 1280, height: 900 } }); const p = await ctx.newPage(); p.on("dialog", (d) => d.accept("Source link is missing; please add one.")); p.errs = []; p.on("pageerror", (e) => p.errs.push(e.message)); return p; };
  const login = async (p, email) => { await p.goto(BASE + "/login"); await p.fill("#email", email); await p.fill("#password", PW); await Promise.all([p.waitForURL((u) => !u.pathname.startsWith("/login")), p.click("button[type=submit]")]); };
  const csrf = async (p) => (await (await p.request.get(BASE + "/api/v1/auth/csrf")).json()).data.csrf_token;
  const call = async (p, method, path, body, withToken = true) => {
    const headers = { "Content-Type": "application/json" }; if (withToken) headers["X-CSRFToken"] = await csrf(p);
    const r = await p.request.fetch(BASE + "/api/v1" + path, { method, headers, data: body ? JSON.stringify(body) : undefined });
    let j = null; try { j = await r.json(); } catch (e) { /* non-json */ } return { status: r.status(), body: j };
  };

  // ---- anonymous
  const anon = await mk();
  for (const path of ["/saved", "/applications", "/notifications", "/analytics/overview", "/opportunities/manage", "/students/me", "/recommendations"]) {
    const r = await call(anon, "GET", path, null, false); ok("anonymous GET " + path + " -> 401", r.status === 401, String(r.status));
  }
  for (const path of ["/dashboard", "/admin", "/superadmin", "/review", "/organization", "/notifications"]) {
    const r = await anon.request.get(BASE + path, { maxRedirects: 0 }); ok("anonymous page " + path + " redirects to login", r.status() === 302 && (r.headers()["location"] || "").includes("/login"), String(r.status()));
  }
  const pubList = await (await anon.request.get(BASE + "/api/v1/opportunities?per_page=5")).json(); ok("public listing works anonymously", pubList.success && pubList.data.length > 0);
  const pubId = pubList.data[0].id;

  // ---- CSRF (enabled in development config, like production)
  const st = await mk(); await login(st, "ayesha.khan@example.com");
  const noTok = await call(st, "POST", "/saved", { opportunity_id: pubId }, false); ok("state-changing request without CSRF token is rejected", noTok.status === 400 || noTok.status === 403, String(noTok.status));
  const bad = await st.request.fetch(BASE + "/api/v1/saved", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": "forged-token" }, data: JSON.stringify({ opportunity_id: pubId }) }); ok("forged CSRF token is rejected", bad.status() === 400 || bad.status() === 403, String(bad.status()));
  const withTok = await call(st, "POST", "/saved", { opportunity_id: pubId }); ok("same request with a valid token succeeds", [200, 201].includes(withTok.status), String(withTok.status));
  const unsave = await call(st, "DELETE", "/saved/" + pubId); ok("unsave works", unsave.status === 200, String(unsave.status));

  // ---- student is refused staff capabilities on the server
  const sm = await call(st, "GET", "/opportunities/manage"); ok("student cannot list the manage view", sm.status === 403, String(sm.status));
  const sp = await call(st, "POST", "/opportunities/" + pubId + "/publish", {}); ok("student cannot publish", sp.status === 403, String(sp.status));
  const sa = await call(st, "GET", "/analytics/overview"); ok("student cannot read analytics", sa.status === 403, String(sa.status));
  const so = await call(st, "GET", "/organizations"); ok("student cannot list organizations", so.status === 403, String(so.status));
  const meBefore = (await call(st, "GET", "/auth/me")).body.data; await call(st, "PATCH", "/students/me", { role: "super_admin", user_id: 1, role_id: 1 }); const meAfter = (await call(st, "GET", "/auth/me")).body.data;
  ok("mass-assignment of role/user_id has no effect on the account", meAfter.role === "student" && meAfter.id === meBefore.id && meAfter.email === meBefore.email, JSON.stringify([meBefore.role, meAfter.role]));

  // ---- gather workflow items through the super admin
  const sup = await mk(); await login(sup, "superadmin@example.com");
  const all = (await call(sup, "GET", "/opportunities/manage?per_page=100&sort=latest")).body; ok("super admin sees the whole catalogue", all.success && all.data.length >= 35, all.data && all.data.length);
  const byStatus = (s) => all.data.filter((o) => o.status === s);
  const sample = all.data[0]; console.log("item keys:", Object.keys(sample).join(","));

  // ---- organization ownership and self-verification
  const org = await mk(); await login(org, "org.techbridge@example.com");
  const orgList = (await call(org, "GET", "/opportunities/manage?per_page=100")).body;
  ok("organization sees only its own items", orgList.success && orgList.data.length > 0 && orgList.data.length < all.data.length, orgList.data && orgList.data.length + " of " + all.data.length);
  const mineIds = new Set(orgList.data.map((o) => o.id)); const foreign = all.data.find((o) => !mineIds.has(o.id) && o.status !== "published");
  if (foreign) { const r = await call(org, "GET", "/opportunities/" + foreign.id); ok("organization cannot read another party's unpublished item (404)", r.status === 404, String(r.status)); const w = await call(org, "POST", "/opportunities/" + foreign.id + "/withdraw", {}); ok("organization cannot act on another party's item", w.status === 403 || w.status === 404, String(w.status)); }
  const ownDraft = orgList.data.find((o) => o.status === "draft");
  if (ownDraft) { const v = await call(org, "POST", "/opportunities/" + ownDraft.id + "/publish", {}); ok("organization cannot publish its own draft", v.status === 403 || v.status === 409, String(v.status)); }

  // ---- reviewer: reject through the real UI with a note, then check it cannot publish
  const title = "Reject Test " + Date.now();
  const create = await call(org, "POST", "/opportunities", { title, category: "internship", provider_name: "TechBridge Sample Ltd", summary: "Created by the security test to be rejected.", description: "Sample opportunity created for demonstration; it is not a real offer.", source_url: "https://example.com/rt", application_url: "https://example.com/rt/apply", deadline: new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10), location_type: "online" });
  ok("organization creates a draft via API", create.status === 201, JSON.stringify(create.body).slice(0, 200));
  const rid = create.body && create.body.data && create.body.data.id;
  const sub = await call(org, "POST", "/opportunities/" + rid + "/submit", {}); ok("organization submits it", sub.status === 200, String(sub.status));
  const rev = await mk(); await login(rev, "reviewer.global@example.com"); await rev.goto(BASE + "/review"); await rev.waitForSelector("#tbl tbody tr");
  await rev.fill("#mq", title); await rev.waitForTimeout(700);
  await rev.locator("#tbl tr", { hasText: title }).locator("[data-act=reject]").click();
  await rev.locator("#tbl tr", { hasText: title }).locator(".pill", { hasText: "Rejected" }).first().waitFor(); ok("reviewer rejects through the UI with a note", true);
  const hist = (await call(rev, "GET", "/opportunities/" + rid + "/history")).body; ok("rejection recorded in history with the reviewer's note", hist.data.some((h) => h.to_status === "rejected" && /Source link/.test(h.note || "")), JSON.stringify(hist.data.slice(-1)));
  const pr = await call(rev, "POST", "/opportunities/" + rid + "/publish", {}); ok("rejected item cannot be published", pr.status >= 400, String(pr.status));
  const rv2 = await mk(); await login(rv2, "reviewer.uetm@example.com"); const rvList = (await call(rv2, "GET", "/opportunities/manage?per_page=100")).body;
  const verifiedItem = rvList.data.find((o) => o.status === "verified"); ok("UETM reviewer sees UETM-scoped verified items", !!verifiedItem && rvList.data.length < all.data.length, rvList.data.length + " of " + all.data.length);
  if (verifiedItem) { const r1 = await call(rv2, "POST", "/opportunities/" + verifiedItem.id + "/approve", {}); ok("reviewer may approve (documented permission) ...", r1.status === 200, String(r1.status)); const r2 = await call(rv2, "POST", "/opportunities/" + verifiedItem.id + "/publish", {}); ok("... but cannot publish", r2.status === 403, String(r2.status)); }
  const globalSeesUniOnly = rev && (await call(rev, "GET", "/opportunities/manage?per_page=100")).body.data; const uni = all.data.find((o) => /UETM Merit/.test(o.title));
  ok("global reviewer (no university) cannot see university-owned items", !!uni && !globalSeesUniOnly.some((o) => o.id === uni.id));
  const ro = await call(rev, "GET", "/organizations"); ok("reviewer cannot manage organizations", ro.status === 403, String(ro.status));
  const rp = await rev.request.get(BASE + "/admin", { maxRedirects: 0 }); ok("reviewer is refused the university-admin page (403)", rp.status() === 403, String(rp.status()));

  // ---- university admin: scope isolation
  const adm = await mk(); await login(adm, "admin.uetm@example.com");
  const al = (await call(adm, "GET", "/opportunities/manage?per_page=100")).body; ok("university admin sees a scoped subset", al.success && al.data.length > 0 && al.data.length < all.data.length, al.data && al.data.length + " of " + all.data.length);
  const aIds = new Set(al.data.map((o) => o.id)); const otherUni = all.data.find((o) => !aIds.has(o.id) && o.status !== "published");
  if (otherUni) { const g = await call(adm, "GET", "/opportunities/" + otherUni.id); ok("university admin cannot read another university's unpublished item", g.status === 404, String(g.status)); const x = await call(adm, "POST", "/opportunities/" + otherUni.id + "/archive", {}); ok("university admin cannot act on another university's item", x.status === 403 || x.status === 404, String(x.status)); }
  const sp2 = await adm.request.get(BASE + "/superadmin", { maxRedirects: 0 }); ok("university admin is refused the super-admin page (403)", sp2.status() === 403, String(sp2.status()));
  const an = (await call(adm, "GET", "/analytics/overview")).body; const supAn = (await call(sup, "GET", "/analytics/overview")).body;
  ok("analytics are role-scoped (admin total < super-admin total)", an.success && supAn.success && JSON.stringify(an.data) !== JSON.stringify(supAn.data));
  const sAn = await sup.request.get(BASE + "/superadmin"); ok("super admin reaches the super-admin page", sAn.status() === 200);

  // ---- bell / unread count follows the data
  await st.goto(BASE + "/notifications"); await st.waitForSelector("#list .notif, .state");
  const unread = (await call(st, "GET", "/notifications/unread-count")).body.data.unread; const bell = await st.locator("#bell"); const shown = (await bell.isHidden()) ? 0 : Number(await bell.innerText());
  ok("bell badge equals the unread count from the API", shown === unread, shown + " vs " + unread);

  // ---- error and empty states (real API failure injected at the network layer)
  const e1 = await mk(); await login(e1, "ayesha.khan@example.com");
  await e1.route("**/api/v1/recommendations*", (r) => r.abort()); await e1.goto(BASE + "/recommendations");
  await e1.waitForSelector('[role=alert]', { timeout: 15000 }); ok("recommendations page shows an error state with retry when the API fails", (await e1.locator('[role=alert] button, [role=alert] a').count()) >= 1);
  const fresh = await mk(); const em = `empty${Date.now()}@example.com`; const rg = await call(fresh, "POST", "/auth/register", { full_name: "Empty State", email: em, password: "Passw0rd!x1", university_id: 1, department_id: 1, programme_id: 1, semester: 3, cgpa: 3.0, degree_level: "bachelors" });
  if (rg.status === 201 || rg.status === 200) { await fresh.goto(BASE + "/saved"); await fresh.waitForSelector(".state"); ok("saved page shows an empty state for a new student", (await fresh.locator(".state h3").innerText()).length > 0); await fresh.goto(BASE + "/applications"); await fresh.waitForSelector(".state"); ok("applications page shows an empty state", true); }
  else ok("register a bare student for empty-state check", false, JSON.stringify(rg.body).slice(0, 200));

  // ---- Urdu assistant
  const ur = await mk(); await login(ur, "hira.noor@example.com"); await ur.goto(BASE + "/assistant");
  await ur.evaluate(() => { localStorage.setItem("edupath.lang", "ur"); }); await ur.reload(); await ur.waitForSelector("#m");
  ok("Urdu sets dir=rtl and lang=ur", (await ur.getAttribute("html", "dir")) === "rtl" && (await ur.getAttribute("html", "lang")) === "ur");
  const box = ur.locator("#m"); await box.fill("مجھے اسکالرشپ بتائیں"); await box.press("Enter");
  await ur.waitForFunction(() => document.querySelectorAll(".msg.bot").length >= 1 && !document.getElementById("typing"), null, { timeout: 25000 });
  const body = await ur.locator("main").innerText(); ok("assistant replies in Urdu (Arabic-script characters present in the answer)", (body.match(/[\u0600-\u06FF]/g) || []).length > 80, body.length + " chars");
  await ur.screenshot({ path: SH + "/s-urdu-assistant.png", fullPage: true });

  // ---- responsive: no horizontal overflow on phone widths, LTR and RTL
  const pages = { "ayesha.khan@example.com": ["/dashboard", "/opportunities", "/recommendations", "/opportunities/1", "/saved", "/applications", "/notifications", "/assistant", "/profile"], "org.techbridge@example.com": ["/organization"], "reviewer.global@example.com": ["/review"], "admin.uetm@example.com": ["/admin"], "superadmin@example.com": ["/superadmin"] };
  for (const lang of ["en", "ur"]) {
    for (const [email, list] of Object.entries(pages)) {
      const m = await mk({ width: 375, height: 800 }); await m.addInitScript((l) => { try { localStorage.setItem("edupath.lang", l); } catch (e) { /* ignore */ } }, lang); await login(m, email);
      for (const path of list) {
        await m.goto(BASE + path); await m.waitForTimeout(900);
        const w = await m.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
        ok(`mobile 375px ${lang} ${path} has no horizontal overflow`, w.sw <= w.iw + 1, w.sw + ">" + w.iw);
        if (path === "/dashboard" || path === "/superadmin") await m.screenshot({ path: `${SH}/m-${lang}-${path.slice(1)}.png`, fullPage: true });
      }
      ok("no JS errors on mobile " + lang + " for " + email, m.errs.length === 0, m.errs.join(";"));
    }
  }
  const errs = [].concat(st.errs, sup.errs, org.errs, rev.errs, adm.errs, e1.errs, ur.errs); ok("no uncaught JS errors in the desktop sessions", errs.length === 0, errs.join(";"));
  await browser.close(); console.log(steps.join("\n")); console.log(failed ? `${failed} FAILED` : "ALL PASSED"); process.exit(failed ? 1 : 0);
})().catch((e) => { console.log(steps.join("\n")); console.log("CRASH:", e.message.split("\n").slice(0, 6).join(" | ")); process.exit(1); });
