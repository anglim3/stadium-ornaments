#!/usr/bin/env python3
"""Make <team>/ornament-flush-color.3mf: face-down flush multi-color ornament.

Total thickness: 3.0 mm (z = 0..3.0), flat solid back at z = 3.0.
Color inlay depth: 0.8 mm (z = 0..0.8), completely flush on the build plate (z = 0.0),
mirrored in X so artwork and text read left-to-right when flipped over.
Base is a single watertight manifold solid with zero-overlap pockets for all artwork
and an isolated conformal DateBand so VisitDate can be swapped cleanly in set-date or JS.

Needs: numpy, shapely, mapbox-earcut (e.g. `uv run --with numpy --with shapely --with mapbox-earcut`).
"""
import glob, json, math, os, re, sys, zipfile
import numpy as np
import mapbox_earcut as earcut
from shapely import affinity
from shapely.geometry import Polygon
from shapely.ops import unary_union

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOTAL_Z = 3.0
INLAY_Z = 0.8

# Analytical Base + Rim geometry (identical across all 30 stadiums)
DISC_R = 40.0
RIM_INNER_R = 38.0
LOOP_CY = 42.5
LOOP_R = 5.0
LOOP_HOLE_R = 2.0

# Isolated DateBand ring sector (verified disjoint from Rim & all static art across all 30 parks)
DATE_R_IN = 26.5
DATE_R_OUT = 36.5
DATE_A0 = -145.0
DATE_A1 = -35.0
DATE_ARC_SEGS = 32

DATE_VERTS_MARKER = "<!--FLUSH_DATE_VERTS-->"
DATE_TRIS_MARKER = "<!--FLUSH_DATE_TRIS-->"


def ring_area(pts):
    """Signed area (>0 for CCW, <0 for CW)."""
    a = np.asarray(pts, dtype=np.float64)
    return 0.5 * float(np.sum(a[:, 0] * np.roll(a[:, 1], -1) - np.roll(a[:, 0], -1) * a[:, 1]))


def clean_ring(pts, tol=1e-5):
    """Remove consecutive near-duplicate vertices (matching MeshBuilder 1e-6 rounding)."""
    out = []
    for p in pts:
        rp = (round(float(p[0]), 6), round(float(p[1]), 6))
        if not out or abs(rp[0] - out[-1][0]) > tol or abs(rp[1] - out[-1][1]) > tol:
            out.append(rp)
    while len(out) > 1 and abs(out[0][0] - out[-1][0]) <= tol and abs(out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return out


def orient_ring(pts, ccw=True):
    pts = clean_ring(pts)
    if (ring_area(pts) > 0) != ccw:
        pts.reverse()
    return pts


def triangulate_2d(outer_ccw, holes_cw=()):
    """Triangulate a 2D polygon (outer CCW, holes CW) via mapbox_earcut. Returns (pts_2d, tris_ccw)."""
    rings = [orient_ring(outer_ccw, True)] + [orient_ring(h, False) for h in holes_cw]
    pts = np.vstack([np.asarray(r, dtype=np.float64) for r in rings])
    ends = np.cumsum([len(r) for r in rings], dtype=np.uint32)
    # Tiny deterministic jitter keeps earcut from dropping collinear ring vertices while preserving consistent winding
    rng = np.random.default_rng(1)
    tri = earcut.triangulate_float64(pts + rng.uniform(-1e-6, 1e-6, pts.shape), ends).reshape(-1, 3)
    total = 0.0
    out_tris = []
    for a, b, c in tri:
        a, b, c = int(a), int(b), int(c)
        (ax, ay), (bx, by), (cx, cy) = pts[a], pts[b], pts[c]
        total += (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
        out_tris.append((a, b, c))
    if total < 0:
        out_tris = [(a, c, b) for a, b, c in out_tris]
    return pts, out_tris


def closed_manifold(T):
    """Verify every directed half-edge occurs once and has an exact opposite half-edge."""
    edges = {}
    for a, b, c in T:
        if a == b or b == c or c == a:
            return False, "degenerate triangle"
        for u, v in ((a, b), (b, c), (c, a)):
            edges[(u, v)] = edges.get((u, v), 0) + 1
    bad = [(e, n) for e, n in edges.items() if n != 1 or edges.get((e[1], e[0])) != 1]
    if bad:
        return False, f"{len(bad)} unmatched/non-manifold edges, sample: {bad[:5]}"
    return True, "ok"


def signed_volume(V, T):
    vol = 0.0
    for a, b, c in T:
        ax, ay, az = V[a]
        bx, by, bz = V[b]
        cx, cy, cz = V[c]
        vol += (ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)) / 6.0
    return vol


class MeshBuilder:
    """Exact-coordinate deduplicating mesh builder for zero-gap conformal stitching."""
    def __init__(self):
        self.V = []
        self.T = []
        self._map = {}

    def v(self, x, y, z):
        key = (round(float(x), 6), round(float(y), 6), round(float(z), 6))
        idx = self._map.get(key)
        if idx is None:
            idx = len(self.V)
            self.V.append(key)
            self._map[key] = idx
        return idx

    def add_face_2d(self, outer_ccw, holes_cw, z, normal_up=True):
        pts, tris = triangulate_2d(outer_ccw, holes_cw)
        idxs = [self.v(p[0], p[1], z) for p in pts]
        for a, b, c in tris:
            ia, ib, ic = idxs[a], idxs[b], idxs[c]
            if ia == ib or ib == ic or ic == ia:
                continue
            self.T.append((ia, ib, ic) if normal_up else (ia, ic, ib))

    def add_wall(self, ring_pts, z_bot, z_top, closed=True):
        """Extrude vertical quad wall along ring_pts.
        Outward normal is to the RIGHT of ring_pts direction (so CCW outer ring -> outward;
        CW hole ring -> inward into the hole).
        """
        n = len(ring_pts)
        m = n if closed else n - 1
        for i in range(m):
            x0, y0 = ring_pts[i]
            x1, y1 = ring_pts[(i + 1) % n]
            b0 = self.v(x0, y0, z_bot)
            b1 = self.v(x1, y1, z_bot)
            t0 = self.v(x0, y0, z_top)
            t1 = self.v(x1, y1, z_top)
            if b0 == b1:
                continue
            self.T.append((b0, b1, t1))
            self.T.append((b0, t1, t0))


def analytic_rings():
    """Exact shared vertex chains for Base disc, hanging loop, loop hole, Rim, and DateBand."""
    # Exact intersection of x^2 + y^2 = 40^2 and x^2 + (y - 42.5)^2 = 5^2
    y_int = (DISC_R**2 - LOOP_R**2 + LOOP_CY**2) / (2.0 * LOOP_CY)
    x_int = math.sqrt(DISC_R**2 - y_int**2)
    p_left = (-x_int, y_int)
    p_right = (x_int, y_int)

    # Arc 1: main disc outer arc CCW from p_left around bottom to p_right (includes endpoints)
    a_left_disc = math.atan2(y_int, -x_int)       # ~96.02 deg
    a_right_disc = math.atan2(y_int, x_int) + 2.0 * math.pi  # ~443.98 deg
    n_arc1 = 240
    arc1 = [p_left] + [
        (DISC_R * math.cos(a_left_disc + (a_right_disc - a_left_disc) * i / n_arc1),
         DISC_R * math.sin(a_left_disc + (a_right_disc - a_left_disc) * i / n_arc1))
        for i in range(1, n_arc1)
    ] + [p_right]

    # Chord: short arc on r=40 CCW from p_right to p_left (across base of hanging loop, includes endpoints)
    a_right_s = math.atan2(y_int, x_int)
    a_left_s = math.atan2(y_int, -x_int)
    n_chord = 12
    chord = [p_right] + [
        (DISC_R * math.cos(a_right_s + (a_left_s - a_right_s) * i / n_chord),
         DISC_R * math.sin(a_right_s + (a_left_s - a_right_s) * i / n_chord))
        for i in range(1, n_chord)
    ] + [p_left]

    # Arc 2: hanging loop outer arc CCW from p_right around top (0, 47.5) to p_left (includes endpoints)
    a_right_loop = math.atan2(y_int - LOOP_CY, x_int)
    a_left_loop = math.atan2(y_int - LOOP_CY, -x_int)
    if a_left_loop <= a_right_loop:
        a_left_loop += 2.0 * math.pi
    n_arc2 = 48
    arc2 = [p_right] + [
        (LOOP_R * math.cos(a_right_loop + (a_left_loop - a_right_loop) * i / n_arc2),
         LOOP_CY + LOOP_R * math.sin(a_right_loop + (a_left_loop - a_right_loop) * i / n_arc2))
        for i in range(1, n_arc2)
    ] + [p_left]

    # Loop hole circle (CCW)
    n_hole = 48
    loop_hole_ccw = [
        (LOOP_HOLE_R * math.cos(2.0 * math.pi * i / n_hole),
         LOOP_CY + LOOP_HOLE_R * math.sin(2.0 * math.pi * i / n_hole))
        for i in range(n_hole)
    ]

    # Rim inner circle r=38 (CCW)
    n_rim_in = 256
    rim_inner_ccw = [
        (RIM_INNER_R * math.cos(2.0 * math.pi * i / n_rim_in),
         RIM_INNER_R * math.sin(2.0 * math.pi * i / n_rim_in))
        for i in range(n_rim_in)
    ]

    # DateBand ring sector (CCW)
    angs = [math.radians(DATE_A0 + (DATE_A1 - DATE_A0) * i / DATE_ARC_SEGS) for i in range(DATE_ARC_SEGS + 1)]
    date_band_ccw = (
        [(DATE_R_OUT * math.cos(a), DATE_R_OUT * math.sin(a)) for a in angs] +
        [(DATE_R_IN * math.cos(a), DATE_R_IN * math.sin(a)) for a in reversed(angs)]
    )

    return {
        "arc1": arc1,
        "chord": chord,
        "arc2": arc2,
        "loop_hole_ccw": loop_hole_ccw,
        "rim_inner_ccw": rim_inner_ccw,
        "date_band_ccw": date_band_ccw,
    }


def extract_footprint_mirrored(body):
    """Extract top-face 2D footprint from a raised 3MF object and mirror X -> -X."""
    v = [tuple(map(float, m)) for m in re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', body)]
    top = max(p[2] for p in v)
    tris = [[v[int(i)] for i in t] for t in re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', body)]
    polys = []
    for t in tris:
        if all(abs(p[2] - top) < 1e-3 for p in t):
            p = Polygon([(-q[0], q[1]) for q in t])
            if p.is_valid and p.area > 1e-9:
                polys.append(p.buffer(1e-4))
    geo = unary_union(polys).buffer(-1e-4)
    return clean_geo(geo)


def clean_geo(geo, min_area=0.02, min_hole=0.01, do_buffer0=True):
    """Drop degenerate slivers and tiny holes; normalize rings so vertices match identically."""
    if geo.is_empty:
        return []
    if do_buffer0:
        geo = geo.buffer(0)
    geoms = list(getattr(geo, "geoms", [geo]))
    out = []
    for g in geoms:
        if g.geom_type != "Polygon" or g.area < min_area:
            continue
        ext = clean_ring(list(g.exterior.coords)[:-1])
        if len(ext) < 3:
            continue
        holes = []
        for h in g.interiors:
            if Polygon(h).area >= min_hole:
                ch = clean_ring(list(h.coords)[:-1])
                if len(ch) >= 3:
                    holes.append(ch)
        out.append(Polygon(ext, holes))
    return out


def extrude_polys(polys, z0, z1):
    mb = MeshBuilder()
    for poly in polys:
        ext = orient_ring(list(poly.exterior.coords)[:-1], True)
        holes = [orient_ring(list(h.coords)[:-1], False) for h in poly.interiors]
        mb.add_face_2d(ext, holes, z0, normal_up=False)
        mb.add_face_2d(ext, holes, z1, normal_up=True)
        mb.add_wall(ext, z0, z1)
        for h in holes:
            mb.add_wall(h, z0, z1)
    return mb.V, mb.T


def glyph_loops(g):
    """Split a glyph's outline edges into outer (area > 0) and hole (area < 0) vertex-index rings."""
    v = g["v"]
    pts = [(v[2 * i], v[2 * i + 1]) for i in range(len(v) // 2)]
    e = g["e"]
    nxt = {e[i]: e[i + 1] for i in range(0, len(e), 2)}
    seen = set()
    outers, holes = [], []
    for start in nxt:
        if start in seen:
            continue
        loop, cur = [], start
        while cur not in seen:
            seen.add(cur)
            loop.append(cur)
            cur = nxt[cur]
        area = ring_area([pts[i] for i in loop])
        if area > 0:
            outers.append(loop)
        else:
            holes.append(loop)
    return pts, outers, holes


def build_flush_date(glyphs, text):
    """Build mirrored flush VisitDate (z=0..0.8) and the matching Base DateBand patch.

    Returns dict with:
      visit_V, visit_T: watertight VisitDate mesh at z=0..0.8
      base_V, base_T: dynamic Base vertices & triangles for DateBand (referencing date_band_ccw at z=0)
    """
    text = text.strip().replace("'", "\u2019").replace("\u2018", "\u2019").replace("\u201c", '"').replace("\u201d", '"')
    if not text:
        raise ValueError("Type a date.")
    if any(c not in glyphs for c in text):
        raise ValueError("Use plain letters, numbers and punctuation.")
    R = 33.0
    w = sum(glyphs[c]["a"] for c in text)
    # Measure arc advance near top of letters (R - 1.05*h) so inward-curved glyphs never touch
    h = min(5.0, (55.0 * R) / (w * R + 55.0 * 1.05))
    if h < 2.8:
        raise ValueError("That is too long to print legibly. Keep it to about 22 characters.")
    track = R / (R - 1.05 * h)

    # Build mirrored 2D coordinates of each glyph's vertices, triangles, outer loops, and inner counter loops
    visit_V = []
    visit_T = []
    # Also collect outer loops (CW in mirrored XY) and counter loops (CCW in mirrored XY) as 2D point lists
    # plus exact indices into visit_V for conformal Base pocket walls & ceiling
    outer_loops_xy = []      # list of [(x,y), ...] (CW in mirrored XY)
    outer_loops_vidx = []    # corresponding indices into visit_V (z=0 vertex index; z=0.8 is idx + n_char)
    counter_loops_xy = []    # list of [(x,y), ...] (CCW in mirrored XY)
    counter_loops_vidx = []
    ceiling_tris = []        # triangles at z=0.8 facing -Z, indexing into visit_V
    pocket_wall_tris = []    # vertical walls facing into pocket, indexing into visit_V

    s = -w * h * track / 2.0
    for c in text:
        g = glyphs[c]
        step = g["a"] * h * track
        half = g["a"] * h / 2.0
        a = 1.5 * math.pi + (s + step / 2.0) / R
        s += step
        if not g["v"]:
            continue
        pts, outers, holes = glyph_loops(g)
        cos, sin = math.cos(a), math.sin(a)
        n = len(pts)
        base = len(visit_V)
        xy = []
        for vx, vy in pts:
            lx = vx * h - half
            ly = vy * h
            # Original (x_orig, y_orig), then mirrored X -> -x_orig
            x_orig = R * cos - sin * lx - cos * ly
            y_orig = R * sin + cos * lx - sin * ly
            xy.append((round(-x_orig, 6), round(y_orig, 6)))
        for z in (0.0, INLAY_Z):
            for x, y in xy:
                visit_V.append((x, y, z))
        # VisitDate triangles (mirroring reversed 2D orientation: glyph tris (p,q,r) are CW in mirrored XY!)
        gt = g["t"]
        for i in range(0, len(gt), 3):
            p, q, r = gt[i], gt[i + 1], gt[i + 2]
            # VisitDate bottom at z=0 (-Z -> CW): (p, q, r)
            visit_T.append((base + p, base + q, base + r))
            # VisitDate top at z=0.8 (+Z -> CCW): (p, r, q)
            visit_T.append((base + n + p, base + n + r, base + n + q))
            # Base pocket ceiling at z=0.8 (-Z -> CW): (p, q, r)
            ceiling_tris.append((base + n + p, base + n + q, base + n + r))
        # VisitDate & Base pocket side walls along glyph edges (e)
        ge = g["e"]
        for i in range(0, len(ge), 2):
            p, q = ge[i], ge[i + 1]
            # VisitDate outward wall (edge p->q is CW for outer / CCW for hole in mirrored XY)
            visit_T.append((base + p, base + n + q, base + q))
            visit_T.append((base + p, base + n + p, base + n + q))
            # Base pocket wall (exact opposite winding!)
            pocket_wall_tris.append((base + p, base + q, base + n + q))
            pocket_wall_tris.append((base + p, base + n + q, base + n + p))
        for lp in outers:
            outer_loops_xy.append([xy[i] for i in lp])
            outer_loops_vidx.append([base + i for i in lp])
        for lp in holes:
            counter_loops_xy.append([xy[i] for i in lp])
            counter_loops_vidx.append([base + i for i in lp])

    return {
        "text": text,
        "height": h,
        "visit_V": visit_V,
        "visit_T": visit_T,
        "outer_loops_xy": outer_loops_xy,
        "outer_loops_vidx": outer_loops_vidx,
        "counter_loops_xy": counter_loops_xy,
        "counter_loops_vidx": counter_loops_vidx,
        "ceiling_tris": ceiling_tris,
        "pocket_wall_tris": pocket_wall_tris,
    }


def date_base_patch(date_band_ccw, date_band_base_indices, date_data, v_offset):
    """Build dynamic Base vertices & triangles inside DateBand for a given date_data.

    date_band_base_indices: vertex indices in Base for date_band_ccw at z=0.0.
    v_offset: index where date_data['visit_V'] starts when appended to Base vertices.
    Returns (extra_V, extra_T).
    """
    extra_V = list(date_data["visit_V"])
    extra_T = []

    # 1. DateBand bottom face (DateBand CCW minus glyph outer loops CW), normal -Z (CW)
    rings_xy = [date_band_ccw] + date_data["outer_loops_xy"]
    rings_idx = [list(date_band_base_indices)] + [[v_offset + i for i in lp] for lp in date_data["outer_loops_vidx"]]
    pts = np.vstack([np.asarray(r, dtype=np.float64) for r in rings_xy])
    flat_idx = [idx for r in rings_idx for idx in r]
    ends = np.cumsum([len(r) for r in rings_xy], dtype=np.uint32)
    tri = earcut.triangulate_float64(pts, ends).reshape(-1, 3)
    total = sum((pts[b][0] - pts[a][0]) * (pts[c][1] - pts[a][1]) - (pts[c][0] - pts[a][0]) * (pts[b][1] - pts[a][1]) for a, b, c in tri)
    for a, b, c in tri:
        a, b, c = int(a), int(b), int(c)
        # Flip CCW -> CW for normal -Z
        extra_T.append((flat_idx[a], flat_idx[c], flat_idx[b]) if total >= 0 else (flat_idx[a], flat_idx[b], flat_idx[c]))

    # 2. Positive bottom faces for glyph inner counters (inside 0, 8, A, e, etc.), normal -Z (CW)
    for lp_xy, lp_vidx in zip(date_data["counter_loops_xy"], date_data["counter_loops_vidx"]):
        cpts = np.asarray(lp_xy, dtype=np.float64)
        ends = np.array([len(cpts)], dtype=np.uint32)
        ctri = earcut.triangulate_float64(cpts, ends).reshape(-1, 3)
        ctotal = sum((cpts[b][0] - cpts[a][0]) * (cpts[c][1] - cpts[a][1]) - (cpts[c][0] - cpts[a][0]) * (cpts[b][1] - cpts[a][1]) for a, b, c in ctri)
        for a, b, c in ctri:
            a, b, c = int(a), int(b), int(c)
            extra_T.append((v_offset + lp_vidx[a], v_offset + lp_vidx[c], v_offset + lp_vidx[b]) if ctotal >= 0 else (v_offset + lp_vidx[a], v_offset + lp_vidx[b], v_offset + lp_vidx[c]))

    # 3. Pocket ceiling at z=0.8 (facing -Z) and pocket side walls
    for a, b, c in date_data["ceiling_tris"]:
        extra_T.append((v_offset + a, v_offset + b, v_offset + c))
    for a, b, c in date_data["pocket_wall_tris"]:
        extra_T.append((v_offset + a, v_offset + b, v_offset + c))

    return extra_V, extra_T


def mesh_xml(V, T, split_v=None, split_t=None):
    """Serialize mesh to 3MF XML, optionally inserting DATE_VERTS/TRIS markers at split indices."""
    v_strs = [f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in V]
    t_strs = [f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in T]
    if split_v is not None:
        v_strs.insert(split_v, DATE_VERTS_MARKER)
    if split_t is not None:
        t_strs.insert(split_t, DATE_TRIS_MARKER)
    return "<mesh><vertices>" + "".join(v_strs) + "</vertices><triangles>" + "".join(t_strs) + "</triangles></mesh>"


def build_flush(folder, glyphs, date_text="00/00/00", out_path=None):
    src = os.path.join(folder, "ornament-color.3mf")
    out = out_path or os.path.join(folder, "ornament-flush-color.3mf")
    with zipfile.ZipFile(src) as z:
        model = z.read("3D/3dmodel.model").decode()
        src_files = {n: z.read(n) for n in z.namelist()}

    mats = re.findall(r'<base name="([^"]+)" displaycolor="([^"]+)"', model)
    raw_objs = re.findall(r'<object id="(\d+)" type="model" name="([^"]+)" pid="100" pindex="(\d+)">(.*?)</object>', model, re.S)

    rings = analytic_rings()
    arc1 = rings["arc1"]
    chord = rings["chord"]
    arc2 = rings["arc2"]
    loop_hole_ccw = rings["loop_hole_ccw"]
    loop_hole_cw = list(reversed(loop_hole_ccw))
    rim_inner_ccw = rings["rim_inner_ccw"]
    rim_inner_cw = list(reversed(rim_inner_ccw))
    date_band_ccw = rings["date_band_ccw"]
    date_band_cw = list(reversed(date_band_ccw))

    # Build Rim (exact annulus r=38..40, z=0..0.8, sharing exact arc1 + chord + rim_inner vertices)
    rim_outer_ccw = arc1[:-1] + chord[:-1]
    rim_mb = MeshBuilder()
    rim_mb.add_face_2d(rim_outer_ccw, [rim_inner_cw], 0.0, normal_up=False)
    rim_mb.add_face_2d(rim_outer_ccw, [rim_inner_cw], INLAY_Z, normal_up=True)
    rim_mb.add_wall(rim_outer_ccw, 0.0, INLAY_Z)
    rim_mb.add_wall(rim_inner_cw, 0.0, INLAY_Z)
    ok, msg = closed_manifold(rim_mb.T)
    assert ok, f"{folder} Rim not closed: {msg}"

    # Extract mirrored static artwork footprints (FieldFence, Infield, Logo #HEX, StadiumName)
    inlay_parts = []       # (name, pindex, V, T)
    static_cut_polys = []  # polygons to subtract from Base inside r=38
    logo_raw = []

    for _, name, pindex, body in raw_objs:
        pindex = int(pindex)
        if name == "Base":
            continue
        if name == "Rim":
            inlay_parts.append((name, pindex, rim_mb.V, rim_mb.T))
            continue
        if name == "VisitDate":
            continue
        polys = extract_footprint_mirrored(body)
        V, T = extrude_polys(polys, 0.0, INLAY_Z)
        ok, msg = closed_manifold(T)
        assert ok, f"{folder} {name} not closed: {msg}"
        assert signed_volume(V, T) > 0, f"{folder} {name} inverted"
        inlay_parts.append((name, pindex, V, T))
        if name.startswith("Logo"):
            logo_raw.extend(polys)
        else:
            static_cut_polys.extend(polys)

    # Morphologically close Logo union by 0.025 mm so tiny 0.016 mm inter-color gaps don't trap white Base slivers
    if logo_raw:
        logo_closed = unary_union(logo_raw).buffer(0.025, join_style=2).buffer(-0.025, join_style=2)
        static_cut_polys.extend(clean_geo(logo_closed, min_area=0.05, min_hole=0.02))

    # Union all static interior cutouts inside r=38
    cut_geo = unary_union(static_cut_polys)
    cut_polys = clean_geo(cut_geo, min_area=0.02, min_hole=0.01)

    # Verify DateBand and RimInner are strictly disjoint from cut_geo
    rim_inner_poly = Polygon(rim_inner_ccw)
    date_band_poly = Polygon(date_band_ccw)
    assert rim_inner_poly.contains(unary_union(cut_polys)), f"{folder}: static cutout crosses RimInner"
    assert not unary_union(cut_polys).intersects(date_band_poly), f"{folder}: static cutout hits DateBand"

    # Build single-solid watertight Base mesh (z=0..3.0 with 0.8 mm pockets for Rim, cut_polys, and VisitDate)
    base_mb = MeshBuilder()

    # 1. Top face at z=TOTAL_Z (full disc + loop - loop_hole, normal +Z)
    top_outer_ccw = arc1[:-1] + arc2[:-1]
    base_mb.add_face_2d(top_outer_ccw, [loop_hole_cw], TOTAL_Z, normal_up=True)

    # 2. Upper outer wall along Arc1 (r=40 below loop): z=INLAY_Z..TOTAL_Z
    base_mb.add_wall(arc1, INLAY_Z, TOTAL_Z, closed=False)

    # 3. Full-height outer wall along Arc2 (loop outer): split at INLAY_Z to match Arc1/Chord junction vertices
    base_mb.add_wall(arc2, 0.0, INLAY_Z, closed=False)
    base_mb.add_wall(arc2, INLAY_Z, TOTAL_Z, closed=False)

    # 4. Full-height loop hole wall: z=0..TOTAL_Z
    base_mb.add_wall(loop_hole_cw, 0.0, TOTAL_Z, closed=True)

    # 5. LoopTab bottom face at z=0 (bounded by Arc2 + reversed(chord), hole=loop_hole, normal -Z)
    loop_tab_outer_ccw = arc2[:-1] + list(reversed(chord))[:-1]
    base_mb.add_face_2d(loop_tab_outer_ccw, [loop_hole_cw], 0.0, normal_up=False)

    # 6. Chord vertical wall between LoopTab and Rim pocket: z=0..INLAY_Z
    # Normal must point into Rim pocket (toward -Y / disc center), i.e., to the right of reversed(chord)
    base_mb.add_wall(list(reversed(chord)), 0.0, INLAY_Z, closed=False)

    # 7. Rim pocket ceiling at z=INLAY_Z (exact annulus r=38..40, normal -Z)
    base_mb.add_face_2d(rim_outer_ccw, [rim_inner_cw], INLAY_Z, normal_up=False)

    # 8. Rim inner vertical wall (r=38): z=0..INLAY_Z
    # Base interior is INSIDE r=38, so outward wall of Base interior points radially OUTWARD (right of rim_inner_ccw)
    base_mb.add_wall(rim_inner_ccw, 0.0, INLAY_Z, closed=True)

    # 9. Static interior cutout ceilings at z=INLAY_Z (normal -Z) and pocket side walls (z=0..INLAY_Z)
    for poly in cut_polys:
        ext = orient_ring(list(poly.exterior.coords)[:-1], True)
        holes = [orient_ring(list(h.coords)[:-1], False) for h in poly.interiors]
        base_mb.add_face_2d(ext, holes, INLAY_Z, normal_up=False)
        # Pocket wall around ext: Base is OUTSIDE ext, so Base's wall normal points INWARD (right of reversed(ext))
        base_mb.add_wall(list(reversed(ext)), 0.0, INLAY_Z, closed=True)
        # Pocket wall around each hole of cut_poly: Base is INSIDE the hole, so wall normal points OUTWARD (right of reversed(hole) = CCW)
        for h in holes:
            base_mb.add_wall(list(reversed(h)), 0.0, INLAY_Z, closed=True)

    # 10. Static BaseInnerBottom at z=0.0: (r<=38) \ cut_polys \ DateBand (normal -Z)
    # Build exact BaseInnerBottom using shapely difference (strictly preserves exact vertices of rim_inner, cut_polys, date_band!)
    inner_base_geo = rim_inner_poly.difference(unary_union(cut_polys)).difference(date_band_poly)
    inner_base_polys = clean_geo(inner_base_geo, min_area=0.005, min_hole=0.005, do_buffer0=False)
    for poly in inner_base_polys:
        ext = orient_ring(list(poly.exterior.coords)[:-1], True)
        holes = [orient_ring(list(h.coords)[:-1], False) for h in poly.interiors]
        base_mb.add_face_2d(ext, holes, 0.0, normal_up=False)

    # Record exact vertex indices of date_band_ccw at z=0.0 (already inserted by inner_base_polys!)
    date_band_indices = [base_mb.v(x, y, 0.0) for x, y in date_band_ccw]
    static_v_count = len(base_mb.V)
    static_t_count = len(base_mb.T)

    # 11. Build VisitDate + dynamic DateBand Base patch
    date_data = build_flush_date(glyphs, date_text)
    ok, msg = closed_manifold(date_data["visit_T"])
    assert ok, f"{folder} VisitDate not closed: {msg}"
    assert signed_volume(date_data["visit_V"], date_data["visit_T"]) > 0, f"{folder} VisitDate inverted"

    extra_V, extra_T = date_base_patch(date_band_ccw, date_band_indices, date_data, static_v_count)
    full_base_V = base_mb.V + extra_V
    full_base_T = base_mb.T + extra_T

    ok, msg = closed_manifold(full_base_T)
    assert ok, f"{folder} Base not closed: {msg}"
    vol = signed_volume(full_base_V, full_base_T)
    assert vol > 10000, f"{folder} Base unexpected volume: {vol}"

    # Assemble all parts in original material order
    trim_pindex = next(int(pi) for _, name, pi, _ in raw_objs if name == "VisitDate")
    ordered_parts = [("Base", 0, full_base_V, full_base_T, static_v_count, static_t_count)]
    for name, pi, V, T in inlay_parts:
        ordered_parts.append((name, pi, V, T, None, None))
    ordered_parts.append(("VisitDate", trim_pindex, date_data["visit_V"], date_data["visit_T"], None, None))

    # Store DateBand indices as compact metadata comment right before Base so web/ornament.js & set-date can splice cleanly
    meta_comment = f'<!--FLUSH_DATE_BAND:{",".join(map(str, date_band_indices))}-->\n'
    res = '<basematerials id="100">' + "".join(
        f'<base name="{name}" displaycolor="{dc}"/>' for name, dc in mats
    ) + "</basematerials>\n" + meta_comment

    for i, (name, pi, V, T, sv, st) in enumerate(ordered_parts, 2):
        res += f'<object id="{i}" type="model" name="{name}" pid="100" pindex="{pi}">{mesh_xml(V, T, sv, st)}</object>\n'
    res += '<object id="1" type="model" name="Ornament"><components>' + "".join(
        f'<component objectid="{i}"/>' for i in range(2, 2 + len(ordered_parts))
    ) + "</components></object>\n"

    head = model[:model.index("<resources>")]
    out_model = head + "<resources>\n" + res + '</resources>\n<build><item objectid="1"/></build>\n</model>\n'

    settings = '<?xml version="1.0" encoding="UTF-8"?>\n<config><object id="1"><metadata key="name" value="Ornament"/><metadata key="extruder" value="1"/>' + "".join(
        f'<part id="{i}" subtype="normal_part"><metadata key="name" value="{name}"/><metadata key="extruder" value="{pi + 1}"/></part>'
        for i, (name, pi, *_rest) in enumerate(ordered_parts, 2)
    ) + "</object></config>\n"

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as o:
        for n, data in src_files.items():
            if n in ("3D/3dmodel.model", "Metadata/thumbnail.png", "Metadata/model_settings.config"):
                continue
            if n == "_rels/.rels":
                data = re.sub(rb"<Relationship [^>]*thumbnail\.png[^>]*/>", b"", data)
            o.writestr(n, data)
        o.writestr("3D/3dmodel.model", out_model)
        o.writestr("Metadata/model_settings.config", settings)

    return out, len(full_base_T), vol


if __name__ == "__main__":
    glyphs = json.load(open(os.path.join(ROOT, "web", "glyphs.json")))
    folders = [os.path.join(ROOT, a) for a in sys.argv[1:]] or sorted(
        os.path.dirname(f) for f in glob.glob(os.path.join(ROOT, "*", "ornament-color.3mf"))
    )
    for folder in folders:
        out, ntris, vol = build_flush(folder, glyphs)
        print(f"{os.path.basename(folder):55s} OK  base_tris={ntris:6d}  base_vol={vol:8.1f} mm3")
