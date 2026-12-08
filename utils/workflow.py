#!/usr/bin/env python3
"""Incrementally prepare mapping materials from the data/source directory."""

import argparse
import contextlib
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path


# Targets and their prerequisite targets. The order also determines progress reporting.
RULES = {
    "boundary": (),
    "merged": (),
    "ground": ("boundary", "merged"),
    "dem": ("ground",),
    "dem_dense": ("ground",),
    "contours": ("dem",),
    "contours_dense": ("dem_dense",),
    "hillshade": ("dem_dense",),
    "tri": ("dem_dense",),
    "vegetation": ("boundary", "dem"),
    "mapant": ("boundary",),
    "orto": ("boundary",),
    "vaaravari": ("boundary",),
    "osm": ("boundary",),
    "maastotietokanta": ("boundary",),
    "kiinteistot": ("boundary",),
}

OUTPUTS = {
    "boundary": ("output/rajaus.gpkg",),
    "merged": ("tmp/merged.laz",),
    "ground": ("tmp/ground.laz",),
    "dem": ("tmp/dem.tif",),
    "dem_dense": ("tmp/dem_dense.tif",),
    "contours": ("output/contours05.gpkg",),
    "contours_dense": ("output/Contours05_dense.tif",),
    "hillshade": ("output/Hillshade.tif",),
    "tri": ("output/Tri.tif",),
    "vegetation": ("output/vegetation_green.tif", "output/vegetation_open.tif",
                   "tmp/vegetation_ratio.tif", "tmp/canopy_ratio.tif", "tmp/vegetation_counts.tif"),
    "mapant": ("output/MapAnt.tif",),
    "orto": ("output/Orto.tif",),
    "vaaravari": ("output/Vaaravari.tif",),
    "osm": ("output/OSM.gpkg",),
    "maastotietokanta": ("output/mtk_rajattu.gpkg",),
    "kiinteistot": ("output/Kiinteistorajat.gpkg",),
}

DEFAULTS = {
    "dem_resolution": 0.2, "dem_radius": 3.0, "dem_window": 1,
    "dense_resolution": 0.2, "dense_radius": 1.0, "dense_window": 0,
    "contour_interval": 0.5,
    "cell_size": 3.0, "lower": 0.8, "upper": 2.7, "min_returns": 5,
    "green_thresholds": [0.2, 0.4, 0.6], "open_green_max": 0.1,
    "open_canopy_max": 0.1, "assume_epsg3067": False,
}

SETTINGS = {
    "dem": ("dem_resolution", "dem_radius", "dem_window"),
    "dem_dense": ("dense_resolution", "dense_radius", "dense_window"),
    "contours": ("contour_interval",),
    "contours_dense": ("contour_interval",),
    "vegetation": ("cell_size", "lower", "upper", "min_returns", "green_thresholds",
                   "open_green_max", "open_canopy_max", "assume_epsg3067"),
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="+", choices=RULES)
    parser.add_argument("--data", type=Path, default=Path("data"), help="data directory (default: data)")
    for name in ("dem_resolution", "dem_radius", "dense_resolution", "dense_radius",
                 "contour_interval", "cell_size", "lower", "upper", "open_green_max", "open_canopy_max"):
        parser.add_argument("--" + name.replace("_", "-"), type=float)
    for name in ("dem_window", "dense_window", "min_returns"):
        parser.add_argument("--" + name.replace("_", "-"), type=int)
    parser.add_argument("--green-thresholds", nargs=3, type=float, metavar=("LIGHT", "MEDIUM", "DARK"))
    parser.add_argument("--assume-epsg3067", action=argparse.BooleanOptionalAction, default=None)
    return parser.parse_args()


def write_json(path, data):
    content = json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        name = file.name
        try:
            file.write(content)
        except BaseException:
            os.unlink(name)
            raise
    try:
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def file_info(path):
    stat = path.stat()
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def output_info(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return {**file_info(path), "sha256": digest.hexdigest()}


def inputs_in(directory, suffixes, exactly_one=False):
    paths = sorted(p.resolve() for p in directory.rglob("*")
                   if p.is_file() and p.suffix.lower() in suffixes)
    if not paths or (exactly_one and len(paths) != 1):
        raise ValueError(f"{directory}: expected {'exactly one' if exactly_one else 'at least one'} "
                         f"{', '.join(suffixes)} file, found {len(paths)}")
    return paths


def source_inputs(data, rule):
    source = data / "source"
    if rule == "boundary":
        shp = inputs_in(source / "rajaus", (".shp",), exactly_one=True)[0]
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
    if rule in ("merged", "vegetation"):
        return inputs_in(source / "lidar", (".las", ".laz"))
    if rule in ("orto", "vaaravari"):
        return inputs_in(source / rule, (".jp2",))
    if rule == "mapant":
        png = inputs_in(source / "mapant", (".png",), exactly_one=True)[0]
        sidecars = [p for p in png.parent.iterdir()
                    if p.stem.lower() == png.stem.lower() and p.suffix.lower() in (".pgw", ".wld")]
        if len(sidecars) != 1:
            raise ValueError(f"{png}: expected exactly one matching .pgw or .wld file")
        return [png, sidecars[0]]
    if rule == "osm":
        return inputs_in(source / "osm", (".osm",), exactly_one=True)
    if rule in ("maastotietokanta", "kiinteistot"):
        return inputs_in(source / rule, (".gpkg",), exactly_one=True)
    return []


def ordered_targets(targets):
    result = []
    seen = set()

    def visit(target):
        if target in seen:
            return
        seen.add(target)
        for dependency in RULES[target]:
            visit(dependency)
        result.append(target)

    for target in targets:
        visit(target)
    return result


def run_command(command):
    print("  " + subprocess.list2cmdline([str(item) for item in command]), flush=True)
    start = time.monotonic()
    process = subprocess.Popen([str(item) for item in command])
    try:
        while True:
            try:
                code = process.wait(timeout=10)
                break
            except subprocess.TimeoutExpired:
                print(f"  Running... {int(time.monotonic() - start)} s", flush=True)
    except BaseException:
        process.terminate()
        process.wait()
        raise
    if code:
        raise RuntimeError(f"command failed with exit code {code}: {command[0]}")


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


def generate(rule, data, stage, inputs, settings):
    dests = [stage / Path(name).name for name in OUTPUTS[rule]]
    boundary = data / OUTPUTS["boundary"][0]
    pdal = "pdal"
    if rule == "boundary":
        run_command(["ogr2ogr", "-t_srs", "EPSG:3067", dests[0], inputs[0], "-nln", "rajaus"])
    elif rule == "merged":
        run_command([pdal, "merge", *inputs, dests[0]])
    elif rule == "ground":
        filtered = stage / "filtered.laz"
        run_command([pdal, "translate", "-i", data / OUTPUTS["merged"][0], "-o", filtered,
                     "-f", "range", "--filters.range.limits=Classification[2:2]"])
        run_command([pdal, "translate", "-i", filtered, "-o", dests[0], "-f", "crop",
                     "--filters.crop.polygon=" + boundary_wkt(boundary)])
    elif rule in ("dem", "dem_dense"):
        prefix = "dem" if rule == "dem" else "dense"
        run_command([pdal, "translate", "-i", data / OUTPUTS["ground"][0], "-o", dests[0],
                     "-w", "gdal", f"--writers.gdal.resolution={settings[prefix + '_resolution']}",
                     f"--writers.gdal.radius={settings[prefix + '_radius']}",
                     f"--writers.gdal.window_size={settings[prefix + '_window']}",
                     "--writers.gdal.output_type=idw"])
    elif rule in ("contours", "contours_dense"):
        dem = data / OUTPUTS["dem" if rule == "contours" else "dem_dense"][0]
        contours = dests[0] if rule == "contours" else stage / "contours.gpkg"
        run_command(["gdal_contour", "-i", settings["contour_interval"], "-a", "elev", dem, contours])
        if rule == "contours_dense":
            run_command(["gdal_rasterize", "-of", "GTiff", "-ot", "Byte", "-tr", "0.5", "0.5",
                         "-init", "0", "-init", "0", "-init", "0", "-init", "0",
                         "-burn", "0", "-burn", "0", "-burn", "0", "-burn", "255",
                         "-co", "PHOTOMETRIC=RGB", "-co", "ALPHA=YES", "-co", "COMPRESS=DEFLATE",
                         contours, dests[0]])
    elif rule == "hillshade":
        run_command(["gdaldem", "hillshade", data / OUTPUTS["dem_dense"][0], dests[0],
                     "-multidirectional", "-co", "compress=JPEG"])
    elif rule == "tri":
        raw = stage / "tri-data.tif"
        run_command(["gdaldem", "TRI", data / OUTPUTS["dem_dense"][0], raw,
                     "-co", "compress=DEFLATE", "-co", "predictor=2"])
        run_command(["gdal_translate", "-scale", "0", "0.4", "-ot", "Byte", raw, dests[0],
                     "-co", "compress=JPEG"])
    elif rule == "vegetation":
        geojson = stage / "boundary.geojson"
        outdir, tempdir = stage / "output", stage / "tmp"
        outdir.mkdir()
        tempdir.mkdir()
        run_command(["ogr2ogr", "-f", "GeoJSON", "-t_srs", "EPSG:4326", geojson, boundary, "rajaus"])
        command = [sys.executable, Path(__file__).with_name("vegetation.py"), "--boundary", geojson,
                   "--dem", data / OUTPUTS["dem"][0], "--output", outdir, "--temp", tempdir]
        for name in SETTINGS["vegetation"]:
            value = settings[name]
            flag = "--" + name.replace("_", "-")
            if name == "assume_epsg3067":
                if value:
                    command.append(flag)
            elif isinstance(value, list):
                command.extend([flag, *map(str, value)])
            else:
                command.extend([flag, str(value)])
        run_command([*command, *inputs])
        return [outdir / path.name for path in dests[:2]] + [tempdir / path.name for path in dests[2:]]
    elif rule in ("mapant", "orto", "vaaravari"):
        source = inputs[0]
        if rule != "mapant":
            source = stage / "merged.vrt"
            run_command(["gdalbuildvrt", source, *inputs])
        run_command(["gdalwarp", "-cutline", boundary, "-crop_to_cutline", "-dstalpha",
                     "-s_srs", "EPSG:3067", "-co", "COMPRESS=JPEG", source, dests[0]])
    elif rule == "osm":
        run_command(["ogr2ogr", "-t_srs", "EPSG:3067", "-clipsrc", boundary, dests[0], inputs[0]])
    elif rule == "maastotietokanta":
        run_command(["ogr2ogr", "-nlt", "PROMOTE_TO_MULTI", "-clipsrc", boundary, dests[0], inputs[0]])
    elif rule == "kiinteistot":
        layer, sql = property_selection(inputs[0])
        command = ["ogr2ogr", "-f", "GPKG", "-clipsrc", boundary]
        if sql:
            command.extend(["-dialect", "SQLite", "-sql", sql])
        command.extend(["-nln", "kiinteistorajat", dests[0], inputs[0]])
        if layer:
            command.append(layer)
        run_command(command)
    return dests


@contextlib.contextmanager
def workflow_lock(path):
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise RuntimeError(f"workflow lock exists: {path}; if no run is active, remove it manually") from error
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(str(os.getpid()))
        yield
    finally:
        path.unlink()


def main():
    args = parse_args()
    data = args.data.resolve()
    if not (data / "source").is_dir():
        raise ValueError(f"source directory not found: {data / 'source'}")
    for folder in ("tmp", "output"):
        (data / folder).mkdir(parents=True, exist_ok=True)
    state_dir = data / "tmp" / ".workflow"
    state_dir.mkdir(exist_ok=True)
    with workflow_lock(state_dir / "lock"):
        execute(args, data, state_dir)


def execute(args, data, state_dir):
    rules = ordered_targets(args.targets)
    settings_path = state_dir / "settings.json"
    settings = dict(DEFAULTS)
    if settings_path.exists():
        settings.update(json.loads(settings_path.read_text(encoding="utf-8")))
    for key in DEFAULTS:
        value = getattr(args, key)
        if value is not None:
            settings[key] = value
    for key in ("dem_resolution", "dem_radius", "dense_resolution", "dense_radius", "contour_interval", "cell_size"):
        if not 0 < settings[key] < float("inf"):
            raise ValueError(f"{key} must be positive and finite")
    if settings["dem_window"] < 0 or settings["dense_window"] < 0 or settings["min_returns"] < 1:
        raise ValueError("window sizes must be nonnegative and min-returns at least 1")
    if not 0 <= settings["lower"] < settings["upper"] < float("inf"):
        raise ValueError("heights must satisfy 0 <= lower < upper")
    thresholds = settings["green_thresholds"]
    if not 0 <= thresholds[0] < thresholds[1] < thresholds[2] <= 1:
        raise ValueError("green thresholds must be strictly increasing between 0 and 1")
    if not all(0 <= settings[key] <= 1 for key in ("open_green_max", "open_canopy_max")):
        raise ValueError("open-area thresholds must be between 0 and 1")
    write_json(settings_path, settings)
    for index, rule in enumerate(rules, 1):
        prefix = f"[{index}/{len(rules)}] {rule}"
        inputs = source_inputs(data, rule)
        deps = [data / name for dep in RULES[rule] for name in OUTPUTS[dep]]
        if rule == "vegetation":
            deps.append(Path(__file__).with_name("vegetation.py").resolve())
        config = {name: settings[name] for name in SETTINGS.get(rule, ())}
        config_path = state_dir / f"{rule}.settings.json"
        write_json(config_path, config)
        deps.append(config_path)
        signature = {"inputs": {str(path): file_info(path) for path in [*inputs, *deps]},
                     "settings": config, "workflow": file_info(Path(__file__))}
        paths = [data / name for name in OUTPUTS[rule]]
        state_path = state_dir / f"{rule}.json"
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
        previous = state.get("outputs", {})
        pending = state.get("pending", {})
        current = {str(path.relative_to(data)): output_info(path) for path in paths if path.exists()}
        for path in paths:
            key = str(path.relative_to(data))
            if key in current and current[key] not in (previous.get(key), pending.get(key)):
                raise ValueError(f"refusing to overwrite an unowned or modified file: {path}")
        if state.get("signature") == signature and not pending and len(current) == len(paths) and current == previous:
            print(f"{prefix}: up to date", flush=True)
            continue
        print(f"{prefix}: generating", flush=True)
        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix=f".{rule}-", dir=data / "tmp") as name:
            staged = generate(rule, data, Path(name), inputs, settings)
            if len(staged) != len(paths) or not all(path.is_file() for path in staged):
                raise RuntimeError(f"{rule}: generation did not produce all expected files")
            if (source_inputs(data, rule) != inputs or
                    {str(path): file_info(path) for path in [*inputs, *deps]} != signature["inputs"] or
                    file_info(Path(__file__)) != signature["workflow"]):
                raise RuntimeError(f"{rule}: inputs changed during generation; retry")
            for path in paths:
                key = str(path.relative_to(data))
                if path.exists() and output_info(path) not in (previous.get(key), pending.get(key)):
                    raise ValueError(f"output changed during generation: {path}")
            state["pending"] = {str(path.relative_to(data)): output_info(temp)
                                for path, temp in zip(paths, staged)}
            write_json(state_path, state)
            for path, temp in zip(paths, staged):
                os.replace(temp, path)
            write_json(state_path, {"signature": signature,
                                    "outputs": {str(path.relative_to(data)): output_info(path) for path in paths}})
        print(f"{prefix}: done ({int(time.monotonic() - start)} s)", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        sys.exit(130)
