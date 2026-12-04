// End-to-end UI test: console (TV) interface + web dashboard, driven like a controller/keyboard user.
// Usage: node tests/e2e/ui.e2e.js <console-url> <admin-url> <screenshot-dir> <sample-file>
// Started by scripts/test-ui.sh, which runs both servers in --dev mode on a throwaway NEXORA_ROOT.
const { chromium } = require("playwright");
const assert = require("assert");

const [consoleUrl, adminUrl, outDir, sample] = process.argv.slice(2);
const errors = [];
const watch = (p) => {
  p.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  p.on("console", (m) => { if (m.type() === "error" && !m.text().includes("401")) errors.push(`console: ${m.text()}`); });
};

(async () => {
  const b = await chromium.launch();
  // --- console: first boot wizard ---
  const tv = await b.newPage({ viewport: { width: 1920, height: 1080 } });
  watch(tv);
  const shot = async (page, name) => { await page.waitForTimeout(700); await page.screenshot({ path: `${outDir}/${name}.png` }); };
  await tv.goto(consoleUrl);
  await tv.waitForSelector(".stepper");
  await shot(tv, "tv-01-welcome");
  await tv.keyboard.press("Enter");                       // A: start
  await tv.waitForSelector("h1:has-text('Langue')");
  for (let i = 0; i < 4; i++) await tv.keyboard.press("KeyE");   // RB: language → network → controller → persistence → admin
  await tv.waitForSelector("h1:has-text('Compte administrateur')");
  await shot(tv, "tv-02-admin-step");
  // Account creation goes through the on-screen keyboard; drive the API for the secret parts.
  const r = await tv.evaluate(() => fetch("/api/setup/admin", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "admin", password: "Sup3r-Secret", pin: "2580" }) }).then((x) => x.status));
  assert.strictEqual(r, 200, "admin creation");
  await tv.evaluate(() => fetch("/api/setup/complete", { method: "POST" }));
  await tv.reload();
  await tv.waitForSelector(".tile, .card");
  await shot(tv, "tv-03-home");
  for (const v of ["games", "cloud", "moonlight", "store", "settings", "install"]) {
    await tv.evaluate((v) => window.nexora.go(v), v);
    await tv.waitForTimeout(600);
    assert.ok(await tv.locator("#view h1").count() > 0, `view ${v} renders a title`);
    await shot(tv, `tv-10-${v}`);
  }
  // Y + PIN unlocks administration
  await tv.keyboard.press("KeyY");
  await tv.waitForSelector(".pinpad");
  await tv.keyboard.type("2580");
  await tv.keyboard.press("KeyM");
  await tv.waitForSelector("#view h1:has-text('Système')");
  await shot(tv, "tv-20-admin");

  // --- web dashboard ---
  const web = await b.newPage({ viewport: { width: 1440, height: 900 } });
  watch(web);
  await web.goto(adminUrl);
  await web.fill("[name=username]", "admin");
  await web.fill("[name=password]", "bad-password");
  await web.click("button[type=submit]");
  await web.waitForFunction(() => document.querySelector("#login-error").textContent.length > 0);
  await web.fill("[name=password]", "Sup3r-Secret");
  await web.click("button[type=submit]");
  await web.waitForSelector("#shell:not([hidden])");
  await shot(web, "web-01-overview");
  for (const pg of ["store", "network", "services", "remote", "backups", "logs", "users", "settings"]) {
    await web.goto(`${adminUrl}#${pg}`);
    await web.waitForTimeout(700);
    assert.ok(!(await web.locator("#page .notice").filter({ hasText: "Erreur" }).count()), `page ${pg}`);
    await shot(web, `web-10-${pg}`);
  }
  await web.goto(`${adminUrl}#games`);
  await web.waitForSelector("input[type=file]");
  await web.setInputFiles("input[type=file]", sample);
  await web.waitForSelector("td:has-text('test-homebrew')", { timeout: 15000 });
  await shot(web, "web-20-import");

  await b.close();
  if (errors.length) { console.error(errors.join("\n")); process.exit(1); }
  console.log("UI e2e: OK");
})().catch((e) => { console.error(e); process.exit(1); });
