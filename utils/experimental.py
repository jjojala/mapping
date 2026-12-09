"""Experimental LiDAR-derived raster products."""

import heapq

import laspy
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import rowcol
from rasterio.warp import reproject

import vegetation


def grid(counts_path, boundary_path):
    with rasterio.open(counts_path) as src:
        counts = src.read()
        transform = src.transform
        if src.crs != vegetation.CRS_3067 or transform.b != 0 or transform.d != 0:
            raise ValueError("vegetation counts must be an unrotated EPSG:3067 grid")
    geometries = vegetation.load_boundary(boundary_path)
    inside = geometry_mask(geometries, counts.shape[1:], transform, invert=True)
    return counts, transform, inside


def grid_dem(path, shape, transform):
    dem = np.full(shape, vegetation.NODATA, dtype=np.float32)
    with rasterio.open(path) as src:
        if vegetation.horizontal_epsg(src.crs) != 3067:
            raise ValueError("DEM must have CRS EPSG:3067")
        reproject(rasterio.band(src, 1), dem, src_transform=src.transform, src_crs=src.crs,
                  src_nodata=src.nodata, dst_transform=transform, dst_crs=vegetation.CRS_3067,
                  dst_nodata=vegetation.NODATA, resampling=Resampling.average)
    return dem


def write_float(path, data, valid, transform):
    vegetation.write_raster(path, np.where(valid, data, vegetation.NODATA).astype(np.float32),
                            transform, vegetation.NODATA)


def write_rgba(path, image, valid, transform):
    image[~valid] = 0
    vegetation.write_raster(path, np.moveaxis(image.astype(np.uint8), -1, 0), transform)


def render_tpi(source, boundary, output):
    with rasterio.open(source) as src:
        data = src.read(1, masked=True)
        transform = src.transform
        valid = ~np.ma.getmaskarray(data)
    valid &= geometry_mask(vegetation.load_boundary(boundary), data.shape, transform, invert=True)
    if not valid.any():
        raise ValueError("no valid TPI cells inside boundary")
    values = data.filled(0)
    image = np.zeros((*data.shape, 4), dtype=np.uint8)
    image[values > 0, :3] = (230, 45, 20)
    image[values < 0, :3] = (20, 80, 240)
    image[:, :, 3] = (np.clip((np.abs(values) - 0.05) / 0.45, 0, 1) * 220).astype(np.uint8)
    write_rgba(output, image, valid, transform)


def ground_density(counts_path, boundary, image_path, numeric_path):
    counts, transform, inside = grid(counts_path, boundary)
    area = abs(transform.a * transform.e)
    density = counts[4].astype(np.float32) / area
    image = np.zeros((*inside.shape, 4), dtype=np.uint8)
    image[:, :, :3] = (220, 30, 180)
    image[:, :, 3] = np.where(density < 0.5, 210, np.where(density < 1, 150,
                                  np.where(density < 2, 70, 0)))
    write_float(numeric_path, density, inside, transform)
    write_rgba(image_path, image, inside, transform)


def point_product(mode, counts_path, boundary, dem_path, lidar_path, image_path, numeric_path, assume_crs=False):
    counts, transform, inside = grid(counts_path, boundary)
    height, width = inside.shape
    grid_elevation = grid_dem(dem_path, inside.shape, transform)
    valid = inside & (grid_elevation != vegetation.NODATA)
    maxima = np.full(inside.size, -np.inf, dtype=np.float32)
    sums = np.zeros(inside.size, dtype=np.float64)
    number = np.zeros(inside.size, dtype=np.uint32)
    with rasterio.open(dem_path) as dem, laspy.open(lidar_path) as lidar:
        crs = lidar.header.parse_crs()
        if crs is None and not assume_crs:
            raise ValueError(f"{lidar_path}: missing CRS; verify it and use --assume-epsg3067")
        if crs is not None and vegetation.horizontal_epsg(crs) != 3067:
            raise ValueError(f"{lidar_path}: expected EPSG:3067 point cloud CRS")
        if vegetation.horizontal_epsg(dem.crs) != 3067 or dem.transform.b or dem.transform.d:
            raise ValueError("DEM must be unrotated and in EPSG:3067")
        elevations = dem.read(1, masked=True).filled(np.nan)
        for points in lidar.chunk_iterator(1_000_000):
            x, y = np.asarray(points.x), np.asarray(points.y)
            rows, cols = (np.asarray(v) for v in rowcol(transform, x, y))
            dr, dc = (np.asarray(v) for v in rowcol(dem.transform, x, y))
            index = np.flatnonzero((rows >= 0) & (rows < height) & (cols >= 0) & (cols < width) &
                                   (dr >= 0) & (dr < dem.height) & (dc >= 0) & (dc < dem.width))
            rr, cc = rows[index], cols[index]
            classes = np.asarray(points.classification)[index]
            usable = inside[rr, cc] & ~np.asarray(points.withheld, dtype=bool)[index]
            flat = rr * width + cc
            if mode == "vegetation_height":
                z = np.asarray(points.z)[index] - elevations[dr[index], dc[index]]
                keep = usable & np.isin(classes, [1, 3, 4, 5]) & np.isfinite(z) & (z >= 0) & (z <= 50)
                np.maximum.at(maxima, flat[keep], z[keep])
            else:
                keep = usable & (classes == 2)
                np.add.at(sums, flat[keep], np.asarray(points.intensity)[index][keep])
                np.add.at(number, flat[keep], 1)
    image = np.zeros((*inside.shape, 4), dtype=np.uint8)
    if mode == "vegetation_height":
        values = maxima.reshape(inside.shape)
        valid &= np.isfinite(values) & (counts[5] == 0)
        if not valid.any():
            raise ValueError("no valid vegetation-height cells inside boundary")
        for lo, hi, color in ((0, 2, (255, 215, 0, 160)), (2, 5, (165, 210, 45, 170)),
                              (5, 15, (35, 155, 75, 180)), (15, 51, (0, 75, 50, 190))):
            image[(values >= lo) & (values < hi)] = color
    else:
        number = number.reshape(inside.shape)
        values = np.divide(sums.reshape(inside.shape), number, out=np.zeros(inside.shape), where=number > 0)
        valid = inside & (number >= 3)
        if not valid.any():
            raise ValueError("no cells contain at least three ground returns for intensity")
        low, high = np.percentile(values[valid], [2, 98])
        if high <= low:
            raise ValueError("ground intensity is constant and cannot be scaled")
        grey = (np.clip((values - low) / (high - low), 0, 1) * 255).astype(np.uint8)
        image[:, :, :3] = grey[:, :, None]
        image[:, :, 3] = 220
    write_float(numeric_path, values, valid, transform)
    write_rgba(image_path, image, valid, transform)


def accumulate_flow(dem, valid):
    h, w = valid.shape
    neighbors = [(dy, dx, 2 ** 0.5 if dy and dx else 1.0)
                 for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]
    filled = dem.copy()
    visited = np.zeros((h, w), bool)
    parent = np.full((h, w), -1, np.int64)
    rank = np.full((h, w), -1, np.int64)
    heap, order = [], []
    for r, c in zip(*np.where(valid)):
        if any(not (0 <= r + dy < h and 0 <= c + dx < w) or not valid[r + dy, c + dx]
               for dy, dx, _ in neighbors):
            visited[r, c] = True
            heapq.heappush(heap, (float(filled[r, c]), int(r), int(c)))
    while heap:
        z, r, c = heapq.heappop(heap)
        rank[r, c] = len(order)
        order.append((r, c))
        for dy, dx, _ in neighbors:
            nr, nc = r + dy, c + dx
            if 0 <= nr < h and 0 <= nc < w and valid[nr, nc] and not visited[nr, nc]:
                visited[nr, nc] = True
                filled[nr, nc] = max(float(dem[nr, nc]), z)
                parent[nr, nc] = r * w + c
                heapq.heappush(heap, (float(filled[nr, nc]), nr, nc))
    accum = np.ones((h, w), dtype=np.uint64)
    for r, c in reversed(order):
        best, slope_max = int(parent[r, c]), 0.0
        if best < 0:
            continue
        for dy, dx, dist in neighbors:
            nr, nc = r + dy, c + dx
            if 0 <= nr < h and 0 <= nc < w and valid[nr, nc] and rank[nr, nc] < rank[r, c]:
                slope = (float(filled[r, c]) - float(filled[nr, nc])) / dist
                if slope > slope_max:
                    best, slope_max = nr * w + nc, slope
        accum.flat[best] += accum[r, c]
    return accum


def flow(counts_path, boundary, dem_path, image_path, numeric_path):
    counts, transform, inside = grid(counts_path, boundary)
    dem = grid_dem(dem_path, inside.shape, transform)
    valid = inside & (dem != vegetation.NODATA) & np.isfinite(dem)
    if not valid.any():
        raise ValueError("no DEM coverage inside boundary for flow accumulation")
    accum = accumulate_flow(dem, valid)
    image = np.zeros((*inside.shape, 4), dtype=np.uint8)
    image[:, :, :3] = (0, 90, 245)
    image[:, :, 3] = np.where(accum >= 1000, 230, np.where(accum >= 300, 190,
                                   np.where(accum >= 100, 145, 0)))
    write_float(numeric_path, accum, valid, transform)
    write_rgba(image_path, image, valid, transform)
