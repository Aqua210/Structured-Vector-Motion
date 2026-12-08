// Replay the R7 Inspector and accepted-only downloads in real Microsoft Edge.
"use strict";

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createInterface } = require("node:readline");
const driver = process.env.SVM_R7_PLAYWRIGHT || "playwright-core";
const { chromium } = require(driver);

const repo = path.resolve(process.env.SVM_R7_REPO || process.cwd());
const output = path.resolve(process.env.SVM_R7_ARTIFACTS || path.join(repo, "build/r7-edge"));
const python = process.env.SVM_R7_PYTHON || "python";
const git = (...args) => execFileSync("git", args, { cwd: repo, encoding: "utf8" }).trim();
const digest = (buffer) => createHash("sha256").update(buffer).digest("hex");
const fixtures = [
  { name: "demo-001", source: "demo/001-group-motion/scene.svm.json",
    edit: 0, confirm: 24, ticks: [0, 6, 12, 24, 48, 156] },
  { name: "spec-31", source: "examples/023-group-transform-motion.svm.json",
    edit: 24, confirm: 36, ticks: [0, 12, 24, 36, 48, 60] },
];
const action = "preview-edit-group-keyframe";

function startStudio() {
  const server = spawn(python, [
    "-B", "-u", "-c",
    "from svm.studio import create_server; s=create_server(port=0); print(s.server_port); s.serve_forever()",
  ], { cwd: repo, windowsHide: true });
  server.stderr.on("data", (chunk) => process.stderr.write(chunk));
  const port = new Promise((resolve, reject) => {
    const lines = createInterface({ input: server.stdout });
    const timer = setTimeout(() => reject(new Error("Studio startup timeout")), 30000);
    lines.once("line", (line) => {
      clearTimeout(timer);
      const value = Number(line.trim());
      if (Number.isInteger(value) && value > 0) resolve(value);
      else reject(new Error("Studio did not return a port"));
    });
    server.once("error", (error) => { clearTimeout(timer); reject(error); });
    server.once("exit", (code) => { clearTimeout(timer); reject(new Error("Studio exited " + code)); });
  });
  return { server, port };
}

async function replay(page, url, fixture, report) {
  const dir = path.join(output, fixture.name);
  await fs.mkdir(dir, { recursive: true });
  const original = await fs.readFile(path.join(repo, fixture.source));
  const document = JSON.parse(original);
  const copy = path.join(dir, "working-copy.svm.json");
  await fs.writeFile(copy, original);
  const evidence = { name: fixture.name, sourceSha256: digest(original), operations: [], samples: [] };
  report.fixtures.push(evidence);
  const button = (id) => page.locator("#" + id);

  async function clickAction(name, trigger) {
    const waiting = page.waitForResponse((response) =>
      response.url() === url + "/api/action"
      && response.request().method() === "POST"
      && response.request().postDataJSON().action === name);
    const [response] = await Promise.all([waiting, trigger()]);
    const body = await response.json();
    const sent = response.request().postDataJSON();
    const { svg, ...preview } = body.preview || {};
    evidence.operations.push({
      action: name, status: response.status(), requestTick: sent.tick,
      baseRevision: sent.revision, revision: body.revision, preview,
      previewSvgSha256: svg && digest(svg), error: body.error,
    });
    assert.equal(response.status(), 200, body.error);
    await page.waitForFunction((revision) => document.querySelector("#revision").title === revision,
      body.revision);
    await button("accept-preview").waitFor({ state: body.preview ? "visible" : "hidden" });
    return body;
  }

  async function seek(tick) {
    const location = url + "/api/state?tick=" + tick;
    if (Number(await button("tick").inputValue()) === tick) {
      const response = await page.request.get(location);
      assert.equal(response.status(), 200);
      return response.json();
    }
    const waiting = page.waitForResponse((response) => response.url() === location);
    await button("tick").fill(String(tick));
    await button("tick").press("Tab");
    const response = await waiting;
    assert.equal(response.status(), 200);
    await page.waitForFunction((value) => Number(document.querySelector("#timeline-range").value) === value,
      tick);
    return response.json();
  }

  async function download(id, filename) {
    const waiting = page.waitForEvent("download");
    await button(id).click();
    const file = await waiting;
    const destination = path.join(dir, filename);
    await file.saveAs(destination);
    return fs.readFile(destination, "utf8");
  }

  async function saveAndExport(label, state) {
    const saved = await download("save", label + ".svm.json");
    const svg = await download("export", label + ".svg");
    assert.deepEqual(JSON.parse(saved), state.document);
    assert.equal(svg, state.svg);
    assert.match(svg, /data-svm-quality="FINAL"/);
    (evidence.downloads ||= {})[label] = {
      revision: state.revision, tick: state.tick, docSha256: digest(saved), svgSha256: digest(svg),
    };
  }

  const opened = await clickAction("open", () => button("project-file").setInputFiles(copy));
  assert.deepEqual(opened.document, document);
  await clickAction("fit", () => button("fit").click());
  const base = await seek(fixture.edit);
  let last;
  for (const [channel, value] of [["translate.x", 7], ["translate.y", -13],
    ["rotation_degrees", 28], ["scale", 2.5]]) {
    const track = document.animation.content.find((item) =>
      item.target.group && item.target.property === channel);
    const key = track.keyframes.find((item) => item.tick === fixture.edit);
    assert.ok(key, channel);
    await page.locator('#layer-list [data-entity="' + track.target.group + '"]').click();
    const form = page.locator('#inspector form[data-track="' + track.id + '"]');
    const preview = async () => {
      await form.locator("input").fill(String(value));
      return clickAction(action, () => form.locator("button").click());
    };
    const state = await preview();
    assert.deepEqual({ ...state, preview: null }, base);
    assert.equal(state.preview.kind, "group-keyframe-edit");
    assert.equal(state.preview.mode, channel.startsWith("translate.") ? "anchored" : "ordinary");
    assert.equal(state.preview.keyframe, key.id);
    assert.equal(state.preview.keyframe_tick, fixture.edit);
    assert.equal(state.preview.value, value);
    assert.notEqual(state.preview.svg, base.svg);
    if (channel === "scale") {
      await page.screenshot({ path: path.join(dir, "preview.png") });
      await saveAndExport("pending", state);
    }
    const cancelled = await clickAction("clear-preview", () => button("clear-preview").click());
    assert.deepEqual(cancelled, base);
    if (channel === "scale") {
      await saveAndExport("cancelled", cancelled);
      last = (await preview()).preview;
      assert.notEqual(last.id, state.preview.id);
    }
  }

  const sought = await seek(fixture.confirm);
  assert.equal(sought.preview.id, last.id);
  assert.equal(sought.preview.keyframe_tick, fixture.edit);
  const accepted = await clickAction("accept-preview", () => button("accept-preview").click());
  const changed = structuredClone(document);
  const track = changed.animation.content.find((item) => item.id === last.track);
  track.keyframes.find((item) => item.id === last.keyframe).value = last.value;
  assert.deepEqual(accepted.document, changed);
  assert.equal(accepted.tick, fixture.confirm);
  assert.equal(accepted.svg, sought.preview.svg);
  assert.notEqual(accepted.revision, base.revision);
  const undone = await clickAction("undo", () => button("undo").click());
  assert.equal(undone.revision, base.revision);
  const redone = await clickAction("redo", () => button("redo").click());
  assert.deepEqual(redone, accepted);
  await saveAndExport("accepted", redone);
  await page.screenshot({ path: path.join(dir, "accepted.png") });

  await seek(0);
  await clickAction("fit", () => button("fit").click());
  const samples = new Map();
  for (const tick of fixture.ticks) {
    const state = await seek(tick);
    assert.equal(await download("export", "accepted-" + tick + ".svg"), state.svg);
    samples.set(tick, state);
  }
  const reopened = await clickAction("open", () =>
    button("project-file").setInputFiles(path.join(dir, "accepted.svm.json")));
  assert.deepEqual(reopened.document, changed);
  await clickAction("fit", () => button("fit").click());
  for (const tick of fixture.ticks) {
    const state = await seek(tick);
    const reference = samples.get(tick);
    const exported = await download("export", "reopened-" + tick + ".svg");
    assert.match(exported, /data-svm-quality="FINAL"/);
    assert.equal(exported, state.svg);
    assert.equal(exported, reference.svg);
    assert.deepEqual(state.viewBox, reference.viewBox);
    assert.deepEqual(state.motionValues, reference.motionValues);
    evidence.samples.push({
      tick, viewBox: state.viewBox, accepted: accepted.revision,
      reopened: reopened.revision, svgSha256: digest(exported),
    });
  }
  assert.equal(digest(await fs.readFile(path.join(repo, fixture.source))), evidence.sourceSha256);
}

async function main() {
  await fs.mkdir(output, { recursive: true });
  const report = {
    checkout: git("rev-parse", "HEAD"),
    trackedChanges: git("diff", "HEAD", "--name-only").split(/\r?\n/).filter(Boolean),
    contract: "cfa146d1392680a00abbda4a1df2188f50beb2bb",
    python: execFileSync(python, ["--version"], { encoding: "utf8" }).trim(),
    node: process.version, playwright: require(require.resolve(driver + "/package.json")).version,
    fixtures: [], errors: [],
  };
  let server;
  let browser;
  let page;
  try {
    if (process.env.SVM_R7_EXPECT_SHA) {
      assert.equal(report.checkout, process.env.SVM_R7_EXPECT_SHA);
      assert.deepEqual(report.trackedChanges, []);
    }
    const studio = startStudio();
    server = studio.server;
    const url = "http://127.0.0.1:" + await studio.port;
    browser = await chromium.launch({ channel: "msedge", headless: true });
    report.edge = browser.version();
    page = await browser.newPage({ acceptDownloads: true, viewport: { width: 1440, height: 1050 } });
    page.setDefaultTimeout(15000);
    page.on("dialog", (dialog) => dialog.accept());
    page.on("pageerror", (error) => report.errors.push(error.message));
    await page.goto(url);
    await page.waitForFunction(() => document.querySelector("#revision").title.startsWith("revision:"));
    report.userAgent = await page.evaluate(() => navigator.userAgent);
    for (const fixture of fixtures) await replay(page, url, fixture, report);
    assert.deepEqual(report.errors, []);
    report.status = "PASS";
  } catch (error) {
    report.errors.push(error.message);
    report.status = "FAIL";
    if (page) await page.screenshot({ path: path.join(output, "failure.png") }).catch(() => {});
    throw error;
  } finally {
    await fs.writeFile(path.join(output, "report.json"), JSON.stringify(report, null, 2) + "\n");
    if (browser) await browser.close();
    if (server) server.kill();
  }
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
