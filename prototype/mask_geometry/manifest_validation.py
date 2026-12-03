"""Executable admission validator for real-photo manifests (A-012).

This validator is intentionally outside the SVM Core. It does not create
Document state. It enforces authorization, repository-visibility, completion
evidence, and annotation-structure rules before any real photo can be used in
an A-domain experiment.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import mask_geometry as mg

SCHEMA = "svm-a011-real-photo-manifest-0.1"
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
VISIBILITIES = {"full", "occluded", "cropped", "unknown"}
EVIDENCE_TYPES = {"none", "manual", "external"}
REDISTRIBUTIONS = {"allowed", "internal-only", "denied"}


def validate_manifest(
    manifest: dict[str, Any],
    *,
    root: Path,
    mode: str = "admission",
    repo_visibility: str = "public",
    external_root: Path | None = None,
) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    _validate_source(manifest, mode, errors)
    _validate_authorization(manifest, errors)
    _validate_repository_policy(manifest, repo_visibility, errors, warnings)
    image = _validate_image(manifest, root, external_root, errors, warnings)
    binary = _validate_derived(manifest, root, external_root, image, errors, warnings)
    _validate_objects(manifest, root, external_root, image, binary, errors, warnings)
    _validate_frames(manifest, errors)
    return {
        "ok": not errors,
        "mode": mode,
        "repo_visibility": repo_visibility,
        "errors": errors,
        "warnings": warnings,
    }


def validate_repository_policy(
    manifest: dict[str, Any], repo_visibility: str = "public"
) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    _validate_repository_policy(manifest, repo_visibility, errors, warnings)
    return {"ok": not errors, "errors": errors, "warnings": warnings}


def _validate_source(manifest: dict[str, Any], mode: str, errors: list[dict[str, str]]) -> None:
    if mode not in {"admission", "fixture"}:
        _error(errors, "INVALID_MODE", "mode", f"unknown mode {mode}")
        return
    source_kind = manifest.get("source_kind")
    test_fixture = bool(manifest.get("test_fixture"))
    if source_kind == "naturalistic-synthetic":
        _error(
            errors, "SYNTHETIC_NOT_REAL", "source_kind", "synthetic data cannot be admitted as real"
        )
        return
    if mode == "admission":
        if source_kind != "real-photo":
            _error(
                errors, "NOT_REAL_PHOTO", "source_kind", "admission requires source_kind=real-photo"
            )
        if test_fixture:
            _error(
                errors,
                "TEST_FIXTURE_NOT_ADMITTED",
                "test_fixture",
                "test fixtures cannot be admitted",
            )
    else:
        if not test_fixture:
            _error(
                errors,
                "FIXTURE_FLAG_REQUIRED",
                "test_fixture",
                "fixture mode requires test_fixture=true",
            )
        if source_kind != "test-fixture":
            _error(
                errors,
                "FAKE_REAL_FIXTURE",
                "source_kind",
                "fixture mode requires source_kind=test-fixture, not real-photo",
            )


def _validate_authorization(manifest: dict[str, Any], errors: list[dict[str, str]]) -> None:
    authorization = manifest.get("authorization")
    if not isinstance(authorization, dict):
        _error(errors, "AUTHORIZATION_MISSING", "authorization", "authorization is required")
        return
    for key in ("license", "rights_holder", "evidence"):
        if not _non_empty(authorization.get(key)):
            _error(errors, "AUTHORIZATION_FIELD", f"authorization.{key}", "value is required")
    redistribution = authorization.get("redistribution")
    if redistribution not in REDISTRIBUTIONS:
        _error(
            errors,
            "REDISTRIBUTION_INVALID",
            "authorization.redistribution",
            "must be allowed/internal-only/denied",
        )
    if redistribution == "denied":
        _error(
            errors,
            "REDISTRIBUTION_DENIED",
            "authorization.redistribution",
            "denied data cannot be used",
        )


def _validate_repository_policy(
    manifest: dict[str, Any],
    repo_visibility: str,
    errors: list[dict[str, str]],
    warnings: list[dict[str, str]],
) -> None:
    if repo_visibility not in {"public", "internal"}:
        _error(errors, "REPO_VISIBILITY_INVALID", "repo_visibility", "must be public or internal")
        return
    authorization = manifest.get("authorization")
    redistribution = (
        authorization.get("redistribution") if isinstance(authorization, dict) else None
    )
    if repo_visibility != "public" or redistribution == "allowed":
        return
    repo_paths = _repository_paths(manifest)
    if repo_paths:
        _error(
            errors,
            "INTERNAL_ONLY_PUBLIC_REPO",
            "image.path",
            f"non-allowed data cannot be committed to a public repo: {', '.join(repo_paths)}",
        )
    else:
        _warning(
            warnings,
            "EXTERNAL_DATA_ONLY",
            "image.path",
            "non-allowed data is external; public repo contains no image/annotation bytes",
        )


def _validate_image(
    manifest: dict[str, Any],
    root: Path,
    external_root: Path | None,
    errors: list[dict[str, str]],
    warnings: list[dict[str, str]],
) -> tuple[int, int, Any] | None:
    image = manifest.get("image")
    if not isinstance(image, dict):
        _error(errors, "IMAGE_MISSING", "image", "image block is required")
        return None
    storage = image.get("storage")
    if storage not in {"repo", "external"}:
        _error(errors, "IMAGE_STORAGE_INVALID", "image.storage", "must be repo/external")
    width, height = image.get("width"), image.get("height")
    if not _positive_int(width) or not _positive_int(height):
        _error(errors, "IMAGE_DIMENSIONS", "image", "positive width/height required")
        return None
    if not _non_empty(image.get("color_space")) or not _positive_int(image.get("bit_depth")):
        _error(errors, "IMAGE_FORMAT", "image", "color_space and bit_depth are required")
    if not _sha(image.get("sha256")):
        _error(errors, "IMAGE_SHA", "image.sha256", "sha256:<64-hex> required")
    path = _resolve_path(image.get("path"), root, external_root, storage)
    if path is None:
        _error(errors, "IMAGE_PATH", "image.path", "path is missing or escapes the configured root")
        return None
    if not path.exists():
        if storage == "external":
            _warning(
                warnings,
                "EXTERNAL_NOT_VERIFIED",
                "image.path",
                "external image is not locally verifiable",
            )
        else:
            _error(errors, "IMAGE_MISSING_FILE", "image.path", "repo image is missing")
        return None
    content = path.read_bytes()
    if _sha(image.get("sha256")) and _content_sha(content) != image["sha256"]:
        _error(errors, "IMAGE_SHA_MISMATCH", "image.sha256", "image bytes do not match")
    decoded = _read_gray(path)
    if decoded is None:
        _error(errors, "IMAGE_UNREADABLE", "image.path", "image could not be decoded")
        return None
    if (decoded.shape[1], decoded.shape[0]) != (width, height):
        _error(errors, "IMAGE_DIMENSION_MISMATCH", "image", "declared dimensions do not match")
    return int(width), int(height), decoded


def _validate_derived(
    manifest: dict[str, Any],
    root: Path,
    external_root: Path | None,
    image: tuple[int, int, Any] | None,
    errors: list[dict[str, str]],
    warnings: list[dict[str, str]],
) -> Any | None:
    derived = manifest.get("derived")
    if not isinstance(derived, dict):
        _error(errors, "DERIVED_MISSING", "derived", "derived block is required")
        return None
    threshold = derived.get("threshold")
    if type(threshold) is not int or not 0 <= threshold <= 255:
        _error(errors, "THRESHOLD_INVALID", "derived.threshold", "integer in [0,255] required")
    if derived.get("polarity") not in {"dark", "light"}:
        _error(errors, "POLARITY_INVALID", "derived.polarity", "dark/light required")
    for key in ("gray8", "gray8_sha256", "binary_mask", "binary_mask_sha256"):
        if not _non_empty(derived.get(key)):
            _error(errors, "DERIVED_FIELD", f"derived.{key}", "value is required")
    for key in ("gray8_sha256", "binary_mask_sha256"):
        if not _sha(derived.get(key)):
            _error(errors, "DERIVED_SHA", f"derived.{key}", "sha256:<64-hex> required")
    image_block = manifest.get("image")
    storage = image_block.get("storage") if isinstance(image_block, dict) else "repo"
    gray_path = _resolve_path(derived.get("gray8"), root, external_root, storage)
    if gray_path is None or not gray_path.exists():
        if gray_path is not None:
            _warning(warnings, "DERIVED_NOT_VERIFIED", "derived.gray8", "file is absent")
    elif (
        _sha(derived.get("gray8_sha256"))
        and _content_sha(gray_path.read_bytes()) != derived["gray8_sha256"]
    ):
        _error(errors, "GRAY_SHA_MISMATCH", "derived.gray8_sha256", "bytes do not match")
    binary_path = _resolve_path(derived.get("binary_mask"), root, external_root, storage)
    if binary_path is None or not binary_path.exists():
        if binary_path is not None:
            _warning(warnings, "DERIVED_NOT_VERIFIED", "derived.binary_mask", "file is absent")
        return None
    binary = _read_gray(binary_path)
    if binary is None:
        _error(
            errors, "BINARY_UNREADABLE", "derived.binary_mask", "binary mask could not be decoded"
        )
        return None
    if not _is_binary(binary):
        _error(errors, "BINARY_VALUES", "derived.binary_mask", "mask must contain only 0/255")
    if image is not None and (binary.shape[1], binary.shape[0]) != (image[0], image[1]):
        _error(
            errors, "BINARY_DIMENSIONS", "derived.binary_mask", "mask dimensions do not match image"
        )
    if _sha(derived.get("binary_mask_sha256")):
        if _content_sha(binary_path.read_bytes()) != derived["binary_mask_sha256"]:
            _error(
                errors, "BINARY_SHA_MISMATCH", "derived.binary_mask_sha256", "bytes do not match"
            )
    return binary


def _validate_objects(
    manifest: dict[str, Any],
    root: Path,
    external_root: Path | None,
    image: tuple[int, int, Any] | None,
    binary: Any | None,
    errors: list[dict[str, str]],
    warnings: list[dict[str, str]],
) -> None:
    objects = manifest.get("objects")
    if not isinstance(objects, list) or not objects:
        _error(errors, "OBJECTS_MISSING", "objects", "at least one annotated object is required")
        return
    seen: set[str] = set()
    for index, obj in enumerate(objects):
        base = f"objects[{index}]"
        if not isinstance(obj, dict):
            _error(errors, "OBJECT_INVALID", base, "object must be a mapping")
            continue
        object_id = obj.get("id")
        if not _non_empty(object_id):
            _error(errors, "OBJECT_ID", f"{base}.id", "non-empty id required")
        elif object_id in seen:
            _error(errors, "OBJECT_ID_DUPLICATE", f"{base}.id", "id must be unique")
        else:
            seen.add(str(object_id))
        if "temporal_identity" in obj:
            _error(
                errors,
                "IDENTITY_OVERREACH",
                f"{base}.temporal_identity",
                "frame-local id cannot claim temporal identity",
            )
        polygon = obj.get("complete_polygon")
        if not isinstance(polygon, list) or len(polygon) < 3:
            _error(
                errors,
                "POLYGON_INVALID",
                f"{base}.complete_polygon",
                "at least three points required",
            )
        holes = obj.get("holes", [])
        if not isinstance(holes, list):
            _error(errors, "HOLES_INVALID", f"{base}.holes", "holes must be a list")
        visibility = obj.get("visibility")
        if visibility not in VISIBILITIES:
            _error(
                errors,
                "VISIBILITY_INVALID",
                f"{base}.visibility",
                "full/occluded/cropped/unknown required",
            )
        if type(obj.get("layer")) is not int:
            _error(errors, "LAYER_INVALID", f"{base}.layer", "integer layer required")
        evidence = obj.get("completion_evidence")
        if evidence not in EVIDENCE_TYPES:
            _error(
                errors,
                "EVIDENCE_INVALID",
                f"{base}.completion_evidence",
                "none/manual/external required",
            )
        if visibility != "full" and evidence == "none":
            _error(
                errors,
                "COMPLETION_EVIDENCE_REQUIRED",
                f"{base}.completion_evidence",
                "occluded/cropped objects require explicit manual/external completion evidence",
            )
        if evidence == "manual":
            for key in ("completion_note", "annotator"):
                if not _non_empty(obj.get(key)):
                    _error(
                        errors,
                        "MANUAL_EVIDENCE_FIELD",
                        f"{base}.{key}",
                        "required for manual completion",
                    )
        if evidence == "external":
            if not _non_empty(obj.get("completion_source")):
                _error(errors, "EXTERNAL_EVIDENCE_SOURCE", f"{base}.completion_source", "required")
            if not _sha(obj.get("completion_sha256")):
                _error(
                    errors, "EXTERNAL_EVIDENCE_SHA", f"{base}.completion_sha256", "sha256 required"
                )
        if isinstance(polygon, list) and image is not None:
            valid_points = [
                point
                for point in polygon
                if isinstance(point, (list, tuple))
                and len(point) == 2
                and all(isinstance(value, (int, float)) for value in point)
            ]
            xs = [point[0] for point in valid_points]
            ys = [point[1] for point in valid_points]
            if xs and (min(xs) < 0 or min(ys) < 0 or max(xs) > image[0] or max(ys) > image[1]):
                if evidence == "none":
                    _error(
                        errors,
                        "COMPLETION_EVIDENCE_REQUIRED",
                        f"{base}.completion_evidence",
                        "complete contour extends beyond the image; evidence is required",
                    )
        image_block = manifest.get("image")
        storage = image_block.get("storage", "repo") if isinstance(image_block, dict) else "repo"
        visible_path = _resolve_path(
            obj.get("visible_mask"),
            root,
            external_root,
            storage,
        )
        if visible_path is None or not visible_path.exists():
            if visible_path is not None:
                _warning(warnings, "VISIBLE_NOT_VERIFIED", f"{base}.visible_mask", "file is absent")
            continue
        visible = _read_gray(visible_path)
        if visible is None:
            _error(
                errors, "VISIBLE_UNREADABLE", f"{base}.visible_mask", "mask could not be decoded"
            )
            continue
        if not _is_binary(visible):
            _error(errors, "VISIBLE_VALUES", f"{base}.visible_mask", "mask must contain only 0/255")
        if image is not None and (visible.shape[1], visible.shape[0]) != (image[0], image[1]):
            _error(
                errors,
                "VISIBLE_DIMENSIONS",
                f"{base}.visible_mask",
                "dimensions do not match image",
            )
        if (
            binary is not None
            and bool((visible > 0).any())
            and bool(((visible > 0) & (binary == 0)).any())
        ):
            _error(
                errors,
                "VISIBLE_NOT_SUBSET",
                f"{base}.visible_mask",
                "visible mask escapes binary mask",
            )


def _validate_frames(manifest: dict[str, Any], errors: list[dict[str, str]]) -> None:
    frames = manifest.get("frames", [])
    if not isinstance(frames, list):
        _error(errors, "FRAMES_INVALID", "frames", "frames must be a list")
        return
    ticks: set[int] = set()
    for index, frame in enumerate(frames):
        base = f"frames[{index}]"
        if not isinstance(frame, dict):
            _error(errors, "FRAME_INVALID", base, "frame must be a mapping")
            continue
        for key in ("frame_index", "tick"):
            if key in frame and (type(frame[key]) is not int or frame[key] < 0):
                _error(errors, "FRAME_FIELD", f"{base}.{key}", "non-negative integer required")
        tick = frame.get("tick")
        if type(tick) is int:
            if tick in ticks:
                _error(errors, "FRAME_TICK_DUPLICATE", f"{base}.tick", "tick must be unique")
            ticks.add(tick)


def _repository_paths(manifest: dict[str, Any]) -> list[str]:
    paths = []
    image = manifest.get("image")
    if isinstance(image, dict) and image.get("storage") == "repo":
        paths.append(str(image.get("path", "")))
    derived = manifest.get("derived")
    if isinstance(derived, dict) and isinstance(image, dict) and image.get("storage") == "repo":
        for key in ("gray8", "binary_mask"):
            if _non_empty(derived.get(key)):
                paths.append(str(derived[key]))
    objects = manifest.get("objects", [])
    if isinstance(objects, list):
        for obj in objects:
            if isinstance(obj, dict):
                path = obj.get("visible_mask")
                if _non_empty(path) and not str(path).startswith("external://"):
                    paths.append(str(path))
    return [path for path in paths if path and not path.startswith("external://")]


def _resolve_path(value: Any, root: Path, external_root: Path | None, storage: Any) -> Path | None:
    if not _non_empty(value):
        return None
    text = str(value)
    if storage == "external":
        if not text.startswith("external://"):
            return None
        if external_root is None:
            return Path(text)
        return external_root / text[len("external://") :]
    if text.startswith("external://"):
        return None
    path = (root / text).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return None
    return path


def _read_gray(path: Path) -> Any | None:
    cv2, _ = mg._opencv()
    image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    return image


def _is_binary(image: Any) -> bool:
    _, np = mg._opencv()
    return bool(np.all((image == 0) | (image == 255)))


def _content_sha(content: bytes) -> str:
    return "sha256:" + hashlib.sha256(content).hexdigest()


def _sha(value: Any) -> bool:
    return isinstance(value, str) and bool(SHA256_RE.fullmatch(value))


def _non_empty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _positive_int(value: Any) -> bool:
    return type(value) is int and value > 0


def _error(errors: list[dict[str, str]], code: str, path: str, message: str) -> None:
    errors.append({"code": code, "path": path, "message": message})


def _warning(warnings: list[dict[str, str]], code: str, path: str, message: str) -> None:
    warnings.append({"code": code, "path": path, "message": message})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate an A-012 real-photo manifest")
    parser.add_argument("manifest")
    parser.add_argument("--root", default=".")
    parser.add_argument("--mode", choices=("admission", "fixture"), default="admission")
    parser.add_argument("--repo-visibility", choices=("public", "internal"), default="public")
    parser.add_argument("--external-root", default=None)
    arguments = parser.parse_args(argv)
    manifest = json.loads(Path(arguments.manifest).read_text(encoding="utf-8"))
    result = validate_manifest(
        manifest,
        root=Path(arguments.root),
        mode=arguments.mode,
        repo_visibility=arguments.repo_visibility,
        external_root=Path(arguments.external_root) if arguments.external_root else None,
    )
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
