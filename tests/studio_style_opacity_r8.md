# R8 Entity Opacity dispatch fixtures

Dispatch baseline 5103840f3ef6ee7aa6f474a77865576bdb98ccae.
Codex Windows session, Windows 11 and Python 3.12.10. The exact model subtype
and reasoning setting are not exposed in the session.

Use the actual demo/002-style-rhythm/scene.svm.json in a temporary Studio
session. Run from the repository root in PowerShell:

    $env:PYTHONUTF8 = '1'
    $env:PYTHONPATH = 'tests'
    python -u -m studio_style_opacity_r8_fixtures

The replay prints JSON lines to stdout and the Studio server log to stderr.
It exercises the published legacy actions and the current Core Changes.

## Fixture and legacy baseline

| Check | Observation |
| --- | --- |
| Halo | Existing track:halo-opacity is numeric and eased. The base Style opacity is 0.7, the recorded tick 0 value is 0.3, tick 12 is vacant, and tick 24 has keyframe:halo-opacity-0024. |
| A Face | entity:a-face has base opacity 1 and no opacity Track. Existing project timebase is 24 ticks per second. |
| Legacy HTTP | preview-keyframe returns 400 for an Entity opacity Track. track-keyframe changes the existing key at tick 24 and returns 400 at vacant tick 12. |
| Core Track creation | The registered CreateStyleTrackChange and AddKeyframeChange provide one transaction with two intents. A variant sets the source opacity to 0.625 and supplies that value as the initial tick 0 key. Both interpolation modes preserve that sample at tick 48 and keep base presentation intact. |
| Core insertion | The AddKeyframeChange fixture places a 0.5 opacity key at vacant tick 12 and preserves the input Revision. |

## Permission paths

| Permission declaration | Open | Policy evidence |
| --- | --- | --- |
| set_keyframe_value deny on track:halo-opacity | 200 through normal HTTP | Legacy direct editing returns 403 and preserves the original session, Document and Revision DAG. |
| add_keyframe deny on track:halo-opacity | 400 from the public Schema | Core accepts the declaration and the real Proposal policy denies the insertion without a write. |
| add_keyframe wildcard deny | Runtime-only | The real Policy denies the first-key intent of the atomic creation transaction. The base document and single Revision remain. |
| create_style_track deny addressed to entity:a-face | 400 from the public Schema | Core also rejects the permission definition. The create intent itself is registered, as observed in the two-intent transaction above. |

R8 HTTP assertions will use the signed contract. The temporary Core-only
add-keyframe snapshot and the normal public deny project are separate fixtures.
Any later injected Policy failure needs a separately recorded injection point.

## Baseline checks

The fixture replay exits 0 and emits thirteen observations. Existing Spec 33
tests pass 5 of 5 and Golden O passes 9 of 9. The Studio suite passes all 100 tests, including R7, R6, R5 and Phase 1. Ruff format, Ruff lint and Pyright
exit 0. [Published dispatch baseline Actions](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/48313068098)
runs the four existing matrix jobs at the exact dispatch SHA. Each passes 597
unittest and 7 Armor tests.

R8 protocol, browser and final matrix results require the signed contract and
exact integrated implementation candidate.

## Signed R8 acceptance

Frozen contract 9beef35c7dfc5a9bbe8e43b358fe3372a0dadabb, sections 1–6.
Planning acceptance c7f6b8a7f22004e885674b2207b1a2ba0c1f3341.

| Gate | Evidence |
| --- | --- |
| O1 | Atomic a-face Track and tick 0 key, base opacity default, 0/1, both modes, preserved timebase, static 24, Camera version and incompatible legacy upgrade |
| O2 | Halo insertion, tick 0 and nonzero edits, locked confirmation, fixed opacity samples, same-sample insertion, deterministic ID collision handling |
| O3 | Malformed requests, separate permission layers, expiry, strict token fields and rejection without writes |
| O4 | Concurrent confirmation, cancel, replacement, Undo/Redo, reopen and fault injection at preview, acceptance and history navigation |
| O5 | Real Edge accepted-only save and FINAL export before/after confirmation, fixed viewBox and byte-identical reopen. A Face uses a styled CreatePath working copy and non-unit base opacity. |
| O6 | Legacy numeric opacity, Phase 1, independent segment token and existing R1/R5/R6/R7 and Golden discovery |

    python -m unittest discover -s tests -p test_studio_style_opacity_r8.py -v

Permission evidence uses normal public open for the set-keyframe-value deny.
The real add-keyframe deny bypasses only public Schema during the fixture's
open. A wildcard covers the not-yet-existing Track for the atomic first key.
Set/add acceptance-denial setup temporarily overrides Policy only while
obtaining a pending preview, and then restores real Policy for confirmation.
The create-style-track test instead asserts the registered intent inside an
injected refusal at svm.proposals.enforce_transaction_policies, separately
for preview and acceptance.

To replay Edge, use Node, installed Microsoft Edge and Playwright Core
1.58.2. SVM_R8_PLAYWRIGHT can name a driver package installed outside the
repository. Run from the candidate with SVM_R8_EXPECT_SHA set to its full
SHA to require a clean tracked checkout:

    node tests/studio_style_opacity_r8_edge.cjs

SVM_R8_PYTHON and SVM_R8_REPO select the interpreter and checkout when
testing from a second worktree. SVM_R8_ARTIFACTS selects the destination,
with build/r8-edge as the default. report.json records actual revisions,
browser version, operations, viewBox, samples and digests. Retain the
downloads, working copy and screenshots adjacent to the report.
