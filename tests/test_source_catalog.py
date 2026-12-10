import argparse
import contextlib
import io
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "utils"))
import source_catalog


class SourceCatalogTest(unittest.TestCase):
    def test_geopackage_probe_does_not_rewrite_auxiliary_metadata(self):
        from osgeo import gdal, ogr

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "properties.gpkg"
            db = ogr.GetDriverByName("GPKG").CreateDataSource(str(path))
            db.CreateLayer("boundaries", geom_type=ogr.wkbLineString)
            db.SetMetadataItem("registry_date", "2026-12-09")
            db = None
            auxiliary = Path(str(path) + ".aux.xml")
            auxiliary.write_text('<PAMDataset><Metadata><MDI key="note">test</MDI></Metadata></PAMDataset>')
            original = auxiliary.read_bytes(), auxiliary.stat().st_mtime_ns
            policy = gdal.GetConfigOption("GDAL_PAM_ENABLED")
            for _ in range(2):
                result = source_catalog.probe(path)
                self.assertEqual(result[0], "vector")
                self.assertEqual(result[1], [path.resolve()])
                self.assertEqual((auxiliary.read_bytes(), auxiliary.stat().st_mtime_ns), original)
                self.assertEqual(gdal.GetConfigOption("GDAL_PAM_ENABLED"), policy)

    def test_gdal_exception_policy_is_explicit_without_warning_filters(self):
        code = (
            "import source_catalog; from osgeo import gdal, ogr; "
            "assert not gdal.GetUseExceptions(); assert not ogr.GetUseExceptions(); "
            "gdal.OpenEx('/vsimem/nonexistent-source'); "
            "ogr.Open('/vsimem/nonexistent-source')"
        )
        result = subprocess.run(
            [sys.executable, "-W", "error::FutureWarning", "-c", code],
            cwd=Path(source_catalog.__file__).parent, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        self.source = self.data / "source"
        self.source.mkdir()
        self.common = argparse.Namespace(data=self.data)

    def geojson(self):
        return json.dumps({"type": "FeatureCollection", "features": [{
            "type": "Feature", "properties": {}, "geometry": {
                "type": "Polygon", "coordinates": [[[24, 60], [24.01, 60],
                                                       [24.01, 60.01], [24, 60]]]}
        }]})

    def test_zip_discovery_preserves_choices_and_detects_changes(self):
        archive = self.source / "rajaus.zip"
        def write_archive(contents):
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("nested/boundary.geojson", contents)
        write_archive(self.geojson())
        with mock.patch("builtins.input", return_value="boundary") as prompt, contextlib.redirect_stdout(io.StringIO()):
            source_catalog.classify(self.common)
            self.assertEqual(prompt.call_count, 1)
            source_catalog.classify(self.common)
            self.assertEqual(prompt.call_count, 1)
            (self.source / "extra.las").write_bytes(b"LASF" + b"\0" * 50)
            prompt.return_value = "lidar"
            source_catalog.classify(self.common)
            self.assertEqual(prompt.call_count, 2)
            write_archive(self.geojson() + " ")
            prompt.return_value = ""
            source_catalog.classify(self.common)
            self.assertEqual(prompt.call_count, 3)
        entry = source_catalog.selected(self.common, "boundary", True)[0]
        self.assertEqual(entry["id"], "rajaus.zip!nested/boundary.geojson")
        self.assertEqual(entry["layer"], "boundary")

    def test_rejects_unsafe_and_duplicate_zip_members(self):
        for names in (["../escape"], [r"..\escape"], ["C:/escape"], ["A", "a"], ["a", "a/b"]):
            with self.subTest(names=names):
                archive = self.source / "test.zip"
                with zipfile.ZipFile(archive, "w") as z:
                    for name in names:
                        z.writestr(name, "x")
                with self.assertRaises(ValueError):
                    source_catalog.unpack(archive, self.data / "cache")
                self.assertFalse((self.data / "escape").exists())

    def test_modified_cache_is_detected(self):
        archive = self.source / "test.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("a.txt", "original")
        cache = self.data / "cache"
        root = source_catalog.unpack(archive, cache)
        (root / "a.txt").write_text("modified")
        with self.assertRaisesRegex(ValueError, "cache modified"):
            source_catalog.unpack(archive, cache)

    def test_eof_does_not_save_unconfirmed_classification(self):
        (self.source / "area.geojson").write_text(self.geojson())
        with mock.patch("builtins.input", side_effect=EOFError), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "requires interactive input"):
                source_catalog.classify(self.common)
        self.assertFalse((self.source / source_catalog.INDEX).exists())

    def test_multiple_polygon_layers_are_explicitly_selected(self):
        from osgeo import ogr, osr
        path = self.source / "layers.gpkg"
        dataset = ogr.GetDriverByName("GPKG").CreateDataSource(str(path))
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(3067)
        dataset.CreateLayer("first", srs, ogr.wkbPolygon)
        dataset.CreateLayer("second", srs, ogr.wkbPolygon)
        dataset = None
        with mock.patch("builtins.input", side_effect=["boundary", "second"]), contextlib.redirect_stdout(io.StringIO()):
            source_catalog.classify(self.common)
        self.assertEqual(source_catalog.selected(self.common, "boundary", True)[0]["layer"], "second")
        with mock.patch("builtins.input", side_effect=["", "first"]), contextlib.redirect_stdout(io.StringIO()):
            source_catalog.classify(self.common, review=True)
        self.assertEqual(source_catalog.selected(self.common, "boundary", True)[0]["layer"], "first")

    def test_legacy_roles_migrate_without_reclassification(self):
        for old, new in source_catalog.LEGACY_ROLES.items():
            with self.subTest(old=old):
                (self.source / "sample").write_bytes(b"synthetic")
                kind = "raster" if new in ("orthophoto", "false_color") else "vector"
                def fake_probe(path):
                    return kind, [path], [], "synthetic"
                with mock.patch.object(source_catalog, "probe", side_effect=fake_probe), \
                        mock.patch("builtins.input", return_value=new), \
                        contextlib.redirect_stdout(io.StringIO()):
                    source_catalog.classify(self.common, review=True)
                index_path = self.source / source_catalog.INDEX
                index = json.loads(index_path.read_text(encoding="utf-8"))
                index["datasets"][0]["role"] = old
                index_path.write_text(json.dumps(index), encoding="utf-8")
                with mock.patch.object(source_catalog, "probe", side_effect=fake_probe), \
                        mock.patch("builtins.input", side_effect=AssertionError("unexpected prompt")), \
                        contextlib.redirect_stdout(io.StringIO()):
                    source_catalog.classify(self.common)
                self.assertEqual(source_catalog.selected(self.common, new, True)[0]["role"], new)


if __name__ == "__main__":
    unittest.main()
