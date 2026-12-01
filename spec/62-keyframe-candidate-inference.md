# Keyframe Candidate Inference v0.1

Status: normative evidence-only slice. It consumes accepted S0 observed
translation and S4 observed similarity evidence of one Temporal Identity and
emits reviewable keyframe candidate intervals. It creates no Track, Keyframe,
animation state, Entity, or identity binding. Promotion of explicitly selected
candidates is a separate, explicitly specified step in this same slice.

Governing precedent: `spec/28` (conservative candidate inference abstains and
grants no mutation authority) and `spec/29` (only an explicit user selection
promotes). Candidate inference here is the motion analogue: evidence suggests
where Keys belong; it never authors them.

The governing invariants are explicit temporal identity/binding/authoring,
INV-REF-001/002, INV-PROP-001/002 and INV-TXN-001. Missing is not an
observation, evidence is not authoring authority, and runtime interpolation is
not observed evidence.

## Status and boundary

Candidate inference SHALL NOT create, modify, or remove Tracks, Keyframes,
Groups, Entities, identities, or Camera state. Acceptance appends one immutable
DERIVED inference Artifact to the Document `references` only. A Document that
has accepted candidate inference SHALL be section-for-section identical to its
base except `references`.

Candidate inference SHALL NOT relax R0 thresholds, re-run correspondence,
re-fit similarity, invent geometry, or interpolate geometry at unobserved
ticks. It reads only already accepted Artifacts.

## Identity

Policy identity: `svm-keyframe-candidate-inference@0.1`.

Schema: `svm-keyframe-candidate-inference-0.1`.

Media: `application/vnd.svm.keyframe-candidate-inference+json;version=0.1`.

The Artifact records the Temporal Identity ID, its exact `observed_ticks`, the
sorted exact source S0/S4 Artifact IDs, and one candidate per observed interval
per property:

- `translate.x` and `translate.y` from each accepted S0 interval;
- `scale` from each accepted S4 interval.

`candidate_id` is the canonical hash of the candidate content: property,
endpoint ticks, Temporal Identity ID, value, and the exact `source_artifact_ids`
chain `(evidence, R0 correspondence, raw observation)`.

## Observed-tick discipline

A candidate endpoint tick SHALL belong to the Temporal Identity's exact binding
tick set. An S0 or S4 interval with an endpoint outside that set rejects with an
`observed tick` error before any deeper provenance check.

When the caller explicitly declares `expected_tick_schedule` and
`missing_ticks`:

- both SHALL be supplied together;
- the schedule SHALL be a strictly increasing list of at least three
  non-negative integers;
- `missing_ticks` SHALL be a non-empty, sorted, distinct list of internal
  schedule occurrences (never the first or last);
- the identity bindings SHALL equal exactly `schedule − missing_ticks`;
- a candidate interval whose open span contains any declared missing tick
  SHALL reject with a `missing tick` error. Candidates are never silently
  split, shifted, or reconciled across a declared absence.

No production constant encodes a fixture cadence. Absence is declared by the
caller; inference does not discover visibility.

## Confidence

Confidence is a property judgement, not Document state.

Confidence is judged over the identity's complete observed chain. The submitted
S0/S4 evidence SHALL cover every consecutive observed-tick interval of the
identity for the corresponding property. Evidence that covers only a subset,
repeats an interval, or contains an interval that skips a bound tick SHALL
reject before any candidate is emitted; a partial chain is never reported as
`SUPPORTED`.

- `translate.x` / `translate.y` are `SUPPORTED` iff the per-tick velocity
  `value / (target_tick − source_tick)` is identical across every observed
  interval of that property in the identity; otherwise `UNCERTAIN`.
- `scale` is `SUPPORTED` iff every contributing S4 interval scale status is
  `SUPPORTED` and every interval ratio is identical; `REJECTED` iff every
  contributing S4 interval scale status is `REJECTED`; otherwise `UNCERTAIN`.

A constant-velocity chain is a shape hypothesis about sampling, not proof that
the underlying motion is exactly linear. Divergent, accelerating, or
inconsistent chains SHALL abstain. `SUPPORTED` grants no authoring authority.

## Explicit promotion

`adapter:keyframe-candidate-promotion@0.1` requires one accepted inference
Artifact, one explicit `motion_target_binding_id`, an explicit non-empty unique
`candidate_ids` selection, and an explicit `ticks_per_second`.

Only `SUPPORTED` candidates may be promoted. Selected candidates SHALL form one
ordered contiguous chain per property, anchored to the bound Group's static
`transform` baseline. Each selected property chain SHALL begin at the identity's
first observed tick: the static baseline is the pose at that tick, and a
later-starting chain SHALL reject rather than reinterpret the baseline at a
later pose.

- `translate.x` / `translate.y` accumulate `dx` / `dy` from the baseline;
- `scale` accumulates interval ratios from the baseline scale.

Promotion writes ordinary editable Tracks through the registered Change
authority only: `CreateGroupTransformTrackChange`, `AddKeyframeChange`, and one
`VerifyKeyframeCandidatePromotionChange` carrying the captured Motion Target
Binding, Group baseline, animation-before, and expected animation for atomic
stale rejection. No JSON is mutated directly and no unregistered Change type
participates.

Staleness is enforced at two boundaries: `ProposalAcceptor` rejects a Proposal
whose base Revision is not head with `does not match head`, and
`VerifyKeyframeCandidatePromotionChange` re-checks the captured Motion Target
Binding, Group baseline, and animation-before with `STALE_*` errors. Unlike
`spec/29`, promotion records no source Document hash: the inference Artifact is
content-addressed, the Change carries the exact snapshots it verifies, and head
equality is the primary guard. This keeps the atomic promotion transaction free
of redundant Document digests while preserving stale rejection.

Promoted Tracks carry provenance `type: KeyframeCandidateTrack` with
`authoring_identity: svm-keyframe-candidate-promotion@0.1`, the binding ID, the
inference Artifact ID as `evidence_artifact_id`, and the source Revision ID.
Track validation accepts this provenance only for Group `translate.x`,
`translate.y`, and `scale` targets.

`adapter:keyframe-candidate-inference@0.1` is read-only with respect to
evidence lineage and is a Proposal generator, never an acceptance authority.

## Invariants and red lines

- **INV-REF-001 / INV-REF-002** — inference and promotion consume only
  content-addressed accepted Artifacts; lineage is recorded as Artifact IDs.
- **INV-PROP-001 / INV-PROP-002** — inference reaches the Document only as a
  Proposal on one base Revision; promotion re-verifies binding, Group baseline,
  and base staleness before applying.
- **INV-TXN-001** — inference attachment is one atomic Change; promotion is one
  atomic Transaction whose failure leaves no Track, Keyframe, or Revision.
- **INV-TIME-003** — candidate ticks are explicit integers and promotion
  records an explicit integer `ticks_per_second` Timebase.
- **INV-TIME-004** — promotion creates new Track and Keyframe identity and
  never changes existing Entity, Operation, Track, or Keyframe identity.
- **INV-TIME-007** — promoted Group Transform Tracks sample only the recorded
  Group Transform property; they never rewrite `origin` or member-local state.
- **INV-TIME-011** — R0 correspondence remains a hypothesis until explicit R1
  promotion; candidates are evidence, not identity, and promotion requires an
  explicit user selection.

Red lines:

1. **Evidence is not authorization.** Candidate inference never authors
   animation; only explicit promotion does.
2. **Missing is not an observation.** No candidate may span a declared gap, and
   no Keyframe may be created at an unobserved tick.
3. **Runtime interpolation is not evidence.** Sampled values between observed
   ticks never become candidates, Keyframes, or recorded lineage.

Additionally forbidden: a parallel "suggested animation" section in the
Document; inference that reruns R0/S4; promotion of `UNCERTAIN` or `REJECTED`
candidates; relaxing confidence thresholds to make a fixture pass.

## Frozen list

This spec does not change:

- R0 correspondence, S0 displacement, S4 similarity mathematics and thresholds;
- the Temporal Identity schema, R1 promotion, or Motion Target Binding;
- MotionEvaluator sampling and interpolation semantics;
- Track/Keyframe Document Format fields, other than accepting the new
  `KeyframeCandidateTrack` provenance shape for the three supported Group
  properties;
- sparse observation policy semantics (`spec/55`, `spec/61`).

## Executable proof and acceptance criteria

`tests/test_keyframe_candidate_inference.py` builds its fixture only from frozen
adapters over `examples/022-group-transform.svm.json`: two observed intervals
`(0, 24)` and `(24, 48)` with constant per-tick displacement `(10, 6)` and
constant interval scale ratio `1.5`.

1. Inference emits exactly one DERIVED Artifact whose media type carries
   `keyframe-candidate-inference`; candidates are unique and all `SUPPORTED`.
2. Candidate intervals per property are exactly `{(0,24), (24,48)}` for
   `translate.x`, `translate.y`, and `scale`.
3. Each candidate's `source_artifact_ids` equals
   `(evidence, R0 correspondence, raw observation)` for its interval.
4. Re-running inference over an equivalent accepted state reproduces the
   identical Artifact ID, including an independently rebuilt fixture.
5. An S0 interval forged with an unobserved endpoint rejects with an
   `observed tick` error and leaves the Document, Revision count, and animation
   unchanged.
6. With `expected_tick_schedule = [0, 12, 24, 36, 48]` and
   `missing_ticks = [12, 36]`, an interval spanning a missing tick rejects with
   a `missing tick` error and leaves the Document unchanged.
7. Accepting inference adds only the inference Artifact to `references`; every
   other Document section, including `animation.content`, is unchanged.
8. Promotion of all six `SUPPORTED` candidates creates exactly three Tracks
   (`translate.x`, `translate.y`, `scale`) whose every Change resolves to a
   registered `ChangeAuthority`, and produces baseline-anchored Keyframes
   `x: [(0,2),(24,12.0),(48,22.0)]`, `y: [(0,3),(24,9.0),(48,15.0)]`,
   `scale: [(0,2),(24,3.0),(48,4.5)]`.
9. Advancing head with an unrelated Group edit after a promotion Proposal was
   built rejects promotion with `does not match head`; head, Document, and
   Revision count are unchanged and `animation.content` stays empty.
10. Submitting only the `(0, 24)` S0 and S4 Artifacts while the identity binds
    `{0, 24, 48}` rejects with a `complete S0/S4 evidence set` error and leaves
    the Document and Revision count unchanged.
11. Selecting only the `(24, 48)` `SUPPORTED` candidates rejects promotion with
    a `first observed tick` error and leaves the Document unchanged; the static
    baseline is never reinterpreted at tick 24.
12. Applying the promotion Verify Change to a Document whose Group baseline or
    Motion Target Binding changed rejects with `STALE_GROUP` or
    `STALE_MOTION_TARGET_BINDING` before any Track is created.
13. An accepted S0 interval `(0, 48)` that skips bound tick 24 rejects with a
    `complete S0/S4 evidence set` error even when the complete per-interval
    evidence is also supplied.

Explicitly unsupported: automatic keyframe density choice, easing or
non-linear candidate curves, rotation candidates, overshoot/deformation
detection, candidates for Entities or Camera, candidate merging across
identities, and any assertion that an interpolated pose was observed. Final
freeze approval remains a separate acceptance decision.
