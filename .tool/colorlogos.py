#!/usr/bin/env python3
"""Make <team>/ornament-color.3mf: ornament.3mf with the logo split into one part per team color.
Needs rsvg-convert and: pip install numpy opencv-python-headless shapely mapbox-earcut"""
import glob, os, re, subprocess, sys, zipfile
import cv2, numpy as np, mapbox_earcut as earcut
from shapely import affinity
from shapely.geometry import Polygon
from shapely.ops import unary_union

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_COLOR = "#F2EFE9"
# outlines too thin to print cleanly are widened outward: folder -> (color, millimeters)
WIDEN = {"boston-red-sox-fenway-park": ("#FFFFFF", 0.15)}

def rgb(h):
    h = h.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)])

def palette(px, mask):
    """Exact colors present in the rendered logo, merging near-identical shades."""
    p = px[mask]
    packed = (p[:, 0] << 16) | (p[:, 1] << 8) | p[:, 2]
    uniq, counts = np.unique(packed, return_counts=True)
    found = []
    for _, v in sorted(zip(counts, uniq), key=lambda x: -x[0]):
        c = np.array([(v >> 16) & 255, (v >> 8) & 255, v & 255])
        if all(np.linalg.norm(c - o) > 45 for o in found):
            found.append(c)
    return found or [rgb("#000000")]

def color_regions(path):
    """Logo as {hex: geometry}, y up, in pixels. Regions never overlap."""
    svg = open(path).read()
    png = subprocess.run(["rsvg-convert", "-w", "4000", "--keep-aspect-ratio"], input=svg.replace("<svg ", '<svg shape-rendering="crispEdges" ', 1).encode(),
                         capture_output=True, check=True).stdout
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
    img = cv2.copyMakeBorder(img, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
    solid = (img[:, :, 3] > 127).astype(np.uint8)
    # drop the TM mark and specks
    n, lab, stat, _ = cv2.connectedComponentsWithStats(solid)
    for i in range(1, n):
        if stat[i, 4] < 0.035 * stat[1:, 4].max():
            solid[lab == i] = 0
    px = img[:, :, 2::-1].astype(int)
    opaque = (img[:, :, 3] == 255) & (solid > 0)
    colors = palette(px, opaque if opaque.any() else (solid > 0))
    index = np.argmin([np.linalg.norm(px - c, axis=2) for c in colors], axis=0)
    # slivers too thin to print join the neighboring color
    ys, xs = np.nonzero(solid)
    r = max(2, int(max(np.ptp(xs), np.ptp(ys)) / 16 * 0.04))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    cores = [cv2.morphologyEx(((index == i) & (solid > 0)).astype(np.uint8), cv2.MORPH_OPEN, kernel) for i in range(len(colors))]
    distance = [cv2.distanceTransform(1 - c, cv2.DIST_L2, 3) if c.any() else np.full(solid.shape, 1e9) for c in cores]
    index = np.argmin(distance, axis=0)

    regions, taken = {}, Polygon()
    order = sorted(range(len(colors)), key=lambda i: ((index == i) & (solid > 0)).sum())
    for i in order:
        mask = ((index == i) & (solid > 0)).astype(np.uint8) * 255
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        geo = Polygon()
        for c in contours:
            c = cv2.approxPolyDP(c, 2.0, True)[:, 0, :]
            if len(c) > 2:
                geo = geo.symmetric_difference(Polygon(c).buffer(0))
        geo = geo.difference(taken)
        if geo.area > (3 * r) ** 2:
            regions["#%02X%02X%02X" % tuple(colors[i])] = affinity.scale(geo, 1, -1, origin=(0, 0))
            taken = unary_union([taken, geo])
    return regions

def objects(model):
    return re.findall(r'<object id="(\d+)" type="model" name="([^"]+)"[^>]*>(.*?)</object>', model, re.S)

def footprint(body):
    v = [tuple(map(float, m)) for m in re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', body)]
    top = max(p[2] for p in v)
    tris = [[v[int(i)] for i in t] for t in re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', body)]
    return unary_union([Polygon([p[:2] for p in t]).buffer(1e-4) for t in tris if all(abs(p[2] - top) < 1e-3 for p in t)])

def outline(geo):
    return unary_union([Polygon(p.exterior) for p in getattr(geo, "geoms", [geo])])

def place(regions, parts):
    """Largest size and position near the old logo where the whole logo fits inside the field."""
    old = footprint(parts["Logo"]).bounds
    size, cx, cy = max(old[2] - old[0], old[3] - old[1]), (old[0] + old[2]) / 2, (old[1] + old[3]) / 2
    fence = footprint(parts["FieldFence"])
    field = outline(fence).difference(fence.buffer(0.5)).difference(outline(footprint(parts["Infield"])).buffer(0.5))
    whole = unary_union(list(regions.values()))
    x0, y0, x1, y1 = whole.bounds
    unit = affinity.scale(affinity.translate(whole, -(x0 + x1) / 2, -(y0 + y1) / 2), *[1 / max(x1 - x0, y1 - y0)] * 2, origin=(0, 0))
    offsets = sorted(((dx, dy) for dx in np.arange(-5, 5.1, 0.5) for dy in np.arange(-5, 5.1, 0.5)), key=lambda o: o[0] ** 2 + o[1] ** 2)
    for s in np.arange(size * 1.08, 6, -0.25):
        shape = affinity.scale(unit, s, s, origin=(0, 0)).simplify(0.05)
        for dx, dy in offsets:
            if field.contains(affinity.translate(shape, cx + dx, cy + dy)):
                k = s / max(x1 - x0, y1 - y0)
                return {c: affinity.translate(affinity.scale(affinity.translate(g, -(x0 + x1) / 2, -(y0 + y1) / 2), k, k, origin=(0, 0)),
                                              cx + dx, cy + dy) for c, g in regions.items()}, s
    raise SystemExit("logo does not fit")

def extrude(geo, z0=3.0, z1=4.2):
    V, T = [], []
    geo = geo.buffer(-0.008, join_style=2).simplify(0.006)
    rng = np.random.default_rng(1)
    for poly in getattr(geo, "geoms", [geo]):
        if poly.area < 0.05:
            continue
        poly = Polygon(poly.exterior, [h for h in poly.interiors if Polygon(h).area > 0.02])
        rings = [np.array(r.coords[:-1]) for r in [poly.exterior, *poly.interiors]]
        for i, r in enumerate(rings):  # outline anticlockwise, holes clockwise
            area = np.sum(r[:, 0] * np.roll(r[:, 1], -1) - np.roll(r[:, 0], -1) * r[:, 1])
            if (area > 0) != (i == 0):
                rings[i] = r[::-1]
        pts = np.vstack(rings)
        ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
        tri = earcut.triangulate_float64(pts + rng.uniform(-2e-6, 2e-6, pts.shape), ends).reshape(-1, 3)
        n, base = len(pts), len(V)
        V += [(x, y, z) for z in (z0, z1) for x, y in pts]
        for a, b, c in tri:
            (ax, ay), (bx, by), (cx, cy) = pts[a], pts[b], pts[c]
            if (bx - ax) * (cy - ay) - (cx - ax) * (by - ay) < 0:
                b, c = c, b
            T += [(base + a, base + c, base + b), (base + n + a, base + n + b, base + n + c)]
        start = 0
        for r in rings:
            for i in range(len(r)):
                a, b = base + start + i, base + start + (i + 1) % len(r)
                T += [(a, b, b + n), (a, b + n, a + n)]
            start += len(r)
    return V, T

def closed(T):
    edges = {}
    for t in T:
        for i in range(3):
            e = (t[i], t[(i + 1) % 3])
            edges[e] = edges.get(e, 0) + 1
    return all(n == 1 and edges.get((b, a)) == 1 for (a, b), n in edges.items())

def mesh_xml(V, T):
    return ("<mesh><vertices>" + "".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z}"/>' for x, y, z in V) +
            "</vertices><triangles>" + "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in T) + "</triangles></mesh>")

def build(folder):
    z = zipfile.ZipFile(f"{folder}/ornament.3mf")
    model = z.read("3D/3dmodel.model").decode()
    parts = {name: body for _, name, body in objects(model)}
    regions, size = place(color_regions(f"{folder}/logo.svg"), parts)
    if os.path.basename(folder) in WIDEN:
        color, extra = WIDEN[os.path.basename(folder)]
        logo = unary_union(list(regions.values()))
        regions[color] = regions[color].union(logo.buffer(extra).difference(logo))
    # rim, field and lettering use the darkest team color, so they share a filament with the logo
    trim = min(regions, key=lambda c: rgb(c) @ [0.3, 0.6, 0.1])
    if rgb(trim) @ [0.3, 0.6, 0.1] > 140:
        trim = "#1A1A1A"
    colors = [BASE_COLOR, trim] + [c for c in regions if c != trim]
    new = []
    for name in ["Base", "Rim", "FieldFence", "Infield", "Logo", "StadiumName", "VisitDate"]:
        if name != "Logo":
            new.append((name, 0 if name == "Base" else 1, parts[name]))
            continue
        for color, geo in regions.items():
            V, T = extrude(geo)
            if T:
                assert closed(T), f"{folder}: open mesh in {color}"
                new.append((f"Logo {color}", colors.index(color), mesh_xml(V, T)))
    res = '<basematerials id="100">' + "".join(f'<base name="{c}" displaycolor="{c}"/>' for c in colors) + "</basematerials>\n"
    res += "".join(f'<object id="{i}" type="model" name="{name}" pid="100" pindex="{k}">{body}</object>\n' for i, (name, k, body) in enumerate(new, 2))
    res += '<object id="1" type="model" name="Ornament"><components>' + "".join(f'<component objectid="{i}"/>' for i in range(2, 2 + len(new))) + "</components></object>\n"
    out = model[:model.index("<resources>")] + "<resources>\n" + res + '</resources>\n<build><item objectid="1"/></build>\n</model>\n'
    # filament number per part, read by Bambu Studio and OrcaSlicer
    settings = '<?xml version="1.0" encoding="UTF-8"?>\n<config><object id="1"><metadata key="name" value="Ornament"/><metadata key="extruder" value="1"/>' + "".join(
        f'<part id="{i}" subtype="normal_part"><metadata key="name" value="{name}"/><metadata key="extruder" value="{k + 1}"/></part>'
        for i, (name, k, _) in enumerate(new, 2)) + "</object></config>\n"
    with zipfile.ZipFile(f"{folder}/ornament-color.3mf", "w", zipfile.ZIP_DEFLATED) as o:
        for n in z.namelist():
            if n not in ("3D/3dmodel.model", "Metadata/thumbnail.png", "Metadata/model_settings.config"):
                data = z.read(n)
                if n == "_rels/.rels":
                    data = re.sub(rb"<Relationship [^>]*thumbnail\.png[^>]*/>", b"", data)
                o.writestr(n, data)
        o.writestr("3D/3dmodel.model", out)
        o.writestr("Metadata/model_settings.config", settings)
    return size, colors

if __name__ == "__main__":
    folders = [f"{ROOT}/{a}" for a in sys.argv[1:]] or sorted(os.path.dirname(f) for f in glob.glob(f"{ROOT}/*/ornament.3mf"))
    for folder in folders:
        size, colors = build(folder)
        print(f"{os.path.basename(folder):52s} logo {size:4.1f} mm  filaments {len(colors)}  {' '.join(colors[1:])}")
