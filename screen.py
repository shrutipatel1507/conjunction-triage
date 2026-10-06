import numpy as np
from scipy.optimize import minimize_scalar
from scipy.spatial import cKDTree
from sgp4.api import SatrecArray, jday
from config import MISS_KM, HORIZON_H, STEP_S, MIN_VREL

# Earth's radius in km (we need it to turn orbit size into height).
RE = 6378.135


# SGP4 wants dates as Julian dates, so we convert normal dates here.
def _jd(dt):
    jd, fr = jday(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second + dt.microsecond / 1e6)
    return jd, fr


# We count how many pairs survive the first filter, so we can show it on the page.
stats = {"pairs": 0}
VMAX = 16.0  # km/s, upper bound on LEO relative speed


def screen(objs, start):
    """Find conjunctions with miss < MISS_KM within the horizon. Returns raw event dicts."""
    jd0, fr0 = _jd(start)
    # Time steps: every 60 seconds for 72 hours. Then we ask SGP4 for every object's position and speed at every step, all in one go.
    t = np.arange(0, HORIZON_H * 3600 + 1, STEP_S, dtype=float)
    err, pos, vel = SatrecArray([o["sat"] for o in objs]).sgp4(np.full_like(t, jd0), fr0 + t / 86400.0)
    # If SGP4 failed for an object (e.g. it already re-entered) we mark it so we can ignore it.
    ok = ~err.any(axis=1)
    pos[~ok] = 1e9 + 1e4 * np.arange(len(objs))[~ok, None, None]  # park failed objects far away
    # coarse filter: perigee/apogee shells must overlap within the miss threshold
    # Lowest point (perigee) and highest point (apogee) of every orbit, in km from Earth's centre.
    rp = np.array([o["sat"].a * (1 - o["sat"].ecco) * RE for o in objs])
    ra = np.array([o["sat"].a * (1 + o["sat"].ecco) * RE for o in objs])
    nor = np.array([o["norad"] for o in objs])
    # First quick filter: two objects can only meet if their height ranges overlap. 'allow' says which pairs are worth checking.
    allow = np.triu((rp[:, None] <= ra[None, :] + MISS_KM) & (rp[None, :] <= ra[:, None] + MISS_KM)
                    & ok[:, None] & ok[None, :] & (nor[:, None] != nor[None, :]), 1)
    stats["pairs"] = int(allow.sum())

    # time grid: at each step only pairs inside a radius a 30 s flight can close are examined
    # Search radius: how far apart two objects can be at one time step and still get under 20 km within the next 30 s.
    R = np.sqrt(MISS_KM**2 + (1.1 * VMAX * STEP_S / 2) ** 2)
    cand = {}
    # Go through every time step and look for pairs that are close to each other (a KD-tree finds neighbours fast).
    for k in range(1, len(t) - 1):
        pr = cKDTree(pos[:, k]).query_pairs(R, output_type="ndarray")
        if not len(pr):
            continue
        pr = pr[allow[pr[:, 0], pr[:, 1]]]
        if not len(pr):
            continue
        i, j = pr[:, 0], pr[:, 1]
        # Distance now (d), one step before (dm) and one step after (dp). The closest moment is where d is smaller than both.
        d = np.linalg.norm(pos[i, k] - pos[j, k], axis=1)
        dm = np.linalg.norm(pos[i, k - 1] - pos[j, k - 1], axis=1)
        dp = np.linalg.norm(pos[i, k + 1] - pos[j, k + 1], axis=1)
        # Carry on in a straight line to estimate how close they would really pass between two time steps.
        p, v = pos[j, k] - pos[i, k], vel[j, k] - vel[i, k]
        with np.errstate(invalid="ignore", divide="ignore"):
            miss = np.sqrt(np.maximum(d**2 - np.sum(p * v, axis=1) ** 2 / np.sum(v * v, axis=1), 0))  # straight-line estimate
        # Keep this pair if it's at a local minimum and the estimated miss is small enough.
        for a in np.nonzero((d < dm) & (d <= dp) & (miss < MISS_KM + 15))[0]:
            cand[(i[a], j[a], k)] = 1

    # Second step: for each candidate find the exact closest moment (the 60 s grid can miss it).
    events = []
    for i, j, k in cand:
        ev = _refine(objs[i], objs[j], jd0, fr0, t[k])
        if ev:
            events.append(ev)
    return events


# Position and speed of one satellite 'ts' seconds after the start.
def _state(sat, jd0, fr0, ts):
    e, r, v = sat.sgp4(jd0, fr0 + ts / 86400.0)
    return np.array(r), np.array(v)


# Fine-tune around the grid time to find the exact moment they are closest, then keep it only if the miss is small enough.
def _refine(o1, o2, jd0, fr0, tk, limit=MISS_KM):
    f = lambda ts: np.linalg.norm(_state(o1["sat"], jd0, fr0, ts)[0] - _state(o2["sat"], jd0, fr0, ts)[0])
    # Finds the time with the smallest distance, accurate to 0.01 s.
    res = minimize_scalar(f, bounds=(tk - STEP_S, tk + STEP_S), method="bounded", options={"xatol": 0.01})
    r1, v1 = _state(o1["sat"], jd0, fr0, res.x)
    r2, v2 = _state(o2["sat"], jd0, fr0, res.x)
    if res.fun >= limit or np.linalg.norm(v2 - v1) < MIN_VREL:
        return None
    # How old each TLE is at the closest-approach time (in days).
    tca_jd = jd0 + fr0 + res.x / 86400.0
    return {"names": (o1["name"], o2["name"]), "norad": (o1["norad"], o2["norad"]), "t_s": float(res.x),
            "r": (r1, r2), "v": (v1, v2), "age_days": (tca_jd - o1["epoch_jd"], tca_jd - o2["epoch_jd"])}


# Used by the 'Check a pair' page: closest approach for just two objects, even if it's far away.
def closest(o1, o2, start):
    """Closest approach of one pair over the horizon, whatever the distance (None if SGP4 fails or they co-orbit)."""
    jd0, fr0 = _jd(start)
    t = np.arange(0, HORIZON_H * 3600 + 1, STEP_S, dtype=float)
    err, pos, vel = SatrecArray([o1["sat"], o2["sat"]]).sgp4(np.full_like(t, jd0), fr0 + t / 86400.0)
    if err.any():
        return None
    p, v = pos[1] - pos[0], vel[1] - vel[0]
    d = np.linalg.norm(p, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        est = np.sqrt(np.maximum(d**2 - np.sum(p * v, axis=1) ** 2 / np.sum(v * v, axis=1), 0))  # straight-line miss per sample
    ks = np.nonzero((d[1:-1] < d[:-2]) & (d[1:-1] <= d[2:]))[0] + 1
    ks = ks[np.argsort(est[ks])][:20] if len(ks) else [int(np.argmin(d))]  # refine the most promising passes
    evs = [x for x in (_refine(o1, o2, jd0, fr0, t[k], limit=float("inf")) for k in ks) if x]
    return min(evs, key=lambda x: np.linalg.norm(x["r"][0] - x["r"][1]), default=None)
