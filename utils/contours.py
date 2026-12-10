"""Classify and prepare contour lines for GIS and OpenOrienteering Mapper.

Copyright (C) 2018 Jari Ojala (jari.ojala@iki.fi)

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
"""

import math
import xml.etree.ElementTree as ET
from collections import defaultdict

import numpy as np
from osgeo import ogr, osr
from shapely import from_wkb, line_merge, to_wkb
from shapely.geometry import LineString, MultiLineString
from pyproj import CRS, Transformer


def classify_contour(elevation, interval, index_elevation=0.0):
    """Classify a contour relative to a shared index elevation."""
    relative = elevation - index_elevation

    def on_level(spacing):
        value = relative / spacing
        return math.isclose(value, round(value), abs_tol=1e-7, rel_tol=0)

    if on_level(interval * 5):
        return "INDEX"
    if on_level(interval):
        return "CONTOUR"
    if interval >= 5 and on_level(interval / 2):
        return "FORMLINE"
    return "UTIL"


def merged_lines(lines, tolerance):
    if len(lines) == 1:
        merged = lines[0]
    else:
        merged = line_merge(MultiLineString(lines))
    for line in (merged.geoms if merged.geom_type == "MultiLineString" else [merged]):
        simplified = line.simplify(tolerance, preserve_topology=True)
        if line.is_ring and not simplified.is_ring:
            simplified = line
        if simplified.is_empty or len(simplified.coords) < 2:
            raise ValueError("contour simplification produced an invalid line")
        yield simplified


def bezier_points(line):
    """Return cubic segment controls, using neighboring points for tangents."""
    points = list(line.coords)
    closed = points[0] == points[-1]
    unique = points[:-1] if closed else points
    tangents = []
    for i, point in enumerate(unique):
        previous = unique[(i - 1) % len(unique)] if closed or i else point
        following = unique[(i + 1) % len(unique)] if closed or i + 1 < len(unique) else point
        dx, dy = following[0] - previous[0], following[1] - previous[1]
        length = math.hypot(dx, dy)
        tangents.append((dx / length, dy / length) if length else (0.0, 0.0))
    result = []
    count = len(unique) if closed else len(unique) - 1
    for i in range(count):
        j = (i + 1) % len(unique)
        a, b = unique[i], unique[j]
        distance = math.dist(a, b) * 0.390524291729
        result.append((a, (a[0] + distance * tangents[i][0], a[1] + distance * tangents[i][1]),
                       (b[0] - distance * tangents[j][0], b[1] - distance * tangents[j][1]), b))
    return result


def split_bezier(segment, t):
    a, b, c = (1 - t) * segment[:-1] + t * segment[1:]
    d, e = (1 - t) * np.array([a, b]) + t * np.array([b, c])
    middle = (1 - t) * d + t * e
    return np.array([segment[0], a, d, middle]), np.array([middle, e, c, segment[3]])


def bezier_section(segment, start, end):
    left, _ = split_bezier(segment, end)
    if start == 0:
        return left
    return split_bezier(left, start / end)[1]


def fit_bezier_span(segments, tolerance):
    """Fit one tangent-preserving cubic, bounding error with Bernstein controls."""
    origin = segments[0, 0]
    source = segments - origin
    lengths = np.linalg.norm(np.diff(source, axis=1), axis=2).sum(axis=1)
    if np.any(lengths <= 0):
        return None
    boundaries = np.concatenate(([0.0], np.cumsum(lengths) / lengths.sum()))
    first = source[0, 1] - source[0, 0]
    last = source[-1, 2] - source[-1, 3]
    first_length, last_length = np.linalg.norm(first), np.linalg.norm(last)
    if first_length == 0 or last_length == 0:
        return None
    first, last = first / first_length, last / last_length
    local_t = np.linspace(0, 1, 7)
    local_basis = np.array([(1 - local_t) ** 3, 3 * local_t * (1 - local_t) ** 2,
                            3 * local_t ** 2 * (1 - local_t), local_t ** 3]).T
    samples = (local_basis @ source).reshape(-1, 2)
    t = (boundaries[:-1, None] + np.diff(boundaries)[:, None] * local_t).ravel()
    b1, b2 = 3 * t * (1 - t) ** 2, 3 * t ** 2 * (1 - t)
    base = (b2 + t ** 3)[:, None] * source[-1, 3]
    matrix = np.stack((b1[:, None] * first, b2[:, None] * last), axis=-1).reshape(-1, 2)
    handles, _, rank, _ = np.linalg.lstsq(matrix, (samples - base).ravel(), rcond=None)
    if rank < 2 or not np.isfinite(handles).all() or np.any(handles < 0):
        return None
    candidate = np.array([source[0, 0], handles[0] * first,
                          source[-1, 3] + handles[1] * last, source[-1, 3]])
    for i, original in enumerate(source):
        section = bezier_section(candidate, boundaries[i], boundaries[i + 1])
        # A cubic difference is a convex combination of its control differences.
        if np.max(np.linalg.norm(section - original, axis=1)) > tolerance:
            return None
    return candidate + origin


def simplify_beziers(segments, tolerance):
    """Reduce cubic segments against the original curve, not successive fits."""
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("Bezier simplification must be nonnegative and finite")
    if tolerance == 0 or len(segments) < 2:
        return segments
    source = np.asarray(segments, dtype=float)
    count = len(source)
    closed = np.array_equal(source[0, 0], source[-1, 3])
    if closed and count < 3:
        return segments
    # Keep at least three anchors on closed contours, including their seam.
    edges = [0, count // 3, 2 * count // 3, count] if closed else [0, count]
    pending = list(reversed(list(zip(edges, edges[1:]))))
    result = []
    while pending:
        start, end = pending.pop()
        if end - start == 1:
            result.append(source[start])
            continue
        fitted = fit_bezier_span(source[start:end], tolerance)
        if fitted is not None:
            result.append(fitted)
        else:
            middle = (start + end) // 2
            pending.extend(((middle, end), (start, middle)))
    return result


def write_mapper(path, features, spatial_ref, scale, bezier_simplify=0.08):
    # Mapper needs only horizontal positioning, not vertical datum grids.
    crs = CRS.from_wkt(spatial_ref.ExportToWkt()).to_2d()
    if not crs.is_projected or not all(math.isclose(a.unit_conversion_factor, 1.0) for a in crs.axis_info[:2]):
        raise ValueError("contour CRS must use projected metre coordinates")
    bounds = [line.bounds for _, _, line in features]
    if not bounds:
        raise ValueError("DEM produced no contours")
    origin_x = (min(b[0] for b in bounds) + max(b[2] for b in bounds)) / 2
    origin_y = (min(b[1] for b in bounds) + max(b[3] for b in bounds)) / 2
    root = ET.Element("map", xmlns="http://openorienteering.org/apps/mapper/xml/v2", version="9")
    ET.SubElement(root, "notes").text = "Generated contours; verify geometry and symbols before mapping."
    georef = ET.SubElement(root, "georeferencing", scale=str(int(scale)), auxiliary_scale_factor="1")
    authority = crs.to_authority()
    projected = ET.SubElement(georef, "projected_crs",
                              id="EPSG" if authority and authority[0] == "EPSG" else "PROJ.4")
    horizontal_ref = osr.SpatialReference()
    horizontal_ref.ImportFromWkt(crs.to_wkt())
    ET.SubElement(projected, "spec", language="PROJ.4").text = horizontal_ref.ExportToProj4()
    if authority and authority[0] == "EPSG":
        ET.SubElement(projected, "parameter").text = authority[1]
    ET.SubElement(projected, "ref_point", x=str(origin_x), y=str(origin_y))
    longitude, latitude = Transformer.from_crs(crs, 4326, always_xy=True).transform(
        origin_x, origin_y, errcheck=True)
    geographic = ET.SubElement(georef, "geographic_crs", id="Geographic coordinates")
    ET.SubElement(geographic, "spec", language="PROJ.4").text = "+proj=latlong +datum=WGS84"
    ET.SubElement(geographic, "ref_point_deg", lat=str(latitude), lon=str(longitude))
    colors = ET.SubElement(root, "colors", count="1")
    color = ET.SubElement(colors, "color", priority="0", name="Brown", c="0", m="0.56",
                          y="1", k="0.18", opacity="1")
    ET.SubElement(color, "cmyk", method="custom")
    ET.SubElement(color, "rgb", method="cmyk", r="0.82", g="0.36", b="0")
    barrier = ET.SubElement(root, "barrier", version="6", required="0.6.0")
    symbols = ET.SubElement(barrier, "symbols", count="4")
    classes = ("INDEX", "CONTOUR", "FORMLINE", "UTIL")
    for i, name in enumerate(classes):
        symbol = ET.SubElement(symbols, "symbol", type="2", id=str(i), code=str(i + 1), name=name)
        ET.SubElement(symbol, "line_symbol", color="0", line_width="250" if i == 0 else "140",
                      dashed="true" if name == "FORMLINE" else "false",
                      minimum_length="0", join_style="1", cap_style="0", start_offset="0",
                      end_offset="0", segment_length="4000", end_length="0",
                      show_at_least_one_symbol="true", minimum_mid_symbol_count="0",
                      minimum_mid_symbol_count_when_closed="0", dash_length="4000",
                      break_length="1000", dashes_in_group="1", in_group_break_length="500",
                      mid_symbols_per_spot="1", mid_symbol_distance="0")
    parts = ET.SubElement(barrier, "parts", count="1", current="0")
    part = ET.SubElement(parts, "part", name="Contours")
    objects = ET.SubElement(part, "objects", count=str(len(features)))

    def coordinate(point, flag=0):
        x = round((point[0] - origin_x) * 1000000 / scale)
        y = round((origin_y - point[1]) * 1000000 / scale)
        if abs(x) > 2147483647 or abs(y) > 2147483647:
            raise ValueError("contour coordinates exceed Mapper's coordinate range")
        return f"{x} {y}" + (f" {flag}" if flag else "") + ";"

    for elevation, category, line in features:
        obj = ET.SubElement(objects, "object", type="1", symbol=str(classes.index(category)))
        tags = ET.SubElement(obj, "tags")
        ET.SubElement(tags, "t", k="CLASS").text = category
        ET.SubElement(tags, "t", k="ELEVATION").text = str(elevation)
        segments = simplify_beziers(bezier_points(line), bezier_simplify * scale / 1000)
        entries = []
        for a, first, second, _ in segments:
            entries.extend((coordinate(a, 1), coordinate(first), coordinate(second)))
        entries.append(coordinate(segments[-1][3], 2 if line.is_ring else 0))
        ET.SubElement(obj, "coords", count=str(len(entries))).text = "".join(entries)
        pattern = ET.SubElement(obj, "pattern", rotation="0")
        ET.SubElement(pattern, "coord", x="0", y="0")
    templates = ET.SubElement(barrier, "templates", count="0", first_front_template="0")
    ET.SubElement(templates, "defaults", use_meters_per_pixel="true", meters_per_pixel="0", dpi="0", scale="0")
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def process(source, output, mapper_output, settings):
    dataset = ogr.Open(str(source))
    if dataset is None:
        raise ValueError(f"cannot open contours: {source}")
    layer = dataset.GetLayer(0)
    spatial_ref = layer.GetSpatialRef()
    if spatial_ref is None:
        raise ValueError("contours have no coordinate reference system")
    grouped = defaultdict(list)
    for feature in layer:
        geom = feature.GetGeometryRef()
        elevation = feature.GetField("elev")
        if geom is None or elevation is None or not math.isfinite(elevation):
            raise ValueError("contour is missing geometry or elevation")
        line = from_wkb(bytes(geom.ExportToWkb()))
        if line.geom_type != "LineString" or line.is_empty or len(line.coords) < 2:
            raise ValueError("contour must be a nonempty line")
        grouped[elevation].append(line)
    features = []
    for elevation, lines in sorted(grouped.items()):
        category = classify_contour(elevation, settings["map_interval"], settings["index_elevation"])
        features.extend((elevation, category, line) for line in merged_lines(lines, settings["simplify"]))
    write_mapper(mapper_output, features, spatial_ref, settings["map_scale"],
                 settings["bezier_simplify"])
    result = ogr.GetDriverByName("GPKG").CreateDataSource(str(output))
    if result is None:
        raise ValueError(f"cannot create contours: {output}")
    target = result.CreateLayer("contours", srs=spatial_ref, geom_type=ogr.wkbLineString)
    target.CreateField(ogr.FieldDefn("ELEVATION", ogr.OFTReal))
    target.CreateField(ogr.FieldDefn("CLASS", ogr.OFTString))
    for elevation, category, line in features:
        feature = ogr.Feature(target.GetLayerDefn())
        feature.SetField("ELEVATION", elevation)
        feature.SetField("CLASS", category)
        feature.SetGeometry(ogr.CreateGeometryFromWkb(to_wkb(line)))
        if target.CreateFeature(feature) != 0:
            raise RuntimeError("failed to write contour feature")
    result = None
