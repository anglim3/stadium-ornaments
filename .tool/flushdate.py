"""Pure-stdlib date replacement for face-down flush 3MF templates (ornament-flush-color.3mf).

Zero external dependencies: mirrors the exact algorithm in web/ornament.js so CLI and browser
produce identical watertight manifold 3MF files.
"""
import json, math, os, re, zipfile

INLAY_Z = 0.8
DATE_VERTS_MARKER = "<!--FLUSH_DATE_VERTS-->"
DATE_TRIS_MARKER = "<!--FLUSH_DATE_TRIS-->"
DATE_BAND_RE = re.compile(r"<!--FLUSH_DATE_BAND:([0-9,]+)-->")
BASE_OBJ_RE = re.compile(r'(<object id="\d+" type="model" name="Base"[^>]*>)(.*?)(</object>)', re.S)
DATE_OBJ_RE = re.compile(r'(<object id="\d+" type="model" name="VisitDate"[^>]*>)(.*?)(</object>)', re.S)


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _point_in_tri(p, a, b, c):
    c1 = _cross(a, b, p)
    c2 = _cross(b, c, p)
    c3 = _cross(c, a, p)
    return c1 >= -1e-11 and c2 >= -1e-11 and c3 >= -1e-11


def _signed_area(pts):
    n = len(pts)
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))


def _bridge_hole(outer_pts, outer_idx, hole_pts, hole_idx):
    """Splice one CW hole into a CCW outer ring via a mutually visible bridge (Eberly algorithm)."""
    # Rightmost vertex M of the hole (max x, tie-break max y)
    m_i = max(range(len(hole_pts)), key=lambda i: (hole_pts[i][0], hole_pts[i][1]))
    mx, my = hole_pts[m_i]

    # Ray cast +X from M against edges of outer_pts where interior is on the left (a.y <= my <= b.y, b.y > a.y)
    best_x = float("inf")
    best_edge = None
    n = len(outer_pts)
    for i in range(n):
        a = outer_pts[i]
        b = outer_pts[(i + 1) % n]
        if a[1] <= my <= b[1] and b[1] > a[1]:
            t = (my - a[1]) / (b[1] - a[1])
            ix = a[0] + t * (b[0] - a[0])
            if ix >= mx - 1e-11 and ix < best_x:
                best_x = ix
                best_edge = (i, (i + 1) % n, ix)
        elif abs(a[1] - my) <= 1e-11 and a[0] >= mx - 1e-11 and a[0] < best_x:
            best_x = a[0]
            best_edge = (i, i, a[0])

    assert best_edge is not None, "hole ray-cast missed outer ring"
    ei, ej, ix = best_edge
    if ei == ej or abs(outer_pts[ei][0] - ix) <= 1e-11 and abs(outer_pts[ei][1] - my) <= 1e-11:
        q_i = ei
    elif abs(outer_pts[ej][0] - ix) <= 1e-11 and abs(outer_pts[ej][1] - my) <= 1e-11:
        q_i = ej
    else:
        # Pick the endpoint of (ei, ej) with larger x
        p_i = ei if outer_pts[ei][0] >= outer_pts[ej][0] else ej
        M = (mx, my)
        I = (ix, my)
        P = outer_pts[p_i]
        # Orient triangle (M, I, P) CCW for point-in-triangle test
        t_a, t_b, t_c = (M, I, P) if _cross(M, I, P) >= 0 else (M, P, I)
        q_i = p_i
        best_key = (float("inf"), float("inf"))
        for k in range(n):
            if k == p_i:
                continue
            pk = outer_pts[k]
            # Check reflex vertex (or any vertex) inside triangle (M, I, P)
            prev_p = outer_pts[(k - 1) % n]
            next_p = outer_pts[(k + 1) % n]
            if _cross(prev_p, pk, next_p) > 1e-11:
                continue
            if _point_in_tri(pk, t_a, t_b, t_c):
                dx, dy = pk[0] - mx, pk[1] - my
                dist2 = dx * dx + dy * dy
                if dist2 < 1e-18:
                    continue
                ang = abs(math.atan2(dy, dx))
                key = (ang, dist2)
                if key < best_key:
                    best_key = key
                    q_i = k

    # Splice: outer[0..q_i] + hole[m_i..] + hole[..m_i] + [hole[m_i]] + [outer[q_i]] + outer[q_i+1..]
    h_pts = hole_pts[m_i:] + hole_pts[:m_i] + [hole_pts[m_i]]
    h_idx = hole_idx[m_i:] + hole_idx[:m_i] + [hole_idx[m_i]]
    new_pts = outer_pts[: q_i + 1] + h_pts + [outer_pts[q_i]] + outer_pts[q_i + 1 :]
    new_idx = outer_idx[: q_i + 1] + h_idx + [outer_idx[q_i]] + outer_idx[q_i + 1 :]
    return new_pts, new_idx


def triangulate_polygon(outer_pts, outer_idx, holes=()):
    """Triangulate a CCW polygon with 0+ CW holes into CCW triangles of vertex indices."""
    pts = list(outer_pts)
    idx = list(outer_idx)
    if holes:
        ordered = sorted(holes, key=lambda h: max(p[0] for p in h[0]), reverse=True)
        for h_pts, h_idx in ordered:
            pts, idx = _bridge_hole(pts, idx, h_pts, h_idx)

    # Ear clipping on simple CCW polygon (pts, idx)
    n = len(pts)
    # Linked list of active vertex slots
    prev = [(i - 1) % n for i in range(n)]
    nxt = [(i + 1) % n for i in range(n)]
    alive = [True] * n
    remaining = n
    tris = []

    def same_xy(u, v):
        return abs(pts[u][0] - pts[v][0]) <= 1e-9 and abs(pts[u][1] - pts[v][1]) <= 1e-9

    def is_ear(i, strict=True):
        a, b, c = prev[i], i, nxt[i]
        pa, pb, pc = pts[a], pts[b], pts[c]
        cr = _cross(pa, pb, pc)
        if strict:
            if cr <= 1e-11:
                return False
        else:
            if cr < -1e-11:
                return False
        minx = min(pa[0], pb[0], pc[0]) - 1e-10
        maxx = max(pa[0], pb[0], pc[0]) + 1e-10
        miny = min(pa[1], pb[1], pc[1]) - 1e-10
        maxy = max(pa[1], pb[1], pc[1]) + 1e-10
        cur = nxt[c]
        while cur != a:
            pk = pts[cur]
            if minx <= pk[0] <= maxx and miny <= pk[1] <= maxy:
                if not (same_xy(cur, a) or same_xy(cur, b) or same_xy(cur, c)):
                    if _point_in_tri(pk, pa, pb, pc):
                        return False
            cur = nxt[cur]
        return True

    cur = 0
    for strict in (True, False):
        stalled = 0
        while remaining > 3 and stalled < remaining:
            if is_ear(cur, strict=strict):
                a, b, c = prev[cur], cur, nxt[cur]
                ia, ib, ic = idx[a], idx[b], idx[c]
                if ia != ib and ib != ic and ic != ia:
                    tris.append((ia, ib, ic))
                alive[b] = False
                nxt[a] = c
                prev[c] = a
                remaining -= 1
                cur = c
                stalled = 0
            else:
                cur = nxt[cur]
                stalled += 1
        if remaining <= 3:
            break

    if remaining == 3:
        a, b, c = prev[cur], cur, nxt[cur]
        ia, ib, ic = idx[a], idx[b], idx[c]
        if ia != ib and ib != ic and ic != ia:
            tris.append((ia, ib, ic))
    assert remaining <= 3, f"ear clipping did not finish ({remaining} vertices left)"
    return tris


def _glyph_loops(g):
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
        if _signed_area([pts[i] for i in loop]) > 0:
            outers.append(loop)
        else:
            holes.append(loop)
    return pts, outers, holes


def flush_date_geometry(glyphs, raw_text):
    text = raw_text.strip().replace("'", "\u2019").replace("\u2018", "\u2019").replace("\u201c", '"').replace("\u201d", '"')
    if not text:
        raise ValueError("Type a date.")
    if any(c not in glyphs for c in text):
        raise ValueError("Use plain letters, numbers and punctuation.")
    R = 33.0
    w = sum(glyphs[c]["a"] for c in text)
    h = min(5.0, (55.0 * R) / (w * R + 55.0 * 1.05))
    if h < 2.8:
        raise ValueError("That is too long to print legibly; shorten it (about 22 characters fit).")
    track = R / (R - 1.05 * h)

    visit_V = []
    visit_T = []
    outer_loops = []
    counter_loops = []
    ceiling_tris = []
    pocket_wall_tris = []

    s = -w * h * track / 2.0
    for c in text:
        g = glyphs[c]
        step = g["a"] * h * track
        half = g["a"] * h / 2.0
        a = 1.5 * math.pi + (s + step / 2.0) / R
        s += step
        if not g["v"]:
            continue
        pts, outers, holes = _glyph_loops(g)
        cos, sin = math.cos(a), math.sin(a)
        n = len(pts)
        base = len(visit_V)
        xy = []
        for vx, vy in pts:
            lx = vx * h - half
            ly = vy * h
            x_orig = R * cos - sin * lx - cos * ly
            y_orig = R * sin + cos * lx - sin * ly
            xy.append((round(-x_orig, 6), round(y_orig, 6)))
        for z in (0.0, INLAY_Z):
            for x, y in xy:
                visit_V.append((x, y, z))
        gt = g["t"]
        for i in range(0, len(gt), 3):
            p, q, r = gt[i], gt[i + 1], gt[i + 2]
            visit_T.append((base + p, base + q, base + r))
            visit_T.append((base + n + p, base + n + r, base + n + q))
            ceiling_tris.append((base + n + p, base + n + q, base + n + r))
        ge = g["e"]
        for i in range(0, len(ge), 2):
            p, q = ge[i], ge[i + 1]
            visit_T.append((base + p, base + n + q, base + q))
            visit_T.append((base + p, base + n + p, base + n + q))
            pocket_wall_tris.append((base + p, base + q, base + n + q))
            pocket_wall_tris.append((base + p, base + n + q, base + n + p))
        for lp in outers:
            outer_loops.append(([xy[i] for i in lp], [base + i for i in lp]))
        for lp in holes:
            counter_loops.append(([xy[i] for i in lp], [base + i for i in lp]))

    return {
        "text": text,
        "visit_V": visit_V,
        "visit_T": visit_T,
        "outer_loops": outer_loops,
        "counter_loops": counter_loops,
        "ceiling_tris": ceiling_tris,
        "pocket_wall_tris": pocket_wall_tris,
    }


def apply_flush_date(template_3mf, glyphs, date_text, out_3mf):
    """Write a dated flush 3MF from ornament-flush-color.3mf with zero overlap."""
    data = flush_date_geometry(glyphs, date_text)
    with zipfile.ZipFile(template_3mf) as z:
        model = z.read("3D/3dmodel.model").decode()
        files = {n: z.read(n) for n in z.namelist()}

    m_band = DATE_BAND_RE.search(model)
    if not m_band:
        raise ValueError("Template is not a flush ornament (missing FLUSH_DATE_BAND metadata)")
    band_indices = [int(x) for x in m_band.group(1).split(",")]

    m_base = BASE_OBJ_RE.search(model)
    base_open, base_body, base_close = m_base.group(1), m_base.group(2), m_base.group(3)
    if DATE_VERTS_MARKER not in base_body or DATE_TRIS_MARKER not in base_body:
        raise ValueError("Template Base mesh is missing date splice markers")

    v_prefix = base_body.split(DATE_VERTS_MARKER, 1)[0]
    t_prefix = base_body.split("</vertices>", 1)[1].split(DATE_TRIS_MARKER, 1)[0]
    static_verts = [
        (float(x), float(y))
        for x, y in re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="[^"]+"/>', v_prefix)
    ]
    v_offset = len(static_verts)
    band_pts = [static_verts[i] for i in band_indices]

    # Triangulate DateBand bottom face (CCW outer minus CW glyph outer loops), flip to CW for -Z
    holes = [(xy, [v_offset + i for i in idxs]) for xy, idxs in data["outer_loops"]]
    extra_T = [(a, c, b) for a, b, c in triangulate_polygon(band_pts, band_indices, holes)]

    # Positive bottom faces for glyph inner counters (inside 0, 8, A, e, ...), flip to CW for -Z
    for xy, idxs in data["counter_loops"]:
        c_tris = triangulate_polygon(xy, [v_offset + i for i in idxs])
        extra_T.extend((a, c, b) for a, b, c in c_tris)

    # Pocket ceiling (z=0.8, -Z) and pocket walls
    extra_T.extend((v_offset + a, v_offset + b, v_offset + c) for a, b, c in data["ceiling_tris"])
    extra_T.extend((v_offset + a, v_offset + b, v_offset + c) for a, b, c in data["pocket_wall_tris"])

    extra_v_xml = "".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in data["visit_V"])
    extra_t_xml = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in extra_T)
    new_base_body = (
        v_prefix + DATE_VERTS_MARKER + extra_v_xml + "</vertices>"
        + t_prefix + DATE_TRIS_MARKER + extra_t_xml + "</triangles></mesh>"
    )

    visit_v_xml = extra_v_xml
    visit_t_xml = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in data["visit_T"])
    new_visit_body = f"<mesh><vertices>{visit_v_xml}</vertices><triangles>{visit_t_xml}</triangles></mesh>"

    model = BASE_OBJ_RE.sub(lambda _: base_open + new_base_body + base_close, model, count=1)
    model = DATE_OBJ_RE.sub(lambda m: m.group(1) + new_visit_body + m.group(3), model, count=1)

    with zipfile.ZipFile(out_3mf, "w", zipfile.ZIP_DEFLATED) as o:
        for n, content in files.items():
            if n == "3D/3dmodel.model":
                o.writestr(n, model.encode())
            else:
                o.writestr(n, content)
    return out_3mf
