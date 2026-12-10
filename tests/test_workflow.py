import contextlib
import argparse
import importlib.util
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import laspy
import numpy as np
import rasterio
from pyproj import CRS
from rasterio.warp import transform_geom


SCRIPT = Path(__file__).resolve().parents[1] / "utils" / "workflow.py"
sys.path.insert(0, str(SCRIPT.parent))
spec = importlib.util.spec_from_file_location("workflow", SCRIPT)
workflow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(workflow)
import source_catalog


class PropertySelectionTest(unittest.TestCase):
    def test_modern_boundary_layer_preserves_native_schema(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "properties.gpkg"
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE gpkg_contents (table_name TEXT, data_type TEXT)")
                db.executemany("INSERT INTO gpkg_contents VALUES (?, 'features')",
                               [("RajamerkinSijaintitiedot",), ("KiinteistorajanSijaintitiedot",),
                                ("PalstanSijaintitiedot",)])
            self.assertEqual(workflow.mapping_tasks.property_selection(path),
                             ("KiinteistorajanSijaintitiedot", None))
            with sqlite3.connect(path) as db:
                db.execute("INSERT INTO gpkg_contents VALUES ('a_kiinteistoraja', 'features')")
            with self.assertRaisesRegex(ValueError, "ambiguous boundary layers"):
                workflow.mapping_tasks.property_selection(path)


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
        def fake_probe(path):
            if path.name == "area.shp":
                files = [path.with_suffix(ext) for ext in (".shp", ".shx", ".dbf", ".prj")]
                if not all(p.exists() for p in files):
                    raise ValueError("missing or ambiguous shapefile sidecar")
                return "vector", files, ["area"], "ESRI Shapefile"
            if path.name == "input.laz":
                return "lidar", [path], [], "LAS"
            return None
        probe_patch = mock.patch.object(source_catalog, "probe", side_effect=fake_probe)
        input_patch = mock.patch("builtins.input", return_value="")
        probe_patch.start()
        input_patch.start()
        self.addCleanup(probe_patch.stop)
        self.addCleanup(input_patch.stop)

    def generate(self, rule, data, stage, inputs, settings):
        self.generated.append(rule)
        files = [stage / Path(name).name for name in workflow.RULES[rule].outputs]
        for path in files:
            path.write_text(f"{rule} {len(self.generated)}")
        return files

    def run_workflow(self, *args):
        argv = [str(SCRIPT), "--data", str(self.data), *args]
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(sys, "argv", argv))
            for name, rule in workflow.RULES.items():
                if rule.operation.always_run:
                    continue
                stack.enter_context(mock.patch.object(
                    rule.operation, "run",
                    side_effect=lambda ctx, name=name: self.generate(
                        name, ctx.common.data, ctx.stage, ctx.inputs, ctx.settings)))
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
        self.run_workflow("dem", "--resolution", "1", "vegetation")
        self.assertEqual(self.generated, ["dem", "vegetation"])

    def test_multiple_target_options_are_scoped_and_dependencies_use_saved_settings(self):
        self.run_workflow("dem", "--resolution", "1", "--radius", "2",
                          "vegetation", "--cell-size", "4", "--open-green-max", "0.2")
        state = self.data / "tmp" / ".workflow"
        dem = json.loads((state / "dem.settings.json").read_text())
        vegetation = json.loads((state / "vegetation.settings.json").read_text())
        self.assertEqual(dem, {"resolution": 1.0, "radius": 2.0, "window": 1})
        self.assertEqual(vegetation["cell_size"], 4)
        self.assertEqual(vegetation["open_green_max"], 0.2)
        self.generated.clear()
        self.run_workflow("vegetation")
        self.assertEqual(self.generated, [])
        self.run_workflow("dem", "--radius", "1", "vegetation")
        self.assertEqual(self.generated, ["dem", "vegetation"])
        self.assertEqual(json.loads((state / "vegetation.settings.json").read_text()), vegetation)

    def test_legacy_flat_and_target_settings_migrate(self):
        state = self.data / "tmp" / ".workflow"
        state.mkdir(parents=True)
        workflow.write_json(state / "settings.json", {
            "dem_resolution": 1.0, "dem_radius": 4.0, "dem_window": 2,
            "dense_resolution": 0.3, "dense_radius": 0.8, "dense_window": 0,
            "contour_interval": 1.0, "cell_size": 6.0,
        })
        workflow.write_json(state / "dem.settings.json",
                            {"dem_resolution": 0.5, "dem_radius": 2.0, "dem_window": 3})
        self.run_workflow("dem", "dem_dense", "contours", "contours_dense", "vegetation")
        self.assertEqual(json.loads((state / "dem.settings.json").read_text()),
                         {"resolution": 0.5, "radius": 2.0, "window": 3})
        self.assertEqual(json.loads((state / "dem_dense.settings.json").read_text()),
                         {"resolution": 0.3, "radius": 0.8, "window": 0})
        self.assertEqual(json.loads((state / "contours.settings.json").read_text())["interval"], 1.0)
        self.assertEqual(json.loads((state / "contours_dense.settings.json").read_text())["interval"], 1.0)
        self.assertEqual(json.loads((state / "vegetation.settings.json").read_text())["cell_size"], 6.0)
        self.generated.clear()
        self.run_workflow("contours", "--interval", "0.25", "contours_dense")
        self.assertEqual(self.generated, ["contours"])
        self.assertEqual(json.loads((state / "contours_dense.settings.json").read_text())["interval"], 1.0)

    def test_invalid_or_misplaced_options_fail_before_generation(self):
        for args in (("vegetation", "--resolution", "1"),
                     ("dem", "--resolution", "-1"),
                     ("dem", "--radius", "1", "dem"),
                     ("dem", "--resolution", "vegetation"),
                     ("--resolution", "1", "dem")):
            with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    self.run_workflow(*args)
            self.assertEqual(self.generated, [])
        self.assertFalse((self.data / "tmp").exists())

    def test_target_help_displays_only_its_options(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(SystemExit) as result:
                workflow.parse_args(["dem", "--help"])
        self.assertEqual(result.exception.code, 0)
        self.assertIn("--resolution", output.getvalue())
        self.assertNotIn("--green-thresholds", output.getvalue())

    def test_contours_use_separate_dem_and_settings(self):
        self.run_workflow("contours", "--index-elevation", "102.5", "--contour-interval", "5")
        self.assertEqual(self.generated, ["boundary", "merged", "ground", "dem_contours", "contours"])
        self.generated.clear()
        self.run_workflow("dem", "--resolution", "2", "contours")
        self.assertEqual(self.generated, ["dem"])
        settings = json.loads((self.data / "tmp" / ".workflow" / "contours.settings.json").read_text())
        self.assertEqual(settings["index_elevation"], 102.5)
        self.assertEqual(settings["bezier_simplify"], 0.08)
        self.generated.clear()
        self.run_workflow("contours", "--bezier-simplify", "0.12")
        self.assertEqual(self.generated, ["contours"])
        self.generated.clear()
        self.run_workflow("contours")
        self.assertEqual(self.generated, [])
        self.assertEqual(json.loads((self.data / "tmp" / ".workflow" /
                                    "contours.settings.json").read_text())["bezier_simplify"], 0.12)

    def test_invalid_settings_do_not_update_any_settings_or_outputs(self):
        self.run_workflow("dem", "vegetation")
        state = self.data / "tmp" / ".workflow"
        old = (state / "dem.settings.json").read_text()
        self.generated.clear()
        with self.assertRaisesRegex(ValueError, "heights must"):
            self.run_workflow("dem", "--radius", "2", "vegetation", "--lower", "3", "--upper", "2")
        self.assertEqual(self.generated, [])
        self.assertEqual((state / "dem.settings.json").read_text(), old)

    def test_common_parameters_and_reporting_available_to_operations(self):
        rule = workflow.RULES["boundary"]
        argv = [str(SCRIPT), "--data", str(self.data), "boundary"]
        def run(ctx):
            self.assertEqual(ctx.common.data, self.data)
            ctx.report("operation progress")
            return self.generate("boundary", ctx.common.data, ctx.stage, ctx.inputs, ctx.settings)
        with mock.patch.object(sys, "argv", argv), mock.patch.object(rule.operation, "run", side_effect=run):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                workflow.main()
        self.assertIn("boundary: operation progress", output.getvalue())

    def test_common_setting_changes_invalidate_operation(self):
        state = self.data / "tmp" / ".workflow"
        state.mkdir(parents=True)
        (self.data / "output").mkdir()
        common = argparse.Namespace(data=self.data, example="first")
        operation = workflow.RULES["boundary"].operation
        def run(ctx):
            return self.generate("boundary", ctx.common.data, ctx.stage, ctx.inputs, ctx.settings)
        with mock.patch.object(operation, "run", side_effect=run), contextlib.redirect_stdout(io.StringIO()):
            workflow.execute(common, {"boundary": {}}, state)
            self.generated.clear()
            workflow.execute(common, {"boundary": {}}, state)
            self.assertEqual(self.generated, [])
            common.example = "second"
            workflow.execute(common, {"boundary": {}}, state)
        self.assertEqual(self.generated, ["boundary"])

    def test_legacy_code_fingerprints_do_not_trigger_rebuilds(self):
        self.run_workflow("vegetation")
        self.generated.clear()
        state_dir = self.data / "tmp" / ".workflow"
        for name in ("boundary", "merged", "ground", "dem", "vegetation"):
            path = state_dir / f"{name}.json"
            state = json.loads(path.read_text())
            signature = state["signature"]
            signature["workflow"] = {"old": "workflow code"}
            signature["operation"] = {"old": "operation code"}
            for code in workflow.RULES[name].operation.code_dependencies():
                signature["inputs"][str(code)] = {"old": "helper code"}
            workflow.write_json(path, state)
        original_info = workflow.file_info

        def no_code_reads(path):
            if Path(path).suffix == ".py":
                raise AssertionError(f"code must not be fingerprinted: {path}")
            return original_info(path)

        with mock.patch.object(workflow, "file_info", side_effect=no_code_reads):
            self.run_workflow("vegetation")
        self.assertEqual(self.generated, [])
        self.run_workflow("dem", "--radius", "5", "vegetation")
        self.assertEqual(self.generated, ["dem", "vegetation"])
        state = json.loads((state_dir / "vegetation.json").read_text())
        self.assertNotIn("workflow", state["signature"])
        self.assertNotIn("operation", state["signature"])
        self.assertFalse(any(Path(path).suffix == ".py" for path in state["signature"]["inputs"]))

    def test_helper_code_changes_and_removal_do_not_invalidate_outputs(self):
        helper = self.data / "helper.py"
        helper.write_text("first version")
        operation = workflow.RULES["boundary"].operation
        with mock.patch.object(operation, "code_dependencies", return_value=[helper]):
            self.run_workflow("boundary")
            self.generated.clear()
            helper.write_text("changed version")
            self.run_workflow("boundary")
            helper.unlink()
            self.run_workflow("boundary")
        self.assertEqual(self.generated, [])

    def test_modified_input_rebuilds_dependents(self):
        self.run_workflow("vegetation")
        self.generated.clear()
        source = self.source / "lidar" / "input.laz"
        source.write_text("changed lidar")
        self.run_workflow("vegetation")
        self.assertEqual(self.generated, ["merged", "ground", "dem", "vegetation"])

    def test_unowned_and_edited_outputs_are_never_overwritten(self):
        output = self.data / "output" / "boundary.gpkg"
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

    def test_existing_old_named_boundary_is_not_modified(self):
        old = self.data / "output" / "rajaus.gpkg"
        old.parent.mkdir(parents=True)
        old.write_text("existing output")
        self.run_workflow("boundary")
        self.assertEqual(old.read_text(), "existing output")
        self.assertTrue((old.parent / "boundary.gpkg").exists())

    def test_equal_size_edit_with_preserved_timestamp_is_detected(self):
        self.run_workflow("boundary")
        output = self.data / "output" / "boundary.gpkg"
        original = output.stat()
        output.write_bytes(b"x" * original.st_size)
        os.utime(output, ns=(original.st_atime_ns, original.st_mtime_ns))
        with self.assertRaisesRegex(ValueError, "unowned or modified"):
            self.run_workflow("boundary")

    def test_failed_generation_does_not_replace_previous_output(self):
        self.run_workflow("boundary")
        output = self.data / "output" / "boundary.gpkg"
        original = output.read_text()
        (self.source / "rajaus" / "area.shp").write_text("new input")
        def fail(*args):
            raise RuntimeError("failed")
        self.generate = fail
        with self.assertRaisesRegex(RuntimeError, "failed"):
            self.run_workflow("boundary")
        self.assertEqual(output.read_text(), original)
        self.generate = lambda rule, data, stage, inputs, settings: [
            self.write_stage(stage / "boundary.gpkg")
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
        (self.source / "rajaus" / "area.prj").write_text("boundary")
        (self.source / "lidar" / "input.laz").unlink()
        with self.assertRaisesRegex(ValueError, "at least one"):
            self.run_workflow("merged")

    def test_pending_output_can_be_recovered_after_interrupted_commit(self):
        self.run_workflow("boundary")
        state_path = self.data / "tmp" / ".workflow" / "boundary.json"
        state = json.loads(state_path.read_text())
        output = self.data / "output" / "boundary.gpkg"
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
        self.assertFalse((self.data / "output" / "boundary.gpkg").exists())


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
            with zipfile.ZipFile(boundary_dir / "area.zip", "w") as archive:
                for part in sorted(boundary_dir.glob("area.*")):
                    if part.suffix != ".zip":
                        archive.write(part, "layers/" + part.name)
            for part in boundary_dir.glob("area.*"):
                if part.suffix != ".zip":
                    part.unlink()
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
            cloud.intensity = np.tile(np.arange(len(x), dtype=np.uint16) + 10, 2)
            cloud.write(lidar_dir / "input.laz")

            def run(*options):
                result = subprocess.run([sys.executable, str(SCRIPT), "--data", str(data),
                                         "vegetation", *options], text=True, capture_output=True, input="\n\n")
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
            multi = subprocess.run(
                [sys.executable, str(SCRIPT), "--data", str(data), "dem", "--resolution", "0.5",
                 "vegetation", "--cell-size", "4"],
                text=True, capture_output=True,
            )
            self.assertEqual(multi.returncode, 0, multi.stdout + multi.stderr)
            self.assertIn("dem: done", multi.stdout)
            self.assertIn("vegetation: done", multi.stdout)
            with rasterio.open(dem) as image:
                self.assertAlmostEqual(image.res[0], 0.5)
            with rasterio.open(data / "output" / "vegetation_green.tif") as image:
                self.assertAlmostEqual(image.res[0], 4)
            self.assertIn("vegetation: up to date", run())

            experimental_targets = ["tpi", "ground_density", "vegetation_height",
                                    "ground_intensity", "flow_accumulation"]
            command = [sys.executable, str(SCRIPT), "--data", str(data), *experimental_targets]
            result = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            from rasterio.enums import ColorInterp
            for target in experimental_targets:
                with rasterio.open(data / workflow.RULES[target].outputs[0]) as image:
                    self.assertEqual(image.colorinterp[3], ColorInterp.alpha)
                    self.assertEqual(image.crs.to_epsg(), 3067)
                self.assertTrue((data / workflow.RULES[target].outputs[1]).is_file())
            again = subprocess.run(command, text=True, capture_output=True)
            self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
            for target in experimental_targets:
                self.assertIn(target + ": up to date", again.stdout)
            changed = subprocess.run([sys.executable, str(SCRIPT), "--data", str(data),
                                      "vegetation", "--cell-size", "3", *experimental_targets],
                                     text=True, capture_output=True)
            self.assertEqual(changed.returncode, 0, changed.stdout + changed.stderr)
            self.assertIn("tpi: up to date", changed.stdout)
            for target in experimental_targets[1:]:
                self.assertIn(target + ": done", changed.stdout)
            with rasterio.open(data / "output" / "ground_density.tif") as image:
                self.assertAlmostEqual(image.res[0], 3)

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
                       "orthophoto", "false_color", "osm", "terrain_database", "property_boundaries"]
            result = subprocess.run([sys.executable, str(SCRIPT), "--data", str(data), *targets],
                                    text=True, capture_output=True, input="\n" * 10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for target in targets:
                for output in workflow.RULES[target].outputs:
                    self.assertTrue((data / output).is_file(), output)
            properties = ogr.Open(str(data / "output" / "property_boundaries.gpkg"))
            self.assertEqual(properties.GetLayerByName("property_boundaries").GetFeatureCount(), 1)
            properties = None
            again = subprocess.run([sys.executable, str(SCRIPT), "--data", str(data), *targets],
                                   text=True, capture_output=True)
            self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
            for target in targets:
                self.assertIn(target + ": up to date", again.stdout)


if __name__ == "__main__":
    unittest.main()
