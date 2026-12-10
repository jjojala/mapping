#!/usr/bin/env python3
"""Incrementally execute targets and their dependencies."""

import argparse
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, NamedTuple, Sequence

import mapping_tasks


class Rule(NamedTuple):
    dependencies: tuple
    outputs: tuple
    operation: type


RULES = {
    "classify": Rule((), (), mapping_tasks.Classify),
    "boundary": Rule(("classify",), ("output/boundary.gpkg",), mapping_tasks.Boundary),
    "merged": Rule(("classify",), ("tmp/merged.laz",), mapping_tasks.Merged),
    "ground": Rule(("boundary", "merged"), ("tmp/ground.laz",), mapping_tasks.Ground),
    "dem": Rule(("ground",), ("tmp/dem.tif",), mapping_tasks.Dem),
    "dem_contours": Rule(("ground",), ("tmp/dem_contours.tif",), mapping_tasks.ContourDem),
    "dem_dense": Rule(("ground",), ("tmp/dem_dense.tif",), mapping_tasks.DenseDem),
    "contours": Rule(("dem_contours",), ("output/contours.gpkg", "output/contours.omap"), mapping_tasks.Contours),
    "contours_dense": Rule(("dem_dense",), ("output/contours_dense.tif",), mapping_tasks.DenseContours),
    "hillshade": Rule(("dem_dense",), ("output/hillshade.tif",), mapping_tasks.Hillshade),
    "tri": Rule(("dem_dense",), ("output/tri.tif",), mapping_tasks.Tri),
    "vegetation": Rule(("boundary", "dem"), ("output/vegetation_green.tif", "output/vegetation_open.tif",
                                               "tmp/vegetation_ratio.tif", "tmp/canopy_ratio.tif",
                                               "tmp/vegetation_counts.tif"), mapping_tasks.Vegetation),
    "tpi": Rule(("boundary", "dem_dense"), ("output/tpi.tif", "tmp/tpi_dem_1m.tif",
                                               "tmp/tpi_numeric.tif"), mapping_tasks.Tpi),
    "ground_density": Rule(("boundary", "vegetation"), ("output/ground_density.tif",
                                                            "tmp/ground_density_numeric.tif"), mapping_tasks.GroundDensity),
    "vegetation_height": Rule(("boundary", "vegetation", "dem_dense", "merged"),
                              ("output/vegetation_height.tif", "tmp/vegetation_height_numeric.tif"),
                              mapping_tasks.VegetationHeight),
    "ground_intensity": Rule(("boundary", "vegetation", "dem_dense", "merged"),
                             ("output/ground_intensity.tif", "tmp/ground_intensity_numeric.tif"),
                             mapping_tasks.GroundIntensity),
    "flow_accumulation": Rule(("boundary", "vegetation", "dem_dense"),
                              ("output/flow_accumulation.tif", "tmp/flow_accumulation_numeric.tif"),
                              mapping_tasks.FlowAccumulation),
    "mapant": Rule(("boundary",), ("output/mapant.tif",), mapping_tasks.Mapant),
    "orthophoto": Rule(("boundary",), ("output/orthophoto.tif",), mapping_tasks.Orthophoto),
    "false_color": Rule(("boundary",), ("output/false_color.tif",), mapping_tasks.FalseColor),
    "osm": Rule(("boundary",), ("output/osm.gpkg",), mapping_tasks.Osm),
    "terrain_database": Rule(("boundary",), ("output/terrain_database.gpkg",), mapping_tasks.TerrainDatabase),
    "property_boundaries": Rule(("boundary",), ("output/property_boundaries.gpkg",), mapping_tasks.Properties),
}


class Context(NamedTuple):
    common: argparse.Namespace
    stage: Path
    inputs: list[Path]
    dependencies: dict[str, list[Path]]
    outputs: list[Path]
    settings: dict
    run_command: Callable[[Sequence[object]], None]
    report: Callable[[str], None]


def target_parser(name):
    parser = argparse.ArgumentParser(prog=f"{Path(sys.argv[0]).name} {name}",
                                     argument_default=argparse.SUPPRESS, allow_abbrev=False)
    RULES[name].operation.configure(parser)
    return parser


def argument_end(tokens, start, parser):
    """Find the next target, without treating an option's value as a target."""
    i = start
    while i < len(tokens):
        token = tokens[i]
        if token in RULES:
            break
        flag, separator, _ = token.partition("=")
        action = parser._option_string_actions.get(flag)
        if action and not separator:
            count = action.nargs
            if count is None:
                count = 1
            if not isinstance(count, int):
                raise ValueError(f"{flag}: variable-length options are not supported")
            i += count
        i += 1
    return i


def parse_args(argv=None):
    tokens = list(sys.argv[1:] if argv is None else argv)
    common_parser = argparse.ArgumentParser(
        description=__doc__, allow_abbrev=False,
        epilog="Targets: " + ", ".join(RULES) + ". Use TARGET --help for target options.")
    common_parser.add_argument("--data", type=Path, default=Path("data"),
                               help="data directory (default: data)")
    end = argument_end(tokens, 0, common_parser)
    common = common_parser.parse_args(tokens[:end])
    common.data = common.data.resolve()
    targets = {}
    while end < len(tokens):
        name = tokens[end]
        if name not in RULES:
            common_parser.error(f"unknown target: {name}")
        if name in targets:
            common_parser.error(f"target specified more than once: {name}")
        parser = target_parser(name)
        start = end + 1
        end = argument_end(tokens, start, parser)
        values = vars(parser.parse_args(tokens[start:end]))
        targets[name] = {key: value for key, value in values.items() if value is not None}
    if not targets:
        common_parser.error("at least one target is required")
    return common, targets


def ordered_targets(targets):
    result, seen, visiting = [], set(), set()

    def visit(name):
        if name in visiting:
            raise ValueError(f"cyclic dependency at {name}")
        if name in seen:
            return
        visiting.add(name)
        for dependency in RULES[name].dependencies:
            visit(dependency)
        visiting.remove(name)
        seen.add(name)
        result.append(name)

    for target in targets:
        visit(target)
    return result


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
    common, targets = parse_args()
    data = common.data
    if not (data / "source").is_dir():
        raise ValueError(f"source directory not found: {data / 'source'}")
    for folder in ("tmp", "output"):
        (data / folder).mkdir(parents=True, exist_ok=True)
    state_dir = data / "tmp" / ".workflow"
    state_dir.mkdir(exist_ok=True)
    with workflow_lock(state_dir / "lock"):
        execute(common, targets, state_dir)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def data_signature(signature, operation):
    """Ignore code fingerprints stored by older workflow versions."""
    if signature is None:
        return None
    legacy_code = {str(path) for path in operation.code_dependencies()}
    return {key: ({path: info for path, info in value.items() if path not in legacy_code}
                  if key == "inputs" else value)
            for key, value in signature.items() if key not in ("workflow", "operation")}


def execute(common, targets, state_dir):
    data = common.data
    names = ordered_targets(targets)
    legacy = read_json(state_dir / "settings.json")
    configs = {}
    for name in names:
        rule = RULES[name]
        saved = read_json(state_dir / f"{name}.settings.json")
        configs[name] = rule.operation.settings(saved, legacy, targets.get(name, {}))
    for index, name in enumerate(names, 1):
        rule = RULES[name]
        operation = rule.operation
        prefix = f"[{index}/{len(names)}] {name}"
        if operation.always_run:
            ctx = Context(common, data / "tmp", [], {}, [], configs[name], run_command,
                          lambda message: print(f"{prefix}: {message}", flush=True))
            operation.run(ctx)
            continue
        inputs = operation.inputs(common)
        dependencies = {dep: [data / path for path in RULES[dep].outputs] for dep in rule.dependencies}
        deps = [path for paths in dependencies.values() for path in paths]
        config = configs[name]
        config_path = state_dir / f"{name}.settings.json"
        write_json(config_path, config)
        deps.append(config_path)
        common_settings = {key: str(value) if isinstance(value, Path) else value
                           for key, value in vars(common).items()}
        signature = {"inputs": {str(path): file_info(path) for path in [*inputs, *deps]},
                     "settings": config, "common": common_settings,
                     "operation_data": operation.signature_data(common)}
        paths = [data / path for path in rule.outputs]
        state_path = state_dir / f"{name}.json"
        state = read_json(state_path)
        previous, pending = state.get("outputs", {}), state.get("pending", {})
        current = {str(path.relative_to(data)): output_info(path) for path in paths if path.exists()}
        for path in paths:
            key = str(path.relative_to(data))
            if key in current and current[key] not in (previous.get(key), pending.get(key)):
                raise ValueError(f"refusing to overwrite an unowned or modified file: {path}")
        if (data_signature(state.get("signature"), operation) == signature and not pending
                and len(current) == len(paths) and current == previous):
            print(f"{prefix}: up to date", flush=True)
            continue
        print(f"{prefix}: generating", flush=True)
        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix=f".{name}-", dir=data / "tmp") as directory:
            stage = Path(directory)
            staged_paths = [stage / path.name for path in paths]
            ctx = Context(common, stage, inputs, dependencies, staged_paths, config, run_command,
                          lambda message: print(f"{prefix}: {message}", flush=True))
            staged = operation.run(ctx)
            if len(staged) != len(paths) or not all(path.is_file() for path in staged):
                raise RuntimeError(f"{name}: generation did not produce all expected files")
            if (operation.inputs(common) != inputs or
                    {str(path): file_info(path) for path in [*inputs, *deps]} != signature["inputs"] or
                    operation.signature_data(common) != signature["operation_data"]):
                raise RuntimeError(f"{name}: inputs changed during generation; retry")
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
    except (ValueError, OSError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        sys.exit(130)
