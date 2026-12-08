#!/usr/bin/env python3
"""Create exploratory vegetation and open-area rasters from classified LAS/LAZ."""

import argparse
import json
import math
import sys
from pathlib import Path

import laspy
import numpy as np
import rasterio
from pyproj import CRS as PyprojCRS
from rasterio.crs import CRS
from rasterio.features import geometry_mask
from rasterio.transform import from_origin, rowcol
from rasterio.warp import transform_geom


CRS_3067 = CRS.from_epsg(3067)
NODATA = -9999.0
OUTPUTS = (
    "vegetation_green.tif",
    "vegetation_open.tif",
    "vegetation_ratio.tif",
    "canopy_ratio.tif",
    "vegetation_counts.tif",
)


def horizontal_epsg(crs):
    """Return the EPSG code of a CRS's horizontal component."""
    if crs is None:
        return None
    pyproj_crs = PyprojCRS.from_user_input(crs.to_wkt())
    if pyproj_crs.sub_crs_list:
        projected = [component for component in pyproj_crs.sub_crs_list
                     if getattr(component, "is_projected", False)]
        if projected:
            return projected[0].to_epsg()
    return pyproj_crs.to_epsg()


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--boundary", required=True, help="Polygon GeoJSON in EPSG:4326")
    parser.add_argument("--dem", required=True, help="Ground DEM in EPSG:3067")
    parser.add_argument("--output", required=True, help="Existing output directory")
    parser.add_argument("--temp", required=True, help="Existing directory for temporary ratio and count rasters")
    parser.add_argument("--cell-size", type=float, default=3.0, help="Grid cell size in metres")
    parser.add_argument("--lower", type=float, default=0.8, help="Running-height lower limit in metres")
    parser.add_argument("--upper", type=float, default=2.7, help="Running-height upper limit in metres")
    parser.add_argument("--min-returns", type=int, default=5, help="Minimum returns below upper limit")
    parser.add_argument("--green-thresholds", type=float, nargs=3, default=(0.2, 0.4, 0.6),
                        metavar=("LIGHT", "MEDIUM", "DARK"))
    parser.add_argument("--open-canopy-max", type=float, default=0.1,
                        help="Maximum fraction of returns at or above the upper limit")
    parser.add_argument("--open-green-max", type=float, default=0.1,
                        help="Maximum running-height ratio for an open-area candidate")
    parser.add_argument("--assume-epsg3067", action="store_true",
                        help="Accept LAS files with missing CRS as EPSG:3067")
    parser.add_argument("las", nargs="+", help="Original classified LAS/LAZ files")
    args = parser.parse_args()
    if not (math.isfinite(args.cell_size) and args.cell_size > 0):
        parser.error("--cell-size must be positive")
    if not (math.isfinite(args.lower) and math.isfinite(args.upper) and 0 <= args.lower < args.upper):
        parser.error("heights must satisfy 0 <= lower < upper")
    if args.min_returns < 1:
        parser.error("--min-returns must be at least 1")
    if not (0 <= args.green_thresholds[0] < args.green_thresholds[1] < args.green_thresholds[2] <= 1):
        parser.error("green thresholds must be strictly increasing values between 0 and 1")
    if not 0 <= args.open_canopy_max <= 1:
        parser.error("--open-canopy-max must be between 0 and 1")
    if not 0 <= args.open_green_max <= 1:
        parser.error("--open-green-max must be between 0 and 1")
    return args


def load_boundary(path):
    with open(path, encoding="utf-8") as source:
        data = json.load(source)
    if data.get("type") == "FeatureCollection":
        geometries = [feature.get("geometry") for feature in data.get("features", [])]
    elif data.get("type") == "Feature":
        geometries = [data.get("geometry")]
    else:
        geometries = [data]
    if not geometries or any(not geometry or geometry.get("type") not in ("Polygon", "MultiPolygon")
                             for geometry in geometries):
        raise ValueError("boundary must contain only Polygon or MultiPolygon geometries")
    return [transform_geom("EPSG:4326", CRS_3067, geometry) for geometry in geometries]


def make_grid(geometries, resolution):
    from rasterio.features import bounds

    extents = [bounds(geometry) for geometry in geometries]
    left = math.floor(min(e[0] for e in extents) / resolution) * resolution
    bottom = math.floor(min(e[1] for e in extents) / resolution) * resolution
    right = math.ceil(max(e[2] for e in extents) / resolution) * resolution
    top = math.ceil(max(e[3] for e in extents) / resolution) * resolution
    width = round((right - left) / resolution)
    height = round((top - bottom) / resolution)
    if width <= 0 or height <= 0:
        raise ValueError("boundary has empty extent")
    transform = from_origin(left, top, resolution, resolution)
    inside = geometry_mask(geometries, (height, width), transform, invert=True)
    if not inside.any():
        raise ValueError("boundary contains no grid cell centres; use a smaller cell size")
    return transform, inside


def accumulate(las_files, dem, transform, inside, lower, upper, assume_crs):
    shape = inside.shape
    counts = np.zeros((6, *shape), dtype=np.uint32)
    dem_values = dem.read(1, masked=True)
    dem_mask = np.ma.getmaskarray(dem_values)
    if dem.transform.b != 0 or dem.transform.d != 0:
        raise ValueError("rotated DEMs are not supported")

    for filename in las_files:
        print(f"Reading {filename}", file=sys.stderr)
        with laspy.open(filename) as source:
            crs = source.header.parse_crs()
            if crs is None and not assume_crs:
                raise ValueError(f"{filename}: missing CRS; verify it and use --assume-epsg3067")
            if crs is not None and horizontal_epsg(crs) != 3067:
                raise ValueError(f"{filename}: expected EPSG:3067, got {crs}")
            for points in source.chunk_iterator(1_000_000):
                x, y = np.asarray(points.x), np.asarray(points.y)
                rows, cols = rowcol(transform, x, y)
                rows, cols = np.asarray(rows), np.asarray(cols)
                dr, dc = rowcol(dem.transform, x, y)
                dr, dc = np.asarray(dr), np.asarray(dc)
                valid = ((rows >= 0) & (rows < shape[0]) & (cols >= 0) & (cols < shape[1]) &
                         (dr >= 0) & (dr < dem.height) & (dc >= 0) & (dc < dem.width))
                indices = np.flatnonzero(valid)
                if not len(indices):
                    continue
                indices = indices[inside[rows[indices], cols[indices]] &
                                  ~dem_mask[dr[indices], dc[indices]]]
                if not len(indices):
                    continue
                classification = np.asarray(points.classification)[indices]
                not_withheld = ~np.asarray(points.withheld, dtype=bool)[indices]
                height = np.asarray(points.z)[indices] - dem_values.data[dr[indices], dc[indices]]
                height[classification == 2] = 0
                eligible = np.isin(classification, [1, 2, 3, 4, 5]) & not_withheld & np.isfinite(height)
                flat = rows[indices] * shape[1] + cols[indices]
                selectors = (
                    eligible,
                    eligible & (height < upper),
                    eligible & (height >= lower) & (height < upper),
                    eligible & (height >= upper),
                    eligible & (classification == 2),
                    np.isin(classification, [6, 9]) & not_withheld,
                )
                for target, selected in zip(counts, selectors):
                    target += np.bincount(flat[selected], minlength=inside.size).reshape(shape).astype(np.uint32)
    return counts


def classify(counts, inside, min_returns, thresholds, open_canopy_max, open_green_max):
    total, below, running, canopy, ground, excluded = counts
    valid = inside & (below >= min_returns) & (excluded == 0)
    green_ratio = np.full(inside.shape, NODATA, dtype=np.float32)
    canopy_ratio = np.full(inside.shape, NODATA, dtype=np.float32)
    np.divide(running, below, out=green_ratio, where=valid)
    np.divide(canopy, total, out=canopy_ratio, where=valid)
    green = np.zeros((*inside.shape, 4), dtype=np.uint8)
    for threshold, color in zip(thresholds, ((183, 226, 145, 180), (87, 181, 90, 200), (0, 115, 55, 220))):
        green[valid & (green_ratio >= threshold)] = color
    opened = np.zeros_like(green)
    opened[valid & (ground > 0) & (green_ratio < thresholds[0]) &
           (green_ratio <= open_green_max) & (canopy_ratio <= open_canopy_max)] = (255, 225, 0, 180)
    return green_ratio, canopy_ratio, green, opened


def write_raster(path, data, transform, nodata=None, descriptions=None):
    bands = data if data.ndim == 3 else data[np.newaxis, ...]
    profile = dict(driver="GTiff", height=bands.shape[1], width=bands.shape[2],
                   count=bands.shape[0], dtype=bands.dtype, crs=CRS_3067,
                   transform=transform, compress="deflate", nodata=nodata)
    if bands.shape[0] == 4:
        profile.update(photometric="RGB", alpha="non-premultiplied")
    with rasterio.open(path, "w", **profile) as output:
        output.write(bands)
        if descriptions:
            output.descriptions = descriptions


def main():
    args = parse_args()
    out = Path(args.output)
    if not out.is_dir():
        raise ValueError("output directory must already exist")
    temp = Path(args.temp)
    if not temp.is_dir():
        raise ValueError("temp directory must already exist")
    if temp.resolve() == out.resolve():
        raise ValueError("output and temp directories must be different")
    outputs = [out / name for name in OUTPUTS[:2]] + [temp / name for name in OUTPUTS[2:]]
    existing = [str(path) for path in outputs if path.exists()]
    if existing:
        raise ValueError("refusing to overwrite: " + ", ".join(existing))
    paths = [Path(p).resolve() for p in args.las]
    if len(set(paths)) != len(paths):
        raise ValueError("duplicate LAS/LAZ input files")
    geometries = load_boundary(args.boundary)
    transform, inside = make_grid(geometries, args.cell_size)
    with rasterio.open(args.dem) as dem:
        if horizontal_epsg(dem.crs) != 3067:
            raise ValueError("DEM must have CRS EPSG:3067")
        counts = accumulate(paths, dem, transform, inside, args.lower, args.upper, args.assume_epsg3067)
    if not counts[0].any():
        raise ValueError("no usable points in the boundary with valid DEM coverage")
    ratio, canopy, green, opened = classify(counts, inside, args.min_returns,
                                             args.green_thresholds, args.open_canopy_max, args.open_green_max)
    if not np.any(ratio != NODATA):
        raise ValueError("no cells meet the minimum return count")
    write_raster(outputs[0], np.moveaxis(green, -1, 0), transform)
    write_raster(outputs[1], np.moveaxis(opened, -1, 0), transform)
    write_raster(outputs[2], ratio, transform, NODATA)
    write_raster(outputs[3], canopy, transform, NODATA)
    write_raster(outputs[4], counts, transform,
                 descriptions=("all", "below_upper", "running_height", "above_upper", "ground",
                               "building_or_water"))
    print(f"Created vegetation fieldwork layers in {out}")
    print(f"Created temporary vegetation rasters in {temp}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
