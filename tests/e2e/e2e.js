const { chromium } = require("playwright");
const BASE = "http://localhost:5055", SH = process.argv[2];
const PW = "EduPath@Demo1";
(async () => {
  const browser = await chromium.launch();
  const problems = [];
  async function session(email, pages, lang) {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    if (lang) await ctx.addInitScript((l) => localStorage.setItem("edupath.lang", l), lang);
    const page = await ctx.newPage();
    page.on("console", (m) => { if (m.type() === "error") problems.push(`[${email}] console: ${m.text()}`); });
    page.on("pageerror", (e) => problems.push(`[${email}] pageerror: ${e.message}`));
    page.on("response", (r) => { if (r.status() >= 400 && r.url().includes("/api/") && ![401].includes(r.status())) problems.push(`[${email}] ${r.status()} ${r.request().method()} ${r.url().replace(BASE, "")}`); });
    await page.goto(BASE + "/login"); await page.fill("#email", email); await page.fill("#password", PW);
    await Promise.all([page.waitForURL((u) => !u.pathname.startsWith("/login")), page.click("button[type=submit]")]);
    for (const [path, name] of pages) {
      await page.goto(BASE + path); await page.waitForLoadState("networkidle");
      const txt = await page.locator("#app").innerText();
      if (/Something went wrong|aria-busy/.test(txt) ) problems.push(`[${email}] ${path}: error/loading state visible`);
      const missing = (await page.content()).match(/>(nav_|act_|st_|an_|lvl_)[a-z_]+</g); if (missing) problems.push(`[${email}] ${path}: untranslated keys ${missing.slice(0,3)}`);
      await page.screenshot({ path: `${SH}/${name}.png`, fullPage: true });
      console.log("ok", email.split("@")[0], path);
    }
    return { ctx, page };
  }
  await session("ayesha.khan@example.com", [["/dashboard","s-dashboard"],["/opportunities","s-discover"],["/recommendations","s-recs"],["/opportunities/1","s-detail"],["/saved","s-saved"],["/applications","s-apps"],["/notifications","s-notifs"],["/assistant","s-assistant"],["/profile","s-profile"]]);
  await session("hira.noor@example.com", [["/dashboard","u-dashboard"],["/assistant","u-assistant"],["/opportunities","u-discover"]], "ur");
  await session("org.techbridge@example.com", [["/organization","o-org"]]);
  await session("reviewer.global@example.com", [["/review","r-review"]]);
  await session("admin.uetm@example.com", [["/admin","a-admin"]]);
  await session("superadmin@example.com", [["/superadmin","x-super"]]);
  await browser.close();
  console.log(problems.length ? "PROBLEMS:\n" + problems.join("\n") : "NO PROBLEMS");
})();
