import sys
import tempfile
import unittest
from pathlib import Path

import json
import laspy
import numpy as np
import rasterio
from pyproj import CRS
from rasterio.enums import ColorInterp
from rasterio.transform import from_origin
from rasterio.warp import transform_geom

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "utils"))
import experimental


class ExperimentalTest(unittest.TestCase):
    def test_tpi_color_alpha_and_outside_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            transform = from_origin(500000, 7000001, 1, 1)
            values = np.array([[-0.5, 0.05, 0.5, 0.5]], dtype=np.float32)
            experimental.vegetation.write_raster(root / "tpi.tif", values, transform, -9999)
            geom = transform_geom("EPSG:3067", "EPSG:4326", {
                "type": "Polygon", "coordinates": [[[500000, 7000000], [500003, 7000000],
                                                       [500003, 7000001], [500000, 7000001],
                                                       [500000, 7000000]]]})
            (root / "boundary.json").write_text(json.dumps(geom))
            experimental.render_tpi(root / "tpi.tif", root / "boundary.json", root / "image.tif")
            with rasterio.open(root / "image.tif") as src:
                np.testing.assert_array_equal(src.read(4)[0], [220, 0, 220, 0])
                np.testing.assert_array_equal(src.read()[:3, 0, 0], [20, 80, 240])
                np.testing.assert_array_equal(src.read()[:3, 0, 2], [230, 45, 20])
                self.assertEqual(src.colorinterp[3], ColorInterp.alpha)

    def test_flow_routes_flat_depression_to_outlet_without_cycles(self):
        dem = np.array([[5, 5, 0, 5, 5], [5, 3, 3, 3, 5], [5, 3, 1, 3, 5],
                        [5, 3, 3, 3, 5], [5, 5, 5, 5, 5]], dtype=np.float32)
        valid = np.ones(dem.shape, dtype=bool)
        accum = experimental.accumulate_flow(dem, valid)
        self.assertEqual(accum[0, 2], 10)
        edge = np.ones(dem.shape, bool)
        edge[1:-1, 1:-1] = False
        self.assertEqual(int(accum[edge].sum()), 25)
        self.assertGreater(accum[2, 2], 1)

    def test_ground_density_thresholds_and_alpha_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            counts = np.zeros((6, 1, 4), dtype=np.uint32)
            counts[4, 0] = [1, 2, 4, 8]
            transform = from_origin(500000, 7000002, 2, 2)
            experimental.vegetation.write_raster(root / "counts.tif", counts, transform)
            geom = transform_geom("EPSG:3067", "EPSG:4326", {
                "type": "Polygon", "coordinates": [[[500000, 7000000], [500008, 7000000],
                                                       [500008, 7000002], [500000, 7000002],
                                                       [500000, 7000000]]]})
            (root / "boundary.json").write_text(json.dumps(geom))
            experimental.ground_density(root / "counts.tif", root / "boundary.json",
                                        root / "image.tif", root / "numeric.tif")
            with rasterio.open(root / "image.tif") as src:
                np.testing.assert_array_equal(src.read(4)[0], [210, 150, 70, 0])
                self.assertEqual(src.colorinterp[3], ColorInterp.alpha)
            with rasterio.open(root / "numeric.tif") as src:
                np.testing.assert_allclose(src.read(1)[0], [0.25, 0.5, 1, 2])

    def test_point_products_apply_height_intensity_and_water_masks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            transform = from_origin(500000, 7000002, 2, 2)
            geom = transform_geom("EPSG:3067", "EPSG:4326", {
                "type": "Polygon", "coordinates": [[[500000, 7000000], [500008, 7000000],
                                                       [500008, 7000002], [500000, 7000002],
                                                       [500000, 7000000]]]})
            (root / "boundary.json").write_text(json.dumps(geom))
            counts = np.zeros((6, 1, 4), dtype=np.uint32)
            counts[5, 0, 3] = 1
            experimental.vegetation.write_raster(root / "counts.tif", counts, transform)
            experimental.vegetation.write_raster(root / "dem.tif",
                                                 np.full((1, 4), 100, np.float32), transform, -9999)
            header = laspy.LasHeader(point_format=3, version="1.2")
            header.add_crs(CRS.from_epsg(3067))
            cloud = laspy.LasData(header)
            cloud.x = np.repeat([500001, 500003, 500005, 500007], 4)
            cloud.y = np.full(16, 7000001)
            cloud.z = np.tile([100, 100, 100, 101], 4)
            cloud.classification = np.tile([2, 2, 2, 3], 4)
            cloud.intensity = np.repeat([10, 20, 30, 40], 4)
            cloud.write(root / "cloud.laz")
            for mode in ("vegetation_height", "ground_intensity"):
                experimental.point_product(mode, root / "counts.tif", root / "boundary.json",
                                           root / "dem.tif", root / "cloud.laz",
                                           root / (mode + ".tif"), root / (mode + "_numeric.tif"))
            with rasterio.open(root / "vegetation_height.tif") as src:
                np.testing.assert_array_equal(src.read(4)[0], [160, 160, 160, 0])
            with rasterio.open(root / "vegetation_height_numeric.tif") as src:
                np.testing.assert_allclose(src.read(1)[0], [1, 1, 1, -9999])
            with rasterio.open(root / "ground_intensity_numeric.tif") as src:
                np.testing.assert_allclose(src.read(1)[0], [10, 20, 30, 40])


if __name__ == "__main__":
    unittest.main()
