// Developer QA only. Requires a running OfficeAI server and playwright-core.
// Usage: node tools/ui_smoke.mjs   (server on http://127.0.0.1:8770 by default)
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const playwrightCandidates = [
  process.env.PLAYWRIGHT_CORE,
  path.join(root, "node_modules", "playwright-core", "index.mjs"),
  path.resolve(root, "..", "tideora-launch", "node_modules", "playwright-core", "index.mjs"),
].filter(Boolean);
const playwrightModule = playwrightCandidates.find(candidate => fs.existsSync(candidate));
if (!playwrightModule) {
  throw new Error("playwright-core not found. Set PLAYWRIGHT_CORE to its index.mjs path, or run npm install playwright-core.");
}
const { chromium } = await import(pathToFileURL(playwrightModule).href);
const outDir = path.join(root, "screenshots");
fs.mkdirSync(outDir, { recursive: true });
const base = process.env.OFFICEAI_URL || "http://127.0.0.1:8770";
const chrome = process.env.CHROME_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe";

const browser = await chromium.launch({
  executablePath: chrome,
  headless: true,
  args: ["--no-sandbox", "--hide-scrollbars", "--force-color-profile=srgb"],
});
const errors = [];
const results = {};
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1040 }, deviceScaleFactor: 1 });
  const page = await context.newPage();
  page.on("pageerror", error => errors.push("pageerror: " + error.message));
  page.on("console", message => { if (message.type() === "error") errors.push("console: " + message.text()); });
  await page.goto(base + "/", { waitUntil: "networkidle" });
  await page.waitForTimeout(700);
  results.title = await page.title();
  results.initialStatus = await page.locator("#model-status").innerText();
  results.themeCount = await page.locator(".theme-option").count();
  await page.screenshot({ path: path.join(outDir, "01-home-slideloom.png") });

  // SlideLoom: built-in finished sample
  await page.locator("#sl-sample").click();
  await page.waitForSelector("#sl-result:not([hidden])", { timeout: 30000 });
  await page.frameLocator("#sl-frame").locator(".slide.active").waitFor({ timeout: 15000 });
  await page.waitForTimeout(900);
  results.sampleMode = await page.locator("#sl-mode-chip").innerText();
  results.sampleTitle = await page.locator("#sl-deck-title").innerText();
  await page.screenshot({ path: path.join(outDir, "02-slideloom-sample.png") });
  const previewUrl = await page.locator("#sl-frame").getAttribute("src");
  const deckPage = await context.newPage();
  deckPage.on("pageerror", error => errors.push("deck pageerror: " + error.message));
  for (const [slide, name] of [[2, "section"], [3, "cards"], [4, "stats"], [6, "timeline"], [7, "quote"], [9, "closing"]]) {
    await deckPage.goto(base + previewUrl.split("?")[0] + "#slide-" + slide, { waitUntil: "load" });
    await deckPage.waitForTimeout(1200);
    await deckPage.screenshot({ path: path.join(outDir, "deck-aurora-" + String(slide).padStart(2, "0") + "-" + name + ".png") });
  }
  await deckPage.close();

  // SlideLoom: offline generation from the bundled markdown outline
  await page.locator("#sl-load-example").click();
  await page.waitForFunction(() => document.querySelector("#sl-content").value.length > 100);
  await page.locator("#sl-generate").click();
  await page.waitForFunction(() => {
    const chip = document.querySelector("#sl-mode-chip");
    return chip && chip.textContent.includes("离线排版") && !document.querySelector("#sl-result").hidden;
  }, null, { timeout: 30000 });
  results.outlineMode = await page.locator("#sl-mode-chip").innerText();
  results.outlineTitle = await page.locator("#sl-deck-title").innerText();
  await page.frameLocator("#sl-frame").locator(".slide.active").waitFor({ timeout: 15000 });
  await page.waitForTimeout(900);
  await page.screenshot({ path: path.join(outDir, "03-slideloom-outline.png") });

  // DocAtlas: load sample library, ask a question, inspect citations
  await page.locator('.nav-item[data-view="docatlas"]').click();
  await page.waitForTimeout(250);
  await page.locator("#da-load-sample").click();
  await page.waitForFunction(() => document.querySelector("#da-doc-count").textContent.includes("3"), null, { timeout: 30000 });
  await page.waitForTimeout(300);
  results.docCount = await page.locator("#da-doc-count").innerText();
  results.docChips = await page.locator("#da-suggestions .prompt-chip").allInnerTexts();
  await page.locator("#da-suggestions .prompt-chip").first().click();
  await page.waitForFunction(() => {
    const typing = document.querySelector("#da-messages [data-typing]");
    return !typing && document.querySelectorAll("#da-messages .message.assistant").length > 0;
  }, null, { timeout: 30000 });
  await page.waitForTimeout(400);
  results.docAnswerMode = await page.locator("#da-messages .message.assistant .mode-pill").last().innerText();
  results.docAnswer = (await page.locator("#da-messages .message.assistant .bubble").last().innerText()).slice(0, 420);
  results.sourceCount = await page.locator("#da-messages .message.assistant .source-item").count();
  await page.screenshot({ path: path.join(outDir, "04-docatlas-answer.png") });

  // DataPrism: load sample spreadsheet, click the first suggestion
  await page.locator('.nav-item[data-view="dataprism"]').click();
  await page.waitForTimeout(200);
  await page.locator("#dp-load-sample").click();
  await page.waitForSelector("#dp-workspace:not([hidden])", { timeout: 30000 });
  await page.waitForTimeout(300);
  results.datasetTitle = await page.locator("#dp-title").innerText();
  results.suggestionCount = await page.locator("#dp-suggestions .suggestion").count();
  await page.locator("#dp-suggestions .suggestion").first().click();
  await page.waitForSelector("#dp-result:not([hidden])", { timeout: 30000 });
  await page.waitForTimeout(500);
  results.analysisTitle = await page.locator("#dp-result-title").innerText();
  results.analysisAnswer = await page.locator("#dp-answer").innerText();
  results.chartSvg = await page.locator("#dp-chart svg").count();
  await page.locator("#dp-result").scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(outDir, "05-dataprism-analysis.png") });

  // Settings modal
  await page.locator("#top-settings").click();
  await page.waitForSelector("#settings-modal:not([hidden])");
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(outDir, "06-settings.png") });
  await page.locator("#set-base").fill("https://example.test/v1");
  await page.locator("#set-model").fill("demo-model");
  await page.locator("#settings-save").click();
  await page.waitForTimeout(250);
  results.statusAfterSave = await page.locator("#model-status span").innerText();
  await page.locator("#top-settings").click();
  await page.locator("#settings-clear").click();
  await page.locator("#settings-close").click();
  await page.waitForTimeout(250);
  results.statusAfterClear = await page.locator("#model-status span").innerText();

  results.pageErrors = errors;
  console.log(JSON.stringify(results, null, 2));
  if (errors.length) process.exitCode = 1;
} finally {
  await browser.close();
}
