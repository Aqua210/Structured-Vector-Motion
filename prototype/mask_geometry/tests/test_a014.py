"""A-014 geometry completeness, selector, fallback and scaling tests."""

from __future__ import annotations

import unittest
from typing import Any
from unittest.mock import patch

from prototype.mask_geometry import a014_producers as producers
from prototype.mask_geometry import a014_samples as samples
from prototype.mask_geometry import experiments_a014 as exp14
from prototype.mask_geometry import mask_geometry as mg


class A014Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.metrics = samples.run_all()
        cls.fixtures = cls.metrics["fixtures"]

    def test_solid_and_l_shape_choose_pixel_edge(self) -> None:
        for name in ("solid-16", "l-shape"):
            with self.subTest(name=name):
                result = self.fixtures[name]
                self.assertEqual(result["decision"], "PIXEL_EDGE")
                checks = result["candidates"]["pixel_edge"]["checks"]
                self.assertTrue(checks["ok"], checks["failures"])
                self.assertTrue(checks["area_matches"])
                self.assertTrue(checks["bounds_match"])
                self.assertEqual(checks["missed_foreground_centers"], 0)
                self.assertEqual(checks["spurious_background_centers"], 0)

    def test_diagonal_contact_is_rejected_by_both_producers(self) -> None:
        result = self.fixtures["diagonal-contact"]
        self.assertEqual(result["decision"], "REJECT")
        self.assertIn("DIAGONAL_TOUCH", result["warnings"])
        reasons = {item["producer"]: item["code"] for item in result["reasons"]}
        self.assertEqual(reasons["pixel_edge"], "NON_MANIFOLD_BOUNDARY")
        self.assertEqual(reasons["native"], "NATIVE_INCOMPLETE")
        self.assertIn(
            "NATIVE_SELF_TOUCHING_RING",
            result["candidates"]["native"]["checks"]["failures"],
        )

    def test_complex_holes_keep_topology_with_pixel_edge(self) -> None:
        result = self.fixtures["complex-holes-41"]
        self.assertEqual(result["decision"], "PIXEL_EDGE")
        pixel = result["candidates"]["pixel_edge"]
        self.assertTrue(pixel["checks"]["ok"], pixel["checks"]["failures"])
        self.assertEqual(pixel["checks"]["area_error"], 0.0)
        self.assertEqual(pixel["meta"]["polygon_count"], 4)
        self.assertEqual(pixel["meta"]["hole_counts"], [3, 1, 1, 0])
        native = result["candidates"]["native"]
        self.assertEqual(native["status"], "REJECTED")
        self.assertIn("NATIVE_HOLE_INCONSISTENT", native["checks"]["failures"])
        self.assertLess(native["checks"]["area_error_vs_foreground"], -0.2)

    def test_thin_line_falls_back_to_pixel_edge(self) -> None:
        result = self.fixtures["thin-line-1x6"]
        self.assertEqual(result["decision"], "PIXEL_EDGE")
        native = result["candidates"]["native"]
        self.assertEqual(native["status"], "REJECTED")
        self.assertEqual(native["code"], "NATIVE_DEGENERATE_CONTOUR")
        pixel = result["candidates"]["pixel_edge"]
        self.assertEqual(pixel["meta"]["polygon_count"], 1)
        self.assertEqual(pixel["checks"]["polygon_area"], 6.0)
        self.assertEqual(pixel["checks"]["vertex_count"], 4)

    def test_one_pixel_noise_keeps_both_components(self) -> None:
        result = self.fixtures["one-pixel-noise"]
        self.assertEqual(result["decision"], "PIXEL_EDGE")
        self.assertIn("SINGLE_PIXEL_COMPONENTS", result["warnings"])
        pixel = result["candidates"]["pixel_edge"]
        self.assertEqual(pixel["meta"]["polygon_count"], 2)
        self.assertEqual(pixel["meta"]["component_count"], 2)
        self.assertEqual(pixel["checks"]["area_error"], 0.0)
        native = result["candidates"]["native"]
        self.assertEqual(native["status"], "REJECTED")
        self.assertIn("NATIVE_SKIPPED_CONTOURS", native["checks"]["failures"])
        self.assertIn("NATIVE_COVERAGE_INCOMPLETE", native["checks"]["failures"])

    def test_high_noise_is_rejected(self) -> None:
        result = self.fixtures["high-noise-256"]
        self.assertEqual(result["decision"], "REJECT")
        reasons = {item["producer"]: item["code"] for item in result["reasons"]}
        self.assertEqual(reasons["pixel_edge"], "NON_MANIFOLD_BOUNDARY")
        self.assertEqual(reasons["native"], "NATIVE_INCOMPLETE")
        native_failures = result["candidates"]["native"]["checks"]["failures"]
        self.assertIn("NATIVE_SKIPPED_CONTOURS", native_failures)
        self.assertIn("NATIVE_COVERAGE_INCOMPLETE", native_failures)
        self.assertIn("NATIVE_AREA_CONVENTION", native_failures)

    def test_policy_rejects_border_empty_and_full(self) -> None:
        expected = {
            "border-touching": "BORDER_TOUCHING_COMPONENT",
            "empty": "EMPTY_MASK",
            "full-foreground": "FULL_FOREGROUND_MASK",
        }
        for name, code in expected.items():
            with self.subTest(name=name):
                result = self.fixtures[name]
                self.assertEqual(result["decision"], "REJECT")
                self.assertEqual(result["reasons"], [{"producer": "policy", "code": code}])

    def test_single_pixel_is_representable_but_flagged_degenerate(self) -> None:
        result = self.fixtures["single-pixel"]
        self.assertEqual(result["decision"], "PIXEL_EDGE")
        self.assertIn("DEGENERATE_COMPONENTS", result["warnings"])
        self.assertEqual(result["candidates"]["pixel_edge"]["meta"]["polygon_count"], 1)

    def test_native_is_selected_only_as_a_complete_fallback(self) -> None:
        mask = samples.solid_square(512)
        result = exp14.select_geometry(mask)
        self.assertEqual(result["decision"], "NATIVE")
        self.assertEqual(
            result["candidates"]["pixel_edge"]["status"],
            "SKIPPED",
        )
        self.assertEqual(
            result["candidates"]["pixel_edge"]["code"],
            "PIXEL_EDGE_RESOURCE_LIMIT",
        )
        native = result["candidates"]["native"]
        self.assertTrue(native["checks"]["ok"], native["checks"]["failures"])
        self.assertLess(abs(native["checks"]["area_error_vs_foreground"]), 0.01)

    def test_profiles_do_not_silently_cross_their_boundary(self) -> None:
        mask = samples.solid_square(512)
        exact = exp14.select_geometry(mask, profile="exact")
        self.assertEqual(exact["decision"], "REJECT")
        self.assertEqual(exact["reasons"][0]["code"], "PIXEL_EDGE_RESOURCE_LIMIT")
        diagonal = samples.fixture_matrix()["diagonal-contact"]
        native_only = exp14.select_geometry(diagonal, profile="native-evidence")
        self.assertEqual(native_only["decision"], "REJECT")
        self.assertNotIn("pixel_edge", native_only["candidates"])

    def test_cross_resolution_time_and_memory(self) -> None:
        rows = {row["size"]: row for row in self.metrics["cross_resolution"]}
        self.assertEqual(set(rows), {128, 256, 512, 1024})
        for size in (128, 256, 512):
            row = rows[size]
            with self.subTest(size=size):
                self.assertEqual(row["pixel_edge"]["area_error"], 0.0)
                self.assertLess(row["native"]["area_error"], 0.0)
                self.assertGreater(row["native"]["seconds"], 0)
                self.assertGreater(row["pixel_edge"]["seconds"], 0)
                self.assertGreater(row["native"]["tracemalloc_peak"], 0)
                self.assertGreater(row["pixel_edge"]["tracemalloc_peak"], 0)
                self.assertGreaterEqual(row["native"]["peak_rss"], row["native"]["baseline_rss"])
                self.assertGreaterEqual(
                    row["pixel_edge"]["peak_rss"], row["pixel_edge"]["baseline_rss"]
                )
        self.assertNotIn("pixel_edge", rows[1024])

    def test_invalid_masks_are_explicitly_rejected(self) -> None:
        _, np = mg._opencv()
        with self.assertRaises(exp14.A014Error):
            exp14.select_geometry(np.array([[0, 1], [1, 0]], dtype=np.uint8))
        with self.assertRaises(exp14.A014Error):
            exp14.select_geometry(np.zeros((8, 8), dtype=np.float32))
        empty = exp14.select_geometry(np.zeros((8, 8), dtype=np.uint8))
        self.assertEqual(empty["decision"], "REJECT")
        self.assertEqual(empty["reasons"][0]["code"], "EMPTY_MASK")

    def test_selection_is_deterministic(self) -> None:
        mask = samples.solid_square(16)
        first = exp14.select_geometry(mask)
        second = exp14.select_geometry(mask)
        self.assertEqual(first["decision"], second["decision"])
        self.assertEqual(
            first["selected"]["geometry_digest"],
            second["selected"]["geometry_digest"],
        )

    def test_result_has_no_document_semantics(self) -> None:
        result: dict[str, Any] = self.fixtures["solid-16"]
        for key in ("document", "entities", "tracks", "render_stack", "revision"):
            self.assertNotIn(key, result)

    def test_masked_nonbinary_data_never_reaches_opencv(self) -> None:
        _, np = mg._opencv()
        mask = np.ma.array(samples.solid_square(16), mask=False)
        mask.data[1, 1] = 1
        mask.mask[1, 1] = True
        with self.assertRaisesRegex(producers.ProducerError, "INVALID_MASK"):
            producers.native_geometry(mask)
        with self.assertRaisesRegex(exp14.A014Error, "INVALID_MASK"):
            exp14.select_geometry(mask)

    def test_background_label_order_does_not_change_nesting(self) -> None:
        cv2, np = mg._opencv()
        mask = samples.solid_square(512)
        mask[180:240, 180:240] = 0
        geom, meta = producers.native_geometry(mask)
        label = cv2.connectedComponents

        def relabel(image, *, connectivity):
            count, labels = label(image, connectivity=connectivity)
            if connectivity == 4:
                labels = np.where(labels == 0, 0, count - labels)
            return count, labels

        with patch.object(cv2, "connectedComponents", side_effect=relabel):
            checks = exp14.verify_native(mask, geom, meta)
        self.assertTrue(checks["ok"], checks["failures"])

    def test_native_subpixel_hole_cannot_be_justified_by_self_consistent_counts(self) -> None:
        mask = samples.solid_square(512)
        geometry, meta = producers.native_geometry(mask)
        # No integer center lies strictly inside this ring. The outer contour,
        # coverage and 1% area check all still agree with the mask.
        geometry["polygons"][0]["holes"] = [[[10, 10], [11, 10], [11, 11], [10, 11], [10, 10]]]
        meta.update(hole_counts=[1], hole_count=1, contour_count=2, max_depth=1)
        checks = exp14.verify_native(mask, geometry, meta)
        self.assertEqual(checks["missed_foreground_centers"], 0)
        self.assertEqual(checks["spurious_background_centers"], 0)
        self.assertTrue(checks["area_convention_ok"])
        self.assertFalse(checks["ok"])
        with patch.object(producers, "native_geometry", return_value=(geometry, meta)):
            result = exp14.select_geometry(mask)
        self.assertEqual(result["decision"], "REJECT")
        self.assertNotIn("selected", result)

    def test_hole_counts_follow_final_order_for_both_producers(self) -> None:
        _, np = mg._opencv()
        for left_top, right_top in ((4, 40), (40, 4)):
            with self.subTest(left_top=left_top):
                mask = np.zeros((500, 930), dtype=np.uint8)
                mask[left_top : left_top + 440, 10:450] = 255
                mask[right_top : right_top + 440, 480:920] = 255
                mask[100:125, 100:125] = 0
                for geom, meta in (
                    producers.python_set_geometry(mask, max_foreground=400_000),
                    producers.native_geometry(mask),
                ):
                    self.assertEqual([len(p["holes"]) for p in geom["polygons"]], [1, 0])
                    self.assertEqual(meta["hole_counts"], [1, 0])
                self.assertTrue(exp14.verify_native(mask, geom, meta)["ok"])
                wrong = {**meta, "hole_counts": [0, 1]}
                self.assertFalse(exp14.verify_native(mask, geom, wrong)["ok"])

    def test_native_metadata_is_checked_against_mask_and_geometry(self) -> None:
        mask = samples.solid_square(260)
        geom, meta = producers.native_geometry(mask)
        for key, value in (
            ("polygon_count", 2),
            ("foreground_pixels", 0),
            ("hierarchy_levels", 2),
            ("max_depth", 1),
            ("hole_counts", [2]),
        ):
            with self.subTest(key=key):
                self.assertFalse(exp14.verify_native(mask, geom, {**meta, key: value})["ok"])

    def test_exact_selector_rejects_wrong_hole_evidence(self) -> None:
        mask = samples.solid_square(16)
        geom, meta = producers.python_set_geometry(mask, max_foreground=200)
        with patch.object(
            producers, "python_set_geometry", return_value=(geom, {**meta, "hole_counts": [1]})
        ):
            result = exp14.select_geometry(mask, profile="exact")
        self.assertEqual(result["decision"], "REJECT")

    def test_nested_native_island_has_separate_owner(self) -> None:
        mask = samples.solid_square(1024)
        mask[180:840, 180:840] = 0
        mask[280:740, 280:740] = 255
        mask[400:600, 400:600] = 0
        geom, meta = producers.native_geometry(mask)
        self.assertEqual(meta["max_depth"], 3)
        self.assertEqual(meta["hole_counts"], [1, 1])
        checks = exp14.verify_native(mask, geom, meta)
        self.assertTrue(checks["ok"], checks["failures"])

    def test_local_diagonal_contact_with_global_connection_is_reported(self) -> None:
        mask = samples.solid_square(16)
        mask[6, 6] = mask[7, 7] = 0
        facts = exp14.mask_facts(mask)
        self.assertEqual(facts["components4"], facts["components8"])
        self.assertTrue(facts["diagonal_touching"])
        self.assertIn("DIAGONAL_TOUCH", exp14.select_geometry(mask)["warnings"])

    def test_equal_area_hole_shift_is_not_lost_between_samples(self) -> None:
        mask = samples.solid_square(260)
        mask[6, 6] = 0
        other = mask.copy()
        other[6, 6], other[6, 8] = 255, 0
        geom, meta = producers.python_set_geometry(other, max_foreground=200_000)
        checks = exp14.verify_pixel_edge(mask, geom)
        self.assertTrue(checks["area_matches"] and checks["bounds_match"])
        self.assertFalse(checks["ok"])
        self.assertEqual(checks["missed_foreground_centers"], 1)
        self.assertEqual(checks["spurious_background_centers"], 1)
        self.assertEqual(checks["foreground_checked"] + checks["background_checked"], mask.size)
        with patch.object(producers, "python_set_geometry", return_value=(geom, meta)):
            result = exp14.select_geometry(mask, profile="exact")
        self.assertEqual(result["decision"], "REJECT")
        self.assertNotIn("selected", result)

    def test_native_rejects_missing_hole_across_tile_boundary(self) -> None:
        _, np = mg._opencv()
        mask = np.zeros((270, 1041), dtype=np.uint8)
        mask[2:-2, 2:-2] = 255
        geom, meta = producers.native_geometry(mask)
        for y, x in [(255, 1023), (256, 1024)]:
            damaged = mask.copy()
            damaged[y, x] = 0
            checks = exp14.verify_native(damaged, geom, meta)
            self.assertTrue(checks["area_convention_ok"])
            self.assertEqual(checks["spurious_background_centers"], 1)
            self.assertFalse(checks["ok"])

    def test_native_odd_and_even_square_use_the_same_grid(self) -> None:
        for n in (260, 261, 512, 513):
            with self.subTest(size=n):
                mask = samples.solid_square(n)
                result = exp14.select_geometry(mask, profile="native-evidence")
                self.assertEqual(result["decision"], "NATIVE")
                checks = result["candidates"]["native"]["checks"]
                self.assertEqual(checks["bounds"], [2, 2, n - 3, n - 3])
                self.assertFalse(checks["coverage_sampled"])
                self.assertEqual(checks["foreground_checked"], (n - 4) ** 2)
                self.assertEqual(checks["background_checked"], n * n - (n - 4) ** 2)

    def test_native_preserves_real_hole_and_rejects_false_counts(self) -> None:
        mask = samples.solid_square(512)
        mask[180:240, 180:240] = 0
        geom, meta = producers.native_geometry(mask)
        self.assertTrue(exp14.verify_native(mask, geom, meta)["ok"])
        for key in ("hole_count", "contour_count", "exterior_count"):
            checks = exp14.verify_native(mask, geom, {**meta, key: meta[key] + 1})
            self.assertFalse(checks["ok"])
        with self.assertRaises(exp14.A014Error):
            exp14.verify_native(mask, geom, {**meta, "hole_count": True})

    def test_overlapping_polygons_and_open_rings_never_pass(self) -> None:
        mask = samples.solid_square(16)
        geom, _ = producers.python_set_geometry(mask, max_foreground=200)
        overlap = {**geom, "polygons": geom["polygons"] * 2}
        self.assertIn(
            "PIXEL_EDGE_INVALID_TOPOLOGY", exp14.verify_pixel_edge(mask, overlap)["failures"]
        )
        ring = geom["polygons"][0]["exterior"]
        ring.pop()
        with self.assertRaisesRegex(exp14.A014Error, "INVALID_CLOSED_RING"):
            exp14.verify_pixel_edge(mask, geom)

    def test_native_bounds_are_recomputed(self) -> None:
        mask = samples.solid_square(261)
        geom, meta = producers.native_geometry(mask)
        geom["bounds"][2] += 1
        checks = exp14.verify_native(mask, geom, meta)
        self.assertIn("NATIVE_BOUNDS_MISMATCH", checks["failures"])
        self.assertFalse(checks["ok"])

    def test_producers_reject_nonbinary_input_directly(self) -> None:
        mask = samples.solid_square(16)
        mask[3, 3] = 1
        with self.assertRaisesRegex(producers.ProducerError, "NON_BINARY_MASK"):
            producers.native_geometry(mask)
        with self.assertRaisesRegex(producers.ProducerError, "NON_BINARY_MASK"):
            producers.python_set_geometry(mask, max_foreground=200)

    def test_invalid_dimensions_and_policy_parameters(self) -> None:
        _, np = mg._opencv()
        for size in [(0, 4), (4, 0), (0, 0)]:
            with self.assertRaisesRegex(exp14.A014Error, "INVALID_MASK"):
                exp14.select_geometry(np.zeros(size, dtype=np.uint8))
        mask = samples.solid_square(16)
        for value in [True, -1, 1.5, float("inf")]:
            with self.assertRaisesRegex(exp14.A014Error, "INVALID_FOREGROUND_LIMIT"):
                exp14.select_geometry(mask, pixel_edge_foreground_limit=value)
        for value in [True, -1, 0.011, float("inf"), float("nan")]:
            with self.assertRaisesRegex(exp14.A014Error, "INVALID_NATIVE_AREA_TOLERANCE"):
                exp14.select_geometry(mask, native_area_tolerance=value)

    def test_exact_round_trip_for_all_three_by_three_masks(self) -> None:
        _, np = mg._opencv()
        # An independent grid oracle. A checkerboard 2x2 sub-block creates
        # a vertex with more than one incoming and outgoing edge.
        for bits in range(512):
            inner = ((bits >> np.arange(9)) & 1).reshape(3, 3)
            mask = np.pad(inner, 1).astype(np.uint8) * 255
            a, b, c, d = inner[:-1, :-1], inner[:-1, 1:], inner[1:, :-1], inner[1:, 1:]
            pinch = np.any((a == d) & (b == c) & (a != b))
            result = exp14.select_geometry(mask, profile="exact")
            expected = "REJECT" if not bits or pinch else "PIXEL_EDGE"
            self.assertEqual(result["decision"], expected, bits)
            if expected == "PIXEL_EDGE":
                checks = result["candidates"]["pixel_edge"]["checks"]
                self.assertEqual(checks["polygon_area"], bits.bit_count())
                self.assertEqual(checks["foreground_checked"] + checks["background_checked"], 25)


if __name__ == "__main__":
    unittest.main()
