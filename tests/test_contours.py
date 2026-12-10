import sys
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from osgeo import gdal, ogr, osr
import numpy as np
from shapely.geometry import LineString

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "utils"))
import contours
import mapping_tasks


class ContourTest(unittest.TestCase):
    def test_classification_with_offset_and_negative_elevations(self):
        classify = contours.classify_contour
        self.assertEqual(classify(1.2, 5, 1.2), "INDEX")
        self.assertEqual(classify(-23.8, 5, 1.2), "INDEX")
        self.assertEqual(classify(-3.8, 5, 1.2), "CONTOUR")
        self.assertEqual(classify(3.70000000001, 5, 1.2), "FORMLINE")
        self.assertEqual(classify(1.7, 5, 1.2), "UTIL")
        self.assertEqual(classify(1.25, 2.5), "UTIL")

    def test_source_interval_includes_half_levels(self):
        self.assertEqual(mapping_tasks.contour_source_interval(1, 5), 0.5)
        self.assertEqual(mapping_tasks.contour_source_interval(0.5, 5), 0.5)
        with self.assertRaises(ValueError):
            mapping_tasks.contour_source_interval(1, 5.00001)

    def test_merge_and_cubic_segments(self):
        lines = [LineString([(0, 0), (1, 0)]), LineString([(2, 1), (1, 0)]),
                 LineString([(4, 0), (5, 0)])]
        result = list(contours.merged_lines(lines, 0))
        self.assertEqual(len(result), 2)
        line = next(line for line in result if len(line.coords) == 3)
        segments = contours.bezier_points(line)
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0][3], segments[1][0])
        self.assertNotEqual(segments[0][1], segments[0][0])
        ring = LineString([(0, 0), (1, 0), (1, 1), (0, 0)])
        self.assertTrue(list(contours.merged_lines([ring], 10))[0].is_ring)

    @staticmethod
    def sampled_curve(segments):
        t = np.linspace(0, 1, 101)
        basis = np.array([(1 - t) ** 3, 3 * t * (1 - t) ** 2,
                          3 * t ** 2 * (1 - t), t ** 3]).T
        return LineString(np.concatenate([basis @ segment for segment in segments]))

    def test_bezier_simplification_reduces_segments_with_bounded_error(self):
        line = LineString([(x, 0.02 * x * x) for x in range(21)])
        original = contours.bezier_points(line)
        simplified = contours.simplify_beziers(original, 0.2)
        self.assertLess(len(simplified), len(original))
        np.testing.assert_array_equal(simplified[0][0], original[0][0])
        np.testing.assert_array_equal(simplified[-1][-1], original[-1][-1])
        distance = self.sampled_curve(original).hausdorff_distance(self.sampled_curve(simplified))
        self.assertLessEqual(distance, 0.2)
        np.testing.assert_array_equal(contours.simplify_beziers(original, 0), original)
        for tolerance in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                contours.simplify_beziers(original, tolerance)

    def test_bezier_closed_seam_and_tangents_are_preserved(self):
        angles = np.linspace(0, 2 * np.pi, 25)
        points = [(10 * np.cos(t), 10 * np.sin(t)) for t in angles[:-1]]
        line = LineString([*points, points[0]])
        original = contours.bezier_points(line)
        simplified = contours.simplify_beziers(original, 0.3)
        self.assertGreaterEqual(len(simplified), 3)
        self.assertLess(len(simplified), len(original))
        np.testing.assert_array_equal(simplified[0][0], simplified[-1][-1])
        for left, right in zip(simplified, simplified[1:]):
            np.testing.assert_array_equal(left[-1], right[0])
            outgoing, incoming = left[-1] - left[-2], right[1] - right[0]
            np.testing.assert_allclose(outgoing / np.linalg.norm(outgoing),
                                       incoming / np.linalg.norm(incoming), atol=1e-10)
        self.assertLessEqual(self.sampled_curve(original).hausdorff_distance(
            self.sampled_curve(simplified)), 0.3)

    def test_bezier_section_matches_original_parameterization(self):
        cubic = np.array([(0, 0), (1, 3), (4, -2), (6, 0)], dtype=float)
        section = contours.bezier_section(cubic, 0.2, 0.7)
        for t in np.linspace(0, 1, 21):
            u = 0.2 + t * 0.5
            basis = lambda v: np.array([(1-v)**3, 3*v*(1-v)**2, 3*v*v*(1-v), v**3])
            np.testing.assert_allclose(basis(t) @ section, basis(u) @ cubic, atol=1e-12)

    def test_bezier_fit_respects_small_tolerance_at_sharp_turns(self):
        line = LineString([(0, 0), (3, 0), (3, 4), (6, 4), (6, -2), (9, -2)])
        original = contours.bezier_points(line)
        fitted = contours.simplify_beziers(original, 1e-6)
        self.assertEqual(len(fitted), len(original))
        pair = [original[0]]
        np.testing.assert_array_equal(contours.simplify_beziers(pair, 1), pair)

    def test_bezier_settings_validate_and_dense_contours_stay_unchanged(self):
        settings = mapping_tasks.Contours.settings({}, {}, {"bezier_simplify": 0.12})
        self.assertEqual(settings["bezier_simplify"], 0.12)
        self.assertEqual(mapping_tasks.DenseContours.settings({}, {}, {}), {"interval": 0.5})
        for value in (-1, float("nan"), float("inf")):
            with self.assertRaisesRegex(ValueError, "bezier simplify"):
                mapping_tasks.Contours.settings({"bezier_simplify": value}, {}, {})

    def test_mapper_curve_tolerance_scales_with_map_scale(self):
        line = LineString([(x, 0.02 * x * x) for x in range(21)])
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(3067)
        ns = {"m": "http://openorienteering.org/apps/mapper/xml/v2"}
        with tempfile.TemporaryDirectory() as folder:
            counts = []
            for i, (scale, tolerance) in enumerate(((10000, 0), (10000, 0.08), (20000, 0.04))):
                path = Path(folder) / f"scale_{i}.omap"
                contours.write_mapper(path, [(100, "INDEX", line)], srs, scale, tolerance)
                root = ET.parse(path).getroot()
                counts.append(int(root.find(".//m:coords", ns).get("count")))
            self.assertLess(counts[1], counts[0])
            self.assertEqual(counts[1], counts[2])

    def test_geopackage_and_mapper_outputs(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            source = folder / "source.gpkg"
            db = ogr.GetDriverByName("GPKG").CreateDataSource(str(source))
            srs = osr.SpatialReference()
            srs.ImportFromEPSG(3067)
            layer = db.CreateLayer("contours", srs, ogr.wkbLineString)
            layer.CreateField(ogr.FieldDefn("elev", ogr.OFTReal))
            for elevation, coords in ((1.2, [(500000, 7000000), (500001, 7000001)]),
                                      (1.2, [(500001, 7000001), (500002, 7000000)]),
                                      (1.7, [(500000, 7000002), (500002, 7000002)]),
                                      (3.7, [(500000, 7000002), (500002, 7000002)]),
                                      (6.2, [(500000, 7000002), (500002, 7000002)])):
                feature = ogr.Feature(layer.GetLayerDefn())
                feature.SetField("elev", elevation)
                geom = ogr.Geometry(ogr.wkbLineString)
                for x, y in coords:
                    geom.AddPoint_2D(x, y)
                feature.SetGeometry(geom)
                self.assertEqual(layer.CreateFeature(feature), 0)
            feature, layer, db = None, None, None
            gpkg, omap = folder / "result.gpkg", folder / "result.omap"
            contours.process(source, gpkg, omap, {"map_interval": 5, "index_elevation": 1.2,
                                                  "simplify": 0, "map_scale": 10000,
                                                  "bezier_simplify": 0})
            db = ogr.Open(str(gpkg))
            layer = db.GetLayer(0)
            self.assertEqual(layer.GetFeatureCount(), 4)
            self.assertEqual(layer.GetSpatialRef().GetAuthorityCode(None), "3067")
            self.assertEqual({f.GetField("CLASS") for f in layer}, {"INDEX", "UTIL", "FORMLINE", "CONTOUR"})
            ns = {"m": "http://openorienteering.org/apps/mapper/xml/v2"}
            root = ET.parse(omap).getroot()
            projected = root.find(".//m:projected_crs", ns)
            self.assertEqual(projected.get("id"), "EPSG")
            self.assertEqual(projected.find("m:parameter", ns).text, "3067")
            self.assertEqual(root.find("m:georeferencing", ns).get("scale"), "10000")
            reference = projected.find("m:ref_point", ns)
            self.assertAlmostEqual(float(reference.get("x")), 500001)
            self.assertAlmostEqual(float(reference.get("y")), 7000001)
            objects = root.findall(".//m:objects/m:object", ns)
            self.assertEqual(len(objects), 4)
            attributes = [{tag.get("k"): tag.text for tag in obj.findall("m:tags/m:t", ns)}
                          for obj in objects]
            self.assertEqual(attributes, [{"CLASS": category, "ELEVATION": str(elevation)} for
                                         elevation, category in ((1.2, "INDEX"), (1.7, "UTIL"),
                                                                  (3.7, "FORMLINE"), (6.2, "CONTOUR"))])
            coordinates = objects[0].find("m:coords", ns)
            self.assertEqual(int(coordinates.get("count")), 7)
            self.assertIn(" 1;", coordinates.text)
            for entry in coordinates.text.split(";")[:-1]:
                values = entry.split()
                self.assertGreaterEqual(500001 + int(values[0]) / 100, 500000)
                self.assertLessEqual(500001 + int(values[0]) / 100, 500002)

    def test_mapper_uses_horizontal_crs_without_vertical_grid(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "horizontal.omap"
            srs = osr.SpatialReference()
            srs.ImportFromEPSG(10774)
            line = LineString([(319895, 6817119), (319897, 6817121)])
            contours.write_mapper(path, [(100, "INDEX", line)], srs, 10000)
            ns = {"m": "http://openorienteering.org/apps/mapper/xml/v2"}
            root = ET.parse(path).getroot()
            projected = root.find(".//m:projected_crs", ns)
            self.assertEqual(projected.get("id"), "EPSG")
            self.assertEqual(projected.find("m:parameter", ns).text, "3067")
            spec = projected.find("m:spec", ns).text
            self.assertNotIn("geoidgrids", spec)
            self.assertNotIn("vunits", spec)
            geographic = root.find(".//m:geographic_crs/m:ref_point_deg", ns)
            self.assertAlmostEqual(float(geographic.get("lat")), 61.445887, places=5)
            self.assertAlmostEqual(float(geographic.get("lon")), 23.621525, places=5)
            self.assertIsNotNone(root.find(".//m:coords", ns))

    def test_gdal_generates_levels_aligned_to_index(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            raster = folder / "dem.tif"
            db_path = folder / "raw.gpkg"
            dataset = gdal.GetDriverByName("GTiff").Create(str(raster), 10, 10, 1, gdal.GDT_Float32)
            dataset.SetGeoTransform((500000, 1, 0, 7000010, 0, -1))
            srs = osr.SpatialReference()
            srs.ImportFromEPSG(3067)
            dataset.SetProjection(srs.ExportToWkt())
            dataset.GetRasterBand(1).WriteArray(np.tile(np.arange(10, dtype="float32"), (10, 1)))
            dataset = None
            subprocess.run(["gdal_contour", "-i", "0.5", "-off", "1.2", "-a", "elev",
                            str(raster), str(db_path)], check=True, capture_output=True)
            db = ogr.Open(str(db_path))
            elevations = [f.GetField("elev") for f in db.GetLayer(0)]
            self.assertTrue(any(abs(z - 1.2) < 1e-5 for z in elevations))
            self.assertTrue(any(contours.classify_contour(z, 5, 1.2) == "FORMLINE" for z in elevations))


if __name__ == "__main__":
    unittest.main()
