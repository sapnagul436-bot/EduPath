const { chromium } = require("playwright");
const BASE = "http://localhost:5055", PW = "EduPath@Demo1", SH = process.argv[2];
const steps = []; let failed = 0;
const ok = (n, c, extra) => { steps.push((c ? "PASS " : "FAIL ") + n + (c ? "" : "  " + (extra || ""))); if (!c) failed++; };
(async () => {
  const browser = await chromium.launch();
  const mk = async () => { const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } }); const p = await ctx.newPage(); p.on("dialog", (d) => d.accept("Needs a clearer source link.")); const errs = []; p.on("pageerror", (e) => errs.push(e.message)); p.errs = errs; return p; };
  const login = async (p, email) => { await p.goto(BASE + "/login"); await p.fill("#email", email); await p.fill("#password", PW); await Promise.all([p.waitForURL((u) => !u.pathname.startsWith("/login")), p.click("button[type=submit]")]); };
  const unique = "Flow Test Scholarship " + Date.now();

  // 1. registration through the UI
  const s = await mk(); await s.goto(BASE + "/register"); await s.waitForSelector("#university_id option:nth-child(2)", { state: "attached" });
  await s.fill("#full_name", "Flow Student"); await s.fill("#email", `flow${Date.now()}@example.com`); await s.fill("#password", "Passw0rd!x1");
  await s.selectOption("#university_id", { label: "UET Mardan" }); await s.waitForSelector("#department_id:not([disabled]) option:nth-child(2)", { state: "attached" });
  await s.selectOption("#department_id", { label: "Computer Science" }); await s.waitForSelector("#programme_id:not([disabled]) option:nth-child(2)", { state: "attached" });
  await s.selectOption("#programme_id", { label: "BS Computer Science" }); await s.fill("#semester", "5"); await s.fill("#cgpa", "3.3");
  await s.fill("#skills input", "Python, SQL"); await s.fill("#interests input", "Artificial Intelligence"); await s.click("#f button[type=submit]");
  await s.waitForURL("**/dashboard"); ok("student registers and lands on dashboard", (await s.locator("h1").innerText()).includes("Flow"));
  await s.waitForSelector("#recs .opp"); ok("dashboard shows real recommendations", (await s.locator("#recs .opp").count()) > 0);

  // 2. discovery, filters, detail, save, track
  await s.goto(BASE + "/opportunities"); await s.waitForSelector("#list .opp"); const all = await s.locator("#list .opp").count();
  await s.selectOption("#category", "scholarship"); await s.click("#f button[type=submit]"); await s.waitForTimeout(600);
  const titles = await s.locator("#list .opp h3").allInnerTexts(); ok("category filter narrows the list", titles.length > 0 && titles.every((x) => /Scholarship|Aid/i.test(x)), titles.join("|"));
  await s.locator("#list .opp h3 a").first().click(); await s.waitForSelector("#acts #saveBtn");
  await s.click("#saveBtn"); await s.waitForFunction(() => document.querySelector("#saveBtn").textContent.includes("Remove"));
  await s.click("#trackBtn"); await s.waitForSelector("#trk"); await s.selectOption("#trk", "applied"); await s.waitForSelector(".toast-i");
  ok("save + track + status change on detail page", true);
  await s.goto(BASE + "/saved"); await s.waitForSelector("#list .opp"); ok("saved page lists it", (await s.locator("#list .opp").count()) === 1);
  await s.goto(BASE + "/applications"); await s.waitForSelector("#list .opp"); const txt = await s.locator("#list").innerText();
  ok("applications page shows self-reported status and honest note", /Applied \(self-reported\)/.test(txt) && /does not submit applications/.test(await s.locator("#app").innerText()));
  await s.click("[data-hist]"); await s.waitForSelector("ul.small li"); ok("application history is shown", (await s.locator("ul.small li").count()) >= 1);
  await s.screenshot({ path: SH + "/f-apps.png", fullPage: true });

  // 3. recommendations + assistant + notifications
  await s.goto(BASE + "/recommendations"); await s.waitForSelector("#list .opp .why"); ok("recommendations carry explanations", (await s.locator("#list .why").first().innerText()).length > 20);
  await s.goto(BASE + "/assistant"); await s.fill("#m", "What closes soon?"); await s.click("#f button[type=submit]"); await s.waitForSelector(".msg.bot .src", { timeout: 10000 });
  const bot = await s.locator(".msg.bot").last().innerText(); ok("assistant answers from verified listings with sources", /closing soonest/.test(bot) && /Sources/.test(bot), bot.slice(0, 120));
  await s.screenshot({ path: SH + "/f-assistant.png" });
  await s.goto(BASE + "/notifications"); await s.waitForSelector("#prefs form"); ok("notification centre and preferences load", true);

  // 4. language switch
  await s.click("#langBtn"); await s.waitForLoadState("load"); ok("Urdu switches the page to RTL", (await s.evaluate(() => document.documentElement.dir)) === "rtl");
  await s.evaluate(() => localStorage.setItem("edupath.lang", "en"));

  // 5. role protection
  await s.goto(BASE + "/admin"); ok("student cannot open the admin dashboard (403 page)", /not for your account/.test(await s.locator("#app").innerText()));
  const api = await s.evaluate(async () => (await fetch("/api/v1/analytics/overview")).status); ok("analytics API refuses a student", api === 403);

  // 6. organization creates + submits an opportunity through the UI
  const o = await mk(); await login(o, "org.techbridge@example.com"); await o.goto(BASE + "/organization"); await o.waitForSelector("#newOpp");
  await o.click("#newOpp"); await o.waitForSelector("#ef");
  await o.fill("#title", unique); await o.selectOption("#category", "scholarship"); await o.fill("#provider_name", "TechBridge Sample Ltd"); await o.fill("#summary", "A scholarship created during the end-to-end test.");
  await o.fill("#description", "Sample opportunity created for demonstration; it is not a real offer."); await o.fill("#source_url", "https://example.com/flow"); await o.fill("#application_url", "https://example.com/flow/apply");
  const d = new Date(Date.now() + 20 * 864e5).toISOString().slice(0, 10); await o.fill("#deadline", d); await o.selectOption("#location_type", "online");
  await o.click("#ef button[type=submit]"); await o.waitForSelector("text=" + unique);
  await o.locator("tr", { hasText: unique }).locator("[data-act=submit]").click(); await o.locator("tr", { hasText: unique }).locator("text=Pending review").first().waitFor(); ok("organization creates a draft and submits it for review", true);

  // 7. reviewer starts review + verifies
  const r = await mk(); await login(r, "reviewer.global@example.com"); await r.goto(BASE + "/review"); await r.waitForSelector("#tbl tbody tr");
  await r.fill("#mq", unique); await r.waitForTimeout(700); const row = r.locator("#tbl tr", { hasText: unique }); await row.locator("[data-act=start_review]").click(); await r.waitForSelector("#tbl [data-act=verify]");
  await r.locator("#tbl tr", { hasText: unique }).locator("[data-act=verify]").click(); await r.locator("#tbl tr", { hasText: unique }).locator("text=Verified").first().waitFor(); ok("reviewer starts review and verifies", true);
  const unpub = await (await fetch(BASE + "/api/v1/opportunities?q=" + encodeURIComponent(unique))).json(); ok("unverified/unpublished item is not publicly visible yet", unpub.data.length === 0);

  // 8. super admin approves + publishes
  const a = await mk(); await login(a, "superadmin@example.com"); await a.goto(BASE + "/superadmin"); await a.waitForSelector("#tbl tbody tr");
  await a.fill("#mq", unique); await a.waitForTimeout(700); await a.locator("#tbl tr", { hasText: unique }).locator("[data-act=approve]").click(); await a.waitForSelector("#tbl [data-act=publish]");
  await a.locator("#tbl tr", { hasText: unique }).locator("[data-act=publish]").click(); await a.locator("#tbl tr", { hasText: unique }).locator(".pill", { hasText: "Published" }).first().waitFor(); ok("super admin approves and publishes", true);
  await a.screenshot({ path: SH + "/f-super.png", fullPage: true });

  // 9. the student now finds it; the organization's owner and student got notified
  const pub = await (await fetch(BASE + "/api/v1/opportunities?q=" + encodeURIComponent(unique))).json(); ok("published opportunity is now publicly discoverable", pub.data.length === 1);
  await s.goto(BASE + "/opportunities?q=" + encodeURIComponent(unique)); await s.waitForSelector("#list .opp"); ok("student finds it through search in the UI", (await s.locator("#list .opp").count()) === 1);
  await o.goto(BASE + "/notifications"); await o.waitForSelector("#list .notif"); const nt = await o.locator("#list").innerText(); ok("organization is notified of approval and publication", /approved/i.test(nt) && /published/i.test(nt), nt.slice(0, 200));

  const errs = [].concat(s.errs, o.errs, r.errs, a.errs); ok("no uncaught JavaScript errors", errs.length === 0, errs.join(";"));
  await browser.close(); console.log(steps.join("\n")); console.log(failed ? `${failed} FAILED` : "ALL PASSED");
})().catch((e) => { console.log(steps.join("\n")); console.log("CRASH:", e.message.split("\n").slice(0, 6).join(" | ")); process.exit(1); });
