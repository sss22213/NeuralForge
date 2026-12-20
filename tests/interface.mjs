// Non-destructive browser smoke test. Uses a fresh guest session.
import { chromium } from "../ui/node_modules/playwright-core/index.mjs";
import assert from "node:assert/strict";
const browser = await chromium.launch({ args: ["--no-proxy-server"] });
const base =
  process.env.NEURALFORGE_URL ||
  process.env.MODELBAY_URL ||
  "http://127.0.0.1:8090/";
try {
  const page = await browser.newPage({
    viewport: { width: 1366, height: 900 },
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e));
  page.setDefaultTimeout(6500);
  await page.goto(base);
  await page.locator(".hero").waitFor();
  assert.match(await page.title(), /NeuralForge/);
  assert.equal(await page.locator(".logo").innerText(), "NeuralForge");
  assert(await page.locator(".logo img").evaluate((el) => el.naturalWidth > 0));
  assert(await page.locator('link[rel="icon"]').getAttribute("href"));
  await page.locator(".login").click();
  assert.match(await page.locator(".dialog").innerText(), /NeuralForge/);
  await page.keyboard.press("Escape");
  const panel = page.locator(".serviceList");
  await page.locator(".serviceToggle").click();
  await panel.locator(".line").first().waitFor();
  assert.equal(await panel.locator(".line").count(), 6);
  for (const name of [
    "Heretic",
    "LoRA Forge",
    "ClamAV",
    "Ollama",
    "NAS",
    "Hugging Face",
  ]) {
    assert((await panel.innerText()).includes(name));
  }
  await page.keyboard.press("Escape");
  for (const [lang, heading] of [
    ["zh-CN", "探索模型"],
    ["ja", "モデル探索"],
    ["zh-TW", "探索模型"],
    ["en", "Explore"],
  ]) {
    await page.selectOption(".language select", lang);
    assert.equal(await page.locator(".hero h1").innerText(), heading);
    assert.equal(await page.getAttribute("html", "lang"), lang);
  }
  await page.locator(".theme").click();
  await page.reload();
  await page.locator(".hero").waitFor();
  assert.equal(await page.getAttribute("html", "lang"), "en");
  assert.equal(await page.getAttribute("html", "data-theme"), "dark");
  await page.setViewportSize({ width: 375, height: 812 });
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.locator(".theme").click();
  assert.equal(await page.getAttribute("html", "data-theme"), "light");
  await page.route(
    "**/api/services*",
    async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 5000));
      await route.abort().catch(() => {});
    },
    { times: 1 },
  );
  await page.locator(".serviceToggle").click();
  await panel.locator("[role=alert]").waitFor();
  await panel.locator(".outline").click();
  await panel.locator(".line").first().waitFor();
  assert.deepEqual(errors, []);
  console.log("Service list, timeout recovery, languages and themes passed.");
} finally {
  await browser.close();
}
