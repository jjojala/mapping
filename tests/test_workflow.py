import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import laspy
import numpy as np
import rasterio
from pyproj import CRS
from rasterio.warp import transform_geom


SCRIPT = Path(__file__).resolve().parents[1] / "utils" / "workflow.py"
spec = importlib.util.spec_from_file_location("workflow", SCRIPT)
workflow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(workflow)


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.data = Path(self.temporary.name) / "data"
        self.source = self.data / "source"
        for folder in ("rajaus", "lidar"):
            (self.source / folder).mkdir(parents=True)
        for extension in (".shp", ".shx", ".dbf", ".prj"):
            (self.source / "rajaus" / ("area" + extension)).write_text("boundary")
        (self.source / "lidar" / "input.laz").write_text("lidar")
        self.generated = []

    def generate(self, rule, data, stage, inputs, settings):
        self.generated.append(rule)
        files = [stage / Path(name).name for name in workflow.OUTPUTS[rule]]
        for path in files:
            path.write_text(f"{rule} {len(self.generated)}")
        return files

    def run_workflow(self, *args):
        argv = [str(SCRIPT), "--data", str(self.data), *args]
        with mock.patch.object(sys, "argv", argv), mock.patch.object(workflow, "generate", self.generate):
            with contextlib.redirect_stdout(io.StringIO()):
                workflow.main()

    def test_dependencies_incremental_and_parameters_persist(self):
        self.run_workflow("vegetation")
        self.assertEqual(self.generated, ["boundary", "merged", "ground", "dem", "vegetation"])
        self.generated.clear()
        settings = self.data / "tmp" / ".workflow" / "vegetation.settings.json"
        before = settings.stat().st_mtime_ns
        self.run_workflow("vegetation")
        self.assertEqual(self.generated, [])
        self.assertEqual(settings.stat().st_mtime_ns, before)
        self.run_workflow("vegetation", "--green-thresholds", "0.15", "0.35", "0.55")
        self.assertEqual(self.generated, ["vegetation"])
        self.generated.clear()
        self.run_workflow("vegetation")
        self.assertEqual(self.generated, [])
        self.assertEqual(json.loads(settings.read_text())["green_thresholds"], [0.15, 0.35, 0.55])
        self.run_workflow("vegetation", "--dem-resolution", "1")
        self.assertEqual(self.generated, ["dem", "vegetation"])

    def test_modified_input_rebuilds_dependents(self):
        self.run_workflow("vegetation")
        self.generated.clear()
        source = self.source / "lidar" / "input.laz"
        source.write_text("changed lidar")
        self.run_workflow("vegetation")
        self.assertEqual(self.generated, ["merged", "ground", "dem", "vegetation"])

    def test_unowned_and_edited_outputs_are_never_overwritten(self):
        output = self.data / "output" / "rajaus.gpkg"
        output.parent.mkdir(parents=True)
        output.write_text("manual")
        with self.assertRaisesRegex(ValueError, "unowned or modified"):
            self.run_workflow("boundary")
        self.assertEqual(output.read_text(), "manual")
        output.unlink()
        self.run_workflow("boundary")
        output.write_text("edited by user")
        with self.assertRaisesRegex(ValueError, "unowned or modified"):
            self.run_workflow("boundary")
        self.assertEqual(output.read_text(), "edited by user")

    def test_equal_size_edit_with_preserved_timestamp_is_detected(self):
        self.run_workflow("boundary")
        output = self.data / "output" / "rajaus.gpkg"
        original = output.stat()
        output.write_bytes(b"x" * original.st_size)
        os.utime(output, ns=(original.st_atime_ns, original.st_mtime_ns))
        with self.assertRaisesRegex(ValueError, "unowned or modified"):
            self.run_workflow("boundary")

    def test_failed_generation_does_not_replace_previous_output(self):
        self.run_workflow("boundary")
        output = self.data / "output" / "rajaus.gpkg"
        original = output.read_text()
        (self.source / "rajaus" / "area.shp").write_text("new input")
        def fail(*args):
            raise RuntimeError("failed")
        self.generate = fail
        with self.assertRaisesRegex(RuntimeError, "failed"):
            self.run_workflow("boundary")
        self.assertEqual(output.read_text(), original)
        self.generate = lambda rule, data, stage, inputs, settings: [
            self.write_stage(stage / "rajaus.gpkg")
        ]
        self.run_workflow("boundary")
        self.assertEqual(output.read_text(), "retry")

    @staticmethod
    def write_stage(path):
        path.write_text("retry")
        return path

    def test_missing_and_ambiguous_sources_fail(self):
        (self.source / "rajaus" / "area.prj").unlink()
        with self.assertRaisesRegex(ValueError, "missing or ambiguous"):
            self.run_workflow("boundary")
        (self.source / "lidar" / "input.laz").unlink()
        with self.assertRaisesRegex(ValueError, "at least one"):
            self.run_workflow("merged")

    def test_pending_output_can_be_recovered_after_interrupted_commit(self):
        self.run_workflow("boundary")
        state_path = self.data / "tmp" / ".workflow" / "boundary.json"
        state = json.loads(state_path.read_text())
        output = self.data / "output" / "rajaus.gpkg"
        (self.source / "rajaus" / "area.shp").write_text("new input")
        staged = self.data / "tmp" / "staged.gpkg"
        staged.write_text("interrupted")
        state["pending"] = {str(output.relative_to(self.data)): workflow.output_info(staged)}
        workflow.write_json(state_path, state)
        os.replace(staged, output)
        self.generated.clear()
        self.run_workflow("boundary")
        self.assertEqual(self.generated, ["boundary"])
        self.assertNotIn("pending", json.loads(state_path.read_text()))

    def test_existing_lock_prevents_concurrent_run(self):
        state = self.data / "tmp" / ".workflow"
        state.mkdir(parents=True)
        lock = state / "lock"
        lock.write_text("other process")
        with self.assertRaisesRegex(RuntimeError, "workflow lock exists"):
            self.run_workflow("boundary")
        self.assertEqual(lock.read_text(), "other process")

    def test_changed_input_during_generation_is_not_committed(self):
        def mutate(rule, data, stage, inputs, settings):
            result = WorkflowTest.generate(self, rule, data, stage, inputs, settings)
            inputs[0].write_text("changed during processing")
            return result
        self.generate = mutate
        with self.assertRaisesRegex(RuntimeError, "inputs changed during generation"):
            self.run_workflow("boundary")
        self.assertFalse((self.data / "output" / "rajaus.gpkg").exists())


class WorkflowGeospatialTest(unittest.TestCase):
    def test_dem_and_vegetation_run_incrementally_with_real_tools(self):
        import subprocess

        with tempfile.TemporaryDirectory() as name:
            data = Path(name) / "data"
            boundary_dir = data / "source" / "rajaus"
            lidar_dir = data / "source" / "lidar"
            boundary_dir.mkdir(parents=True)
            lidar_dir.mkdir(parents=True)
            geometry = {"type": "Polygon", "coordinates": [[
                [500000, 7000000], [500012, 7000000], [500012, 7000012],
                [500000, 7000012], [500000, 7000000],
            ]]}
            geometry = transform_geom("EPSG:3067", "EPSG:4326", geometry)
            geojson = Path(name) / "boundary.geojson"
            geojson.write_text(json.dumps({"type": "FeatureCollection", "features": [
                {"type": "Feature", "properties": {}, "geometry": geometry}
            ]}))
            subprocess.run(["ogr2ogr", "-f", "ESRI Shapefile", str(boundary_dir / "area.shp"),
                            str(geojson)], check=True, capture_output=True)
            grid_x, grid_y = np.meshgrid(np.arange(500000.5, 500012, 1),
                                         np.arange(7000000.5, 7000012, 1))
            x, y = grid_x.ravel(), grid_y.ravel()
            header = laspy.LasHeader(point_format=3, version="1.2")
            header.add_crs(CRS.from_epsg(3067))
            cloud = laspy.LasData(header)
            cloud.x = np.tile(x, 2)
            cloud.y = np.tile(y, 2)
            elevation = 100.0 + (x - 500000) * 0.3
            cloud.z = np.concatenate((elevation, elevation + 1.0))
            cloud.classification = np.concatenate((np.full(len(x), 2), np.full(len(x), 3)))
            cloud.write(lidar_dir / "input.laz")

            def run(*options):
                result = subprocess.run([sys.executable, str(SCRIPT), "--data", str(data),
                                         "vegetation", *options], text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout

            first = run()
            self.assertIn("dem: done", first)
            dem = data / "tmp" / "dem.tif"
            with rasterio.open(dem) as image:
                self.assertGreater(image.width, 0)
            with rasterio.open(data / "output" / "vegetation_green.tif") as image:
                self.assertGreater(image.read(4).max(), 0)
            old_dem = dem.stat().st_mtime_ns
            second = run()
            self.assertIn("dem: up to date", second)
            self.assertIn("vegetation: up to date", second)
            third = run("--green-thresholds", "0.15", "0.35", "0.55")
            self.assertIn("dem: up to date", third)
            self.assertIn("vegetation: done", third)
            self.assertEqual(dem.stat().st_mtime_ns, old_dem)
            self.assertIn("vegetation: up to date", run())

            from osgeo import gdal, ogr, osr

            source = data / "source"
            for folder in ("orto", "vaaravari", "mapant", "osm", "maastotietokanta", "kiinteistot"):
                (source / folder).mkdir()
            raster = gdal.GetDriverByName("GTiff").Create(str(Path(name) / "source.tif"),
                                                          64, 64, 3, gdal.GDT_Byte)
            raster.SetGeoTransform((500000, 0.1875, 0, 7000012, 0, -0.1875))
            srs = osr.SpatialReference()
            srs.ImportFromEPSG(3067)
            raster.SetProjection(srs.ExportToWkt())
            for band in range(1, 4):
                raster.GetRasterBand(band).Fill(80 + band * 20)
            raster.FlushCache()
            driver = gdal.GetDriverByName("JP2OpenJPEG")
            for folder in ("orto", "vaaravari"):
                image = driver.CreateCopy(str(source / folder / "image.jp2"), raster)
                self.assertIsNotNone(image)
                image = None
            image = gdal.Translate(str(source / "mapant" / "MapAnt.png"), raster, format="PNG",
                                   creationOptions=["WORLDFILE=YES"])
            self.assertIsNotNone(image)
            image = None
            raster = None

            for folder, layer_names in (("maastotietokanta", ("roads",)),
                                        ("kiinteistot", ("a_kiinteistoraja", "b_kiinteistoraja"))):
                db = ogr.GetDriverByName("GPKG").CreateDataSource(str(source / folder / "data.gpkg"))
                for layer_name in layer_names:
                    layer = db.CreateLayer(layer_name, srs, ogr.wkbLineString)
                    for field in ("ID", "LAJI", "LAHDEAINEI", "INTERPOLOI"):
                        layer.CreateField(ogr.FieldDefn(field, ogr.OFTString))
                    feature = ogr.Feature(layer.GetLayerDefn())
                    feature.SetField("ID", "1")
                    line = ogr.Geometry(ogr.wkbLineString)
                    line.AddPoint_2D(500001, 7000001)
                    line.AddPoint_2D(500010, 7000010)
                    feature.SetGeometry(line)
                    layer.CreateFeature(feature)
                feature, layer, db = None, None, None
            from rasterio.warp import transform
            lon, lat = transform("EPSG:3067", "EPSG:4326", [500001, 500010], [7000001, 7000010])
            (source / "osm" / "map.osm").write_text(
                f'<osm version="0.6"><node id="1" lat="{lat[0]}" lon="{lon[0]}"/>'
                f'<node id="2" lat="{lat[1]}" lon="{lon[1]}"/>'
                '<way id="3"><nd ref="1"/><nd ref="2"/><tag k="highway" v="path"/></way></osm>'
            )
            targets = ["contours", "contours_dense", "hillshade", "tri", "mapant",
                       "orto", "vaaravari", "osm", "maastotietokanta", "kiinteistot"]
            result = subprocess.run([sys.executable, str(SCRIPT), "--data", str(data), *targets],
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for target in targets:
                for output in workflow.OUTPUTS[target]:
                    self.assertTrue((data / output).is_file(), output)
            properties = ogr.Open(str(data / "output" / "Kiinteistorajat.gpkg"))
            self.assertEqual(properties.GetLayerByName("kiinteistorajat").GetFeatureCount(), 1)
            properties = None
            again = subprocess.run([sys.executable, str(SCRIPT), "--data", str(data), *targets],
                                   text=True, capture_output=True)
            self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
            for target in targets:
                self.assertIn(target + ": up to date", again.stdout)


if __name__ == "__main__":
    unittest.main()
