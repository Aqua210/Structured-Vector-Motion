from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import asdict
from typing import Any

from ..artifacts import ArtifactKind, ArtifactRepository, ArtifactSnapshot
from ..evaluator import canonical_bytes
from ..proposals import (
    AdapterRequest,
    GeneratorProvenance,
    PreviewArtifact,
    Proposal,
    ProposalPreview,
)
from ..revisions import (
    MOTION_TARGET_BINDING_POLICY_IDENTITY,
    AddKeyframeChange,
    AppendReferencesChange,
    CreateGroupTransformTrackChange,
    Transaction,
    VerifyKeyframeCandidatePromotionChange,
)
from .temporal_correspondence import (
    EVIDENCE_MEDIA_TYPE,
)
from .temporal_correspondence import (
    INFERENCE_IDENTITY as R0_INFERENCE_IDENTITY,
)
from .temporal_correspondence import (
    POLICY_IDENTITY as CORRESPONDENCE_POLICY_IDENTITY,
)

INFERENCE_MEDIA_TYPE = "application/vnd.svm.keyframe-candidate-inference+json;version=0.1"
INFERENCE_IDENTITY = "svm-keyframe-candidate-inference@0.1"
INFERENCE_SCHEMA = "svm-keyframe-candidate-inference-0.1"
PROMOTION_IDENTITY = "svm-keyframe-candidate-promotion@0.1"
TRANSLATION_MEDIA_TYPE = "application/vnd.svm.observed-translation-motion+json;version=0.1"
SIMILARITY_MEDIA_TYPE = "application/vnd.svm.observed-similarity-motion+json;version=0.1"


class KeyframeCandidateInferenceError(ValueError):
    pass


class KeyframeCandidatePromotionError(ValueError):
    pass


def read_candidate_inference(snapshot: ArtifactSnapshot) -> dict[str, Any]:
    try:
        payload = json.loads(snapshot.content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise KeyframeCandidateInferenceError(
            "Keyframe candidate inference Artifact is invalid JSON"
        ) from exc
    if (
        snapshot.kind != ArtifactKind.DERIVED
        or snapshot.media_type != INFERENCE_MEDIA_TYPE
        or not isinstance(payload, dict)
        or canonical_bytes(payload) != snapshot.content
        or payload.get("schema_version") != INFERENCE_SCHEMA
        or payload.get("identity") != INFERENCE_IDENTITY
        or payload.get("policy_identity") != INFERENCE_IDENTITY
        or snapshot.provenance.get("adapter_id") != "adapter:keyframe-candidate-inference"
        or snapshot.provenance.get("policy_identity") != INFERENCE_IDENTITY
        or not isinstance(payload.get("temporal_identity_id"), str)
        or not isinstance(payload.get("candidates"), list)
    ):
        raise KeyframeCandidateInferenceError(
            "Keyframe candidate inference requires canonical accepted inference evidence"
        )
    return payload


def _observed_ticks(payload: dict[str, Any]) -> list[int]:
    ticks = payload.get("observed_ticks")
    if (
        not isinstance(ticks, list)
        or not ticks
        or any(type(tick) is not int or tick < 0 for tick in ticks)
        or ticks != sorted(set(ticks))
    ):
        raise KeyframeCandidateInferenceError(
            "Candidate inference Artifact observed_ticks are invalid"
        )
    return ticks


class KeyframeCandidateInferenceAdapter:
    """Derive evidence-only keyframe candidate intervals from accepted S0/S4.

    Candidates never enter the Document as Tracks or Keyframes. Endpoint ticks
    must be observed ticks of the explicit Temporal Identity, and an interval
    may never silently span a declared missing schedule occurrence.
    """

    adapter_id = "adapter:keyframe-candidate-inference"
    adapter_version = "0.1"

    def propose(self, request: AdapterRequest, artifacts: ArtifactRepository) -> Proposal:
        if request.scope not in {(), ("document",)}:
            raise KeyframeCandidateInferenceError("Candidate inference scope must be document")
        allowed = {"temporal_identity_id", "expected_tick_schedule", "missing_ticks"}
        if not set(request.options) <= allowed or "temporal_identity_id" not in request.options:
            raise KeyframeCandidateInferenceError(
                "Candidate inference requires temporal_identity_id and optional explicit "
                "expected_tick_schedule plus missing_ticks"
            )
        gap_declared = bool({"expected_tick_schedule", "missing_ticks"} & set(request.options))
        if gap_declared and set(request.options) != allowed:
            raise KeyframeCandidateInferenceError(
                "Gap declarations require both expected_tick_schedule and missing_ticks"
            )
        identity_id = request.options["temporal_identity_id"]
        if not isinstance(identity_id, str):
            raise KeyframeCandidateInferenceError("temporal_identity_id must be a string")
        identities = [
            item
            for item in request.document.get("temporal_identities", [])
            if item.get("id") == identity_id
        ]
        if len(identities) != 1:
            raise KeyframeCandidateInferenceError(
                "Candidate inference requires one existing temporal identity"
            )
        bindings = {item["tick"]: item["observation_id"] for item in identities[0]["bindings"]}
        schedule = missing = None
        if gap_declared:
            schedule = _validated_schedule(request.options["expected_tick_schedule"])
            missing = _validated_missing_ticks(request.options["missing_ticks"], schedule)
            if set(bindings) != set(schedule) - set(missing):
                raise KeyframeCandidateInferenceError(
                    "Identity bindings must be exactly the planned observed ticks"
                )
        if not request.artifact_ids:
            raise KeyframeCandidateInferenceError(
                "Candidate inference requires the identity's S0 and S4 evidence Artifacts"
            )
        references = tuple(
            _accepted_reference(request.document, item) for item in request.artifact_ids
        )
        snapshots = tuple(artifacts.resolve_reference(ref) for ref in references)
        translations = _all_evidence(snapshots, TRANSLATION_MEDIA_TYPE, "S0 translation")
        similarities = _all_evidence(snapshots, SIMILARITY_MEDIA_TYPE, "S4 similarity")
        observed_ticks = sorted(bindings)
        _require_complete_observed_intervals(
            "S0 translation",
            [_translation_evidence(snapshot, identity_id, bindings) for snapshot in translations],
            observed_ticks,
        )
        _require_complete_observed_intervals(
            "S4 similarity",
            [_similarity_evidence(snapshot, identity_id, bindings) for snapshot in similarities],
            observed_ticks,
        )
        candidates = [
            *(
                candidate
                for snapshot in translations
                for candidate in _translation_candidates(
                    snapshot, bindings, identity_id, artifacts, request
                )
            ),
            *(
                candidate
                for snapshot in similarities
                for candidate in _scale_candidates(snapshot, bindings, identity_id)
            ),
        ]
        _assign_chain_status(candidates)
        for candidate in candidates:
            candidate.pop("interval_status", None)
        if missing is not None:
            for candidate in candidates:
                _reject_spanned_missing(candidate, missing)
        candidates.sort(
            key=lambda item: (item["property"], item["source_tick"], item["target_tick"])
        )
        payload = {
            "schema_version": INFERENCE_SCHEMA,
            "identity": INFERENCE_IDENTITY,
            "policy_identity": INFERENCE_IDENTITY,
            "source_revision_id": request.base_revision_id,
            "temporal_identity_id": identity_id,
            "observed_ticks": sorted(bindings),
            "source_artifact_ids": sorted(
                {snapshot.artifact_id for snapshot in (*translations, *similarities)}
            ),
            "candidates": candidates,
        }
        if gap_declared:
            payload["expected_tick_schedule"] = schedule
            payload["missing_ticks"] = missing
        evidence = artifacts.import_bytes(
            canonical_bytes(payload),
            media_type=INFERENCE_MEDIA_TYPE,
            kind=ArtifactKind.DERIVED,
            provenance={
                "adapter_id": self.adapter_id,
                "adapter_version": self.adapter_version,
                "engine": "svm-keyframe-candidate-inference",
                "engine_version": INFERENCE_IDENTITY,
                "policy_identity": INFERENCE_IDENTITY,
                "temporal_identity_id": identity_id,
            },
        )
        change = AppendReferencesChange((evidence.document_reference(),))
        generator = GeneratorProvenance(
            self.adapter_id,
            self.adapter_version,
            "svm-keyframe-candidate-inference",
            INFERENCE_IDENTITY,
            {
                "temporal_identity_id": identity_id,
                "source_artifact_ids": payload["source_artifact_ids"],
                "policy_identity": INFERENCE_IDENTITY,
            },
        )
        digest = hashlib.sha256(
            canonical_bytes(
                {
                    "base": request.base_revision_id,
                    "generator": asdict(generator),
                    "evidence": evidence.artifact_id,
                }
            )
        ).hexdigest()[:16]
        return Proposal(
            proposal_id=f"proposal:keyframe-candidate-inference:{digest}",
            base_revision_id=request.base_revision_id,
            generator=generator,
            transaction=Transaction(
                f"transaction:keyframe-candidate-inference:{digest}",
                (change,),
                "Attach keyframe candidate inference evidence",
            ),
            preview_artifacts=(
                PreviewArtifact(evidence.artifact_id, evidence.content_hash, evidence.media_type),
            ),
            preview=ProposalPreview(),
            required_artifact_ids=(evidence.artifact_id,),
            notes="Evidence-only candidates; no Track, Keyframe, or Revision state is changed",
        )


class KeyframeCandidatePromotionAdapter:
    """Promote explicitly selected SUPPORTED candidates into ordinary Tracks.

    Promotion walks the registered Change authority (Create/Add/Verify) and is
    atomic; rejected or stale promotions leave the Document untouched.
    """

    adapter_id = "adapter:keyframe-candidate-promotion"
    adapter_version = "0.1"

    def propose(self, request: AdapterRequest, artifacts: ArtifactRepository) -> Proposal:
        if request.scope not in {(), ("document",)}:
            raise KeyframeCandidatePromotionError("Candidate promotion scope must be document")
        if set(request.options) != {
            "motion_target_binding_id",
            "candidate_ids",
            "ticks_per_second",
        }:
            raise KeyframeCandidatePromotionError(
                "Explicit motion_target_binding_id, candidate_ids and ticks_per_second are required"
            )
        binding_id = request.options["motion_target_binding_id"]
        ticks_per_second = request.options["ticks_per_second"]
        candidate_ids = request.options["candidate_ids"]
        if not isinstance(binding_id, str):
            raise KeyframeCandidatePromotionError("Motion Target Binding ID must be a string")
        if (
            not isinstance(ticks_per_second, int)
            or isinstance(ticks_per_second, bool)
            or ticks_per_second <= 0
        ):
            raise KeyframeCandidatePromotionError("ticks_per_second must be a positive integer")
        if (
            not isinstance(candidate_ids, list)
            or not candidate_ids
            or any(not isinstance(item, str) for item in candidate_ids)
            or len(candidate_ids) != len(set(candidate_ids))
        ):
            raise KeyframeCandidatePromotionError(
                "candidate_ids must be a non-empty unique string list"
            )
        if len(request.artifact_ids) != 1:
            raise KeyframeCandidatePromotionError(
                "Candidate promotion requires one inference Artifact"
            )
        bindings = [
            item
            for item in request.document.get("motion_target_bindings", [])
            if item.get("id") == binding_id
        ]
        if len(bindings) != 1:
            raise KeyframeCandidatePromotionError(
                "Explicit Motion Target Binding is required for candidate promotion"
            )
        binding = copy.deepcopy(bindings[0])
        if (
            binding.get("policy_identity") != MOTION_TARGET_BINDING_POLICY_IDENTITY
            or binding.get("target", {}).get("kind") != "group"
        ):
            raise KeyframeCandidatePromotionError("Motion Target Binding is unsupported")
        group_id = binding["target"]["group_id"]
        groups = [item for item in request.document.get("groups", []) if item.get("id") == group_id]
        if len(groups) != 1 or not isinstance(groups[0].get("transform"), dict):
            raise KeyframeCandidatePromotionError("Bound Group is missing or invalid")
        group = copy.deepcopy(groups[0])
        reference = _accepted_reference(request.document, request.artifact_ids[0])
        snapshot = artifacts.resolve_reference(reference)
        payload = read_candidate_inference(snapshot)
        if payload["temporal_identity_id"] != binding["temporal_identity_id"]:
            raise KeyframeCandidatePromotionError(
                "Candidate inference identity does not match Motion Target Binding"
            )
        observed_ticks = _observed_ticks(payload)
        by_id = {item["candidate_id"]: item for item in payload["candidates"]}
        if len(by_id) != len(payload["candidates"]):
            raise KeyframeCandidatePromotionError("Candidate identities must be unique")
        selected = []
        for candidate_id in candidate_ids:
            candidate = by_id.get(candidate_id)
            if candidate is None:
                raise KeyframeCandidatePromotionError(f"Unknown keyframe candidate {candidate_id}")
            if candidate.get("status") != "SUPPORTED":
                raise KeyframeCandidatePromotionError(
                    "Only a SUPPORTED keyframe candidate may be promoted"
                )
            selected.append(candidate)
        tracks = _authored_tracks(
            binding_id,
            snapshot.artifact_id,
            group,
            selected,
            ticks_per_second,
            request.base_revision_id,
            observed_ticks,
        )
        animation_before = copy.deepcopy(request.document["animation"])
        expected_animation = _expected_animation(animation_before, tracks, ticks_per_second)
        changes: list[Any] = []
        for track in tracks:
            changes.append(
                CreateGroupTransformTrackChange(
                    track["id"],
                    group_id,
                    track["target"]["property"],
                    ticks_per_second,
                    "linear",
                )
            )
            changes.extend(
                AddKeyframeChange(track["id"], item["id"], item["tick"], item["value"])
                for item in track["keyframes"]
            )
        changes.append(
            VerifyKeyframeCandidatePromotionChange(
                reference,
                binding,
                group,
                request.base_revision_id,
                ticks_per_second,
                tuple(candidate_ids),
                tuple(copy.deepcopy(tracks)),
                animation_before,
                expected_animation,
            )
        )
        generator = GeneratorProvenance(
            self.adapter_id,
            self.adapter_version,
            "svm-keyframe-candidate-promotion",
            PROMOTION_IDENTITY,
            {
                "inference_artifact_id": snapshot.artifact_id,
                "motion_target_binding_id": binding_id,
                "group_id": group_id,
                "ticks_per_second": ticks_per_second,
                "candidate_ids": candidate_ids,
            },
        )
        digest = hashlib.sha256(
            canonical_bytes(
                {
                    "base": request.base_revision_id,
                    "generator": asdict(generator),
                    "tracks": tracks,
                }
            )
        ).hexdigest()[:16]
        return Proposal(
            proposal_id=f"proposal:keyframe-candidate-promotion:{digest}",
            base_revision_id=request.base_revision_id,
            generator=generator,
            transaction=Transaction(
                f"transaction:keyframe-candidate-promotion:{digest}",
                tuple(changes),
                "Promote explicitly selected keyframe candidates",
            ),
            preview=ProposalPreview(),
            required_artifact_ids=(snapshot.artifact_id,),
            notes="Explicit candidate promotion creates ordinary editable Tracks only",
        )


def verify_candidate_promotion_change(change: Any, resolved: dict[str, ArtifactSnapshot]) -> None:
    snapshot = resolved.get(change.evidence_reference.get("id"))
    if snapshot is None:
        raise ValueError("Keyframe candidate inference Artifact was not resolved")
    payload = read_candidate_inference(snapshot)
    if payload["temporal_identity_id"] != change.binding.get("temporal_identity_id"):
        raise ValueError("Candidate inference identity does not match Motion Target Binding")
    observed_ticks = _observed_ticks(payload)
    if change.binding.get("target") != {"kind": "group", "group_id": change.group.get("id")}:
        raise ValueError("Motion Target Binding does not match captured Group")
    candidates = [
        item
        for item in payload["candidates"]
        if item.get("status") == "SUPPORTED"
        and item.get("candidate_id") in set(change.promoted_candidate_ids)
    ]
    expected = _authored_tracks(
        change.binding["id"],
        snapshot.artifact_id,
        change.group,
        candidates,
        change.ticks_per_second,
        change.source_revision_id,
        observed_ticks,
    )
    if tuple(change.authored_tracks) != tuple(expected):
        raise ValueError("Promoted keyframe candidate Tracks do not match inference evidence")
    if change.expected_animation != _expected_animation(
        change.animation_before, expected, change.ticks_per_second
    ):
        raise ValueError("Promoted keyframe candidate animation result is inconsistent")


def _authored_tracks(
    binding_id: str,
    artifact_id: str,
    group: dict[str, Any],
    selected: list[dict[str, Any]],
    ticks_per_second: int,
    source_revision_id: str,
    observed_ticks: list[int],
) -> list[dict[str, Any]]:
    chains: dict[str, list[dict[str, Any]]] = {}
    for candidate in selected:
        chains.setdefault(candidate["property"], []).append(candidate)
    if set(chains) - {"translate.x", "translate.y", "scale"}:
        raise KeyframeCandidatePromotionError("Unsupported candidate property")
    translate = group["transform"].get("translate")
    scale = group["transform"].get("scale")
    if (
        not isinstance(translate, list)
        or len(translate) != 2
        or any(not _finite_number(value) for value in translate)
        or not _positive_number(scale)
    ):
        raise KeyframeCandidatePromotionError("Bound Group transform baseline is invalid")
    tracks = []
    for property_name in ("translate.x", "translate.y", "scale"):
        chain = sorted(
            chains.get(property_name, []),
            key=lambda item: (item["source_tick"], item["target_tick"]),
        )
        if not chain:
            continue
        if chain[0]["source_tick"] != observed_ticks[0]:
            raise KeyframeCandidatePromotionError(
                "Promoted candidate chain must start at the identity's first observed tick"
            )
        samples = _accumulate(property_name, chain, translate, scale)
        subject = {
            "policy_identity": PROMOTION_IDENTITY,
            "binding_id": binding_id,
            "inference_artifact_id": artifact_id,
            "group_id": group["id"],
            "property": property_name,
            "ticks_per_second": ticks_per_second,
        }
        track_id = (
            "track:keyframe-candidate:" + hashlib.sha256(canonical_bytes(subject)).hexdigest()
        )
        keyframes = [
            {
                "id": "keyframe:keyframe-candidate:"
                + hashlib.sha256(canonical_bytes({"track_id": track_id, "tick": tick})).hexdigest(),
                "tick": tick,
                "value": value,
            }
            for tick, value in samples
        ]
        tracks.append(
            {
                "id": track_id,
                "target": {"group": group["id"], "property": property_name},
                "value_type": "number",
                "interpolation": "linear",
                "keyframes": keyframes,
                "provenance": {
                    "type": "KeyframeCandidateTrack",
                    "authoring_identity": PROMOTION_IDENTITY,
                    "motion_target_binding_id": binding_id,
                    "evidence_artifact_id": artifact_id,
                    "source_revision_id": source_revision_id,
                },
            }
        )
    return tracks


def _accumulate(
    property_name: str,
    chain: list[dict[str, Any]],
    translate: list[Any],
    scale: Any,
) -> list[tuple[int, int | float]]:
    previous_target: int | None = None
    samples: list[tuple[int, int | float]] = []
    if property_name == "scale":
        value: int | float = scale
        for candidate in chain:
            _require_chain_link(candidate, previous_target)
            ratio = candidate["value"]
            if not _positive_number(ratio):
                raise KeyframeCandidatePromotionError("Candidate scale ratio is invalid")
            if previous_target is None:
                samples.append((candidate["source_tick"], value))
            value = value * ratio
            if not _positive_number(value):
                raise KeyframeCandidatePromotionError("Candidate scale accumulation is invalid")
            samples.append((candidate["target_tick"], value))
            previous_target = candidate["target_tick"]
        return samples
    index = 0 if property_name == "translate.x" else 1
    value = translate[index]
    for candidate in chain:
        _require_chain_link(candidate, previous_target)
        delta = candidate["value"]
        if not _finite_number(delta):
            raise KeyframeCandidatePromotionError("Candidate displacement is invalid")
        if previous_target is None:
            samples.append((candidate["source_tick"], value))
        value = value + delta
        samples.append((candidate["target_tick"], value))
        previous_target = candidate["target_tick"]
    return samples


def _require_chain_link(candidate: dict[str, Any], previous_target: int | None) -> None:
    if previous_target is not None and candidate["source_tick"] != previous_target:
        raise KeyframeCandidatePromotionError(
            "Promoted candidates must form one ordered contiguous chain per property"
        )


def _expected_animation(
    animation_before: dict[str, Any],
    tracks: list[dict[str, Any]],
    ticks_per_second: int,
) -> dict[str, Any]:
    animation = copy.deepcopy(animation_before)
    timebase = animation.get("timebase")
    if timebase is not None and timebase.get("ticks_per_second") != ticks_per_second:
        raise KeyframeCandidatePromotionError(
            "ticks_per_second conflicts with the existing Document timebase"
        )
    if animation.get("semantics_version") not in {
        "svm-motion@0.4",
        "svm-motion@0.5",
        "svm-motion@0.6",
    }:
        animation["semantics_version"] = "svm-motion@0.3"
    animation["timebase"] = {"ticks_per_second": ticks_per_second}
    animation["content"].extend(copy.deepcopy(tracks))
    return animation


def _assign_chain_status(candidates: list[dict[str, Any]]) -> None:
    for property_name in ("translate.x", "translate.y"):
        chain = sorted(
            (item for item in candidates if item["property"] == property_name),
            key=lambda item: (item["source_tick"], item["target_tick"]),
        )
        if not chain:
            continue
        rates = [item["value"] / (item["target_tick"] - item["source_tick"]) for item in chain]
        status = "SUPPORTED" if len(set(rates)) == 1 else "UNCERTAIN"
        for item in chain:
            item["status"] = status
    chain = sorted(
        (item for item in candidates if item["property"] == "scale"),
        key=lambda item: (item["source_tick"], item["target_tick"]),
    )
    if not chain:
        return
    statuses = {item["interval_status"] for item in chain}
    if statuses == {"SUPPORTED"} and len({item["value"] for item in chain}) == 1:
        status = "SUPPORTED"
    elif statuses == {"REJECTED"}:
        status = "REJECTED"
    else:
        status = "UNCERTAIN"
    for item in chain:
        item["status"] = status


def _translation_candidates(
    snapshot: ArtifactSnapshot,
    bindings: dict[int, str],
    identity_id: str,
    artifacts: ArtifactRepository,
    request: AdapterRequest,
) -> list[dict[str, Any]]:
    payload = _translation_evidence(snapshot, identity_id, bindings)
    intervals = _ordered_chain(payload["intervals"])
    observation_id = _observation_artifact_id(payload["intervals"], bindings, artifacts, request)
    candidates = []
    for interval, component in (
        (interval, component)
        for interval in intervals
        for component in ("translate.x", "translate.y")
    ):
        key = "dx" if component == "translate.x" else "dy"
        content = {
            "property": component,
            "source_tick": interval["source_tick"],
            "target_tick": interval["target_tick"],
            "temporal_identity_id": identity_id,
            "value": interval["translation"][key],
            "source_artifact_ids": [
                snapshot.artifact_id,
                interval["correspondence_evidence_artifact_id"],
                observation_id[interval["interval_id"]],
            ],
        }
        candidates.append(
            {
                "candidate_id": "keyframe-candidate:"
                + hashlib.sha256(canonical_bytes(content)).hexdigest(),
                "status": "UNCERTAIN",
                **content,
            }
        )
    return candidates


def _scale_candidates(
    snapshot: ArtifactSnapshot,
    bindings: dict[int, str],
    identity_id: str,
) -> list[dict[str, Any]]:
    payload = _similarity_evidence(snapshot, identity_id, bindings)
    intervals = _ordered_chain(payload["intervals"])
    candidates = []
    for interval in intervals:
        content = {
            "property": "scale",
            "source_tick": interval["source_tick"],
            "target_tick": interval["target_tick"],
            "temporal_identity_id": identity_id,
            "value": interval["scale"]["value"],
            "source_artifact_ids": [
                snapshot.artifact_id,
                interval["correspondence_evidence_artifact_id"],
                interval["source_geometry_artifact_id"],
            ],
        }
        candidates.append(
            {
                "candidate_id": "keyframe-candidate:"
                + hashlib.sha256(canonical_bytes(content)).hexdigest(),
                "status": "UNCERTAIN",
                "interval_status": interval["scale"]["status"],
                **content,
            }
        )
    return candidates


def _reject_spanned_missing(candidate: dict[str, Any], missing: list[int]) -> None:
    for tick in missing:
        if candidate["source_tick"] < tick < candidate["target_tick"]:
            raise KeyframeCandidateInferenceError(
                f"Candidate interval ({candidate['source_tick']}, {candidate['target_tick']}) "
                f"spans declared missing tick {tick}; missing is not an observation"
            )


def _validated_schedule(schedule: Any) -> list[int]:
    if (
        not isinstance(schedule, list)
        or len(schedule) < 3
        or any(type(tick) is not int or tick < 0 for tick in schedule)
        or schedule != sorted(set(schedule))
    ):
        raise KeyframeCandidateInferenceError(
            "expected_tick_schedule must be a strictly increasing integer list"
        )
    return schedule


def _validated_missing_ticks(missing: Any, schedule: list[int]) -> list[int]:
    if (
        not isinstance(missing, list)
        or not missing
        or any(type(tick) is not int for tick in missing)
        or missing != sorted(set(missing))
        or any(tick not in schedule[1:-1] for tick in missing)
    ):
        raise KeyframeCandidateInferenceError(
            "missing_ticks must be distinct internal schedule occurrences"
        )
    return missing


def _translation_evidence(
    snapshot: ArtifactSnapshot, identity_id: str, bindings: dict[int, str]
) -> dict[str, Any]:
    try:
        payload = json.loads(snapshot.content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise KeyframeCandidateInferenceError("S0 evidence is invalid JSON") from exc
    if (
        snapshot.kind != ArtifactKind.DERIVED
        or snapshot.media_type != TRANSLATION_MEDIA_TYPE
        or not isinstance(payload, dict)
        or canonical_bytes(payload) != snapshot.content
        or payload.get("schema_version") != "svm-observed-translation-motion-0.1"
        or payload.get("identity") != "svm-observed-translation-motion@0.1"
        or payload.get("policy_identity") != "svm-r0-displacement-observation-policy@0.1"
        or snapshot.provenance.get("adapter_id") != "adapter:observed-translation-motion"
        or payload.get("temporal_identity_id") != identity_id
        or not isinstance(payload.get("intervals"), list)
        or not payload["intervals"]
    ):
        raise KeyframeCandidateInferenceError(
            "Candidate inference requires canonical accepted S0 translation evidence"
        )
    for interval in payload["intervals"]:
        for endpoint in ("source", "target"):
            tick = interval.get(endpoint + "_tick")
            if tick not in bindings:
                raise KeyframeCandidateInferenceError(
                    f"S0 endpoint tick {tick} is not an observed tick of the temporal identity"
                )
    return payload


def _similarity_evidence(
    snapshot: ArtifactSnapshot, identity_id: str, bindings: dict[int, str]
) -> dict[str, Any]:
    try:
        payload = json.loads(snapshot.content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise KeyframeCandidateInferenceError("S4 evidence is invalid JSON") from exc
    if (
        snapshot.kind != ArtifactKind.DERIVED
        or snapshot.media_type != SIMILARITY_MEDIA_TYPE
        or not isinstance(payload, dict)
        or canonical_bytes(payload) != snapshot.content
        or payload.get("schema_version") != "svm-observed-similarity-motion-0.1"
        or payload.get("identity") != "svm-observed-similarity-motion@0.1"
        or payload.get("policy_identity") != "svm-geometry-similarity-observation-policy@0.1"
        or snapshot.provenance.get("adapter_id") != "adapter:observed-similarity-motion"
        or payload.get("temporal_identity_id") != identity_id
        or not isinstance(payload.get("intervals"), list)
        or not payload["intervals"]
    ):
        raise KeyframeCandidateInferenceError(
            "Candidate inference requires canonical accepted S4 similarity evidence"
        )
    for interval in payload["intervals"]:
        for endpoint in ("source", "target"):
            tick = interval.get(endpoint + "_tick")
            if tick not in bindings:
                raise KeyframeCandidateInferenceError(
                    f"S4 endpoint tick {tick} is not an observed tick of the temporal identity"
                )
    return payload


def _ordered_chain(intervals: list[Any]) -> list[dict[str, Any]]:
    ordered = sorted(
        (item for item in intervals if isinstance(item, dict)),
        key=lambda item: (item.get("source_tick"), item.get("target_tick")),
    )
    previous: int | None = None
    for interval in ordered:
        source = interval.get("source_tick")
        target = interval.get("target_tick")
        if (
            not isinstance(source, int)
            or isinstance(source, bool)
            or not isinstance(target, int)
            or isinstance(target, bool)
            or source < 0
            or target <= source
            or (previous is not None and source != previous)
        ):
            raise KeyframeCandidateInferenceError(
                "Candidate evidence intervals must form one ordered contiguous chain"
            )
        previous = target
    if not ordered:
        raise KeyframeCandidateInferenceError("Candidate evidence has no intervals")
    return ordered


def _observation_artifact_id(
    intervals: list[dict[str, Any]],
    bindings: dict[int, str],
    artifacts: ArtifactRepository,
    request: AdapterRequest,
) -> dict[str, str]:
    result: dict[str, str] = {}
    for interval in intervals:
        if interval["interval_id"] in result:
            continue
        correspondence = artifacts.resolve_reference(
            _accepted_reference(request.document, interval["correspondence_evidence_artifact_id"])
        )
        try:
            payload = json.loads(correspondence.content)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise KeyframeCandidateInferenceError("R0 evidence is invalid JSON") from exc
        if (
            correspondence.kind != ArtifactKind.DERIVED
            or correspondence.media_type != EVIDENCE_MEDIA_TYPE
            or not isinstance(payload, dict)
            or canonical_bytes(payload) != correspondence.content
            or payload.get("identity") != R0_INFERENCE_IDENTITY
            or payload.get("policy_identity") != CORRESPONDENCE_POLICY_IDENTITY
            or not isinstance(payload.get("source_artifact_id"), str)
            or any(
                interval.get(endpoint + "_observation_id") != bindings[endpoint_tick]
                for endpoint, endpoint_tick in (
                    ("source", interval["source_tick"]),
                    ("target", interval["target_tick"]),
                )
            )
        ):
            raise KeyframeCandidateInferenceError(
                "S0 candidate lineage does not reproduce its R0 correspondence"
            )
        result[interval["interval_id"]] = payload["source_artifact_id"]
    return result


def _all_evidence(
    snapshots: tuple[ArtifactSnapshot, ...], media_type: str, label: str
) -> list[ArtifactSnapshot]:
    matches = [item for item in snapshots if item.media_type == media_type]
    if not matches:
        raise KeyframeCandidateInferenceError(
            f"Candidate inference requires accepted {label} Artifacts"
        )
    if len({item.artifact_id for item in matches}) != len(matches):
        raise KeyframeCandidateInferenceError(
            f"Candidate inference evidence {label} Artifacts must be unique"
        )
    return matches


def _require_complete_observed_intervals(
    label: str,
    payloads: list[dict[str, Any]],
    observed_ticks: list[int],
) -> None:
    """Require evidence for every consecutive interval of the identity.

    Confidence is a property-level judgement over the identity's complete
    observed chain, so a caller-selected evidence subset must never be read as
    a full-chain SUPPORTED verdict.
    """
    expected = set(zip(observed_ticks[:-1], observed_ticks[1:], strict=True))
    seen: set[tuple[int, int]] = set()
    for payload in payloads:
        for interval in _ordered_chain(payload["intervals"]):
            pair = (interval["source_tick"], interval["target_tick"])
            if pair in seen:
                raise KeyframeCandidateInferenceError(
                    f"{label} evidence repeats observed interval {pair}"
                )
            seen.add(pair)
    if seen != expected:
        raise KeyframeCandidateInferenceError(
            "Candidate inference requires the complete S0/S4 evidence set; "
            f"{label} must cover every observed interval of the identity; "
            f"uncovered={sorted(expected - seen)} unexpected={sorted(seen - expected)}"
        )


def _accepted_reference(document: dict[str, Any], artifact_id: str) -> dict[str, Any]:
    if not isinstance(artifact_id, str):
        raise KeyframeCandidateInferenceError("Artifact IDs must be strings")
    matches = [item for item in document.get("references", []) if item.get("id") == artifact_id]
    if len(matches) != 1:
        raise KeyframeCandidateInferenceError("Candidate evidence must already be accepted")
    return copy.deepcopy(matches[0])


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _positive_number(value: Any) -> bool:
    return _finite_number(value) and value > 0
