"""Mapping-specific workflow operations and their command-line parameters."""

import argparse
import sqlite3
import sys
from pathlib import Path

import source_catalog


def positive(value):
    value = float(value)
    if not 0 < value < float("inf"):
        raise ValueError("must be positive and finite")
    return value


def nonnegative_integer(value):
    value = int(value)
    if value < 0:
        raise ValueError("must be nonnegative")
    return value


def contour_source_interval(source_interval, map_interval):
    from fractions import Fraction
    from math import gcd, lcm

    source = Fraction(str(source_interval))
    half = Fraction(str(map_interval)) / 2
    denominator = lcm(source.denominator, half.denominator)
    step = Fraction(gcd(source.numerator * (denominator // source.denominator),
                        half.numerator * (denominator // half.denominator)), denominator)
    if source / step > 1000:
        raise ValueError("contour intervals require more than 1000 source subdivisions")
    return float(step)


class Operation:
    """Interface used by the workflow engine."""

    always_run = False

    @classmethod
    def configure(cls, parser):
        pass

    @classmethod
    def settings(cls, saved, legacy, overrides):
        return {}

    @classmethod
    def inputs(cls, common):
        return []

    @classmethod
    def code_dependencies(cls):
        """Identify code entries in legacy state, not rebuild dependencies."""
        return []

    @classmethod
    def signature_data(cls, common):
        return None

    @classmethod
    def run(cls, context):
        raise NotImplementedError


class Classify(Operation):
    always_run = True

    @classmethod
    def configure(cls, parser):
        parser.add_argument("--review", action="store_true")

    @classmethod
    def settings(cls, saved, legacy, overrides):
        return {"review": overrides.get("review", False)}

    @classmethod
    def run(cls, ctx):
        source_catalog.classify(ctx.common, ctx.settings["review"])
        return []


class Indexed(Operation):
    role = ""
    single = False

    @classmethod
    def entries(cls, common):
        return source_catalog.selected(common, cls.role, cls.single)

    @classmethod
    def inputs(cls, common):
        entries = cls.entries(common)
        paths = [Path(entry["path"]) for entry in entries]
        for entry in entries:
            for name in (*entry["files"], *entry["fingerprints"]):
                path = Path(name)
                if path not in paths:
                    paths.append(path)
        return paths

    @classmethod
    def signature_data(cls, common):
        return cls.entries(common)

    @classmethod
    def code_dependencies(cls):
        return [Path(source_catalog.__file__).resolve()]


class Boundary(Indexed):
    role = "boundary"
    single = True

    @classmethod
    def run(cls, ctx):
        from osgeo import ogr
        dataset = ogr.Open(str(ctx.inputs[0]))
        layer = cls.entries(ctx.common)[0]["layer"]
        source_layer = dataset.GetLayerByName(layer) if dataset else None
        if source_layer is None or source_layer.GetSpatialRef() is None:
            raise ValueError(f"{ctx.inputs[0]}: boundary layer is missing or has no coordinate reference system")
        ctx.run_command(["ogr2ogr", "-t_srs", "EPSG:3067", ctx.outputs[0], ctx.inputs[0],
                         layer, "-nln", "boundary"])
        boundary_wkt(ctx.outputs[0])
        return ctx.outputs


class Merged(Indexed):
    role = "lidar"

    @classmethod
    def run(cls, ctx):
        ctx.run_command(["pdal", "merge", *(entry["path"] for entry in cls.entries(ctx.common)), ctx.outputs[0]])
        return ctx.outputs


def boundary_wkt(path):
    from osgeo import ogr

    dataset = ogr.Open(str(path))
    if dataset is None:
        raise ValueError(f"cannot open boundary: {path}")
    layer = dataset.GetLayerByName("boundary")
    if layer is None:
        raise ValueError(f"boundary layer not found: {path}")
    geometries = []
    for feature in layer:
        geom = feature.GetGeometryRef()
        if geom is None or geom.IsEmpty() or ogr.GT_Flatten(geom.GetGeometryType()) not in (
                ogr.wkbPolygon, ogr.wkbMultiPolygon):
            raise ValueError("boundary must contain a nonempty polygon or multipolygon")
        geometries.append(geom.Clone())
    if len(geometries) != 1:
        raise ValueError("boundary must contain exactly one polygon or multipolygon")
    return geometries[0].ExportToWkt()


class Ground(Operation):
    @classmethod
    def run(cls, ctx):
        filtered = ctx.stage / "filtered.laz"
        ctx.run_command(["pdal", "translate", "-i", ctx.dependencies["merged"][0], "-o", filtered,
                         "-f", "range", "--filters.range.limits=Classification[2:2]"])
        ctx.run_command(["pdal", "translate", "-i", filtered, "-o", ctx.outputs[0], "-f", "crop",
                         "--filters.crop.polygon=" + boundary_wkt(ctx.dependencies["boundary"][0])])
        return ctx.outputs


class Dem(Operation):
    defaults = {"resolution": 0.2, "radius": 3.0, "window": 1}
    legacy_prefix = "dem"

    @classmethod
    def configure(cls, parser):
        parser.add_argument("--resolution", type=positive)
        parser.add_argument("--radius", type=positive)
        parser.add_argument("--window", type=nonnegative_integer)

    @classmethod
    def settings(cls, saved, legacy, overrides):
        result = dict(cls.defaults)
        for key in result:
            old_key = f"{cls.legacy_prefix}_{key}"
            if old_key in legacy:
                result[key] = legacy[old_key]
            if old_key in saved:
                result[key] = saved[old_key]
            if key in saved:
                result[key] = saved[key]
        result.update(overrides)
        for key in ("resolution", "radius"):
            positive(result[key])
        if not isinstance(result["window"], int) or result["window"] < 0:
            raise ValueError("window must be a nonnegative integer")
        return result

    @classmethod
    def run(cls, ctx):
        s = ctx.settings
        ctx.run_command(["pdal", "translate", "-i", ctx.dependencies["ground"][0], "-o", ctx.outputs[0],
                         "-w", "gdal", f"--writers.gdal.resolution={s['resolution']}",
                         f"--writers.gdal.radius={s['radius']}", f"--writers.gdal.window_size={s['window']}",
                         "--writers.gdal.output_type=idw"])
        return ctx.outputs


class DenseDem(Dem):
    defaults = {"resolution": 0.2, "radius": 1.0, "window": 0}
    legacy_prefix = "dense"


class ContourDem(Dem):
    defaults = {"resolution": 1.0, "radius": 3.0, "window": 1}
    legacy_prefix = "contour_dem"


class Contours(Operation):
    dem_target = "dem_contours"
    dense = False

    @classmethod
    def configure(cls, parser):
        parser.add_argument("--interval", type=positive)
        if not cls.dense:
            parser.add_argument("--contour-interval", dest="map_interval", type=positive)
            parser.add_argument("--index-elevation", type=float)
            parser.add_argument("--simplify", type=float)
            parser.add_argument("--bezier-simplify", type=float)
            parser.add_argument("--map-scale", type=positive)

    @classmethod
    def settings(cls, saved, legacy, overrides):
        interval = saved.get("interval", saved.get("contour_interval", legacy.get("contour_interval", 0.5)))
        result = {"interval": interval}
        if not cls.dense:
            result.update({"map_interval": saved.get("map_interval", 5.0),
                           "index_elevation": saved.get("index_elevation", 0.0),
                           "simplify": saved.get("simplify", 1.0),
                           "bezier_simplify": saved.get("bezier_simplify", 0.08),
                           "map_scale": saved.get("map_scale", 10000.0)})
        result.update(overrides)
        positive(result["interval"])
        if not cls.dense:
            import math
            positive(result["map_interval"])
            positive(result["map_scale"])
            if not float(result["map_scale"]).is_integer() or result["map_scale"] > 2147483647:
                raise ValueError("map scale must be a positive 32-bit whole number")
            if not math.isfinite(result["index_elevation"]):
                raise ValueError("index elevation must be finite")
            if not math.isfinite(result["simplify"]) or result["simplify"] < 0:
                raise ValueError("simplify must be nonnegative and finite")
            if not math.isfinite(result["bezier_simplify"]) or result["bezier_simplify"] < 0:
                raise ValueError("bezier simplify must be nonnegative and finite")
            contour_source_interval(result["interval"], result["map_interval"])
        return result

    @classmethod
    def code_dependencies(cls):
        return [] if cls.dense else [Path(__file__).with_name("contours.py").resolve()]

    @classmethod
    def run(cls, ctx):
        contours = ctx.stage / "raw_contours.gpkg"
        offset = [] if cls.dense else ["-off", ctx.settings["index_elevation"]]
        interval = (ctx.settings["interval"] if cls.dense else
                    contour_source_interval(ctx.settings["interval"], ctx.settings["map_interval"]))
        ctx.run_command(["gdal_contour", "-i", interval, *offset, "-a", "elev",
                         ctx.dependencies[cls.dem_target][0], contours])
        if cls.dense:
            ctx.run_command(["gdal_rasterize", "-of", "GTiff", "-ot", "Byte", "-tr", "0.5", "0.5",
                             "-init", "0", "-init", "0", "-init", "0", "-init", "0",
                             "-burn", "0", "-burn", "0", "-burn", "0", "-burn", "255",
                             "-co", "PHOTOMETRIC=RGB", "-co", "ALPHA=YES", "-co", "COMPRESS=DEFLATE",
                             contours, ctx.outputs[0]])
        else:
            import contours as contour_processing
            contour_processing.process(contours, ctx.outputs[0], ctx.outputs[1], ctx.settings)
        return ctx.outputs


class DenseContours(Contours):
    dem_target = "dem_dense"
    dense = True


class Hillshade(Operation):
    @classmethod
    def run(cls, ctx):
        ctx.run_command(["gdaldem", "hillshade", ctx.dependencies["dem_dense"][0], ctx.outputs[0],
                         "-multidirectional", "-co", "compress=JPEG"])
        return ctx.outputs


class Tri(Operation):
    @classmethod
    def run(cls, ctx):
        raw = ctx.stage / "tri-data.tif"
        ctx.run_command(["gdaldem", "TRI", ctx.dependencies["dem_dense"][0], raw,
                         "-co", "compress=DEFLATE", "-co", "predictor=2"])
        ctx.run_command(["gdal_translate", "-scale", "0", "0.4", "-ot", "Byte", raw, ctx.outputs[0],
                         "-co", "compress=JPEG"])
        return ctx.outputs


class Vegetation(Merged):
    defaults = {"cell_size": 3.0, "lower": 0.8, "upper": 2.7, "min_returns": 5,
                "green_thresholds": [0.2, 0.4, 0.6], "open_green_max": 0.1,
                "open_canopy_max": 0.1, "assume_epsg3067": False}

    @classmethod
    def configure(cls, parser):
        for name in ("cell_size", "lower", "upper", "open_green_max", "open_canopy_max"):
            parser.add_argument("--" + name.replace("_", "-"), type=float)
        parser.add_argument("--min-returns", type=int)
        parser.add_argument("--green-thresholds", nargs=3, type=float, metavar=("LIGHT", "MEDIUM", "DARK"))
        parser.add_argument("--assume-epsg3067", action=argparse.BooleanOptionalAction, default=None)

    @classmethod
    def settings(cls, saved, legacy, overrides):
        result = dict(cls.defaults)
        for key in result:
            if key in legacy:
                result[key] = legacy[key]
            if key in saved:
                result[key] = saved[key]
        result.update(overrides)
        positive(result["cell_size"])
        if not isinstance(result["min_returns"], int) or result["min_returns"] < 1:
            raise ValueError("min-returns must be at least 1")
        if not 0 <= result["lower"] < result["upper"] < float("inf"):
            raise ValueError("heights must satisfy 0 <= lower < upper")
        thresholds = result["green_thresholds"]
        if not (len(thresholds) == 3 and 0 <= thresholds[0] < thresholds[1] < thresholds[2] <= 1):
            raise ValueError("green thresholds must be strictly increasing between 0 and 1")
        if not all(0 <= result[key] <= 1 for key in ("open_green_max", "open_canopy_max")):
            raise ValueError("open-area thresholds must be between 0 and 1")
        return result

    @classmethod
    def code_dependencies(cls):
        return [*super().code_dependencies(), Path(__file__).with_name("vegetation.py").resolve()]

    @classmethod
    def run(cls, ctx):
        geojson = ctx.stage / "boundary.geojson"
        outdir, tempdir = ctx.stage / "output", ctx.stage / "tmp"
        outdir.mkdir()
        tempdir.mkdir()
        ctx.run_command(["ogr2ogr", "-f", "GeoJSON", "-t_srs", "EPSG:4326",
                         geojson, ctx.dependencies["boundary"][0], "boundary"])
        command = [sys.executable, Path(__file__).with_name("vegetation.py").resolve(), "--boundary", geojson,
                   "--dem", ctx.dependencies["dem"][0], "--output", outdir, "--temp", tempdir]
        for name, value in ctx.settings.items():
            flag = "--" + name.replace("_", "-")
            if name == "assume_epsg3067":
                if value:
                    command.append(flag)
            elif isinstance(value, list):
                command.extend([flag, *map(str, value)])
            else:
                command.extend([flag, str(value)])
        ctx.run_command([*command, *(entry["path"] for entry in cls.entries(ctx.common))])
        return [outdir / path.name for path in ctx.outputs[:2]] + [tempdir / path.name for path in ctx.outputs[2:]]


class Experimental(Operation):
    @classmethod
    def code_dependencies(cls):
        return [Path(__file__).with_name(name).resolve() for name in ("experimental.py", "vegetation.py")]

    @classmethod
    def boundary_geojson(cls, ctx):
        path = ctx.stage / "boundary.geojson"
        ctx.run_command(["ogr2ogr", "-f", "GeoJSON", "-t_srs", "EPSG:4326",
                         path, ctx.dependencies["boundary"][0], "boundary"])
        return path


class Tpi(Experimental):
    @classmethod
    def run(cls, ctx):
        import experimental
        boundary = cls.boundary_geojson(ctx)
        ctx.run_command(["gdalwarp", "-r", "average", "-tr", "1", "1", "-t_srs", "EPSG:3067",
                         "-co", "COMPRESS=DEFLATE", ctx.dependencies["dem_dense"][0], ctx.outputs[1]])
        ctx.run_command(["gdaldem", "TPI", ctx.outputs[1], ctx.outputs[2], "-co", "COMPRESS=DEFLATE"])
        experimental.render_tpi(ctx.outputs[2], boundary, ctx.outputs[0])
        return ctx.outputs


class GroundDensity(Experimental):
    @classmethod
    def run(cls, ctx):
        import experimental
        experimental.ground_density(ctx.dependencies["vegetation"][4], cls.boundary_geojson(ctx),
                                    *ctx.outputs)
        return ctx.outputs


class PointExperiment(Experimental):
    mode = ""

    @classmethod
    def configure(cls, parser):
        parser.add_argument("--assume-epsg3067", action=argparse.BooleanOptionalAction, default=None)

    @classmethod
    def settings(cls, saved, legacy, overrides):
        return {"assume_epsg3067": overrides.get("assume_epsg3067", saved.get("assume_epsg3067", False))}

    @classmethod
    def run(cls, ctx):
        import experimental
        experimental.point_product(cls.mode, ctx.dependencies["vegetation"][4], cls.boundary_geojson(ctx),
                                   ctx.dependencies["dem_dense"][0], ctx.dependencies["merged"][0],
                                   *ctx.outputs, assume_crs=ctx.settings["assume_epsg3067"])
        return ctx.outputs


class VegetationHeight(PointExperiment):
    mode = "vegetation_height"


class GroundIntensity(PointExperiment):
    mode = "ground_intensity"


class FlowAccumulation(Experimental):
    @classmethod
    def run(cls, ctx):
        import experimental
        experimental.flow(ctx.dependencies["vegetation"][4], cls.boundary_geojson(ctx),
                          ctx.dependencies["dem_dense"][0], *ctx.outputs)
        return ctx.outputs


class Raster(Indexed):
    folder = ""

    @classmethod
    def inputs(cls, common):
        return super().inputs(common)

    @classmethod
    def entries(cls, common):
        return source_catalog.selected(common, cls.folder, cls.single)

    @classmethod
    def run(cls, ctx):
        source = ctx.stage / "merged.vrt"
        ctx.run_command(["gdalbuildvrt", "-strict", source, *(entry["path"] for entry in cls.entries(ctx.common))])
        ctx.run_command(["gdalwarp", "-cutline", ctx.dependencies["boundary"][0], "-crop_to_cutline",
                         "-dstalpha", "-t_srs", "EPSG:3067", "-co", "COMPRESS=JPEG", source, ctx.outputs[0]])
        return ctx.outputs


class Orthophoto(Raster):
    folder = "orthophoto"


class FalseColor(Raster):
    folder = "false_color"


class Mapant(Raster):
    folder = "mapant"
    single = True

    @classmethod
    def run(cls, ctx):
        from osgeo import gdal
        dataset = gdal.Open(str(ctx.inputs[0]))
        if dataset is None:
            raise ValueError(f"cannot open raster: {ctx.inputs[0]}")
        source_srs = [] if dataset.GetProjection() else ["-s_srs", "EPSG:3067"]
        ctx.run_command(["gdalwarp", "-cutline", ctx.dependencies["boundary"][0], "-crop_to_cutline",
                         "-dstalpha", *source_srs, "-t_srs", "EPSG:3067", "-co", "COMPRESS=JPEG",
                         ctx.inputs[0], ctx.outputs[0]])
        return ctx.outputs


class Osm(Indexed):
    role = "osm"
    single = True

    @classmethod
    def run(cls, ctx):
        ctx.run_command(["ogr2ogr", "-t_srs", "EPSG:3067", "-clipsrc", ctx.dependencies["boundary"][0],
                         ctx.outputs[0], ctx.inputs[0]])
        return ctx.outputs


class TerrainDatabase(Indexed):
    folder = "terrain_database"
    single = True

    @classmethod
    def entries(cls, common):
        return source_catalog.selected(common, cls.folder, cls.single)

    @classmethod
    def run(cls, ctx):
        ctx.run_command(["ogr2ogr", "-nlt", "PROMOTE_TO_MULTI", "-clipsrc",
                         ctx.dependencies["boundary"][0], ctx.outputs[0], ctx.inputs[0]])
        return ctx.outputs


def property_selection(path):
    with sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True) as db:
        layers = [row[0] for row in db.execute(
            "SELECT table_name FROM gpkg_contents WHERE data_type='features' ORDER BY table_name"
        )]
        if len(layers) == 1:
            return layers[0], None
        modern = [name for name in layers if name.lower() == "kiinteistorajansijaintitiedot"]
        names = [name for name in layers if name.lower().endswith("_kiinteistoraja")]
        if modern and names:
            raise ValueError(f"{path}: ambiguous boundary layers: {', '.join(modern + names)}")
        if modern:
            return modern[0], None
        if not names:
            raise ValueError(f"{path}: no KiinteistorajanSijaintitiedot layer or layers ending in "
                             f"_kiinteistoraja; available layers: {', '.join(layers)}")
        columns = ("geom", "ID", "LAJI", "LAHDEAINEI", "INTERPOLOI")
        for name in names:
            escaped = name.replace('"', '""')
            available = {row[1].lower() for row in db.execute(f'PRAGMA table_info("{escaped}")')}
            if not all(column.lower() in available for column in columns):
                raise ValueError(f"{path}: layer {name} lacks required fields {', '.join(columns)}")
    fields = ", ".join(f'"{column}"' for column in columns)
    return None, " UNION ".join(
        f'SELECT {fields} FROM "{name.replace(chr(34), chr(34) * 2)}"' for name in names
    )


class Properties(TerrainDatabase):
    folder = "property_boundaries"

    @classmethod
    def run(cls, ctx):
        entry = cls.entries(ctx.common)[0]
        if entry["driver"] == "GPKG":
            try:
                layer, sql = property_selection(ctx.inputs[0])
            except sqlite3.Error as error:
                raise ValueError(f"{ctx.inputs[0]}: {error}") from error
        else:
            from osgeo import gdal
            dataset = gdal.OpenEx(str(ctx.inputs[0]), gdal.OF_VECTOR)
            if dataset is None or dataset.GetLayerCount() != 1:
                raise ValueError(f"{ctx.inputs[0]}: properties require a single vector layer or a GeoPackage")
            layer, sql = dataset.GetLayer(0).GetName(), None
        command = ["ogr2ogr", "-f", "GPKG", "-clipsrc", ctx.dependencies["boundary"][0]]
        if sql:
            command.extend(["-dialect", "SQLite", "-sql", sql])
        command.extend(["-nln", "property_boundaries", ctx.outputs[0], ctx.inputs[0]])
        if layer:
            command.append(layer)
        ctx.run_command(command)
        return ctx.outputs
