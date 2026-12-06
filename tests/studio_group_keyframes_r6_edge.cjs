// Replay the R6 Inspector and accepted-only download flow in Microsoft Edge.
"use strict";

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createInterface } = require("node:readline");

const driver = process.env.SVM_R6_PLAYWRIGHT || "playwright-core";
const { chromium } = require(driver);
const repo = path.resolve(process.env.SVM_R6_REPO || process.cwd());
const output = path.resolve(process.env.SVM_R6_ARTIFACTS || path.join(repo, "build/r6-browser"));
const python = process.env.SVM_R6_PYTHON || "python";
const cases = [
  {
    name: "demo-001",
    source: "demo/001-group-motion/scene.svm.json",
    insert: 24,
    confirm: 48,
    ticks: [0, 21, 24, 30, 48, 156],
  },
  {
    name: "spec-31",
    source: "examples/023-group-transform-motion.svm.json",
    insert: 12,
    confirm: 36,
    ticks: [0, 6, 12, 18, 36, 60],
  },
];
const channels = [
  ["translate.x", 0.25],
  ["translate.y", -0.25],
  ["rotation_degrees", 32],
  ["scale", 2.5],
];
const git = (...args) => execFileSync("git", args, { cwd: repo, encoding: "utf8" }).trim();
const sha = (value) => createHash("sha256").update(value).digest("hex");
const report = {
  checkout: git("rev-parse", "HEAD"),
  trackedChanges: git("diff", "HEAD", "--name-only").split(/\r?\n/).filter(Boolean),
  contract: "c877f0c9a28c6e357d2426cdbffc4643d14ea1bd",
  node: process.version,
  python: execFileSync(python, ["--version"], { encoding: "utf8" }).trim(),
  playwright: require(require.resolve(driver + "/package.json")).version,
  startedAt: new Date().toISOString(),
  operations: [],
  cases: [],
  errors: [],
};

function startStudio() {
  const server = spawn(
    python,
    ["-B", "-u", "-c", "from svm.studio import create_server; s = create_server(port=0); print(s.server_port); s.serve_forever()"],
    { cwd: repo, windowsHide: true },
  );
  server.stderr.on("data", (chunk) => process.stderr.write(chunk));
  const port = new Promise((resolve, reject) => {
    const lines = createInterface({ input: server.stdout });
    const timer = setTimeout(() => reject(new Error("Studio startup timeout")), 30000);
    lines.once("line", (line) => {
      clearTimeout(timer);
      const number = Number(line.trim());
      if (Number.isInteger(number) && number > 0) resolve(number);
      else reject(new Error("Studio did not return a loopback port"));
    });
    server.once("error", (error) => {
      clearTimeout(timer);
      reject(error);
    });
    server.once("exit", (code) => {
      clearTimeout(timer);
      reject(new Error("Studio exited: " + code));
    });
  });
  return { server, port };
}

async function replay(page, url, fixture) {
  const { name, source, insert, confirm, ticks } = fixture;
  const raw = await fs.readFile(path.join(repo, source));
  const original = JSON.parse(raw);
  const folder = path.join(output, name);
  await fs.mkdir(folder, { recursive: true });
  const workingCopy = path.join(folder, "working-copy.svm.json");
  await fs.writeFile(workingCopy, raw);
  const evidence = { name, source, sourceSha256: sha(raw), dumps: {}, fixedSamples: [] };
  report.cases.push(evidence);
  const button = (id) => page.locator("#" + id);

  const action = async (name, trigger) => {
    const waiting = page.waitForResponse((response) =>
      response.url() === url + "/api/action"
      && response.request().method() === "POST"
      && response.request().postDataJSON().action === name);
    const [response] = await Promise.all([waiting, trigger()]);
    const result = await response.json();
    const payload = response.request().postDataJSON();
    report.operations.push({
      fixture: fixture.name,
      action: name,
      status: response.status(),
      requestRevision: payload.revision,
      requestTick: payload.tick,
      requestPreview: payload.preview,
      resultRevision: result.revision,
      resultTick: result.tick,
      preview: result.preview && {
        id: result.preview.id,
        kind: result.preview.kind,
        track: result.preview.track,
        keyframe: result.preview.keyframe,
        tick: result.preview.keyframe_tick,
        value: result.preview.value,
        svgSha256: sha(result.preview.svg),
      },
      error: result.error,
    });
    assert.equal(response.status(), 200, result.error);
    await page.waitForFunction(
      (revision) => document.querySelector("#revision").title === revision,
      result.revision,
    );
    if (result.preview) await button("accept-preview").waitFor({ state: "visible" });
    else await button("preview-controls").waitFor({ state: "hidden" });
    return result;
  };

  const seek = async (tick) => {
    if (Number(await button("tick").inputValue()) === tick) {
      const response = await page.request.get(url + "/api/state?tick=" + tick);
      assert.equal(response.status(), 200);
      return response.json();
    }
    const waiting = page.waitForResponse((response) => response.url() === url + "/api/state?tick=" + tick);
    await button("tick").fill(String(tick));
    await button("tick").press("Tab");
    const response = await waiting;
    assert.equal(response.status(), 200);
    await page.waitForFunction(
      (value) => Number(document.querySelector("#timeline-range").value) === value,
      tick,
    );
    return response.json();
  };

  const download = async (id, filename) => {
    const waiting = page.waitForEvent("download");
    await button(id).click();
    const file = await waiting;
    const destination = path.join(folder, filename);
    await file.saveAs(destination);
    return fs.readFile(destination, "utf8");
  };

  const saveAndExport = async (name, state) => {
    const document = await download("save", name + ".svm.json");
    const svg = await download("export", name + ".svg");
    assert.deepEqual(JSON.parse(document), state.document);
    assert.equal(svg, state.svg);
    assert.match(svg, /data-svm-quality="FINAL"/);
    evidence.dumps[name] = {
      revision: state.revision,
      tick: state.tick,
      documentSha256: sha(document),
      finalSvgSha256: sha(svg),
    };
  };

  const opened = await action("open", () => button("project-file").setInputFiles(workingCopy));
  assert.deepEqual(opened.document, original);
  await action("fit", () => button("fit").click());
  const base = await seek(insert);
  let candidate;
  for (const [channel, value] of channels) {
    const track = original.animation.content.find(
      (entry) => entry.target.group && entry.target.property === channel,
    );
    assert.ok(track, channel);
    assert.ok(!track.keyframes.some((key) => key.tick === insert));
    await page.locator('#layer-list [data-entity="' + track.target.group + '"]').click();
    const form = page.locator('#inspector form[data-track="' + track.id + '"]');
    await form.locator("input").fill(String(value));
    const preview = () => action("preview-add-group-keyframe", () => form.locator("button").click());
    const first = await preview();
    assert.equal(first.revision, base.revision);
    assert.deepEqual(first.document, base.document);
    assert.equal(first.svg, base.svg);
    assert.equal(first.preview.kind, "group-keyframe-add");
    assert.equal(first.preview.track, track.id);
    assert.equal(first.preview.keyframe_tick, insert);
    assert.equal(first.preview.value, value);
    assert.notEqual(first.preview.svg, first.svg);
    if (channel === "scale") {
      await page.screenshot({ path: path.join(folder, "scale-preview.png") });
      await saveAndExport("while-previewing", first);
    }
    const cleared = await action("clear-preview", () => button("clear-preview").click());
    assert.deepEqual(cleared, base);
    if (channel === "scale") {
      await saveAndExport("after-cancel", cleared);
      await form.locator("input").fill(String(value));
      candidate = (await preview()).preview;
      assert.notEqual(candidate.id, first.preview.id);
      assert.equal(candidate.keyframe, first.preview.keyframe);
    }
  }

  const sought = await seek(confirm);
  for (const field of ["id", "kind", "track", "keyframe", "keyframe_tick", "value"]) {
    assert.equal(sought.preview[field], candidate[field]);
  }
  const accepted = await action("accept-preview", () => button("accept-preview").click());
  assert.equal(accepted.tick, confirm);
  assert.notEqual(accepted.revision, base.revision);
  assert.equal(accepted.svg, sought.preview.svg);
  const expected = structuredClone(original);
  const track = expected.animation.content.find((entry) => entry.id === candidate.track);
  track.keyframes.push({ id: candidate.keyframe, tick: insert, value: candidate.value });
  track.keyframes.sort((a, b) => a.tick - b.tick);
  assert.deepEqual(accepted.document, expected);

  const undone = await action("undo", () => button("undo").click());
  assert.equal(undone.revision, base.revision);
  assert.deepEqual(undone.document, original);
  const redone = await action("redo", () => button("redo").click());
  assert.deepEqual(redone, accepted);
  await saveAndExport("after-accept", redone);
  await page.screenshot({ path: path.join(folder, "after-accept.png") });

  await seek(0);
  await action("fit", () => button("fit").click());
  const samples = new Map();
  for (const tick of ticks) {
    const state = await seek(tick);
    const svg = await download("export", "accepted-tick-" + tick + ".svg");
    assert.equal(svg, state.svg);
    assert.match(svg, /data-svm-quality="FINAL"/);
    samples.set(tick, state);
  }
  const reopened = await action("open", () =>
    button("project-file").setInputFiles(path.join(folder, "after-accept.svm.json")));
  evidence.reopenedRevision = reopened.revision;
  assert.deepEqual(reopened.document, expected);
  await action("fit", () => button("fit").click());
  for (const tick of ticks) {
    const state = await seek(tick);
    const expected = samples.get(tick);
    const svg = await download("export", "reopened-tick-" + tick + ".svg");
    assert.equal(svg, state.svg);
    assert.equal(svg, expected.svg);
    assert.deepEqual(state.viewBox, expected.viewBox);
    assert.deepEqual(state.motionValues, expected.motionValues);
    evidence.fixedSamples.push({
      tick,
      acceptedRevision: expected.revision,
      reopenedRevision: state.revision,
      viewBox: state.viewBox,
      finalSvgSha256: sha(svg),
      scale: state.motionValues[candidate.track],
    });
  }
  assert.equal(sha(await fs.readFile(path.join(repo, source))), evidence.sourceSha256);
}

async function main() {
  await fs.mkdir(output, { recursive: true });
  let server;
  let browser;
  let page;
  try {
    if (process.env.SVM_R6_EXPECT_SHA) {
      assert.equal(report.checkout, process.env.SVM_R6_EXPECT_SHA, "Unexpected checkout");
      assert.deepEqual(report.trackedChanges, [], "Candidate checkout is modified");
    }
    const studio = startStudio();
    server = studio.server;
    const url = "http://127.0.0.1:" + await studio.port;
    browser = await chromium.launch({ channel: "msedge", headless: true });
    report.edge = browser.version();
    page = await browser.newPage({ acceptDownloads: true, viewport: { width: 1440, height: 1050 } });
    page.setDefaultTimeout(12000);
    page.on("dialog", (dialog) => dialog.accept());
    page.on("pageerror", (error) => report.errors.push(error.message));
    await page.goto(url);
    await page.waitForFunction(() => document.querySelector("#revision").title.startsWith("revision:"));
    report.userAgent = await page.evaluate(() => navigator.userAgent);
    for (const fixture of cases) await replay(page, url, fixture);
    assert.deepEqual(report.errors, []);
    report.status = "PASS";
  } catch (error) {
    report.status = "FAIL";
    report.errors.push(error.message);
    if (page) await page.screenshot({ path: path.join(output, "failure.png") }).catch(() => {});
    throw error;
  } finally {
    await fs.writeFile(path.join(output, "report.json"), JSON.stringify(report, null, 2) + "\n");
    if (browser) await browser.close();
    if (server) server.kill();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
