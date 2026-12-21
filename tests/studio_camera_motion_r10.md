# R10 independent Camera authoring acceptance

Common baseline `41d56a3fafcf3248d0b2e911b06d884e762dbbe5`; contract
`385be057edcab5bc58009fc304591a2aeea291e3` §§1–8, signed in
`996893e1bc28a3fe6c759e0cdef2b3aca755593c`.

| Gate | Independent coverage |
| --- | --- |
| CAM1 | Four channels with atomic tick-zero key, exact Changes/Revision, Demo 004 default position, collision identity, timebase/version and malformed requests. |
| CAM2 | Demo 003 add/edit incl tick zero and tail, exact changes, endpoint and interpolation samples, Camera outer SVG matrix, identity collisions and normalized equal value. |
| CAM3 | Preview and accept safety; all four channels, finite active tick with later offset/product overflow, Camera/Group matrix and translation product overflow, empty-scene interpolation interior, positive scale, ordinary path and finite large opposite values. |
| CAM4 | Core permission definition, schema denial, real Policy separately, injected creation intent, actual verified S9C provenance with public open rejection and isolated schema load followed by rejection of mutating entry points. |
| CAM5 | Cross-style candidate replacement, fresh IDs, stale and malformed tokens, concurrent acceptance, response/evaluation/render/history failures and retries. |
| CAM6 | Genuine Edge against Demo 004 and 003 via Layer/Timeline/Inspector, pending/cancelled/accepted downloads, changes checked at fixed ticks, accepted-only exports, Undo/Redo, fixed-view save/reopen byte-equivalence and outer matrix. |
| CAM7 | Real Phase 1 source-bearing camera protection, preserved Group legacy route; all preceding tests and CI. |

Run from repository root:

```powershell
python -m unittest discover -s tests -p test_studio_camera_motion_r10.py -v
python -m unittest discover -s tests -v
python -m unittest -v research.studio-motion-reconstruction.test_armor_validation
python -m ruff format --check .
python -m ruff check .
python -m pyright
node --check tests/studio_camera_motion_r10_edge.cjs
```

The Edge script requires installed Microsoft Edge and Playwright Core. Set
`SVM_R10_PYTHON`, `SVM_R10_PLAYWRIGHT` and `SVM_R10_ARTIFACTS` for the environment.
`SVM_R10_EXPECT_SHA` enforces the designated clean checkout. Then run
`node tests/studio_camera_motion_r10_edge.cjs`. The script writes `report.json`,
working copies, SVG samples and screenshots to the artifact directory. It
never writes the original Demo files. Normal opening is exercised directly,
then both comparisons use fit at tick 0 to lock the same viewBox.

Record actual checkout and four push jobs, each test total and Armor total,
Edge report, and any independent repeat failure on the same candidate SHA.
