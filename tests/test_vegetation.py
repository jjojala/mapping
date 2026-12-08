import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import laspy
import numpy as np
import rasterio
from pyproj import CRS
from rasterio.enums import ColorInterp
from rasterio.transform import from_origin, rowcol
from rasterio.warp import transform_geom


SCRIPT = Path(__file__).resolve().parents[1] / "utils" / "vegetation.py"


class VegetationIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.output = self.root / "field"
        self.output.mkdir()
        polygon = {
            "type": "Polygon",
            "coordinates": [[
                [500001.1, 6999999.1], [500009.9, 6999999.1],
                [500009.9, 7000004.9], [500001.1, 7000004.9],
                [500001.1, 6999999.1],
            ]],
        }
        geometry = transform_geom("EPSG:3067", "EPSG:4326", polygon)
        (self.root / "boundary.geojson").write_text(json.dumps(geometry), encoding="utf-8")
        self.centres = [
            (500002.5, 7000003.5), (500005.5, 7000003.5), (500008.5, 7000003.5),
            (500002.5, 7000000.5), (500005.5, 7000000.5), (500008.5, 7000000.5),
        ]
        dem = np.full((6, 9), 100, dtype=np.float32)
        dem[3:, 6:] = -9999
        with rasterio.open(self.root / "dem.tif", "w", driver="GTiff", width=9, height=6,
                           count=1, dtype="float32", crs="EPSG:3067",
                           transform=from_origin(500001, 7000005, 1, 1), nodata=-9999) as dst:
            dst.write(dem, 1)
        groups = [
            [(2, 100)] * 2 + [(3, 101)] * 3,
            [(2, 100)] * 5,
            [(2, 100)] * 5 + [(5, 110)] * 4,
            [(2, 100)] * 5 + [(6, 102)],
            [(2, 100)] * 2,
            [(2, 100)] * 5,
        ]
        points = [(x, y, cls, z) for (x, y), group in zip(self.centres, groups) for cls, z in group]
        header = laspy.LasHeader(point_format=3, version="1.2")
        header.add_crs(CRS.from_epsg(3067))
        cloud = laspy.LasData(header)
        cloud.x = [p[0] for p in points]
        cloud.y = [p[1] for p in points]
        cloud.classification = [p[2] for p in points]
        cloud.z = [p[3] for p in points]
        cloud.write(self.root / "input.laz")

    def run_tool(self, *extra, las=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--boundary", str(self.root / "boundary.geojson"),
             "--dem", str(self.root / "dem.tif"), "--output", str(self.output),
             *extra, *(str(path) for path in (las or [self.root / "input.laz"]))],
            capture_output=True, text=True,
        )

    def values_at_centres(self, name):
        with rasterio.open(self.output / name) as src:
            array = src.read()
            return np.array([array[:, *rowcol(src.transform, x, y)] for x, y in self.centres])

    def test_products_and_unknown_cells(self):
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        green = self.values_at_centres("vegetation_green.tif")
        opened = self.values_at_centres("vegetation_open.tif")
        ratios = self.values_at_centres("vegetation_ratio.tif")[:, 0]
        canopy = self.values_at_centres("canopy_ratio.tif")[:, 0]
        np.testing.assert_array_equal(green[0], [0, 115, 55, 220])
        np.testing.assert_array_equal(opened[1], [255, 225, 0, 180])
        self.assertEqual(opened[2, 3], 0)
        self.assertAlmostEqual(ratios[0], 0.6)
        self.assertAlmostEqual(canopy[2], 4 / 9)
        np.testing.assert_array_equal(ratios[3:], [-9999, -9999, -9999])
        with rasterio.open(self.output / "vegetation_green.tif") as src:
            self.assertEqual(src.crs.to_epsg(), 3067)
            self.assertEqual(src.colorinterp, (ColorInterp.red, ColorInterp.green,
                                                ColorInterp.blue, ColorInterp.alpha))
        with rasterio.open(self.output / "vegetation_counts.tif") as src:
            self.assertEqual(src.count, 6)
            self.assertEqual(src.descriptions[5], "building_or_water")

    def test_duplicate_input_and_existing_output_are_rejected(self):
        result = self.run_tool(str(self.root / "input.laz"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("duplicate", result.stderr)
        (self.output / "vegetation_green.tif").write_bytes(b"existing")
        result = self.run_tool()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.output / "vegetation_green.tif").read_bytes(), b"existing")

    def test_thresholds_do_not_turn_dense_vegetation_into_open_area(self):
        result = self.run_tool("--green-thresholds", "0.7", "0.8", "0.9")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.values_at_centres("vegetation_green.tif")[0, 3], 0)
        self.assertEqual(self.values_at_centres("vegetation_open.tif")[0, 3], 0)

    def test_multiple_point_clouds_use_same_grid(self):
        cloud = laspy.read(self.root / "input.laz")
        first, second = self.root / "first.laz", self.root / "second.laz"
        cloud[:10].write(first)
        cloud[10:].write(second)
        result = self.run_tool(las=[first, second])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertAlmostEqual(self.values_at_centres("vegetation_ratio.tif")[0, 0], 0.6)
        self.assertAlmostEqual(self.values_at_centres("canopy_ratio.tif")[2, 0], 4 / 9)

    def test_missing_crs_requires_explicit_assumption(self):
        cloud = laspy.read(self.root / "input.laz")
        unreferenced = laspy.LasData(laspy.LasHeader(point_format=3, version="1.2"))
        unreferenced.points = cloud.points
        path = self.root / "unreferenced.laz"
        unreferenced.write(path)
        result = self.run_tool(las=[path])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing CRS", result.stderr)
        result = self.run_tool("--assume-epsg3067", las=[path])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_compound_epsg3067_crs_is_accepted(self):
        cloud = laspy.read(self.root / "input.laz")
        header = laspy.LasHeader(point_format=3, version="1.2")
        header.add_crs(CRS.from_epsg(10774))
        compound = laspy.LasData(header)
        compound.points = cloud.points
        path = self.root / "compound.laz"
        compound.write(path)
        result = self.run_tool(las=[path])
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
