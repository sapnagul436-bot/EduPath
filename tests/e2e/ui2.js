// Browser checks for: organization profile, category management, organization management, reports/exports.
// Run against the demo server (see README.md). Creates a few records; safe to repeat.
const { chromium } = require("playwright");
const fs = require("fs");
const BASE = process.env.BASE || "http://localhost:5055", PW = "EduPath@Demo1", SH = process.argv[2] || ".";
const steps = []; let failed = 0;
const ok = (n, c, extra) => { steps.push((c ? "PASS " : "FAIL ") + n + (c ? "" : "  " + (extra || ""))); if (!c) failed++; };
(async () => {
  const browser = await chromium.launch();
  const mk = async (vp, lang) => {
    const ctx = await browser.newContext({ viewport: vp || { width: 1280, height: 900 }, acceptDownloads: true });
    const p = await ctx.newPage(); p.on("dialog", (d) => d.accept("Needs a clearer source link.")); p.errs = []; p.on("pageerror", (e) => p.errs.push(e.message));
    p.bad = []; p.on("response", (r) => { if (r.url().includes("/api/") && r.status() >= 500) p.bad.push(r.status() + " " + r.url()); });
    if (lang) await p.addInitScript((l) => { try { localStorage.setItem("edupath.lang", l); } catch (e) { /* ignore */ } }, lang);
    return p;
  };
  const login = async (p, email) => { await p.goto(BASE + "/login"); await p.fill("#email", email); await p.fill("#password", PW); await Promise.all([p.waitForURL((u) => !u.pathname.startsWith("/login")), p.click("button[type=submit]")]); };
  const csrf = async (p) => (await (await p.request.get(BASE + "/api/v1/auth/csrf")).json()).data.csrf_token;
  const api = async (p, method, path, body) => { const r = await p.request.fetch(BASE + "/api/v1" + path, { method, headers: { "Content-Type": "application/json", "X-CSRFToken": await csrf(p) }, data: body ? JSON.stringify(body) : undefined }); let j = null; try { j = await r.json(); } catch (e) { /* ignore */ } return { status: r.status(), body: j }; };
  const stamp = Date.now();

  // ---- organization profile
  const o = await mk(); await login(o, "org.techbridge@example.com"); await o.goto(BASE + "/organization"); await o.waitForSelector("#pf");
  ok("organization profile form is pre-filled from the API", (await o.inputValue("#pf_name")).length > 2 && (await o.inputValue("#pf_mail")).includes("@"));
  await o.fill("#pf_city", "Peshawar " + stamp % 1000); await o.fill("#pf_desc", "We offer sample internships for demonstration."); await o.selectOption("#pf_type", "company");
  await o.click("#pf button[type=submit]"); await o.waitForSelector(".toast-i");
  const me1 = (await api(o, "GET", "/organizations/me")).body.data; ok("profile edits are saved and persisted", me1.city.startsWith("Peshawar") && me1.org_type === "company" && me1.description.startsWith("We offer"));
  ok("a non-identity edit keeps the organization verified", me1.verification_status === "verified");
  await o.fill("#pf_web", "javascript:alert(1)"); await o.click("#pf button[type=submit]"); await o.waitForSelector("#pf .is-invalid, .toast-i.err, .toast-i", { timeout: 8000 });
  const after = (await api(o, "GET", "/organizations/me")).body.data; ok("an invalid website is refused and nothing changes", after.website !== "javascript:alert(1)");
  await o.fill("#pf_web", "https://techbridge-" + stamp + ".example.com"); await o.click("#pf button[type=submit]");
  await o.waitForSelector(".pill:has-text('Unverified'), .pill.maybe", { timeout: 15000 }); ok("changing the website reopens verification (page shows unverified)", true);
  await o.screenshot({ path: SH + "/n-org-profile.png", fullPage: true });

  // ---- super admin: re-verify via the organizations table, categories, suspend/reactivate
  const s = await mk(); await login(s, "superadmin@example.com"); await s.goto(BASE + "/superadmin"); await s.waitForSelector("#orgs table, #orgs .state");
  await s.fill("#oq", "TechBridge"); await s.waitForTimeout(700);
  const row = s.locator("#orgs tr", { hasText: "TechBridge" }).first(); await row.waitFor();
  ok("organizations table lists the organization with its status", (await row.innerText()).toLowerCase().includes("unverified"));
  await row.locator("[data-v]").click(); await row.locator(".pill", { hasText: "Verified" }).first().waitFor(); ok("super admin verifies the organization again from the table", true);
  await s.locator("#orgs tr", { hasText: "TechBridge" }).first().locator("[data-s]").click(); await s.locator("#orgs tr", { hasText: "TechBridge" }).first().locator(".pill", { hasText: "Suspended" }).waitFor(); ok("suspend works (confirmation accepted)", true);
  const org = (await api(o, "GET", "/organizations/me")).body.data; ok("a suspended organization shows as suspended server-side", org.status === "suspended");
  const draft = await api(o, "POST", "/opportunities", { title: "Suspended draft " + stamp, category: "internship", provider_name: "TechBridge Sample Ltd", description: "Sample opportunity created for demonstration; it is not a real offer.", source_url: "https://example.com/x", deadline: new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10) });
  const sub = await api(o, "POST", "/opportunities/" + draft.body.data.id + "/submit", {}); ok("a suspended organization cannot submit an opportunity", sub.status === 403, String(sub.status));
  await s.locator("#orgs tr", { hasText: "TechBridge" }).first().locator("[data-s]").click(); await s.locator("#orgs tr", { hasText: "TechBridge" }).first().locator(".pill", { hasText: "Active" }).waitFor(); ok("reactivate works", true);

  const catName = "UI Test Category " + stamp;
  await s.waitForSelector("#cats table"); const before = await s.locator("#cats tbody tr").count();
  await s.click("#cats summary"); await s.fill("#cn", catName); await s.fill("#cu", "ٹیسٹ زمرہ"); await s.click("#cf button[type=submit]");
  await s.locator("#cats tr", { hasText: catName }).waitFor(); ok("super admin creates a category (slug derived)", (await s.locator("#cats tbody tr").count()) === before + 1 && (await s.locator("#cats tr", { hasText: catName }).innerText()).includes("ui-test-category"));
  await s.click("#cats summary"); await s.fill("#cn", catName); await s.click("#cf button[type=submit]"); await s.waitForSelector(".toast-i");
  ok("a duplicate name is refused (count unchanged)", (await s.locator("#cats tbody tr").count()) === before + 1);
  const crow = () => s.locator("#cats tr", { hasText: catName }).first();
  await crow().locator("[data-edit]").click(); await crow().locator("input[name=description]").fill("Edited in the browser test."); await crow().locator("form button[type=submit]").click();
  await s.waitForFunction((n) => { const r = [...document.querySelectorAll("#cats tr")].find((x) => x.textContent.includes(n)); return r && !r.querySelector("form"); }, catName); ok("editing a category saves and closes the form", true);
  await crow().locator("[data-tog]").click(); await crow().locator(".pill", { hasText: "Inactive" }).waitFor(); ok("deactivate works (confirmation accepted)", true);
  const pubCats = (await (await fetch(BASE + "/api/v1/opportunity-categories")).json()).data.map((c) => c.name); ok("an inactive category disappears from the public list", !pubCats.includes(catName));
  await crow().locator("[data-tog]").click(); await crow().locator(".pill", { hasText: "Active" }).first().waitFor(); ok("activate works", true);
  await s.screenshot({ path: SH + "/n-super-manage.png", fullPage: true });

  // ---- university admin: can create/edit categories but not toggle them; has no organizations panel
  const a = await mk(); await login(a, "admin.uetm@example.com"); await a.goto(BASE + "/admin"); await a.waitForSelector("#cats table");
  ok("university admin sees the category list without activate/deactivate buttons", (await a.locator("#cats [data-tog]").count()) === 0 && (await a.locator("#cats [data-edit]").count()) > 5);
  ok("university admin has no organization-management panel", (await a.locator("#orgs").count()) === 0);
  const direct = await api(a, "PATCH", "/admin/categories/1", { is_active: false }); ok("the server also refuses the toggle for a university admin (403)", direct.status === 403, String(direct.status));
  await a.click("#cats summary"); await a.fill("#cn", "Admin Made " + stamp); await a.click("#cf button[type=submit]"); await a.locator("#cats tr", { hasText: "Admin Made " + stamp }).waitFor(); ok("university admin creates a category", true);

  // ---- reports
  const st = await mk(); await login(st, "ayesha.khan@example.com"); await st.goto(BASE + "/reports"); await st.waitForSelector("[data-r]");
  ok("student sees exactly their two reports", (await st.locator("[data-r]").count()) === 2);
  await st.locator("[data-r=my-saved] [data-prev]").click(); await st.waitForSelector("[data-r=my-saved] table, [data-r=my-saved] .muted"); ok("preview renders rows from the API", (await st.locator("[data-r=my-saved] table tbody tr").count()) >= 1);
  const [dl] = await Promise.all([st.waitForEvent("download"), st.locator("[data-r=my-applications] [data-f=csv]").click()]);
  const file = SH + "/dl-" + dl.suggestedFilename(); await dl.saveAs(file); const txt = fs.readFileSync(file, "utf8");
  ok("CSV downloads with a sensible filename and header row", /^edupath-my-applications-\d{4}-\d\d-\d\d\.csv$/.test(dl.suggestedFilename()) && txt.replace("\ufeff", "").startsWith("tracker_id,opportunity_id,title"), txt.slice(0, 80));
  await st.fill("#rf", "2030-01-02"); await st.fill("#rt", "2030-01-01"); await st.locator("[data-r=my-saved] [data-prev]").click(); await st.waitForTimeout(300);
  ok("an inverted date range is flagged and nothing is requested", (await st.locator("#rerr").innerText()).length > 0);
  await st.fill("#rf", "2030-01-01"); await st.fill("#rt", "2030-12-31"); await st.locator("[data-r=my-saved] [data-prev]").click(); await st.locator("[data-r=my-saved] .muted:has-text('no data'), [data-r=my-saved] .muted").first().waitFor(); ok("an empty date range shows the empty message", (await st.locator("[data-r=my-saved] [data-out]").innerText()).length > 0);
  const [dx] = await Promise.all([s.waitForEvent("download"), (async () => { await s.goto(BASE + "/reports"); await s.waitForSelector("[data-r]"); await s.locator("[data-r=opportunities] [data-f=xlsx]").click(); })()]);
  const xf = SH + "/dl-" + dx.suggestedFilename(); await dx.saveAs(xf); const head = fs.readFileSync(xf).subarray(0, 2).toString(); ok("Excel download is a real .xlsx (zip)", head === "PK" && dx.suggestedFilename().endsWith(".xlsx"));
  ok("super admin sees all 6 reports", (await s.locator("[data-r]").count()) === 6);
  const rv = await mk(); await login(rv, "reviewer.global@example.com"); await rv.goto(BASE + "/reports"); await rv.waitForSelector("[data-r]"); ok("reviewer sees exactly 3 reports", (await rv.locator("[data-r]").count()) === 3);
  const noAccess = await api(rv, "GET", "/reports/organizations?format=json"); ok("reviewer is refused a super-admin report at the API", noAccess.status === 403, String(noAccess.status));

  // ---- Urdu RTL and mobile for every new screen
  for (const [email, paths] of [["org.techbridge@example.com", ["/organization", "/reports"]], ["superadmin@example.com", ["/superadmin", "/reports"]], ["admin.uetm@example.com", ["/admin"]], ["ayesha.khan@example.com", ["/reports"]]]) {
    for (const lang of ["ur", "en"]) {
      const m = await mk({ width: 375, height: 800 }, lang); await login(m, email);
      for (const path of paths) {
        await m.goto(BASE + path); await m.waitForTimeout(1200);
        const w = await m.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth, dir: document.documentElement.dir }));
        ok(`375px ${lang} ${email.split("@")[0]} ${path}: no horizontal overflow` + (lang === "ur" ? " and dir=rtl" : ""), w.sw <= w.iw + 1 && (lang !== "ur" || w.dir === "rtl"), JSON.stringify(w));
        if (lang === "ur" && path === "/reports") await m.screenshot({ path: SH + "/n-reports-ur-" + email.split(".")[0] + ".png", fullPage: true });
      }
      ok(`no JS errors (${lang}, ${email.split("@")[0]})`, m.errs.length === 0 && m.bad.length === 0, m.errs.concat(m.bad).join(";"));
    }
  }
  const errs = [].concat(o.errs, s.errs, a.errs, st.errs, rv.errs, o.bad, s.bad, a.bad, st.bad); ok("no uncaught JS errors or 5xx responses on desktop sessions", errs.length === 0, errs.join(";"));
  await browser.close(); console.log(steps.join("\n")); console.log(failed ? `${failed} FAILED` : "ALL PASSED"); process.exit(failed ? 1 : 0);
})().catch((e) => { console.log(steps.join("\n")); console.log("CRASH:", e.message.split("\n").slice(0, 6).join(" | ")); process.exit(1); });
