// Browser test of the main flow against a running, freshly seeded demo:
//   DEMO_PASSWORD=... npm run e2e        (needs Playwright; not a project dependency)
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
const { chromium } = createRequire(import.meta.url)("playwright");

const base = process.env.BASE_URL ?? "http://localhost:3000";
const shots = "e2e-shots";
mkdirSync(shots, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
page.setDefaultTimeout(10_000);
const problems = [];
page.on("pageerror", (e) => problems.push(e.message));
page.on("console", (m) => m.type() === "error" && !m.text().includes("401") && problems.push(m.text()));

await page.goto(base);
await page.waitForURL("**/login");
await page.getByLabel("Email").fill("admin@example.com");
await page.getByLabel("Password").fill("wrong password");
await page.getByRole("button", { name: "Sign in" }).click();
await page.getByText("Email or password is incorrect.").waitFor();
await page.getByLabel("Password").fill(process.env.DEMO_PASSWORD);
await page.getByRole("button", { name: "Sign in" }).click();

// Queue: wait for the worker to finish reading.
await page.getByRole("row").nth(10).waitFor();
await page.waitForFunction(() => !document.body.innerText.includes("Reading…"));
await page.getByRole("row", { name: /fax-npi-typo/ }).getByText("1 error").waitFor();
await page.getByRole("row", { name: /fax-07004/ }).getByText("Check type").waitFor();
await page.screenshot({ path: `${shots}/1-queue.png` });

// A wrong NPI digit blocks approval until it is corrected.
await page.getByRole("row", { name: /fax-npi-typo/ }).getByRole("link").click();
await page.getByText("fails its check digit").waitFor();
const npi = page.getByLabel("Prescriber NPI");
await npi.focus();
await page.locator(".mark").waitFor();
await page.locator(".sheet img").first().evaluate((img) => img.decode());
await page.waitForTimeout(400);
assert(await page.getByRole("button", { name: "Approve" }).isDisabled());
await page.screenshot({ path: `${shots}/2-review.png` });
await npi.fill("1234567893");
await npi.press("Enter");
await page.getByText("fails its check digit").waitFor({ state: "detached" });
await page.getByRole("button", { name: "Approve" }).click();
// Approving moves on to the next document, ready to work on.
await page.getByText("fax-07001.pdf").first().waitFor();
await page.locator("#approve:enabled").waitFor();

// It is in the archive with its history, and read-only.
await page.goto(base);
await page.getByRole("button", { name: /^Approved/ }).click();
await page.getByRole("row", { name: /fax-npi-typo/ }).getByRole("link").click();
await page.getByText("Approved by admin@example.com").waitFor();
await page.getByText(/^History/).click();
await page.getByText("prescriber_npi:").waitFor();
assert(await page.getByLabel("Prescriber NPI").evaluate((e) => e.readOnly));

// Uploading the same file again raises a duplicate warning.
await page.goto(base);
await page.waitForSelector("tbody tr");
const id = (await page.locator("tbody a").first().getAttribute("href")).split("/").pop();
await page.setInputFiles('input[type="file"]', process.env.SAMPLE ?? "../samples/fax-07001.pdf");
await page.waitForFunction(() => document.querySelectorAll("tbody tr").length === 10 && !document.body.innerText.includes("Reading…"));
await page.locator("tbody a").last().click();
await page.getByText("Possible duplicate").waitFor();
assert(id);
assert(await page.getByRole("button", { name: "Approve" }).isDisabled());
await page.getByLabel(/not a duplicate/).check();
assert(await page.getByRole("button", { name: "Approve" }).isEnabled());

// Reject it.
await page.getByRole("button", { name: "Reject…" }).click();
await page.getByLabel("Why are you rejecting this?").fill("Duplicate fax");
await page.getByRole("button", { name: "Reject document" }).click();
await page.waitForFunction(() => !document.body.innerText.includes("Duplicate fax"));

for (const [i, name] of ["insights", "audit"].entries()) {
  await page.goto(`${base}/${name}`);
  await page.locator("tbody tr").first().waitFor();
  await page.screenshot({ path: `${shots}/${i + 3}-${name}.png` });
}

// Phone: nothing wider than the screen.
await page.setViewportSize({ width: 390, height: 844 });
await page.goto(base);
await page.locator("tbody a").first().click();
await page.locator(".field input").first().focus();
await page.waitForTimeout(500);
assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "page scrolls sideways on a phone");
await page.screenshot({ path: `${shots}/5-phone.png` });

assert.deepEqual(problems, []);
await browser.close();
console.log("e2e passed");
