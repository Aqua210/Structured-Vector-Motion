from __future__ import annotations

import copy
import hashlib
from collections.abc import Callable
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Any, Literal
from uuid import uuid4

from .anchored_regeneration import (
    AnchoredRegenerationContract,
    ImpactTarget,
    validate_contract_against_document,
)
from .artifacts import ArtifactResolver, ArtifactStore
from .backends import GeometryBackend
from .evaluator import DocumentError, Evaluator, Quality, canonical_bytes
from .motion import (
    CAMERA_TRACK_PROPERTIES,
    GROUP_TRANSFORM_TRACK_PROPERTIES,
    SUPPORTED_INTERPOLATIONS,
    MotionEvaluator,
    MotionRevisionDelta,
    _group_transform_property,
    canonical_motion_number,
    canonical_track_value,
)
from .operations import get_operation_registry
from .proposal_generators import AnchoredProposalProvider, DeterministicProposalProvider
from .proposals import (
    AdapterRequest,
    GeneratorProvenance,
    Proposal,
    ProposalAcceptor,
    ProposalConflictError,
)
from .renderers import SVGRenderer, SVGRenderOptions
from .revisions import (
    AddKeyframeChange,
    CreateCameraTransformTrackChange,
    CreateGroupTransformTrackChange,
    CreateStyleTrackChange,
    CreateTrackChange,
    Revision,
    RevisionStore,
    SetKeyframeValueChange,
    SetOperationParameterChange,
    Transaction,
)
from .scene import EvaluatedScene, build_evaluated_scene

EDITOR_IDENTITY = "svm-document-editor@0.4"
EDITOR_ACTOR = "editor:motion-timeline"
SUPPORTED_OPERATION_TYPES = frozenset({"CreateRectangle", "CreateEllipse"})
GROUP_TRACK_AUTHORING_IDENTITY = "group-motion-authoring@0.1"
_OMITTED = object()


@dataclass(frozen=True)
class MotionEditTarget:
    track_id: str
    keyframe_id: str


@dataclass(frozen=True)
class _EditorRuntime:
    evaluator: Evaluator | MotionEvaluator
    static_scene: EvaluatedScene | None = None
    retain_motion_history: bool = True

    def scene(self, tick: int) -> EvaluatedScene:
        if isinstance(self.evaluator, MotionEvaluator):
            if (
                not self.retain_motion_history
                and (tick, Quality.FINAL) not in self.evaluator.frame_cache
            ):
                # Studio playback and scrubbing retain only the current sample.
                self.evaluator.frame_cache.clear()
                self.evaluator.value_cache.clear()
            return self.evaluator.evaluate(tick, Quality.FINAL).scene
        if self.static_scene is None:
            raise DocumentError("Static Editor scene is unavailable")
        return self.static_scene


@dataclass(frozen=True)
class StudioPreparedEdit:
    """An authorized candidate and its isolated evaluation runtime."""

    proposal: Proposal
    _runtime: _EditorRuntime
    contract: AnchoredRegenerationContract | None
    preview_id: str
    preview_details: dict[str, Any] | None = None

    @property
    def is_group_keyframe_preview(self) -> bool:
        return self.preview_details is not None and self.preview_details["kind"] in {
            "group-keyframe-add",
            "group-keyframe-edit",
        }

    @property
    def is_style_opacity_preview(self) -> bool:
        return self.preview_details is not None and self.preview_details["kind"] == "style-opacity"

    @property
    def is_style_preview(self) -> bool:
        return self.is_style_opacity_preview or (
            self.preview_details is not None and self.preview_details["kind"] == "style-fill"
        )

    @property
    def is_camera_preview(self) -> bool:
        return self.preview_details is not None and self.preview_details["kind"] == "camera-motion"

    @property
    def requires_isolated_projection(self) -> bool:
        return self.is_group_keyframe_preview or self.is_style_preview or self.is_camera_preview

    @property
    def document(self) -> dict[str, Any]:
        return copy.deepcopy(self._runtime.evaluator.document)

    def scene(self, tick: int) -> EvaluatedScene:
        return self._runtime.scene(tick)


class DocumentEditorSession:
    """Own the accepted Document, evaluation runtime, and editor navigation."""

    def __init__(
        self,
        document: dict[str, Any],
        proposal_provider: AnchoredProposalProvider | None = None,
        artifacts: ArtifactResolver | None = None,
        *,
        _studio_store: RevisionStore | None = None,
        _geometry_backend_for: Callable[[dict[str, Any]], GeometryBackend | None] | None = None,
    ) -> None:
        if _studio_store is None:
            self._validate_editor_subset(document)
            self.store = RevisionStore.create(document, "Editor Vertical Slice 04 base")
        else:
            self.store = _studio_store
        if self.store.head is None:
            raise DocumentError("Editor Revision Store did not create a head")
        self.base_revision_id = self.store.head
        self.proposal_provider = proposal_provider or DeterministicProposalProvider()
        self.artifacts = artifacts
        self._geometry_backend_for = _geometry_backend_for
        self._acceptor = ProposalAcceptor()
        self.studio_preview: StudioPreparedEdit | None = None
        self._studio_redo: list[str] = []
        self._revision_labels = {
            revision_id: f"R{index}" for index, revision_id in enumerate(self.store.revisions)
        }
        self._preview_motion: MotionEvaluator | None = None
        self._preview_value: int | float | None = None
        self._preview_target: MotionEditTarget | None = None
        self._preview_deltas: tuple[MotionRevisionDelta, ...] = ()
        self._transition_deltas: tuple[MotionRevisionDelta, ...] = ()
        self._anchored_contract: AnchoredRegenerationContract | None = None
        self._anchored_proposals: dict[str, Proposal] = {}
        self._anchored_preview_document: dict[str, Any] | None = None
        self._anchored_preview_id: str | None = None
        self._accepted_candidates: dict[str, str] = {}
        self.reference_ticks: tuple[int, ...] = ()
        self.view_box: tuple[float, float, float, float] = (-1, -1, 2, 2)
        self._load_runtime(self.store.get_document(self.store.head))

    @classmethod
    def for_studio(
        cls,
        store: RevisionStore,
        artifacts: ArtifactStore,
        geometry_backend_for: Callable[[dict[str, Any]], GeometryBackend | None],
    ) -> DocumentEditorSession:
        """Adopt Studio's accepted history while Studio supplies framing and capabilities."""
        if store.head is None:
            raise DocumentError("Studio Revision Store has no head")
        return cls(
            store.get_document(store.head),
            artifacts=artifacts,
            _studio_store=store,
            _geometry_backend_for=geometry_backend_for,
        )

    @property
    def head(self) -> str:
        if self.store.head is None:
            raise DocumentError("Editor Revision Store has no head")
        return self.store.head

    @property
    def document(self) -> dict[str, Any]:
        return self._runtime.evaluator.document

    @property
    def motion(self) -> MotionEvaluator | None:
        evaluator = self._runtime.evaluator
        return evaluator if isinstance(evaluator, MotionEvaluator) else None

    @property
    def static_evaluator(self) -> Evaluator | None:
        evaluator = self._runtime.evaluator
        return evaluator if isinstance(evaluator, Evaluator) else None

    @property
    def static_scene(self) -> EvaluatedScene | None:
        return self._runtime.static_scene

    @property
    def studio_artifacts(self) -> ArtifactStore:
        if not isinstance(self.artifacts, ArtifactStore):
            raise DocumentError("Studio Artifact Store is unavailable")
        return self.artifacts

    @property
    def studio_can_redo(self) -> bool:
        return bool(self._studio_redo)

    def studio_scene(self, tick: int) -> EvaluatedScene:
        return self._runtime.scene(tick)

    def studio_scene_for_edit(self, tick: int) -> EvaluatedScene:
        """Project accepted state without changing its playback cache."""
        motion = self.motion
        if motion is None:
            return self.studio_scene(tick)
        frame = motion.frame_cache.get((tick, Quality.FINAL))
        if frame is not None:
            return frame.scene
        return self._build_runtime(self.document).scene(tick)

    def prepare_studio_edit(
        self, proposal: Proposal, contract: AnchoredRegenerationContract | None = None
    ) -> StudioPreparedEdit:
        self._require_studio_edit_head(proposal)
        if contract is None:
            document = self._acceptor.validate(self.store, proposal, self.artifacts)
        else:
            document = self._acceptor.validate_anchored(
                self.store, proposal, contract, self.artifacts
            )
        return StudioPreparedEdit(
            proposal, self._build_runtime(document), contract, proposal.proposal_id
        )

    def prepare_style_opacity(
        self, operation: str, payload: dict[str, Any], tick: int, actor: GeneratorProvenance
    ) -> StudioPreparedEdit:
        return self.prepare_style_edit("opacity", operation, payload, tick, actor)

    def prepare_style_edit(
        self,
        property_name: Literal["opacity", "fill"],
        operation: str,
        payload: dict[str, Any],
        tick: int,
        actor: GeneratorProvenance,
    ) -> StudioPreparedEdit:
        document = self.document
        animation = document["animation"]
        value_type = "color" if property_name == "fill" else "number"
        default_interpolation = "hold" if property_name == "fill" else "linear"
        interpolations = {"hold"} if property_name == "fill" else SUPPORTED_INTERPOLATIONS
        create = None
        track = None
        if operation == "create":
            entity = payload["entity"]
            if not isinstance(entity, str) or not entity:
                raise DocumentError("Style creation requires an Entity ID")
            interpolation = payload.get("interpolation", default_interpolation)
            if not isinstance(interpolation, str) or interpolation not in interpolations:
                raise DocumentError(f"Unsupported {property_name} Track interpolation")
        else:
            track_id = payload["track"]
            if not isinstance(track_id, str) or not track_id:
                raise DocumentError("Style authoring requires a Track ID")
            track = self._track(document, track_id)
            target = track["target"]
            entity = target.get("entity")
            interpolation = track.get("interpolation", "linear")
            if (
                track["value_type"] != value_type
                or target.get("property") != property_name
                or interpolation not in interpolations
            ):
                raise DocumentError(f"Style authoring requires an existing {property_name} Track")

        styles = document.get("presentation", {}).get("styles", [])
        style = next((item for item in styles if item["entity"] == entity), None)
        if style is None:
            raise DocumentError("Style authoring requires an existing Entity Style")
        value = payload.get("value", style[property_name])
        if property_name == "fill":
            value = canonical_track_value({"value_type": value_type}, value)
        else:
            if type(value) not in {int, float}:
                raise DocumentError("Opacity Keyframe value must be a finite number")
            try:
                value = canonical_motion_number(value)
            except OverflowError as exc:
                raise DocumentError("Opacity Keyframe value must be a finite number") from exc
            if not 0 <= value <= 1:
                raise DocumentError("Opacity Keyframe value must be in [0, 1]")

        if track is None:
            target = {"entity": entity, "property": property_name}
            tracks = animation["content"]
            if any(item["target"] == target for item in tracks):
                raise DocumentError(f"The Entity already has a {property_name} Track")
            target_digest = hashlib.sha256(
                canonical_bytes((document["document_id"], target))
            ).hexdigest()
            track_id = self._unused_identity(
                f"track:studio-{property_name}-{target_digest}", {item["id"] for item in tracks}
            )
            keyframe_tick = 0
            keyframe_id = self._keyframe_identity(track_id, keyframe_tick)
            timebase = animation.get("timebase")
            ticks_per_second = 24 if timebase is None else timebase["ticks_per_second"]
            create = CreateStyleTrackChange(
                track_id, entity, property_name, ticks_per_second, interpolation
            )
        else:
            track_id = track["id"]
            keyframe_tick = tick
            if operation == "add":
                if tick <= 0 or any(frame["tick"] == tick for frame in track["keyframes"]):
                    raise DocumentError("Style insertion requires an unoccupied positive tick")
                keyframe_id = self._unused_identity(
                    self._keyframe_identity(track_id, tick),
                    {frame["id"] for frame in track["keyframes"]},
                )
            else:
                keyframe_id = payload["keyframe"]
                if not isinstance(keyframe_id, str) or not keyframe_id:
                    raise DocumentError("Style editing requires a Keyframe ID")
                key = next(
                    (frame for frame in track["keyframes"] if frame["id"] == keyframe_id), None
                )
                if key is None or key["tick"] != tick:
                    raise DocumentError("The Keyframe ID and tick must match an existing Style key")
                if canonical_track_value(track, key["value"]) == value:
                    raise DocumentError("SetKeyframeValueChange must change the canonical value")

        keyframe_change = (
            SetKeyframeValueChange(track_id, keyframe_id, value)
            if operation == "edit"
            else AddKeyframeChange(track_id, keyframe_id, keyframe_tick, value)
        )
        changes = (keyframe_change,) if create is None else (create, keyframe_change)
        head = self.head
        identity = hashlib.sha256(
            canonical_bytes(
                (head, operation, track_id, keyframe_id, keyframe_tick, value, interpolation)
            )
        ).hexdigest()
        proposal = Proposal(
            f"proposal:studio-{property_name}:{identity}",
            head,
            actor,
            Transaction(
                f"transaction:studio-{property_name}:{identity}",
                changes,
                f"Studio {property_name} authoring",
            ),
        )
        return replace(
            self.prepare_studio_edit(proposal),
            preview_id=f"preview:studio:{uuid4().hex}",
            preview_details={
                "kind": f"style-{property_name}",
                "operation": operation,
                "entity": entity,
                "track": track_id,
                "keyframe": keyframe_id,
                "keyframe_tick": keyframe_tick,
                "value": value,
                "interpolation": interpolation,
            },
        )

    def prepare_camera_edit(
        self, operation: str, payload: dict[str, Any], tick: int, actor: GeneratorProvenance
    ) -> StudioPreparedEdit:
        document = self.document
        camera = document["presentation"].get("camera")
        if not isinstance(camera, dict):
            raise DocumentError("Camera authoring requires an existing Camera")
        animation = document["animation"]
        tracks = animation["content"]
        track = None
        create = None

        if operation == "create":
            property_name = payload["property"]
            interpolation = payload.get("interpolation", "linear")
            if not isinstance(property_name, str) or property_name not in CAMERA_TRACK_PROPERTIES:
                raise DocumentError("Unsupported Camera Track property")
            if not isinstance(interpolation, str) or interpolation not in SUPPORTED_INTERPOLATIONS:
                raise DocumentError("Unsupported Camera Track interpolation")
            target = {"camera": "presentation", "property": property_name}
            if any(item["target"] == target for item in tracks):
                raise DocumentError("The Camera already has a Track for this property")
            base_value = (
                camera["position"][0 if property_name == "position.x" else 1]
                if property_name in {"position.x", "position.y"}
                else camera[property_name]
            )
            value = payload.get("value", base_value)
        else:
            track_id = payload["track"]
            if not isinstance(track_id, str) or not track_id:
                raise DocumentError("Camera authoring requires a Track ID")
            track = self._track(document, track_id)
            target = track["target"]
            property_name = target.get("property")
            interpolation = track.get("interpolation", "linear")
            if (
                track["value_type"] != "number"
                or target.get("camera") != "presentation"
                or property_name not in CAMERA_TRACK_PROPERTIES
                or interpolation not in SUPPORTED_INTERPOLATIONS
                or track.get("provenance") is not None
            ):
                raise DocumentError("Camera authoring requires an ordinary numeric Camera Track")
            value = payload["value"]

        if type(value) not in {int, float}:
            raise DocumentError("Camera Keyframe value must be a finite number")
        try:
            value = canonical_motion_number(value)
        except OverflowError as exc:
            raise DocumentError("Camera Keyframe value must be a finite number") from exc
        if property_name == "scale" and value <= 0:
            raise DocumentError("Camera scale Keyframe value must be positive")

        if track is None:
            target_digest = hashlib.sha256(
                canonical_bytes((document["document_id"], target))
            ).hexdigest()
            track_id = self._unused_identity(
                f"track:studio-camera-{target_digest}", {item["id"] for item in tracks}
            )
            keyframe_tick = 0
            keyframe_id = self._keyframe_identity(track_id, keyframe_tick)
            timebase = animation.get("timebase")
            ticks_per_second = 24 if timebase is None else timebase["ticks_per_second"]
            create = CreateCameraTransformTrackChange(
                track_id, property_name, ticks_per_second, interpolation
            )
        else:
            track_id = track["id"]
            keyframe_tick = tick
            if operation == "add":
                if tick <= 0 or any(frame["tick"] == tick for frame in track["keyframes"]):
                    raise DocumentError("Camera insertion requires an unoccupied positive tick")
                keyframe_id = self._unused_identity(
                    self._keyframe_identity(track_id, tick),
                    {frame["id"] for frame in track["keyframes"]},
                )
            else:
                keyframe_id = payload["keyframe"]
                if not isinstance(keyframe_id, str) or not keyframe_id:
                    raise DocumentError("Camera editing requires a Keyframe ID")
                key = next(
                    (frame for frame in track["keyframes"] if frame["id"] == keyframe_id), None
                )
                if key is None or key["tick"] != tick:
                    raise DocumentError(
                        "The Keyframe ID and tick must match an existing Camera key"
                    )
                if canonical_track_value(track, key["value"]) == value:
                    raise DocumentError("SetKeyframeValueChange must change the canonical value")

        keyframe_change = (
            SetKeyframeValueChange(track_id, keyframe_id, value)
            if operation == "edit"
            else AddKeyframeChange(track_id, keyframe_id, keyframe_tick, value)
        )
        changes = (keyframe_change,) if create is None else (create, keyframe_change)
        head = self.head
        identity = hashlib.sha256(
            canonical_bytes(
                (head, operation, track_id, keyframe_id, keyframe_tick, value, interpolation)
            )
        ).hexdigest()
        proposal = Proposal(
            f"proposal:studio-camera:{identity}",
            head,
            actor,
            Transaction(
                f"transaction:studio-camera:{identity}", changes, "Studio Camera Motion authoring"
            ),
        )
        return replace(
            self.prepare_studio_edit(proposal),
            preview_id=f"preview:studio:{uuid4().hex}",
            preview_details={
                "kind": "camera-motion",
                "operation": operation,
                "camera": "presentation",
                "property": property_name,
                "track": track_id,
                "keyframe": keyframe_id,
                "keyframe_tick": keyframe_tick,
                "value": value,
                "interpolation": interpolation,
            },
        )

    @staticmethod
    def _unused_identity(prefix: str, existing_ids: set[str]) -> str:
        identity = prefix
        suffix = 2
        while identity in existing_ids:
            identity = f"{prefix}-{suffix}"
            suffix += 1
        return identity

    def prepare_group_track(
        self,
        group_id: str,
        property_name: str,
        actor: GeneratorProvenance,
        *,
        interpolation: str = "linear",
        value: Any = _OMITTED,
    ) -> StudioPreparedEdit:
        if not isinstance(group_id, str) or not isinstance(property_name, str):
            raise DocumentError("A Group Track requires a Group ID and property")
        if property_name not in GROUP_TRANSFORM_TRACK_PROPERTIES:
            raise DocumentError("Unsupported Group Transform Track property")
        if not isinstance(interpolation, str) or interpolation not in SUPPORTED_INTERPOLATIONS:
            raise DocumentError("Unsupported Group Transform Track interpolation")
        document = self.document
        group = next(
            (group for group in document.get("groups", []) if group["id"] == group_id), None
        )
        if group is None or not isinstance(group.get("transform"), dict):
            raise DocumentError("Group Transform Track requires an existing transformed Group")
        if value is _OMITTED:
            value = _group_transform_property(group["transform"], property_name)
        if type(value) not in {int, float}:
            raise DocumentError("Group Transform Track value must be a finite number")
        try:
            value = canonical_motion_number(value)
        except OverflowError as exc:
            raise DocumentError("Group Transform Track value must be a finite number") from exc
        if property_name == "scale" and value <= 0:
            raise DocumentError("Group Transform Track scale must be positive")

        animation = document["animation"]
        timebase = animation.get("timebase")
        ticks_per_second = 24 if timebase is None else timebase["ticks_per_second"]
        target_identity = (
            GROUP_TRACK_AUTHORING_IDENTITY,
            document["document_id"],
            group_id,
            property_name,
        )
        track_digest = hashlib.sha256(canonical_bytes(target_identity)).hexdigest()
        track_prefix = f"track:studio-group-{track_digest}"
        existing_ids = {track["id"] for track in animation["content"]}
        track_id = track_prefix
        suffix = 2
        while track_id in existing_ids:
            track_id = f"{track_prefix}-{suffix}"
            suffix += 1
        keyframe_id = self._keyframe_identity(track_id, 0)
        intent = (target_identity, self.head, value, interpolation, ticks_per_second)
        identity = hashlib.sha256(canonical_bytes(intent)).hexdigest()
        proposal = Proposal(
            f"proposal:studio-group:{identity}",
            self.head,
            actor,
            Transaction(
                f"transaction:studio-group:{identity}",
                (
                    CreateGroupTransformTrackChange(
                        track_id, group_id, property_name, ticks_per_second, interpolation
                    ),
                    AddKeyframeChange(track_id, keyframe_id, 0, value),
                ),
                "Studio Group Transform Track authoring",
            ),
        )
        prepared = self.prepare_studio_edit(proposal)
        return replace(
            prepared,
            preview_id=f"preview:studio:{uuid4().hex}",
            preview_details={
                "kind": "group-track-create",
                "group_id": group_id,
                "property": property_name,
                "track": track_id,
                "keyframe": keyframe_id,
                "value": value,
                "interpolation": interpolation,
            },
        )

    def _studio_group_numeric_track(self, track_id: str) -> dict[str, Any]:
        if not isinstance(track_id, str) or not track_id:
            raise DocumentError("A Group Keyframe requires a Track ID")
        document = self.document
        track = self._track(document, track_id)
        target = track["target"]
        if (
            track["value_type"] != "number"
            or target.get("property") not in GROUP_TRANSFORM_TRACK_PROPERTIES
            or not any(
                group["id"] == target.get("group") and isinstance(group.get("transform"), dict)
                for group in document.get("groups", [])
            )
        ):
            raise DocumentError(
                "A Group Keyframe requires an existing numeric Group Transform Track"
            )
        return track

    @staticmethod
    def _studio_group_keyframe_value(track: dict[str, Any], value: Any) -> int | float:
        if type(value) not in {int, float}:
            raise DocumentError("A Group Keyframe value must be a finite number")
        try:
            value = canonical_motion_number(value)
        except OverflowError as exc:
            raise DocumentError("A Group Keyframe value must be a finite number") from exc
        if track["target"]["property"] == "scale" and value <= 0:
            raise DocumentError("A Group scale Keyframe value must be positive")
        return value

    def prepare_group_keyframe(
        self, track_id: str, tick: int, value: Any, actor: GeneratorProvenance
    ) -> StudioPreparedEdit:
        if type(tick) is not int or tick <= 0:
            raise DocumentError("A subsequent Group Keyframe requires a positive integer tick")
        track = self._studio_group_numeric_track(track_id)
        if any(frame["tick"] == tick for frame in track["keyframes"]):
            raise DocumentError(f"Track {track_id} already has a Keyframe at {tick}")
        value = self._studio_group_keyframe_value(track, value)

        keyframe_prefix = self._keyframe_identity(track_id, tick)
        existing_ids = {frame["id"] for frame in track["keyframes"]}
        keyframe_id = keyframe_prefix
        suffix = 2
        while keyframe_id in existing_ids:
            keyframe_id = f"{keyframe_prefix}-{suffix}"
            suffix += 1
        head = self.head
        identity = hashlib.sha256(
            canonical_bytes((head, track_id, keyframe_id, tick, value))
        ).hexdigest()
        proposal = Proposal(
            f"proposal:studio-group-keyframe:{identity}",
            head,
            actor,
            Transaction(
                f"transaction:studio-group-keyframe:{identity}",
                (AddKeyframeChange(track_id, keyframe_id, tick, value),),
                "Studio Group Transform Keyframe authoring",
            ),
        )
        return replace(
            self.prepare_studio_edit(proposal),
            preview_id=f"preview:studio:{uuid4().hex}",
            preview_details={
                "kind": "group-keyframe-add",
                "track": track_id,
                "keyframe": keyframe_id,
                "keyframe_tick": tick,
                "value": value,
            },
        )

    def studio_keyframe_contract(
        self, track: dict[str, Any], keyframe_id: str
    ) -> AnchoredRegenerationContract:
        anchors = tuple(
            ImpactTarget("set_keyframe_value", track["id"], frame["id"])
            for frame in track["keyframes"]
            if frame["id"] != keyframe_id
        )
        impact = ImpactTarget("set_keyframe_value", track["id"], keyframe_id)
        return AnchoredRegenerationContract(self.head, anchors, anchors, anchors, (impact,))

    def prepare_group_keyframe_edit(
        self,
        track_id: str,
        keyframe_id: str,
        tick: int,
        value: Any,
        actor: GeneratorProvenance,
    ) -> StudioPreparedEdit:
        if not isinstance(keyframe_id, str) or not keyframe_id:
            raise DocumentError("A Group Keyframe edit requires a Keyframe ID")
        if type(tick) is not int or tick < 0:
            raise DocumentError("A Group Keyframe edit requires a non-negative integer tick")
        track = self._studio_group_numeric_track(track_id)
        key = next((frame for frame in track["keyframes"] if frame["id"] == keyframe_id), None)
        if key is None or key["tick"] != tick:
            raise DocumentError("The Keyframe ID and tick must match an existing key on the Track")
        value = self._studio_group_keyframe_value(track, value)
        if canonical_motion_number(key["value"]) == value:
            raise DocumentError("SetKeyframeValueChange must change the canonical value")

        contract = (
            self.studio_keyframe_contract(track, keyframe_id)
            if track["target"]["property"] in {"translate.x", "translate.y"}
            and len(track["keyframes"]) > 1
            else None
        )
        head = self.head
        identity = hashlib.sha256(
            canonical_bytes((head, track_id, keyframe_id, tick, value))
        ).hexdigest()
        proposal = Proposal(
            f"proposal:studio-group-keyframe-edit:{identity}",
            head,
            actor,
            Transaction(
                f"transaction:studio-group-keyframe-edit:{identity}",
                (SetKeyframeValueChange(track_id, keyframe_id, value),),
                "Studio Group Transform Keyframe edit",
            ),
        )
        return replace(
            self.prepare_studio_edit(proposal, contract),
            preview_id=f"preview:studio:{uuid4().hex}",
            preview_details={
                "kind": "group-keyframe-edit",
                "mode": "anchored" if contract is not None else "ordinary",
                "track": track_id,
                "keyframe": keyframe_id,
                "keyframe_tick": tick,
                "value": value,
            },
        )

    def studio_group_track_targets(self, document: dict[str, Any] | None = None) -> dict[str, Any]:
        if document is None:
            document = self.document
        tracks = {
            (target["group"], target["property"]): track["id"]
            for track in document["animation"]["content"]
            if "group" in (target := track["target"])
        }
        return {
            group["id"]: {
                name: {
                    "track": tracks.get((group["id"], name)),
                    "value": _group_transform_property(group["transform"], name),
                }
                for name in sorted(GROUP_TRANSFORM_TRACK_PROPERTIES)
            }
            for group in document.get("groups", [])
            if isinstance(group.get("transform"), dict)
        }

    def set_studio_preview(self, prepared: StudioPreparedEdit) -> None:
        self._require_studio_edit_head(prepared.proposal)
        self.studio_preview = prepared

    def require_studio_preview(self, preview_id: Any) -> StudioPreparedEdit:
        if not isinstance(preview_id, str) or not preview_id:
            raise DocumentError("Studio Preview ID must be a non-empty string")
        prepared = self.studio_preview
        if prepared is None or preview_id != prepared.preview_id:
            raise ProposalConflictError("待确认的修改已有更新")
        self._require_studio_edit_head(prepared.proposal)
        return prepared

    def clear_studio_preview(
        self, project: Callable[[], dict[str, Any]], preview_id: Any = _OMITTED
    ) -> dict[str, Any]:
        if preview_id is not _OMITTED:
            self.require_studio_preview(preview_id)
        elif self.studio_preview is not None and self.studio_preview.preview_details is not None:
            if self.studio_preview.is_style_preview:
                raise DocumentError("取消样式预览需要预览标识")
            if self.studio_preview.is_camera_preview:
                raise DocumentError("取消相机预览需要预览标识")
            raise DocumentError("取消对象组运动预览需要预览标识")
        response = project()
        self.studio_preview = None
        return response

    def accept_studio_edit(
        self,
        prepared: StudioPreparedEdit,
        project: Callable[[StudioPreparedEdit], dict[str, Any]],
    ) -> tuple[Revision, dict[str, Any]]:
        self._require_studio_edit_head(prepared.proposal)
        if prepared.preview_details is not None or prepared.contract is not None:
            if self.studio_preview is not prepared:
                raise ProposalConflictError("待确认的修改已有更新")
        if prepared.requires_isolated_projection:
            # Revalidate Policy before rendering. Evaluate into a separate
            # runtime so a failed acceptance leaves the pending cache intact.
            validated = self.prepare_studio_edit(prepared.proposal, prepared.contract)
            prepared = replace(prepared, _runtime=validated._runtime)
        response = project(prepared)
        if prepared.contract is None:
            revision = self._acceptor.accept(self.store, prepared.proposal, self.artifacts)
        else:
            revision = self._acceptor.accept_anchored(
                self.store, prepared.proposal, prepared.contract, self.artifacts
            )
        self._runtime = prepared._runtime
        self._revision_labels.setdefault(revision.revision_id, f"R{len(self._revision_labels)}")
        self.studio_preview = None
        self._studio_redo.clear()
        return revision, response

    def studio_navigate(
        self,
        tick: int,
        *,
        redo: bool,
        project: Callable[[dict[str, Any], EvaluatedScene, Revision, bool], dict[str, Any]],
    ) -> dict[str, Any] | None:
        if redo:
            if not self._studio_redo:
                return None
            revision_id = self._studio_redo[-1]
            history = self._studio_redo[:-1]
        else:
            parents = self.store.revisions[self.head].parent_ids
            if not parents:
                return None
            revision_id = parents[0]
            history = [*self._studio_redo, self.head]
        document = self.store.get_document(revision_id)
        runtime = self._build_runtime(document)
        result = project(
            document, runtime.scene(tick), self.store.revisions[revision_id], bool(history)
        )

        self.store.checkout(revision_id)
        self._runtime = runtime
        self._studio_redo = history
        self.studio_preview = None
        return result

    def _require_studio_edit_head(self, proposal: Proposal) -> None:
        if proposal.base_revision_id != self.head:
            raise ProposalConflictError("工程已有更新，请刷新后重试")

    def state(self, tick: int) -> dict[str, Any]:
        if self._anchored_preview_document is not None:
            return self._serialize_anchored_preview(self._anchored_preview_document, tick)
        if self.motion is None:
            return self._serialize_static()
        runtime = self._preview_motion or self.motion
        return self._serialize_motion(runtime, tick, preview=self._preview_motion is not None)

    def preview(
        self, track_id: str, keyframe_id: str, value: int | float, tick: int
    ) -> dict[str, Any]:
        motion = self._require_motion()
        target = self._target(motion.document, track_id, keyframe_id)
        value = canonical_motion_number(value)
        current = self._keyframe_value(motion.document, target)
        if value == current:
            self.clear_preview()
            return self.state(tick)
        transaction = self._transaction(self.head, target, value, prefix="preview")
        preview_document = transaction.apply(self.store.get_document(self.head))
        self._preview_motion, self._preview_deltas = motion.transition_to_revision(preview_document)
        self._preview_target = target
        self._preview_value = value
        return self.state(tick)

    def clear_preview(self) -> None:
        self._preview_motion = None
        self._preview_target = None
        self._preview_value = None
        self._preview_deltas = ()
        self._anchored_preview_document = None
        self._anchored_preview_id = None

    def generate_anchored_candidates(
        self, scope_parameters: list[str], tick: int = 0
    ) -> dict[str, Any]:
        """Create deterministic pending Proposals from one immutable base Revision."""
        self._require_anchored_fixture()
        if not isinstance(scope_parameters, list) or not scope_parameters:
            raise DocumentError("Anchored regeneration requires a non-empty scope")
        if any(type(value) is not str for value in scope_parameters):
            raise DocumentError("Anchored regeneration scope must contain parameter names")
        scope = tuple(dict.fromkeys(scope_parameters))
        if len(scope) != len(scope_parameters) or not set(scope) <= {"cx", "cy"}:
            raise DocumentError("Anchored regeneration scope supports only highlight cx/cy")

        base_revision_id = self.head
        eye_frame = ImpactTarget("set_parameter", "op:eye-frame", "rx")
        contract = AnchoredRegenerationContract(
            base_revision_id=base_revision_id,
            anchor=(eye_frame,),
            intent=(eye_frame,),
            protection=(
                eye_frame,
                ImpactTarget("set_parameter", "op:unrelated", "x"),
            ),
            regeneration_scope=tuple(
                ImpactTarget("set_parameter", "op:eye-highlight", parameter) for parameter in scope
            ),
        )
        base_document = self.store.get_document(base_revision_id)
        validate_contract_against_document(contract, base_document)
        request = AdapterRequest(
            base_revision_id=base_revision_id,
            document=base_document,
            scope=scope,
            options={
                "protection": [target.__dict__ for target in contract.protection],
                "regeneration_scope": [target.__dict__ for target in contract.regeneration_scope],
            },
        )
        generated = self.proposal_provider.generate(request, contract, self.artifacts)
        if not generated:
            raise DocumentError("Proposal provider returned no anchored candidates")
        proposals = {candidate.candidate_id: candidate.proposal for candidate in generated}
        if len(proposals) != len(generated):
            raise DocumentError("Proposal provider candidate IDs must be unique")
        acceptor = ProposalAcceptor()
        for proposal in proposals.values():
            acceptor.validate_anchored(self.store, proposal, contract, self.artifacts)
        self._anchored_contract = contract
        self._anchored_proposals = proposals
        self.clear_preview()
        return self.state(tick)

    def clear_anchored_candidates(self, tick: int = 0) -> dict[str, Any]:
        self.clear_preview()
        self._anchored_contract = None
        self._anchored_proposals = {}
        return self.state(tick)

    def preview_anchored_candidate(self, candidate_id: str, tick: int = 0) -> dict[str, Any]:
        contract, proposal = self._anchored_candidate(candidate_id)
        preview_document = ProposalAcceptor().validate_anchored(
            self.store, proposal, contract, self.artifacts
        )
        self.clear_preview()
        self._anchored_preview_document = preview_document
        self._anchored_preview_id = candidate_id
        return self.state(tick)

    def accept_anchored_candidate(self, candidate_id: str, tick: int = 0) -> dict[str, Any]:
        contract, proposal = self._anchored_candidate(candidate_id)
        if any(
            accepted_id == candidate_id
            and self.store.revisions[revision_id].parent_ids == (contract.base_revision_id,)
            for revision_id, accepted_id in self._accepted_candidates.items()
        ):
            raise DocumentError(f"Anchored candidate {candidate_id} is already accepted")
        revision = ProposalAcceptor().accept_anchored(
            self.store, proposal, contract, self.artifacts
        )
        if revision.revision_id not in self._revision_labels:
            self._revision_labels[revision.revision_id] = f"R{len(self._revision_labels)}"
        self._accepted_candidates[revision.revision_id] = candidate_id
        self.clear_preview()
        self._transition_deltas = ()
        self._load_runtime(self.store.get_document(revision.revision_id))
        return self.state(tick)

    def commit(
        self, track_id: str, keyframe_id: str, value: int | float, tick: int
    ) -> dict[str, Any]:
        motion = self._require_motion()
        target = self._target(motion.document, track_id, keyframe_id)
        value = canonical_motion_number(value)
        transaction = self._transaction(self.head, target, value, prefix="commit")
        digest = transaction.transaction_id.rsplit(":", 1)[-1]
        proposal = Proposal(
            proposal_id=f"proposal:motion-editor:{digest}",
            base_revision_id=self.head,
            generator=GeneratorProvenance(
                adapter_id=EDITOR_ACTOR,
                adapter_version="0.4",
                engine="svm-core",
                engine_version=EDITOR_IDENTITY,
            ),
            transaction=transaction,
            notes="Explicit local Editor Keyframe commit",
        )
        revision = ProposalAcceptor().accept(self.store, proposal)
        successor, self._transition_deltas = motion.transition_to_revision(
            self.store.get_document(revision.revision_id)
        )
        self._runtime = _EditorRuntime(successor)
        self._revision_labels[revision.revision_id] = f"R{len(self._revision_labels)}"
        self.clear_preview()
        return self.state(tick)

    def checkout_parent(self, tick: int) -> dict[str, Any]:
        revision = self.store.revisions[self.head]
        if not revision.parent_ids:
            raise DocumentError("Initial Editor Revision has no parent")
        document = self.store.checkout(revision.parent_ids[0])
        self.clear_preview()
        self._transition_deltas = ()
        self._load_runtime(document)
        return self.state(tick)

    def create_track(
        self,
        operation_id: str,
        parameter: str,
        ticks_per_second: int,
        tick: int = 0,
    ) -> dict[str, Any]:
        if tick != 0:
            raise DocumentError("Editor Motion authoring creates the initial Keyframe at tick 0")
        operation = next(
            (
                item
                for item in self.document["construction"]["operations"]
                if item["id"] == operation_id
            ),
            None,
        )
        if operation is None or parameter not in operation.get("parameters", {}):
            raise DocumentError(f"Missing authoring target {operation_id}.{parameter}")
        value = canonical_motion_number(operation["parameters"][parameter])
        identity = self._authoring_identity(operation_id, parameter)
        track_id = f"track:editor-{identity}"
        keyframe_id = self._keyframe_identity(track_id, tick)
        changes = (
            CreateTrackChange(track_id, operation_id, parameter, ticks_per_second),
            AddKeyframeChange(track_id, keyframe_id, tick, value),
        )
        return self._commit_structural_authoring(
            changes,
            tick,
            "create-track",
            {
                "operation_id": operation_id,
                "parameter": parameter,
                "ticks_per_second": ticks_per_second,
                "track_id": track_id,
                "keyframe_id": keyframe_id,
                "tick": tick,
                "value": value,
            },
        )

    def add_keyframe(self, track_id: str, tick: int, value: int | float) -> dict[str, Any]:
        self._track(self.document, track_id)
        keyframe_id = self._keyframe_identity(track_id, tick)
        return self._commit_structural_authoring(
            (AddKeyframeChange(track_id, keyframe_id, tick, value),),
            tick,
            "add-keyframe",
            {"track_id": track_id, "keyframe_id": keyframe_id, "value": value},
        )

    def _commit_structural_authoring(
        self,
        changes: tuple[CreateTrackChange | AddKeyframeChange, ...],
        tick: int,
        prefix: str,
        identity_payload: dict[str, Any],
    ) -> dict[str, Any]:
        payload = {
            "identity": EDITOR_IDENTITY,
            "base_revision_id": self.head,
            **identity_payload,
        }
        digest = hashlib.sha256(canonical_bytes(payload)).hexdigest()
        transaction = Transaction(
            f"transaction:motion-editor:{prefix}:{digest}",
            changes,
            "Author Motion from Editor",
        )
        proposal = Proposal(
            f"proposal:motion-editor:{digest}",
            self.head,
            GeneratorProvenance(
                EDITOR_ACTOR,
                "0.4",
                "svm-core",
                EDITOR_IDENTITY,
            ),
            transaction,
            notes="Explicit local Editor Motion authoring",
        )
        revision = ProposalAcceptor().accept(self.store, proposal)
        self._revision_labels[revision.revision_id] = f"R{len(self._revision_labels)}"
        self.clear_preview()
        self._transition_deltas = ()
        self._load_runtime(self.store.get_document(revision.revision_id))
        return self.state(tick)

    def _load_runtime(self, document: dict[str, Any]) -> None:
        self._runtime = self._build_runtime(document)
        if self._geometry_backend_for is not None:
            return
        tracks = document.get("animation", {}).get("content", [])
        self.reference_ticks = self._reference_ticks(tracks)
        scenes = [self._runtime.scene(tick) for tick in self.reference_ticks or (0,)]
        self.view_box = self._scenes_view_box(scenes)

    def _build_runtime(self, document: dict[str, Any]) -> _EditorRuntime:
        backend = (
            self._geometry_backend_for(document) if self._geometry_backend_for is not None else None
        )
        if document.get("animation", {}).get("content"):
            return _EditorRuntime(
                MotionEvaluator(document, geometry_backend=backend),
                retain_motion_history=self._geometry_backend_for is None,
            )
        evaluator = Evaluator(document, geometry_backend=backend)
        scene = build_evaluated_scene(document, evaluator, Quality.FINAL)
        return _EditorRuntime(evaluator, scene)

    def _serialize_static(self) -> dict[str, Any]:
        if self.static_scene is None:
            raise DocumentError("Static Editor scene is unavailable")
        return self._base_payload(
            document=self.document,
            sampled_document=self.document,
            scene=self.static_scene,
            tick=0,
            seconds=Fraction(0),
            preview=False,
            cache=[],
            deltas=(),
        )

    def _serialize_anchored_preview(self, document: dict[str, Any], tick: int) -> dict[str, Any]:
        if tick != 0:
            raise DocumentError("Static anchored preview requires tick 0")
        evaluator = Evaluator(document)
        scene = build_evaluated_scene(document, evaluator, Quality.FINAL)
        return self._base_payload(
            document=document,
            sampled_document=document,
            scene=scene,
            tick=0,
            seconds=Fraction(0),
            preview=True,
            cache=[],
            deltas=(),
        )

    def _serialize_motion(
        self, runtime: MotionEvaluator, tick: int, *, preview: bool
    ) -> dict[str, Any]:
        if not isinstance(tick, int) or isinstance(tick, bool) or tick < 0:
            raise DocumentError("Editor tick must be a non-negative integer")
        before = set(runtime.frame_cache)
        frame = runtime.evaluate(tick, Quality.FINAL)
        sampled_document = runtime.sample_document(tick)
        after = set(runtime.frame_cache)
        deltas = self._preview_deltas if preview else self._transition_deltas
        invalidated = {
            value
            for delta in deltas
            for value in self.reference_ticks
            if value >= delta.interval.start_tick
            and (delta.interval.end_tick is None or value <= delta.interval.end_tick)
        }
        cache = []
        for value in self.reference_ticks:
            key = (value, Quality.FINAL)
            if key in before:
                status = "reused"
            elif key in after:
                status = "reevaluated"
            elif value in invalidated:
                status = "invalidated"
            else:
                status = "clean"
            cache.append({"tick": value, "status": status})
        return self._base_payload(
            document=runtime.document,
            sampled_document=sampled_document,
            scene=frame.scene,
            tick=tick,
            seconds=frame.seconds,
            preview=preview,
            cache=cache,
            deltas=deltas,
        )

    def _base_payload(
        self,
        *,
        document: dict[str, Any],
        sampled_document: dict[str, Any],
        scene: EvaluatedScene,
        tick: int,
        seconds: Fraction,
        preview: bool,
        cache: list[dict[str, Any]],
        deltas: tuple[MotionRevisionDelta, ...],
    ) -> dict[str, Any]:
        revision = self.store.revisions[self.head]
        tracks = copy.deepcopy(document.get("animation", {}).get("content", []))
        renderer = SVGRenderer(SVGRenderOptions(width=900, height=300, view_box=self.view_box))
        return {
            "editor_identity": EDITOR_IDENTITY,
            "document_id": document["document_id"],
            "revision": {
                "id": self.head,
                "label": self._revision_labels[self.head],
                "parent_ids": list(revision.parent_ids),
                "can_checkout_parent": bool(revision.parent_ids),
            },
            "preview": {
                "active": preview,
                "kind": "anchored"
                if self._anchored_preview_id is not None
                else ("motion" if preview else None),
                "base_revision_id": (
                    self._anchored_contract.base_revision_id
                    if self._anchored_preview_id is not None and self._anchored_contract is not None
                    else self.head
                ),
                "value": self._preview_value,
                "candidate_id": self._anchored_preview_id,
                "target": copy.deepcopy(
                    self._preview_target.__dict__ if self._preview_target is not None else None
                ),
            },
            "timebase": copy.deepcopy(document.get("animation", {}).get("timebase")),
            "structure": self._document_outline(document),
            "tracks": tracks,
            "frame": {
                "tick": tick,
                "seconds": {"numerator": seconds.numerator, "denominator": seconds.denominator},
                "effective_parameters": {
                    operation["id"]: copy.deepcopy(operation.get("parameters", {}))
                    for operation in sampled_document["construction"]["operations"]
                },
                "svg": renderer.render(scene),
            },
            "temporal_deltas": [
                {
                    "track_id": delta.track_id,
                    "keyframe_id": delta.keyframe_id,
                    "start_tick": delta.interval.start_tick,
                    "end_tick": delta.interval.end_tick,
                }
                for delta in deltas
            ],
            "cache": cache,
            "anchored_regeneration": self._anchored_payload(document),
            "revision_graph": self._revision_graph(),
        }

    def _anchored_payload(self, document: dict[str, Any]) -> dict[str, Any]:
        available = self._has_anchored_fixture(document)
        contract = self._anchored_contract
        candidates = []
        for candidate_id, proposal in self._anchored_proposals.items():
            impacts = [
                {
                    "operation": change.operation_id,
                    "parameter": change.parameter,
                    "value": change.value,
                }
                for change in proposal.transaction.changes
                if type(change) is SetOperationParameterChange
            ]
            accepted = next(
                (
                    revision_id
                    for revision_id, accepted_id in self._accepted_candidates.items()
                    if accepted_id == candidate_id
                    and contract is not None
                    and self.store.revisions[revision_id].parent_ids == (contract.base_revision_id,)
                ),
                None,
            )
            candidates.append(
                {
                    "id": candidate_id,
                    "proposal_id": proposal.proposal_id,
                    "impacts": impacts,
                    "accepted_revision_id": accepted,
                }
            )
        return {
            "available": available,
            "base_revision_id": contract.base_revision_id if contract is not None else None,
            "selected_candidate_id": self._anchored_preview_id,
            "scope": [impact.parameter for impact in contract.regeneration_scope]
            if contract is not None
            else [],
            "protection": [
                {"target": impact.target, "parameter": impact.parameter}
                for impact in contract.protection
            ]
            if contract is not None
            else [],
            "candidates": candidates,
        }

    def _revision_graph(self) -> list[dict[str, Any]]:
        return [
            {
                "id": revision_id,
                "label": self._revision_labels.get(revision_id, revision_id[:12]),
                "parent_ids": list(revision.parent_ids),
                "current": revision_id == self.head,
                "candidate_id": self._accepted_candidates.get(revision_id),
            }
            for revision_id, revision in self.store.revisions.items()
        ]

    def _anchored_candidate(
        self, candidate_id: str
    ) -> tuple[AnchoredRegenerationContract, Proposal]:
        if self._anchored_contract is None:
            raise DocumentError("Generate anchored candidates before preview or acceptance")
        proposal = self._anchored_proposals.get(candidate_id)
        if proposal is None:
            raise DocumentError(f"Unknown anchored candidate {candidate_id}")
        return self._anchored_contract, proposal

    def _require_anchored_fixture(self) -> None:
        if not self._has_anchored_fixture(self.document):
            raise DocumentError("This Document does not expose the Vertical Slice 04 anchor")

    @staticmethod
    def _has_anchored_fixture(document: dict[str, Any]) -> bool:
        operations = {
            operation.get("id"): operation
            for operation in document.get("construction", {}).get("operations", [])
        }
        return (
            operations.get("op:eye-frame", {}).get("type") == "CreateEllipse"
            and operations.get("op:eye-highlight", {}).get("type") == "CreateEllipse"
            and operations.get("op:unrelated", {}).get("type") == "CreateRectangle"
        )

    def _transaction(
        self,
        base_revision_id: str,
        target: MotionEditTarget,
        value: int | float,
        *,
        prefix: str,
    ) -> Transaction:
        payload = {
            "identity": EDITOR_IDENTITY,
            "base_revision_id": base_revision_id,
            "track_id": target.track_id,
            "keyframe_id": target.keyframe_id,
            "value": value,
        }
        digest = hashlib.sha256(canonical_bytes(payload)).hexdigest()
        return Transaction(
            transaction_id=f"transaction:motion-editor:{prefix}:{digest}",
            changes=(SetKeyframeValueChange(target.track_id, target.keyframe_id, value),),
            message="Set Motion Keyframe from Editor",
        )

    def _authoring_identity(self, operation_id: str, parameter: str) -> str:
        digest = hashlib.sha256(
            canonical_bytes(
                {
                    "identity": EDITOR_IDENTITY,
                    "document_id": self.document["document_id"],
                    "operation_id": operation_id,
                    "parameter": parameter,
                }
            )
        ).hexdigest()
        return digest[:16]

    @staticmethod
    def _keyframe_identity(track_id: str, tick: int) -> str:
        digest = hashlib.sha256(
            canonical_bytes({"identity": EDITOR_IDENTITY, "track_id": track_id, "tick": tick})
        ).hexdigest()
        return f"keyframe:editor-{digest[:16]}"

    def _require_motion(self) -> MotionEvaluator:
        if self.motion is None:
            raise DocumentError("This Document has no editable Motion Track")
        return self.motion

    @classmethod
    def _target(cls, document: dict[str, Any], track_id: str, keyframe_id: str) -> MotionEditTarget:
        track = cls._track(document, track_id)
        if not any(keyframe["id"] == keyframe_id for keyframe in track["keyframes"]):
            raise DocumentError(f"Missing Keyframe {keyframe_id}")
        return MotionEditTarget(track_id, keyframe_id)

    @staticmethod
    def _track(document: dict[str, Any], track_id: str) -> dict[str, Any]:
        track = next(
            (
                item
                for item in document.get("animation", {}).get("content", [])
                if item["id"] == track_id
            ),
            None,
        )
        if track is None:
            raise DocumentError(f"Missing Animation Track {track_id}")
        return track

    @classmethod
    def _keyframe_value(cls, document: dict[str, Any], target: MotionEditTarget) -> int | float:
        track = cls._track(document, target.track_id)
        return next(
            keyframe["value"]
            for keyframe in track["keyframes"]
            if keyframe["id"] == target.keyframe_id
        )

    @staticmethod
    def _reference_ticks(tracks: list[dict[str, Any]]) -> tuple[int, ...]:
        ticks: set[int] = set()
        for track in tracks:
            track_ticks = [keyframe["tick"] for keyframe in track["keyframes"]]
            ticks.update(track_ticks)
            ticks.update(
                (left + right) // 2
                for left, right in zip(track_ticks, track_ticks[1:], strict=False)
            )
        return tuple(sorted(ticks))

    @staticmethod
    def _validate_editor_subset(document: dict[str, Any]) -> None:
        unsupported = sorted(
            {
                operation["type"]
                for operation in document.get("construction", {}).get("operations", [])
                if operation["type"] not in SUPPORTED_OPERATION_TYPES
            }
        )
        if unsupported:
            raise DocumentError(
                "Editor Vertical Slice 04 supports only CreateRectangle/CreateEllipse; "
                f"found {', '.join(unsupported)}"
            )

    @staticmethod
    def _scenes_view_box(scenes: list[EvaluatedScene]) -> tuple[float, float, float, float]:
        bounds: list[tuple[float, float, float, float]] = []
        for scene in scenes:
            for entity in scene.entities:
                geometry = entity.geometry
                if geometry["kind"] == "rectangle":
                    x = float(geometry["x"])
                    y = float(geometry["y"])
                    bounds.append(
                        (x, y, x + float(geometry["width"]), y + float(geometry["height"]))
                    )
                elif geometry["kind"] == "ellipse":
                    cx = float(geometry["cx"])
                    cy = float(geometry["cy"])
                    rx = float(geometry["rx"])
                    ry = float(geometry["ry"])
                    bounds.append((cx - rx, cy - ry, cx + rx, cy + ry))
                else:
                    raise DocumentError(
                        f"Editor Vertical Slice 04 cannot frame geometry {geometry['kind']!r}"
                    )
        if not bounds:
            return (-1, -1, 2, 2)
        min_x = min(value[0] for value in bounds)
        min_y = min(value[1] for value in bounds)
        max_x = max(value[2] for value in bounds)
        max_y = max(value[3] for value in bounds)
        width = max(max_x - min_x, 1e-6)
        height = max(max_y - min_y, 1e-6)
        padding = max(width, height) * 0.08
        return (min_x - padding, min_y - padding, width + 2 * padding, height + 2 * padding)

    @staticmethod
    def _document_outline(document: dict[str, Any]) -> list[dict[str, Any]]:
        registry = get_operation_registry(document["semantics_version"])
        operations = {
            operation["id"]: operation for operation in document["construction"]["operations"]
        }
        bindings = {
            binding["entity"]: binding
            for binding in document["construction"]["output_bindings"]
            if binding["property"] == "geometry"
        }
        styles = {style["entity"]: style for style in document["presentation"].get("styles", [])}
        render_stack = document["presentation"]["render_stack"]
        tracks = document.get("animation", {}).get("content", [])
        outline: list[dict[str, Any]] = []
        for entity in document["entities"]:
            binding = bindings.get(entity["id"])
            operation = None
            if binding is not None:
                operation_id = binding["slot"].rsplit(".", 1)[0]
                operation = operations.get(operation_id)
            operation_tracks = (
                [
                    track["id"]
                    for track in tracks
                    if track["target"].get("operation") == operation["id"]
                ]
                if operation is not None
                else []
            )
            outline.append(
                {
                    "id": entity["id"],
                    "name": entity["name"],
                    "render_index": (
                        render_stack.index(entity["id"]) if entity["id"] in render_stack else None
                    ),
                    "binding": copy.deepcopy(binding),
                    "operation": copy.deepcopy(operation),
                    "animatable_parameters": (
                        sorted(registry.animatable_parameters(operation))
                        if operation is not None
                        else []
                    ),
                    "style": copy.deepcopy(styles.get(entity["id"])),
                    "track_ids": operation_tracks,
                }
            )
        return outline


MotionEditorSession = DocumentEditorSession
