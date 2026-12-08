# R7 baseline fixture replay

Dispatch baseline 51dabfdcded91570ebb1321e0c653d48cffa037a. Local environment
Codex on Windows 11, Python 3.12.10. This records existing routes while the
R7 protocol awaits ratification.

Run from the checkout root in PowerShell:

    $env:PYTHONPATH = 'tests'
    $env:PYTHONUTF8 = '1'
    python -u -m studio_group_keyframe_edit_r7_fixtures

The replay uses a temporary Studio loopback service and copies of Demo 001
and Spec 31. The Phase 1 bundle is generated in a temporary directory. JSON
lines on stdout record the HTTP result and preservation of the Revision,
Document, DAG, history and active candidate. The HTTP server logs to stderr.

## Observed legacy behavior

| Fixture | Existing preview | Existing direct edit or explicit accept |
| --- | --- | --- |
| Demo 001 single-key Group translate.x at tick 0 | preview-keyframe returns 400 because the Track has no anchor | track-keyframe returns 200 and commits |
| Spec 31 multi-key Group translate.x/y at tick 0 | preview-keyframe returns 200 and stages an anchored candidate | Both explicit acceptance and the separate direct edit commit |
| Spec 31 Group rotation and scale at tick 0 | preview-keyframe returns 400 because it handles translation | track-keyframe returns 200 and commits |
| Spec 31 Group translate.y with exact-Track deny | Normal open succeeds. The real Policy returns 403 in preview | Direct edit and explicit acceptance independently return 403 and preserve state |
| Phase 1 Group translation at a recorded tick | Existing anchored preview returns 200 | Direct edit returns 400. Explicit acceptance returns 200 |

The runtime Policy denial uses the normal public Schema and a deny record
for editor:studio with action set_keyframe_value and the exact Track ID.
The acceptance-only fixture temporarily replaces enforce_transaction_policies
while obtaining an anchored candidate. The actual HTTP acceptance runs with
the original Policy restored and leaves the active candidate intact.

## Render counterexamples

Each fixture changes the value of an existing key at tick 24. The accepted
baseline renders at tick 25 and the manually replaced Document can render
at tick 24. The separately evaluated tick 25 reveals the following behavior.

| Fixture | Tick 25 evidence | Legacy HTTP |
| --- | --- | --- |
| Demo 001 scale 7e307 | Group transform cannot be rendered at tick 25 | track-keyframe returns 400 and preserves the accepted state |
| Demo 001 translate.x 1.6e308 with an already scaled Group | Group transform cannot be rendered after the rotation at tick 25 | Existing anchored preview, acceptance and direct edit return 200 |
| Spec 31 translate.x 1e120 with a Camera scale Track | The late composed translation coefficient overflows. Individual SVG matrices still serialize | Existing anchored preview, acceptance and direct edit return 200 |

The Camera check compares evaluated Camera and Group matrix terms without
calling Studio's admission validator. The test data retains the original
Track, Keyframe and tick. Proposed values are applied to in-memory copies
for this independent rendering probe.

## Checks

| Command or run | Result |
| --- | --- |
| python -u -m studio_group_keyframe_edit_r7_fixtures | Exit 0, 29 observations |
| python -m unittest discover -s tests -p test_studio*.py -v | Exit 0, 87 tests |
| python -m unittest discover -s tests -p test_anchored_regeneration.py -v | Exit 0, 9 tests |
| python -m ruff format --check . and python -m ruff check . | Exit 0 |
| python -m pyright --pythonpath <interpreter> | Exit 0 |
| [Baseline Actions #291](https://github.com/Gay-wushuang/Structured-Vector-Motion/actions/runs/48005335515) | Four jobs succeeded. Each log checked out the dispatch SHA and ran 584 unittest and 7 Armor tests |

R7 protocol assertions and the final browser/Actions evidence require a
ratified contract and an integrated implementation checkout.
