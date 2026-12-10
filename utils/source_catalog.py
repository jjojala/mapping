"""Discover, classify and safely unpack source datasets."""

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
import zlib
from pathlib import Path, PurePosixPath

from osgeo import gdal, ogr

# Discovery expects unsupported datasets to return None rather than raise.
gdal.DontUseExceptions()
ogr.DontUseExceptions()


INDEX = "source-index.json"
KIND_ROLES = {
    "lidar": ("lidar", "ignore"),
    "raster": ("orthophoto", "false_color", "mapant", "ignore"),
    "vector": ("boundary", "osm", "terrain_database", "property_boundaries", "ignore"),
}
LEGACY_ROLES = {"orto": "orthophoto", "vaaravari": "false_color",
                "maastotietokanta": "terrain_database", "kiinteistot": "property_boundaries"}
SIDECARS = {".shx", ".dbf", ".prj", ".cpg", ".qix", ".pgw", ".wld", ".tfw",
            ".jgw", ".aux", ".ovr", ".proj4", ".xml"}


def fingerprint(path):
    st = path.stat()
    return {"size": st.st_size, "mtime_ns": st.st_mtime_ns}


def atomic_json(path, value):
    text = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(text)
        except BaseException:
            temporary.unlink()
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def unpack(archive, cache):
    digest = hashlib.sha256()
    with archive.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    dest = cache / digest.hexdigest()
    cache.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        seen = {}
        spellings = {}
        members = []
        for entry in z.infolist():
            name = entry.filename.replace("\\", "/")
            parts = PurePosixPath(name).parts
            mode = entry.external_attr >> 16
            if (not parts or name.startswith("/") or re.match(r"^[A-Za-z]:", name)
                    or any(part in (".", "..") or ":" in part for part in parts)
                    or any(part.endswith((" ", ".")) for part in parts) or stat.S_ISLNK(mode)):
                raise ValueError(f"{archive}: unsafe ZIP member {entry.filename!r}")
            key = "/".join(parts).casefold()
            if key in seen:
                raise ValueError(f"{archive}: duplicate ZIP member {entry.filename!r}")
            for i in range(1, len(parts) + 1):
                spelling = "/".join(parts[:i])
                previous = spellings.setdefault(spelling.casefold(), spelling)
                if previous != spelling:
                    raise ValueError(f"{archive}: case-colliding ZIP paths: {entry.filename!r}")
            seen[key] = entry.is_dir()
            members.append((entry, parts))
        for key in seen:
            parts = key.split("/")
            for i in range(1, len(parts)):
                if seen.get("/".join(parts[:i])) is False:
                    raise ValueError(f"{archive}: overlapping ZIP paths: {key}")
        if dest.exists():
            if dest.is_symlink() or any(p.is_symlink() for p in dest.rglob("*")):
                raise ValueError(f"ZIP cache contains a symlink: {dest}")
            expected = {"/".join(parts) for entry, parts in members if not entry.is_dir()}
            actual = {p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()}
            if actual != expected:
                raise ValueError(f"ZIP cache modified: {dest}; remove this cache directory and retry")
            for entry, parts in members:
                if entry.is_dir():
                    continue
                path = dest.joinpath(*parts)
                crc = 0
                with path.open("rb") as file:
                    for chunk in iter(lambda: file.read(1024 * 1024), b""):
                        crc = zlib.crc32(chunk, crc)
                if path.stat().st_size != entry.file_size or crc != entry.CRC:
                    raise ValueError(f"ZIP cache modified: {dest}; remove this cache directory and retry")
            return dest
        with tempfile.TemporaryDirectory(prefix=".unpack-", dir=cache) as directory:
            root = Path(directory)
            for entry, parts in members:
                target = root.joinpath(*parts)
                if entry.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(entry) as source, target.open("xb") as output:
                        shutil.copyfileobj(source, output)
            os.replace(root, dest)
    return dest


def probe(path):
    """Return kind, GDAL files, polygon layers and driver, or None."""
    with path.open("rb") as file:
        if file.read(4) == b"LASF":
            return "lidar", [path], [], "LAS"
    # GeoPackage stores its metadata internally; PAM can rewrite an aux.xml
    # merely on open and cause perpetual source-change detection.
    options = {"GDAL_PAM_ENABLED": "NO"} if path.suffix.lower() == ".gpkg" else {}
    with gdal.config_options(options):
        return probe_gdal(path)


def probe_gdal(path):
    gdal.PushErrorHandler("CPLQuietErrorHandler")
    try:
        dataset = gdal.OpenEx(str(path), gdal.OF_READONLY | gdal.OF_RASTER | gdal.OF_VECTOR)
    finally:
        gdal.PopErrorHandler()
    if dataset is None:
        return None
    driver = dataset.GetDriver().ShortName
    files = [Path(p).resolve() for p in (dataset.GetFileList() or [str(path)]) if Path(p).is_file()]
    layers = []
    for i in range(dataset.GetLayerCount()):
        layer = dataset.GetLayer(i)
        geom_type = ogr.GT_Flatten(layer.GetGeomType())
        if geom_type in (ogr.wkbPolygon, ogr.wkbMultiPolygon, ogr.wkbUnknown):
            layers.append(layer.GetName())
    kind = "vector" if dataset.GetLayerCount() else "raster"
    return kind, files or [path], layers, driver


def suggestion(kind, driver, path):
    hint = str(path).lower()
    if kind == "lidar":
        return "lidar"
    if kind == "vector":
        if driver == "OSM":
            return "osm"
        if "kiinteist" in hint:
            return "property_boundaries"
        if "maastotieto" in hint:
            return "terrain_database"
        if "boundary" in hint or "rajaus" in hint or "polygon" in hint:
            return "boundary"
        if "property" in hint:
            return "property_boundaries"
        if "terrain_database" in hint:
            return "terrain_database"
    if kind == "raster":
        for substring, role in (("false_color", "false_color"), ("vaaravari", "false_color"),
                                ("vääräväri", "false_color"), ("orthophoto", "orthophoto"),
                                ("orto", "orthophoto"), ("mapant", "mapant")):
            if substring in hint:
                return role
    return None


def candidates(common):
    source = common.data / "source"
    paths = sorted(source.rglob("*"))
    for path in paths:
        if path.is_symlink():
            raise ValueError(f"source symlink is not supported: {path}")
    raw = [p for p in paths if p.is_file() and p != source / INDEX]
    groups = []
    loose = []
    for path in raw:
        if path.suffix.lower() == ".zip":
            try:
                root = unpack(path, common.data / "tmp" / ".source-cache")
            except zipfile.BadZipFile as error:
                raise ValueError(f"{path}: invalid ZIP archive: {error}") from error
            files = sorted(p for p in root.rglob("*") if p.is_file())
            if any(p.suffix.lower() == ".zip" for p in files):
                raise ValueError(f"{path}: nested ZIP archives are not supported")
            groups.append((path, root, files))
        else:
            loose.append(path)
    groups.append((None, source, loose))
    found = []
    for archive, root, files in groups:
        consumed = set()
        for path in sorted(files, key=lambda p: (p.suffix.lower() in SIDECARS, str(p))):
            if path.resolve() in consumed:
                continue
            result = probe(path)
            if not result:
                print(f"Skipping unrecognized source file: {path}", flush=True)
                continue
            kind, dependencies, layers, driver = result
            consumed.update(p.resolve() for p in dependencies if p.resolve() != path.resolve())
            label = (f"{archive.relative_to(source).as_posix()}!{path.relative_to(root).as_posix()}"
                     if archive else path.relative_to(source).as_posix())
            originals = [archive] if archive else dependencies
            found.append({"id": label, "path": str(path.resolve()), "kind": kind, "driver": driver,
                          "layers": layers, "files": [str(p.resolve()) for p in dependencies],
                          "fingerprints": {str(p.resolve()): fingerprint(p) for p in originals}})
    return sorted(found, key=lambda x: x["id"])


def choose(entry, default):
    choices = KIND_ROLES[entry["kind"]]
    proposed = default if default in choices else suggestion(entry["kind"], entry["driver"], entry["id"])
    if proposed not in choices:
        proposed = None
    print(f"\n{entry['id']} ({entry['driver']}, {entry['kind']})", flush=True)
    print("Choices: " + ", ".join(choices), flush=True)
    if entry["kind"] == "raster":
        print("MapAnt rasters without a CRS are assumed to use EPSG:3067.", flush=True)
    while True:
        try:
            value = input(f"Type [{proposed or 'required'}]: ").strip().lower() or proposed
        except EOFError as error:
            raise ValueError("classification requires interactive input; run workflow.py classify") from error
        if value in choices:
            break
        print("Select one of the listed types.", flush=True)
    layer = None
    if value == "boundary":
        layers = entry["layers"]
        if len(layers) == 1:
            layer = layers[0]
        elif not layers:
            raise ValueError(f"{entry['id']}: no polygon layer found")
        else:
            print("Polygon layers: " + ", ".join(layers), flush=True)
            while True:
                try:
                    layer = input("Boundary layer name: ").strip()
                except EOFError as error:
                    raise ValueError("boundary layer selection requires interactive input") from error
                if layer in layers:
                    break
                print("Select one of the listed layers.", flush=True)
    return value, layer


def classify(common, review=False):
    source = common.data / "source"
    index_path = source / INDEX
    old = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    if old and (old.get("version") != 1 or not isinstance(old.get("datasets"), list)):
        raise ValueError(f"invalid source index: {index_path}")
    old_entries = {entry["id"]: entry for entry in old.get("datasets", [])}
    datasets = []
    for entry in candidates(common):
        previous = old_entries.get(entry["id"], {})
        previous_role = previous.get("role")
        previous_role = LEGACY_ROLES.get(previous_role, previous_role)
        if (not review and previous.get("fingerprints") == entry["fingerprints"]
                and previous.get("path") == entry["path"]):
            role, layer = previous_role, previous.get("layer")
            if role not in KIND_ROLES[entry["kind"]] or (role == "boundary" and layer not in entry["layers"]):
                raise ValueError(f"invalid classification for {entry['id']}; run classify --review")
        else:
            role, layer = choose(entry, previous_role)
        entry.update(role=role, layer=layer)
        datasets.append(entry)
    atomic_json(index_path, {"version": 1, "datasets": datasets})
    print(f"Source index: {index_path} ({len(datasets)} datasets)", flush=True)


def selected(common, role, single=False):
    path = common.data / "source" / INDEX
    index = json.loads(path.read_text(encoding="utf-8"))
    entries = [item for item in index["datasets"] if item["role"] == role]
    if not entries or (single and len(entries) != 1):
        raise ValueError(f"{path}: expected {'exactly one' if single else 'at least one'} "
                         f"{role} dataset, found {len(entries)}; run classify --review")
    return entries
