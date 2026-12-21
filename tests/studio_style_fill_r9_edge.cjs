// Replay R9 Fill authoring and accepted-only export in installed Microsoft Edge.
"use strict";

const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs/promises");
const path = require("node:path");
const { createInterface } = require("node:readline");
const driver = process.env.SVM_R9_PLAYWRIGHT || "playwright-core";
const { chromium } = require(driver);

const repo = path.resolve(process.env.SVM_R9_REPO || process.cwd());
const output = path.resolve(process.env.SVM_R9_ARTIFACTS || path.join(repo, "build/r9-edge"));
const python = process.env.SVM_R9_PYTHON || "python";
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

function svgFill(svg, entity) {
  const group = svg.split("<g ").find((tag) => tag.startsWith('data-svm-entity="' + entity + '"'));
  assert.ok(group, entity);
  return group.slice(0, group.indexOf(">")).match(/ fill="([^"]+)"/)[1];
}

async function replay(page, url, report, fixtureName) {
  const source = path.join(repo, "demo/002-style-rhythm/scene.svm.json");
  const raw = await fs.readFile(source);
  report.sourceSha256 = sha(raw);
  const fixture = JSON.parse(raw);
  const caseOutput = path.join(output, fixtureName);
  await fs.mkdir(caseOutput, { recursive: true });
  if (fixtureName === "styled-path") {
    const pathSource = path.join(repo, "examples/008-golden-d.svm.json");
    const pathBytes = await fs.readFile(pathSource);
    report.pathSourceSha256 = sha(pathBytes);
    const pathExample = JSON.parse(pathBytes);
    const face = fixture.construction.operations.find((op) => op.id === "op:a-face");
    face.type = "CreatePath";
    face.parameters = pathExample.construction.operations.find((op) => op.type === "CreatePath").parameters;
  }
  const work = path.join(caseOutput, "demo-002-working.svm.json");
  await fs.writeFile(work, JSON.stringify(fixture, null, 2));
  const button = (id) => page.locator("#" + id);

  async function clickAction(name, trigger) {
    const waiting = page.waitForResponse((r) => r.url() === url + "/api/action"
      && r.request().method() === "POST" && r.request().postDataJSON().action === name);
    const [response] = await Promise.all([waiting, trigger()]);
    const state = await response.json();
    const sent = response.request().postDataJSON();
    const { svg, ...preview } = state.preview || {};
    report.operations.push({
      fixture: fixtureName, action: name, requestTick: sent.tick, requestRevision: sent.revision,
      status: response.status(), revision: state.revision, preview,
      previewSvgSha256: svg && sha(svg), error: state.error,
    });
    assert.equal(response.status(), 200, state.error);
    await page.waitForFunction((revision) => document.querySelector("#revision").title === revision,
      state.revision);
    await button("accept-preview").waitFor({ state: state.preview ? "visible" : "hidden" });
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
    await page.waitForFunction((value) => Number(document.querySelector("#timeline-range").value) === value,
      tick);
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
    assert.match(svg, /data-svm-quality="FINAL"/);
    report.downloads[fixtureName + "/" + label] = {
      revision: state.revision, tick: state.tick, documentSha256: sha(saved), svgSha256: sha(svg),
    };
  }

  const opened = await clickAction("open", () => button("project-file").setInputFiles(work));
  assert.deepEqual(opened.document, fixture);
  if (fixtureName === "styled-path") {
    assert.equal(opened.document.construction.operations.find((op) => op.id === "op:a-face").type,
      "CreatePath");
    assert.match(opened.svg, /<g data-svm-entity="entity:a-face"[^>]*>(?:<g[^>]*>)?<path\b/);
  }
  const addedColor = fixtureName === "demo" ? "#112233" : "none";
  const edits = [
    { operation: "create", entity: "entity:a-face", tick: 24, confirm: 72, value: "#a1B2c380" },
    { operation: "add", entity: "entity:a-body", track: "track:a-body-fill", tick: 24, confirm: 72, value: addedColor, sampled: "#7C5CFC" },
    { operation: "edit", entity: "entity:a-body", track: "track:a-body-fill", tick: 48, confirm: 72, value: "#ff6b8a80", sampled: "#FF6B8A" },
  ];
  for (const edit of edits) {
    const base = await seek(edit.tick);
    if (edit.track) {
      await page.locator('#tracks [data-track="' + edit.track + '"] .track-caption').click();
    } else {
      await page.locator('#layer-list [data-entity="' + edit.entity + '"]').click();
    }
    const form = page.locator("#inspector form").filter({ hasText: "填色动画" });
    const value = form.locator("input[type=text], input:not([type])");
    assert.equal(await value.inputValue(), edit.sampled || "#FFF0D6");
    const prepare = async () => {
      await value.fill(edit.value);
      return clickAction("preview-edit-fill", () => form.locator("button").click());
    };
    const first = await prepare();
    assert.deepEqual({ ...first, preview: null }, base);
    const preview = first.preview;
    assert.equal(preview.kind, "style-fill");
    assert.equal(preview.operation, edit.operation);
    assert.equal(preview.entity, edit.entity);
    assert.equal(preview.keyframe_tick, edit.operation === "create" ? 0 : edit.tick);
    assert.equal(preview.value, edit.value);
    assert.equal(preview.interpolation, "hold");
    assert.notEqual(preview.svg, first.svg);
    assert.equal(svgFill(preview.svg, edit.entity), edit.value);
    await saveAndExport(edit.operation + "-pending", first);
    await page.screenshot({ path: path.join(caseOutput, edit.operation + "-preview.png") });
    const cancelled = await clickAction("clear-preview", () => button("clear-preview").click());
    assert.deepEqual(cancelled, base);
    await saveAndExport(edit.operation + "-cancelled", cancelled);
    const second = (await prepare()).preview;
    assert.notEqual(second.id, preview.id);
    assert.equal(second.track, preview.track);
    assert.equal(second.keyframe, preview.keyframe);
    const sought = await seek(edit.confirm);
    assert.equal(sought.preview.id, second.id);
    const accepted = await clickAction("accept-preview", () => button("accept-preview").click());
    const expected = structuredClone(base.document);
    const tracks = expected.animation.content;
    const key = { id: second.keyframe, tick: second.keyframe_tick, value: second.value };
    if (edit.operation === "create") {
      tracks.push({
        id: second.track, target: { entity: second.entity, property: "fill" },
        value_type: "color", interpolation: second.interpolation, keyframes: [key],
      });
    } else {
      const track = tracks.find((item) => item.id === second.track);
      if (edit.operation === "add") {
        track.keyframes.push(key);
        track.keyframes.sort((a, b) => a.tick - b.tick);
      } else {
        track.keyframes.find((row) => row.id === second.keyframe).value = second.value;
      }
    }
    assert.equal(accepted.tick, edit.confirm);
    assert.equal(accepted.svg, sought.preview.svg);
    assert.deepEqual(accepted.document, expected);
    const undone = await clickAction("undo", () => button("undo").click());
    assert.equal(undone.revision, base.revision);
    assert.deepEqual(undone.document, base.document);
    const redone = await clickAction("redo", () => button("redo").click());
    assert.deepEqual(redone, accepted);
    await saveAndExport(edit.operation + "-accepted", redone);
  }

  const samples = new Map();
  const ticks = [0, 23, 24, 47, 48, 95, 96, 168, 192];
  const expectedColors = ["#7C5CFC", "#7C5CFC", addedColor, addedColor, "#ff6b8a80", "#ff6b8a80", "#56C596", "#7C5CFC", "#7C5CFC"];
  await seek(0);
  await clickAction("fit", () => button("fit").click());
  for (const tick of ticks) {
    const state = await seek(tick);
    assert.equal(await download("export", "accepted-" + tick + ".svg"), state.svg);
    const expected = expectedColors[ticks.indexOf(tick)];
    assert.equal(state.motionValues["track:a-body-fill"], expected);
    assert.equal(svgFill(state.svg, "entity:a-body"), expected);
    assert.equal(svgFill(state.svg, "entity:a-face"), "#a1B2c380");
    samples.set(tick, state);
  }
  const reopened = await clickAction("open", () =>
    button("project-file").setInputFiles(path.join(caseOutput, "edit-accepted.svm.json")));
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
    report.samples.push({
      fixture: fixtureName, tick, viewBox: state.viewBox, accepted: original.revision, reopened: reopened.revision,
      svgSha256: sha(exported), body: state.motionValues["track:a-body-fill"],
      face: svgFill(exported, "entity:a-face"), halo: state.motionValues["track:halo-opacity"],
    });
  }
  assert.equal(sha(await fs.readFile(source)), report.sourceSha256);
  if (fixtureName === "styled-path") {
    const pathSource = path.join(repo, "examples/008-golden-d.svm.json");
    assert.equal(sha(await fs.readFile(pathSource)), report.pathSourceSha256);
  }
}

async function main() {
  await fs.mkdir(output, { recursive: true });
  const report = {
    checkout: git("rev-parse", "HEAD"),
    trackedChanges: git("diff", "HEAD", "--name-only").split(/\r?\n/).filter(Boolean),
    contract: "ce1961cf054a0efd2ad43eae04de6a27230ad89d",
    python: execFileSync(python, ["--version"], { encoding: "utf8" }).trim(),
    node: process.version, playwright: require(require.resolve(driver + "/package.json")).version,
    operations: [], downloads: {}, samples: [], errors: [],
  };
  let server;
  let browser;
  let page;
  try {
    if (process.env.SVM_R9_EXPECT_SHA) {
      assert.equal(report.checkout, process.env.SVM_R9_EXPECT_SHA);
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
    for (const fixture of ["demo", "styled-path"]) await replay(page, url, report, fixture);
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
