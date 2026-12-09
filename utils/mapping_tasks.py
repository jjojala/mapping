"""Mapping-specific workflow operations and their command-line parameters."""

import argparse
import sqlite3
import sys
from pathlib import Path


def files_in(directory, suffixes, exactly_one=False):
    paths = sorted(p.resolve() for p in directory.rglob("*")
                   if p.is_file() and p.suffix.lower() in suffixes)
    if not paths or (exactly_one and len(paths) != 1):
        raise ValueError(f"{directory}: expected {'exactly one' if exactly_one else 'at least one'} "
                         f"{', '.join(suffixes)} file, found {len(paths)}")
    return paths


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


class Operation:
    """Interface used by the workflow engine."""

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
        return []

    @classmethod
    def run(cls, context):
        raise NotImplementedError


class Boundary(Operation):
    @classmethod
    def inputs(cls, common):
        shp = files_in(common.data / "source" / "rajaus", (".shp",), exactly_one=True)[0]
        result = [shp]
        for extension in (".shx", ".dbf", ".prj"):
            sidecars = [p for p in shp.parent.iterdir()
                        if p.stem.lower() == shp.stem.lower() and p.suffix.lower() == extension]
            if len(sidecars) != 1:
                raise ValueError(f"{shp}: missing or ambiguous {extension} sidecar")
            result.extend(sidecars)
        result.extend(p for p in shp.parent.iterdir()
                      if p.stem.lower() == shp.stem.lower() and p.suffix.lower() == ".cpg")
        return result

    @classmethod
    def run(cls, ctx):
        ctx.run_command(["ogr2ogr", "-t_srs", "EPSG:3067", ctx.outputs[0], ctx.inputs[0], "-nln", "rajaus"])
        return ctx.outputs


class Merged(Operation):
    @classmethod
    def inputs(cls, common):
        return files_in(common.data / "source" / "lidar", (".las", ".laz"))

    @classmethod
    def run(cls, ctx):
        ctx.run_command(["pdal", "merge", *ctx.inputs, ctx.outputs[0]])
        return ctx.outputs


def boundary_wkt(path):
    from osgeo import ogr

    dataset = ogr.Open(str(path))
    if dataset is None:
        raise ValueError(f"cannot open boundary: {path}")
    layer = dataset.GetLayerByName("rajaus")
    if layer is None:
        raise ValueError(f"boundary layer not found: {path}")
    geometries = []
    for feature in layer:
        geom = feature.GetGeometryRef()
        if geom is None:
            raise ValueError("boundary contains an empty geometry")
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


class Contours(Operation):
    dem_target = "dem"
    dense = False

    @classmethod
    def configure(cls, parser):
        parser.add_argument("--interval", type=positive)

    @classmethod
    def settings(cls, saved, legacy, overrides):
        interval = saved.get("interval", saved.get("contour_interval", legacy.get("contour_interval", 0.5)))
        result = {"interval": interval}
        result.update(overrides)
        positive(result["interval"])
        return result

    @classmethod
    def run(cls, ctx):
        contours = ctx.stage / "contours.gpkg" if cls.dense else ctx.outputs[0]
        ctx.run_command(["gdal_contour", "-i", ctx.settings["interval"], "-a", "elev",
                         ctx.dependencies[cls.dem_target][0], contours])
        if cls.dense:
            ctx.run_command(["gdal_rasterize", "-of", "GTiff", "-ot", "Byte", "-tr", "0.5", "0.5",
                             "-init", "0", "-init", "0", "-init", "0", "-init", "0",
                             "-burn", "0", "-burn", "0", "-burn", "0", "-burn", "255",
                             "-co", "PHOTOMETRIC=RGB", "-co", "ALPHA=YES", "-co", "COMPRESS=DEFLATE",
                             contours, ctx.outputs[0]])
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
        return [Path(__file__).with_name("vegetation.py").resolve()]

    @classmethod
    def run(cls, ctx):
        geojson = ctx.stage / "boundary.geojson"
        outdir, tempdir = ctx.stage / "output", ctx.stage / "tmp"
        outdir.mkdir()
        tempdir.mkdir()
        ctx.run_command(["ogr2ogr", "-f", "GeoJSON", "-t_srs", "EPSG:4326",
                         geojson, ctx.dependencies["boundary"][0], "rajaus"])
        command = [sys.executable, cls.code_dependencies()[0], "--boundary", geojson,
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
        ctx.run_command([*command, *ctx.inputs])
        return [outdir / path.name for path in ctx.outputs[:2]] + [tempdir / path.name for path in ctx.outputs[2:]]


class Raster(Operation):
    folder = ""

    @classmethod
    def inputs(cls, common):
        return files_in(common.data / "source" / cls.folder, (".jp2",))

    @classmethod
    def run(cls, ctx):
        source = ctx.stage / "merged.vrt"
        ctx.run_command(["gdalbuildvrt", source, *ctx.inputs])
        ctx.run_command(["gdalwarp", "-cutline", ctx.dependencies["boundary"][0], "-crop_to_cutline",
                         "-dstalpha", "-s_srs", "EPSG:3067", "-co", "COMPRESS=JPEG", source, ctx.outputs[0]])
        return ctx.outputs


class Orto(Raster):
    folder = "orto"


class Vaaravari(Raster):
    folder = "vaaravari"


class Mapant(Raster):
    @classmethod
    def inputs(cls, common):
        png = files_in(common.data / "source" / "mapant", (".png",), exactly_one=True)[0]
        sidecars = [p for p in png.parent.iterdir()
                    if p.stem.lower() == png.stem.lower() and p.suffix.lower() in (".pgw", ".wld")]
        if len(sidecars) != 1:
            raise ValueError(f"{png}: expected exactly one matching .pgw or .wld file")
        return [png, sidecars[0]]

    @classmethod
    def run(cls, ctx):
        ctx.run_command(["gdalwarp", "-cutline", ctx.dependencies["boundary"][0], "-crop_to_cutline",
                         "-dstalpha", "-s_srs", "EPSG:3067", "-co", "COMPRESS=JPEG",
                         ctx.inputs[0], ctx.outputs[0]])
        return ctx.outputs


class Osm(Operation):
    @classmethod
    def inputs(cls, common):
        return files_in(common.data / "source" / "osm", (".osm",), exactly_one=True)

    @classmethod
    def run(cls, ctx):
        ctx.run_command(["ogr2ogr", "-t_srs", "EPSG:3067", "-clipsrc", ctx.dependencies["boundary"][0],
                         ctx.outputs[0], ctx.inputs[0]])
        return ctx.outputs


class TerrainDatabase(Operation):
    folder = "maastotietokanta"

    @classmethod
    def inputs(cls, common):
        return files_in(common.data / "source" / cls.folder, (".gpkg",), exactly_one=True)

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
        names = [name for name in layers if name.lower().endswith("_kiinteistoraja")]
        if not names:
            raise ValueError(f"{path}: no layers ending in _kiinteistoraja")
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
    folder = "kiinteistot"

    @classmethod
    def run(cls, ctx):
        try:
            layer, sql = property_selection(ctx.inputs[0])
        except sqlite3.Error as error:
            raise ValueError(f"{ctx.inputs[0]}: {error}") from error
        command = ["ogr2ogr", "-f", "GPKG", "-clipsrc", ctx.dependencies["boundary"][0]]
        if sql:
            command.extend(["-dialect", "SQLite", "-sql", sql])
        command.extend(["-nln", "kiinteistorajat", ctx.outputs[0], ctx.inputs[0]])
        if layer:
            command.append(layer)
        ctx.run_command(command)
        return ctx.outputs
