// Records the product video. See "Make the video" in the README.
//   node make.mjs --ai [--by "Your Name"] [--link example.com] [--skip-eval]
//   node make.mjs            (AI off, no key needed)
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

const here = dirname(fileURLToPath(import.meta.url)), root = join(here, "..");
const { values: opt } = parseArgs({ options: {
  ai: { type: "boolean", default: false }, by: { type: "string" }, link: { type: "string" }, out: { type: "string" },
  "skip-eval": { type: "boolean", default: false }, "no-build": { type: "boolean", default: false } } });
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE ?? "playwright").then((m) => m.default ?? m);
const ffmpeg = process.env.FFMPEG_PATH ?? (await import("ffmpeg-static")).default;
const out = opt.out ?? join(root, opt.ai ? "faxwell-ai-demo.mp4" : "faxwell-demo.mp4");
const BASE = "http://127.0.0.1:3100", PASSWORD = "video-demo-password", K = 4 / 3, FPS = 30;
const fail = (m) => { console.error(`\n${m}`); process.exit(1); };
const step = (m) => console.log(`\n> ${m}`);

if (!existsSync(join(root, ".env"))) fail("Copy .env.example to .env first.");
if (opt.ai && !/^ANTHROPIC_API_KEY=\S+/m.test(readFileSync(join(root, ".env"), "utf8"))) fail("Set ANTHROPIC_API_KEY in .env first.");

const env = { ...process.env, POSTGRES_PASSWORD: "videodemo", DEMO_PASSWORD: PASSWORD, VIDEO_EXTRACTOR: opt.ai ? "claude" : "rules" };
function compose(...args) {
  const r = spawnSync("docker", ["compose", "-p", "faxwell-video", "-f", "docker-compose.yml", "-f", "video/compose.yml", ...args],
    { cwd: root, env, stdio: ["ignore", "inherit", "inherit"] });
  if (r.status !== 0) throw new Error(`docker compose ${args[0]} failed. Is Docker running?`);
}
const run = (args) => new Promise((ok, bad) => spawn(ffmpeg, ["-v", "error", "-y", ...args], { stdio: "inherit" })
  .on("exit", (c) => (c === 0 ? ok() : bad(new Error("ffmpeg failed")))));
const X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-r", String(FPS)];

const work = mkdtempSync(join(tmpdir(), "faxwell-video-"));
let browser, small;
try {
  step("Starting a separate copy of the app on port 3100");
  compose("down", "-v");
  compose("up", "-d", opt["no-build"] ? "--no-build" : "--build", "--scale", "worker=4");
  compose("exec", "-T", "api", "python", "-m", "app.cli", "seed-demo");

  const summary = join(root, "reports", "claude.json");
  if (opt.ai && !opt["skip-eval"]) {
    step("Measuring accuracy on 37 documents (paid API calls)");
    compose("exec", "-T", "api", "python", "-m", "app.evaluate", "--extractor", "claude", "--set", "all", "--out", "/tmp/claude.md");
    mkdirSync(join(root, "reports"), { recursive: true });
    for (const f of ["claude.md", "claude.json"]) compose("cp", `api:/tmp/${f}`, `reports/${f}`);
  }
  const report = opt.ai && existsSync(summary) ? JSON.parse(readFileSync(summary, "utf8")) : null;

  browser = await chromium.launch({ args: [`--force-device-scale-factor=${K}`] });
  step("Recording the app");
  small = opt.ai
    ? [...(report ? [`${report.correct} of ${report.fields} fields read correctly in a test of ${report.documents} synthetic faxes`] : []), "Every person and number shown is invented"]
    : ["Recorded with invented faxes and AI reading off"];
  const credit = [opt.by && `Built by ${opt.by}`, opt.link].filter(Boolean).join("  |  ");
  if (credit) small.push(credit);
  const appSeconds = await recordApp();
  step("Rendering the opening and closing");
  const [intro, outro] = await Promise.all([card("intro", 7), card("outro", 8.5)]);
  step("Putting it together");
  await assemble(intro, outro, appSeconds);
  console.log(`\nDone: ${out}`);
} catch (e) {
  console.error(`\n${e.message}`);
  process.exitCode = 1;
} finally {
  await browser?.close();
  rmSync(work, { recursive: true, force: true });
  compose("down", "-v");
}

async function cardPage() {
  const p = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  await p.goto(pathToFileURL(join(here, "cards.html")).href);
  await p.evaluate(async () => { await Promise.all([document.fonts.load("600 20px S"), document.fonts.load("20px S")]); await Promise.all([...document.images].map((i) => i.decode())); });
  return p;
}

async function card(kind, seconds) {
  const p = await cardPage(), dir = join(work, kind);
  mkdirSync(dir);
  await p.evaluate((l) => window.small(l), small);
  for (let i = 0; i < seconds * FPS; i++) {
    await p.evaluate(([k, t]) => window.seek(k, t), [kind, i / FPS]);
    await p.screenshot({ path: join(dir, `${String(i).padStart(4, "0")}.jpg`), type: "jpeg", quality: 95 });
  }
  await run(["-framerate", String(FPS), "-i", join(dir, "%04d.jpg"), ...X264, `${dir}.mp4`]);
  return { file: `${dir}.mp4`, seconds };
}

async function recordApp() {
  const strip = await (await browser.newContext({ viewport: { width: 1440, height: 90 }, deviceScaleFactor: K })).newPage();
  await strip.goto(pathToFileURL(join(here, "cards.html")).href);
  await strip.evaluate(() => document.fonts.load("20px S"));
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 720 }, deviceScaleFactor: K });
  await ctx.addInitScript(() => addEventListener("DOMContentLoaded", () => {
    const c = document.createElement("div");
    c.innerHTML = '<svg width="28" height="28" viewBox="0 0 24 24"><path d="M4 2l15 11-7 1 4 7-3 1.500-4-7-5 5z" fill="#111" stroke="#fff" stroke-width="1.500"/></svg>';
    Object.assign(c.style, { position: "fixed", left: "700px", top: "400px", zIndex: 99999, pointerEvents: "none" });
    document.documentElement.append(c);
    addEventListener("mousemove", (e) => { c.style.left = `${e.clientX - 4}px`; c.style.top = `${e.clientY - 2}px`; }, true);
    addEventListener("mousedown", () => c.animate([{ transform: "scale(1)" }, { transform: "scale(.7)" }, { transform: "scale(1)" }], 250), true);
  }));
  const p = await ctx.newPage(), sleep = (ms) => p.waitForTimeout(ms);
  p.setDefaultTimeout(15_000);
  await p.goto(`${BASE}/login`);
  await p.getByLabel("Email").fill("admin@example.com");
  await p.getByLabel("Password").fill(PASSWORD);
  await p.getByRole("button", { name: "Sign in" }).click();
  await p.locator("tbody tr").first().waitFor();
  for (const end = Date.now() + 15 * 60_000; ;) {
    const { documents } = await p.evaluate(() => fetch("/api/documents").then((r) => r.json()));
    const waiting = documents.filter((d) => d.status === "queued" || d.status === "processing").length;
    if (!waiting) {
      if (documents.some((d) => d.status === "failed")) throw new Error("Some documents couldn't be read. Check your API key and credit, then try again.");
      break;
    }
    if (Date.now() > end) throw new Error("Reading took longer than 15 minutes.");
    if (opt.ai) console.log(`  ${waiting} documents still being read`);
    await sleep(opt.ai ? 8000 : 1000);
  }
  await p.reload();
  await p.locator("tbody tr").first().waitFor();

  const frames = [], caps = [], now = () => Date.now() / 1000;
  const cdp = await ctx.newCDPSession(p);
  cdp.on("Page.screencastFrame", (f) => {
    const name = `f${String(frames.length).padStart(5, "0")}.jpg`;
    writeFileSync(join(work, name), Buffer.from(f.data, "base64"));
    frames.push([f.metadata.timestamp, name]);
    cdp.send("Page.screencastFrameAck", { sessionId: f.sessionId }).catch(() => {});
  });
  let x = 700, y = 400;
  const say = async (text) => {
    const name = `c${String(caps.length).padStart(2, "0")}.png`;
    await strip.evaluate((t) => window.caption(t), text);
    await strip.screenshot({ path: join(work, name) });
    caps.push([now(), name]);
  };
  const go = async (loc) => {
    await loc.evaluate((e) => { const r = e.getBoundingClientRect(); if (r.top < 60 || r.bottom > innerHeight - 90) e.scrollIntoView({ block: "center", behavior: "smooth" }); });
    await sleep(350);
    const r = await loc.boundingBox(), tx = r.x + Math.min(r.width / 2, 130), ty = r.y + r.height / 2;
    for (let i = 1; i <= 24; i++) { const t = i / 24, e = t * t * (3 - 2 * t); await p.mouse.move(x + (tx - x) * e, y + (ty - y) * e); await sleep(14); }
    [x, y] = [tx, ty];
  };
  const click = async (loc) => { await go(loc); await sleep(150); await p.mouse.down(); await p.mouse.up(); };
  const field = async (label, hold = 1500) => {
    const f = p.getByLabel(label, { exact: true });
    await click(f);
    await f.evaluate((e) => e.scrollIntoView({ block: "center", behavior: "smooth" }));
    await sleep(hold);
  };
  const open = async (file) => { await click(p.getByRole("row", { name: file }).getByRole("link")); await p.locator(".sheet img").first().evaluate((i) => i.decode()); await sleep(900); };
  const back = async () => { await click(p.getByRole("link", { name: "Documents", exact: true })); await p.locator("tbody tr").first().waitFor(); await sleep(500); };
  // Only visit fields that were actually read, so the video never points at nothing.
  const tour = async (labels) => { for (const l of labels) if (await p.getByLabel(l, { exact: true }).inputValue().catch(() => "")) await field(l); };

  await say(opt.ai ? "Claude reads every fax. Plain rules check it. Problems are flagged in the queue" : "Every fax lands in one queue, sorted by type, with problems flagged");
  await cdp.send("Page.startScreencast", { format: "jpeg", quality: 95, maxWidth: 1920, maxHeight: 960 });
  await p.mouse.move(x, y);
  await sleep(4000);

  if (opt.ai) {
    await say("A handwritten prescription. Click a field to see where Claude read it");
    await open("hard-handwritten");
    await tour(["Patient name", "Drug", "Directions (sig)", "Quantity"]);
    await back();
    await say("A quantity crossed out and corrected by hand");
    await open("hard-corrected");
    await tour(["Drug", "Quantity"]);
    await sleep(800);
    await back();
    await say("Not even a fax: a phone photo of a handwritten form");
    await open("hard-phone-photo");
    await tour(["Patient name", "Date of birth", "Drug"]);
    await back();
    await say("Two drugs on one page");
    await open("hard-two-drugs");
    if (await p.getByText("more than one prescription").count()) {
      await say("Two drugs on one page. Approval is blocked, so the second one isn't missed");
      await go(p.locator(".notice.error").first());
      await sleep(3200);
    }
    await back();
  }

  await say("The fax sits beside its fields. Click one to see where it was read");
  await open("fax-npi-typo");
  await tour(opt.ai ? ["Prescriber NPI"] : ["Patient name", "Drug", "Prescriber NPI"]);
  if (await p.getByText("fails its check digit").count()) {
    await say("This NPI fails its check digit, so approval is blocked");
    await go(p.locator("#approve"));
    await sleep(2400);
    await say("The reviewer enters the corrected number, and the error clears");
    await click(p.getByLabel("Prescriber NPI"));
    await p.keyboard.press("ControlOrMeta+A");
    await p.keyboard.type("2775483847", { delay: 60 });
    await p.keyboard.press("Enter");
    await p.getByText("fails its check digit").waitFor({ state: "detached" });
    await sleep(1500);
  }
  for (let i = 0; i < 20 && (await p.getByRole("button", { name: "It's correct" }).count()); i++) {
    const before = await p.getByRole("button", { name: "It's correct" }).count();
    await click(p.getByRole("button", { name: "It's correct" }).first());
    await p.waitForFunction((n) => [...document.querySelectorAll("button")].filter((b) => b.textContent === "It's correct").length < n, before);
  }
  if (await p.locator("#approve:enabled").count()) {
    await say("Nothing leaves without a person's approval");
    const url = p.url();
    await click(p.locator("#approve:enabled"));
    await p.waitForURL((u) => u.href !== url);
    await sleep(2000);
  }
  if (!opt.ai) {
    await back();
    await say("Upload the same fax twice, and it is caught as a duplicate");
    await go(p.getByRole("button", { name: "Upload documents" }));
    await sleep(500);
    await p.setInputFiles('input[type="file"]', join(root, "samples", "fax-07001.pdf"));
    await p.waitForFunction(() => document.querySelectorAll("tbody tr").length === 10 && !document.body.innerText.includes("Reading…"));
    await sleep(700);
    await click(p.locator("tbody a").last());
    await p.getByText("Possible duplicate").waitFor();
    await go(p.locator(".notice.warning"));
    await sleep(2800);
  }
  await click(p.getByRole("link", { name: "Insights" }));
  await p.locator("tbody tr").first().waitFor();
  await say("Insights compare what was read with what people approved");
  await sleep(3800);
  await click(p.getByRole("link", { name: "Audit log" }));
  await p.locator("tbody tr").first().waitFor();
  await say("Every view, change and decision is logged, and the log can't be edited");
  await sleep(3800);
  await cdp.send("Page.stopScreencast");

  const end = now(), t0 = frames[0][0];
  const list = (a) => `${a.map(([t, n], i) => `file '${n}'\nduration ${Math.max(0.001, (a[i + 1]?.[0] ?? end) - Math.max(t, t0)).toFixed(4)}`).join("\n")}\nfile '${a.at(-1)[1]}'\n`;
  writeFileSync(join(work, "frames.txt"), list(frames));
  writeFileSync(join(work, "caps.txt"), list(caps));
  await run(["-f", "concat", "-i", join(work, "frames.txt"), "-f", "concat", "-i", join(work, "caps.txt"), "-filter_complex",
    `[0:v]fps=${FPS},scale=1920:960,setsar=1[a];[1:v]fps=${FPS},scale=1920:120,setsar=1[b];[a][b]vstack`, "-t", String(end - t0), ...X264, join(work, "app.mp4")]);
  return end - t0;
}

async function assemble(intro, outro, appSeconds) {
  const x = 0.5, a = intro.seconds - x, b = a + appSeconds - x, total = b + outro.seconds;
  // Skip the first bar of music so the drums enter as the app appears; loop it if the video is long.
  await run(["-i", intro.file, "-i", join(work, "app.mp4"), "-i", outro.file, "-stream_loop", "1", "-ss", "2.308", "-i", join(here, "assets", "music.m4a"),
    "-filter_complex", `[0:v]settb=AVTB[i];[1:v]settb=AVTB[m];[2:v]settb=AVTB[o];[i][m]xfade=duration=${x}:offset=${a}[v];[v][o]xfade=duration=${x}:offset=${b},fade=t=out:st=${total - 0.7}:d=0.7,format=yuv420p[vo];[3:a]afade=t=in:d=0.8,afade=t=out:st=${total - 4}:d=4[ao]`,
    "-map", "[vo]", "-map", "[ao]", "-t", String(total), ...X264, "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out]);
}
