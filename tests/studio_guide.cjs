const assert = require("node:assert/strict");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE_PATH);
const origin = process.argv[2];

async function checkGuide() {
  const browser = await chromium.launch({ executablePath: process.env.PORTAL_BROWSER_PATH });
  try {
    const page = await browser.newPage({ reducedMotion: "reduce" });
    page.setDefaultTimeout(7500);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));

    await page.goto(`${origin}/guide?lang=fa`);
    await page.waitForFunction(() => window.barba?.wrapper);
    assert.equal(await page.locator("html").getAttribute("dir"), "rtl");
    const originalTitle = await page.title();
    await page.evaluate(() => { window.guideNavigationSentinel = true; });

    await page.locator('nav [data-guide-topic="peers"]').click();
    await page.locator('main[data-barba-namespace="peers"] h1').waitFor();
    await page.waitForFunction(() => document.activeElement.matches('main[data-barba-namespace="peers"] h1'));
    assert.equal(await page.evaluate(() => window.guideNavigationSentinel), true, "Guide navigation retains the document");
    assert.equal(await page.locator('nav [data-guide-topic="peers"]').getAttribute("aria-current"), "page");
    assert.match(page.url(), /\/guide\/peers\?lang=fa$/);
    assert.notEqual(await page.title(), originalTitle);
    assert.equal(await page.locator('script[src*="gsap.min.js"]').count(), 0, "Reduced motion skips GSAP");

    await page.goBack();
    await page.locator('main[data-barba-namespace="overview"] h1').waitFor();
    assert.equal(await page.title(), originalTitle);

    await page.locator('nav [data-guide-topic="peers"]').click();
    await page.locator('main[data-barba-namespace="peers"] h1').waitFor();
    await page.locator("[data-guide-language]").click();
    await page.waitForURL(/\/guide\/peers\?lang=en$/);
    assert.equal(await page.locator("html").getAttribute("dir"), "ltr");
    assert.equal(await page.locator("main h1").textContent(), "Create and connect a peer");
    assert.deepEqual(errors, []);
    console.log("Guide: Barba page switch, Back, reduced motion, and Persian-to-English language switch passed.");
  } finally {
    await browser.close();
  }
}

checkGuide().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
