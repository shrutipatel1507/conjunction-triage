import re
import numpy as np
from config import CLASSES, STATION_KEYS, HBR_KM, TIER_RED, TIER_AMBER, LOSS_RED, LOSS_AMBER

# The three directions we measure error in.
AXES = ("radial", "in-track", "cross-track")


def rtn_matrix(r, v):
    """Columns are the R, T, N unit vectors in the inertial frame."""
    # R points away from Earth, N is sideways (perpendicular to the orbit), T points along the path.
    R = r / np.linalg.norm(r)
    N = np.cross(r, v)
    N /= np.linalg.norm(N)
    return np.column_stack([R, np.cross(N, R), N])


# Guess what kind of object it is from its name: station, debris or normal satellite.
def classify(name):
    n = name.upper()
    if any(re.search(r"\b" + k, n) for k in STATION_KEYS):
        return "station"
    return "debris" if re.search(r"\bDEB\b|R/B", n) else "payload"


# Uncertainty in km for each direction: starting value + growth x age, times the slider scale.
def sigmas(age_days, scale=1.0, cls="payload"):
    c = CLASSES[cls]
    return scale * (np.array(c["sigma0"]) + np.array(c["growth"]) * age_days)


# Advice text for each risk level (it's only advice, the operator decides).
ACTION = {"RED": "Prepare manoeuvre planning (advice only; the operator decides).",
          "AMBER": "Request new tracking / a fresh TLE.", "GREEN": "Monitor."}


# How valuable the more important of the two objects is.
def event_value(ev):
    return max(CLASSES[classify(n)]["value"] for n in ev["names"])


# Turn expected loss into HIGH / MEDIUM / LOW.
def loss_tier(loss):
    return "RED" if loss >= LOSS_RED else "AMBER" if loss >= LOSS_AMBER else "GREEN"


def foster_pc(miss, C2, hbr=HBR_KM, n_r=32, n_t=48):
    # Uncertainty enters via C2: both objects' RTN covariances (sigma grown with TLE age, times sigma_scale), summed and projected onto the encounter plane; a wider C2 spreads the probability mass, so Pc can rise for a big miss and fall for a small one.
    # Foster method: add up the probability over a small circle (the objects' size) by sampling lots of points inside it.
    x, w = np.polynomial.legendre.leggauss(n_r)
    r, wr = hbr * (x + 1) / 2, hbr * w / 2
    # Angles of the points around the circle.
    th = np.linspace(0, 2 * np.pi, n_t, endpoint=False)
    dx, dy = r[:, None] * np.cos(th) - miss, r[:, None] * np.sin(th)
    P = np.linalg.inv(C2)
    # How far each point is from the centre of the uncertainty cloud, measured in the cloud's own shape.
    q = P[0, 0] * dx**2 + 2 * P[0, 1] * dx * dy + P[1, 1] * dy**2
    # Height of the 2D bell curve (the 'cloud') at each point.
    pdf = np.exp(-q / 2) / (2 * np.pi * np.sqrt(np.linalg.det(C2)))
    return float(min(1.0, np.sum(pdf * r[:, None] * wr[:, None]) * 2 * np.pi / n_t))


def chan_pc(miss, C2, hbr):
    """Independent analytic Pc (Chan's series, equivalent-circle approximation for non-circular covariance)."""
    # A second, different formula for Pc, used only to double-check Foster.
    from scipy.stats import poisson
    w, V = np.linalg.eigh(C2)
    m = V.T @ np.array([miss, 0.0])
    u, v = hbr**2 / np.sqrt(w[0] * w[1]), float(m[0] ** 2 / w[0] + m[1] ** 2 / w[1])
    # The number is so tiny it would underflow, so the answer is basically zero.
    if v / 2 > 700:
        return 0.0
    k = np.arange(int(v / 2 + 12 * np.sqrt(v / 2 + 1) + 30))
    return float(min(1.0, np.sum(poisson.pmf(k, v / 2) * poisson.sf(k, u / 2))))


# HIGH / MEDIUM / LOW from the collision chance.
def tier(pc):
    return "RED" if pc >= TIER_RED else "AMBER" if pc >= TIER_AMBER else "GREEN"


def assess(ev, scale=1.0, hbr=None):
    """Encounter-plane geometry, combined covariance and Pc for one raw event at a sigma scale."""
    (r1, r2), (v1, v2) = ev["r"], ev["v"]
    if hbr is None:  # combined radius = sum of the two objects' assumed radii (demo events set their own)
        hbr = ev.get("hbr_km") or sum(CLASSES[classify(n)]["hbr"] for n in ev["names"])
    # Gap and relative speed between the two objects at the closest moment.
    rel, vrel = r2 - r1, v2 - v1
    # The 'encounter plane' is flat and perpendicular to the direction they fly at each other. We measure the miss in that plane.
    vh = vrel / np.linalg.norm(vrel)
    # Remove the part of the gap along the flight direction. What's left is the real miss.
    m3 = rel - rel.dot(vh) * vh
    miss = float(np.linalg.norm(m3))
    if miss > 1e-9:
        xh = m3 / miss
    else:  # exact hit: any in-plane axis works
        xh = np.cross(vh, [1.0, 0, 0] if abs(vh[0]) < 0.9 else [0, 1.0, 0])
        xh /= np.linalg.norm(xh)
    # P turns 3D numbers into 2D numbers on the encounter plane.
    P = np.vstack([xh, np.cross(vh, xh)])  # 2x3 projection onto encounter plane

    # Add up both objects' uncertainty (a 3x3 'covariance' = the shape of the fuzzy cloud).
    C3 = np.zeros((3, 3))
    parts = []  # (object index, axis, variance along miss direction)
    for k in range(2):
        Q = rtn_matrix(ev["r"][k], ev["v"][k])
        cdm = (ev.get("cdm") or [None, None])[k]  # real RTN covariance (km^2) replaces the assumed one
        C = scale**2 * cdm if cdm is not None else np.diag(sigmas(ev["age_days"][k], scale, classify(ev["names"][k])) ** 2)
        C3 += Q @ C @ Q.T
        parts += [(k, a, float(C[a, a] * xh.dot(Q[:, a]) ** 2)) for a in range(3)]
    # Flatten the combined cloud onto the encounter plane.
    C2 = P @ C3 @ P.T

    # The final collision chance, plus how many sigma away the miss is (Mahalanobis). A small number means a risky miss.
    pc = foster_pc(miss, C2, hbr)
    sig_m = float(np.sqrt(C2[0, 0]))
    maha = float(np.sqrt(np.array([miss, 0]) @ np.linalg.inv(C2) @ np.array([miss, 0])))
    return {"miss_km": miss, "miss3d_km": float(np.linalg.norm(rel)), "pc": pc, "tier": tier(pc),
            "sigma_miss_km": sig_m, "mahalanobis": maha, "C2": C2, "parts": parts, "hbr_km": hbr,
            "rel_speed_kms": float(np.linalg.norm(vrel))}


# Makes the 1, 2 and 3 sigma rings of the cloud for the chart.
def ellipses(C2, center, ks=(1, 2, 3)):
    w, V = np.linalg.eigh(C2)
    t = np.linspace(0, 2 * np.pi, 120)
    circle = np.vstack([np.cos(t), np.sin(t)])
    out = {}
    for k in ks:
        pts = V @ (k * np.sqrt(w)[:, None] * circle)
        out[k] = {"x": (pts[0] + center[0]).tolist(), "y": (pts[1] + center[1]).tolist()}
    return out


# We try the uncertainty from 0.5x up to 3x to see how much the answer depends on our assumption.
SWEEP_SCALES = np.linspace(0.5, 3.0, 11)


def sweep(ev):
    """Pc at each sigma scale plus the peak (max Pc, min Pc, scale at the peak)."""
    pcs = [assess(ev, float(s))["pc"] for s in SWEEP_SCALES]
    i = int(np.argmax(pcs))
    return {"scales": SWEEP_SCALES.tolist(), "pcs": pcs, "pc_max": pcs[i], "pc_min": min(pcs), "peak_scale": float(SWEEP_SCALES[i])}


def monte_carlo(a, n=2_000_000, seed=0, chunk=2_000_000):
    """Sample the relative position in the encounter plane and count hits. Inflates the radius only if hits would be too few."""
    # Monte Carlo = a check by brute force: throw millions of random positions and count how many land inside the circle.
    rng = np.random.default_rng(seed)
    hbr = a["hbr_km"]
    # If the real size gives too few hits, we try 10x and 100x bigger (and tell the user).
    for k in range(3):
        r = hbr * 10**k
        f = foster_pc(a["miss_km"], a["C2"], r)
        if f * n >= 100 or k == 2:
            break
    hits = 0
    for _ in range(n // chunk):
        # Random positions drawn from the uncertainty cloud.
        p = rng.multivariate_normal([a["miss_km"], 0.0], a["C2"], chunk)
        hits += int((np.hypot(p[:, 0], p[:, 1]) < r).sum())
    out = {"chan_pc": chan_pc(a["miss_km"], a["C2"], r), "foster_pc": f, "mc_pc": hits / n, "hits": hits, "samples": n, "radius_km": r, "inflated": k > 0}
    # Too few hits means the chance is too small to check this way.
    if hits < 20:
        out.update(mc_pc=None, rel_error=None, note=f"Pc too small for {n:,} samples (only {hits} hits); cannot verify by Monte Carlo.")
        return out
    # How far apart the two methods are, as a fraction.
    out["rel_error"] = abs(f - hits / n) / f
    out["note"] = (f"MC cannot resolve {hbr * 1000:.0f} m with this sample size; maths validated at {r * 1000:.0f} m." if k else "Real hard-body radius used.")
    return out
