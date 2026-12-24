// Replay R10 Camera authoring and accepted-only export in installed Microsoft Edge.
"use strict";

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createInterface } = require("node:readline");
const driver = process.env.SVM_R10_PLAYWRIGHT || "playwright-core";
const { chromium } = require(driver);

const repo = path.resolve(process.env.SVM_R10_REPO || process.cwd());
const output = path.resolve(process.env.SVM_R10_ARTIFACTS || path.join(repo, "build/r10-edge"));
const python = process.env.SVM_R10_PYTHON || "python";
const git = (...args) => execFileSync("git", args, { cwd: repo, encoding: "utf8" }).trim();
const sha = (bytes) => createHash("sha256").update(bytes).digest("hex");

function startStudio() {
  const server = spawn(python, ["-B", "-u", "-c",
    "from svm.studio import create_server; s=create_server(port=0); print(s.server_port); s.serve_forever()",
  ], { cwd: repo, windowsHide: true });
  server.stderr.on("data", (chunk) => process.stderr.write(chunk));
  const port = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Studio startup timeout")), 30000);
    const lines = createInterface({ input: server.stdout });
    lines.once("line", (line) => {
      clearTimeout(timer);
      const port = Number(line.trim());
      if (Number.isInteger(port) && port > 0) resolve(port);
      else reject(new Error("Studio returned an invalid port"));
    });
    server.once("error", (error) => { clearTimeout(timer); reject(error); });
    server.once("exit", (code) => { clearTimeout(timer); reject(new Error("Studio exited " + code)); });
  });
  return { server, port };
}

function cameraMatrix(svg) {
  const tag = svg.match(/<g[^>]*data-svm-role="render-stack"[^>]*>/)?.[0];
  assert.ok(tag, "render stack missing");
  const matrix = tag.match(/transform="matrix\(([^)]*)\)"/)?.[1];
  assert.ok(matrix, "Camera outer matrix missing");
  const values = matrix.split(/\s+/).map(Number);
  assert.equal(values.length, 6);
  assert.ok(values.every(Number.isFinite));
  return values;
}

function expectedMatrix(state) {
  const {position, rotation_degrees, scale} = state.document.presentation.camera;
  const sampled = {"position.x": position[0], "position.y": position[1], rotation_degrees, scale};
  for (const track of state.document.animation.content) {
    if (track.target.camera === "presentation") sampled[track.target.property] = state.motionValues[track.id];
  }
  const angle = -sampled.rotation_degrees * Math.PI / 180;
  const a = sampled.scale * Math.cos(angle), b = sampled.scale * Math.sin(angle);
  const c = -b, d = a;
  return [a, b, c, d, -a * sampled["position.x"] - c * sampled["position.y"],
    -b * sampled["position.x"] - d * sampled["position.y"]];
}

function assertMatrix(state) {
  const actual = cameraMatrix(state.svg), expected = expectedMatrix(state);
  for (let i = 0; i < 6; i++) assert.ok(Math.abs(actual[i] - expected[i]) < 1e-9 * Math.max(1, Math.abs(expected[i])), [actual, expected]);
}

async function replay(page, url, report, fixtureName) {
  const source = path.join(repo, fixtureName === "pop" ? "demo/004-real-pop-animation/scene.svm.json" : "demo/003-camera-punch/scene.svm.json");
  const raw = await fs.readFile(source);
  const sourceSha = sha(raw);
  report.sourceSha256[fixtureName] = sourceSha;
  const fixture = JSON.parse(raw);
  const caseOutput = path.join(output, fixtureName);
  await fs.mkdir(caseOutput, { recursive: true });
  const work = path.join(caseOutput, "working.svm.json");
  await fs.writeFile(work, raw);
  const button = (id) => page.locator("#" + id);

  async function clickAction(name, trigger) {
    const waiting = page.waitForResponse((r) => r.url() === url + "/api/action"
      && r.request().method() === "POST" && r.request().postDataJSON().action === name);
    const [response] = await Promise.all([waiting, trigger()]);
    const state = await response.json();
    const sent = response.request().postDataJSON();
    const {svg, ...preview} = state.preview || {};
    report.operations.push({fixture: fixtureName, action: name, request: name === "open" ? {action: "open"} : sent,
      status: response.status(), revision: state.revision, preview, previewSvgSha256: svg && sha(svg), error: state.error});
    assert.equal(response.status(), 200, state.error);
    await page.waitForFunction((revision) => document.querySelector("#revision").title === revision, state.revision);
    await button("accept-preview").waitFor({state: state.preview ? "visible" : "hidden"});
    return state;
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
    await page.waitForFunction((value) => Number(document.querySelector("#timeline-range").value) === value, tick);
    return response.json();
  }

  async function download(id, filename) {
    const waiting = page.waitForEvent("download");
    await button(id).click();
    const received = await waiting;
    const destination = path.join(caseOutput, filename);
    await received.saveAs(destination);
    return fs.readFile(destination, "utf8");
  }

  async function saveAndExport(label, state) {
    const saved = await download("save", label + ".svm.json");
    const svg = await download("export", label + ".svg");
    assert.deepEqual(JSON.parse(saved), state.document);
    assert.equal(svg, state.svg);
    report.downloads[fixtureName + "/" + label] = {document: sha(saved), svg: sha(svg)};
  }

  const opened = await clickAction("open", () => button("project-file").setInputFiles(work));
  assert.deepEqual(opened.document, fixture);
  const edits = fixtureName === "pop" ? [
    {operation: "create", property: "position.x", tick: 48, confirm: 72, value: 135, interpolation: "linear"},
    {operation: "create", property: "position.y", tick: 48, confirm: 72, value: 123, interpolation: "ease-in-out"},
  ] : [
    {operation: "add", property: "position.x", track: "track:camera-position-x", tick: 36, confirm: 72, value: 0.03},
    {operation: "edit", property: "position.y", track: "track:camera-position-y", tick: 42, confirm: 72, value: -0.12},
    {operation: "edit", property: "rotation_degrees", track: "track:camera-rotation-degrees", tick: 0, confirm: 72, value: 2.5},
    {operation: "edit", property: "scale", track: "track:camera-scale", tick: 42, confirm: 72, value: 1.6},
  ];

  let lastLabel;
  for (const edit of edits) {
    const label = `${edit.operation}-${edit.property}`;
    const base = await seek(edit.tick);
    let form;
    if (edit.track) {
      await page.locator('#tracks [data-track="' + edit.track + '"] .track-caption').click();
      form = page.locator('#inspector form[data-track="' + edit.track + '"]');
    } else {
      await page.locator('#layer-list [data-entity="camera:presentation"]').click();
      form = page.locator('#inspector form[data-camera-authoring]');
      await form.locator("select").nth(0).selectOption(edit.property);
      await form.locator("select").nth(1).selectOption(edit.interpolation);
    }
    const value = form.locator("input[type=number]");
    assert.equal(Number(await value.inputValue()), edit.track ? base.motionValues[edit.track] : 128);
    const prepare = async () => {
      await value.fill(String(edit.value));
      return clickAction("preview-edit-camera", () => form.locator("button").click());
    };
    const first = await prepare();
    assert.deepEqual({...first, preview: null}, base);
    const preview = first.preview;
    assert.equal(preview.kind, "camera-motion");
    assert.equal(preview.operation, edit.operation);
    assert.equal(preview.camera, "presentation");
    assert.equal(preview.property, edit.property);
    assert.equal(preview.keyframe_tick, edit.operation === "create" ? 0 : edit.tick);
    assert.equal(preview.value, edit.value);
    if (edit.interpolation) assert.equal(preview.interpolation, edit.interpolation);
    assert.notDeepEqual(cameraMatrix(preview.svg), cameraMatrix(first.svg));
    await saveAndExport(label + "-pending", first);
    await page.screenshot({path: path.join(caseOutput, label + "-preview.png")});
    const cancelled = await clickAction("clear-preview", () => button("clear-preview").click());
    assert.deepEqual(cancelled, base);
    await saveAndExport(label + "-cancelled", cancelled);
    if (!edit.track) {
      await form.locator("select").nth(0).selectOption(edit.property);
      await form.locator("select").nth(1).selectOption(edit.interpolation);
    }
    const second = (await prepare()).preview;
    assert.notEqual(second.id, preview.id);
    assert.equal(second.track, preview.track);
    assert.equal(second.keyframe, preview.keyframe);
    const sought = await seek(edit.confirm);
    assert.equal(sought.preview.id, second.id);
    const accepted = await clickAction("accept-preview", () => button("accept-preview").click());
    const expected = structuredClone(base.document);
    const tracks = expected.animation.content;
    const key = {id: second.keyframe, tick: second.keyframe_tick, value: second.value};
    if (edit.operation === "create") {
      tracks.push({id: second.track, target: {camera: "presentation", property: second.property},
        value_type: "number", interpolation: second.interpolation, keyframes: [key]});
    } else {
      const track = tracks.find((item) => item.id === second.track);
      if (edit.operation === "add") {
        track.keyframes.push(key);
        track.keyframes.sort((a, b) => a.tick - b.tick);
      } else track.keyframes.find((row) => row.id === second.keyframe).value = second.value;
    }
    assert.equal(accepted.tick, edit.confirm);
    assert.equal(accepted.svg, sought.preview.svg);
    assert.deepEqual(accepted.document, expected);
    assertMatrix(accepted);
    const undone = await clickAction("undo", () => button("undo").click());
    assert.equal(undone.revision, base.revision);
    assert.deepEqual(undone.document, base.document);
    const redone = await clickAction("redo", () => button("redo").click());
    assert.deepEqual(redone, accepted);
    await saveAndExport(label + "-accepted", redone);
    lastLabel = label;
  }

  const samples = new Map();
  const ticks = fixtureName === "pop" ? [0, 38, 41, 48, 72, 98, 168] : [0, 30, 33, 36, 39, 42, 50, 72, 168, 192];
  await seek(0);
  await clickAction("fit", () => button("fit").click());
  for (const tick of ticks) {
    const state = await seek(tick);
    assertMatrix(state);
    assert.equal(await download("export", "accepted-" + tick + ".svg"), state.svg);
    samples.set(tick, state);
  }
  const reopened = await clickAction("open", () => button("project-file").setInputFiles(path.join(caseOutput, lastLabel + "-accepted.svm.json")));
  assert.deepEqual(reopened.document, samples.get(0).document);
  await clickAction("fit", () => button("fit").click());
  for (const tick of ticks) {
    const state = await seek(tick);
    const original = samples.get(tick);
    const exported = await download("export", "reopened-" + tick + ".svg");
    assert.match(exported, /data-svm-quality="FINAL"/);
    assert.equal(exported, state.svg);
    assert.equal(exported, original.svg);
    assert.deepEqual(state.viewBox, original.viewBox);
    assert.deepEqual(state.motionValues, original.motionValues);
    assertMatrix(state);
    report.samples.push({fixture: fixtureName, tick, viewBox: state.viewBox,
      accepted: original.revision, reopened: reopened.revision, cameraMatrix: cameraMatrix(state.svg), svgSha256: sha(exported)});
  }
  assert.equal(sha(await fs.readFile(source)), sourceSha);
}

async function main() {
  await fs.mkdir(output, { recursive: true });
  const report = {
    checkout: git("rev-parse", "HEAD"),
    trackedChanges: git("diff", "HEAD", "--name-only").split(/\r?\n/).filter(Boolean),
    contract: "385be057edcab5bc58009fc304591a2aeea291e3",
    python: execFileSync(python, ["--version"], { encoding: "utf8" }).trim(),
    node: process.version, playwright: require(require.resolve(driver + "/package.json")).version,
    operations: [], downloads: {}, samples: [], errors: [], sourceSha256: {},
  };
  let server;
  let browser;
  let page;
  try {
    if (process.env.SVM_R10_EXPECT_SHA) {
      assert.equal(report.checkout, process.env.SVM_R10_EXPECT_SHA);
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
    for (const fixture of ["pop", "demo"]) await replay(page, url, report, fixture);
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
