import numpy as np
from config import SIGMA0_RTN, GROWTH_RTN, HBR_KM, TIER_RED, TIER_AMBER

AXES = ("radial", "in-track", "cross-track")


def rtn_matrix(r, v):
    """Columns are the R, T, N unit vectors in the inertial frame."""
    R = r / np.linalg.norm(r)
    N = np.cross(r, v)
    N /= np.linalg.norm(N)
    return np.column_stack([R, np.cross(N, R), N])


def sigmas(age_days, scale=1.0):
    return scale * (np.array(SIGMA0_RTN) + np.array(GROWTH_RTN) * age_days)


def foster_pc(miss, C2, hbr=HBR_KM, n_r=32, n_t=48):
    # Uncertainty enters via C2: both objects' RTN covariances (sigma grown with TLE age, times sigma_scale), summed and projected onto the encounter plane; a wider C2 spreads the probability mass, so Pc can rise for a big miss and fall for a small one.
    x, w = np.polynomial.legendre.leggauss(n_r)
    r, wr = hbr * (x + 1) / 2, hbr * w / 2
    th = np.linspace(0, 2 * np.pi, n_t, endpoint=False)
    dx, dy = r[:, None] * np.cos(th) - miss, r[:, None] * np.sin(th)
    P = np.linalg.inv(C2)
    q = P[0, 0] * dx**2 + 2 * P[0, 1] * dx * dy + P[1, 1] * dy**2
    pdf = np.exp(-q / 2) / (2 * np.pi * np.sqrt(np.linalg.det(C2)))
    return float(min(1.0, np.sum(pdf * r[:, None] * wr[:, None]) * 2 * np.pi / n_t))


def tier(pc):
    return "RED" if pc >= TIER_RED else "AMBER" if pc >= TIER_AMBER else "GREEN"


def assess(ev, scale=1.0, hbr=HBR_KM):
    """Encounter-plane geometry, combined covariance and Pc for one raw event at a sigma scale."""
    (r1, r2), (v1, v2) = ev["r"], ev["v"]
    rel, vrel = r2 - r1, v2 - v1
    vh = vrel / np.linalg.norm(vrel)
    m3 = rel - rel.dot(vh) * vh
    miss = float(np.linalg.norm(m3))
    if miss > 1e-9:
        xh = m3 / miss
    else:  # exact hit: any in-plane axis works
        xh = np.cross(vh, [1.0, 0, 0] if abs(vh[0]) < 0.9 else [0, 1.0, 0])
        xh /= np.linalg.norm(xh)
    P = np.vstack([xh, np.cross(vh, xh)])  # 2x3 projection onto encounter plane

    C3 = np.zeros((3, 3))
    parts = []  # (object index, axis, variance along miss direction)
    for k in range(2):
        Q = rtn_matrix(ev["r"][k], ev["v"][k])
        s = sigmas(ev["age_days"][k], scale)
        C3 += Q @ np.diag(s**2) @ Q.T
        parts += [(k, a, float(s[a] ** 2 * xh.dot(Q[:, a]) ** 2)) for a in range(3)]
    C2 = P @ C3 @ P.T

    pc = foster_pc(miss, C2, hbr)
    sig_m = float(np.sqrt(C2[0, 0]))
    maha = float(np.sqrt(np.array([miss, 0]) @ np.linalg.inv(C2) @ np.array([miss, 0])))
    return {"miss_km": miss, "miss3d_km": float(np.linalg.norm(rel)), "pc": pc, "tier": tier(pc),
            "sigma_miss_km": sig_m, "mahalanobis": maha, "C2": C2, "parts": parts, "hbr_km": hbr,
            "rel_speed_kms": float(np.linalg.norm(vrel))}


def ellipses(C2, center, ks=(1, 2, 3)):
    w, V = np.linalg.eigh(C2)
    t = np.linspace(0, 2 * np.pi, 120)
    circle = np.vstack([np.cos(t), np.sin(t)])
    out = {}
    for k in ks:
        pts = V @ (k * np.sqrt(w)[:, None] * circle)
        out[k] = {"x": (pts[0] + center[0]).tolist(), "y": (pts[1] + center[1]).tolist()}
    return out


SWEEP_SCALES = np.linspace(0.5, 3.0, 11)


def sweep(ev):
    """Pc at each sigma scale plus the peak (max Pc, min Pc, scale at the peak)."""
    pcs = [assess(ev, float(s))["pc"] for s in SWEEP_SCALES]
    i = int(np.argmax(pcs))
    return {"scales": SWEEP_SCALES.tolist(), "pcs": pcs, "pc_max": pcs[i], "pc_min": min(pcs), "peak_scale": float(SWEEP_SCALES[i])}
