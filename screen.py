import numpy as np
from scipy.optimize import minimize_scalar
from sgp4.api import SatrecArray, jday
from config import MISS_KM, HORIZON_H, STEP_S, MIN_VREL

RE = 6378.135


def _jd(dt):
    jd, fr = jday(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second + dt.microsecond / 1e6)
    return jd, fr


def screen(objs, start):
    """Find conjunctions with miss < MISS_KM within the horizon. Returns raw event dicts."""
    jd0, fr0 = _jd(start)
    t = np.arange(0, HORIZON_H * 3600 + 1, STEP_S, dtype=float)
    err, pos, vel = SatrecArray([o["sat"] for o in objs]).sgp4(np.full_like(t, jd0), fr0 + t / 86400.0)
    ok = ~err.any(axis=1)
    rp = np.array([o["sat"].a * (1 - o["sat"].ecco) * RE for o in objs])
    ra = np.array([o["sat"].a * (1 + o["sat"].ecco) * RE for o in objs])

    events = []
    for i in range(len(objs)):
        if not ok[i]:
            continue
        # coarse filter: perigee/apogee shells must overlap within the miss threshold
        js = np.array([j for j in range(i + 1, len(objs))
                       if ok[j] and objs[j]["norad"] != objs[i]["norad"]
                       and rp[i] <= ra[j] + MISS_KM and rp[j] <= ra[i] + MISS_KM], dtype=int)
        if not len(js):
            continue
        dp = pos[js] - pos[i]
        d = np.linalg.norm(dp, axis=2)
        vr = np.linalg.norm(vel[js] - vel[i], axis=2)
        # grid minima, allowing for the true minimum falling between 60 s samples
        lim = np.sqrt(MISS_KM**2 + (1.5 * vr[:, 1:-1] * STEP_S / 2) ** 2)
        mins = (d[:, 1:-1] < d[:, :-2]) & (d[:, 1:-1] <= d[:, 2:]) & (d[:, 1:-1] < lim)
        for a, k in zip(*np.nonzero(mins)):
            ev = _refine(objs[i], objs[js[a]], jd0, fr0, t[k + 1])
            if ev:
                events.append(ev)
    return events


def _state(sat, jd0, fr0, ts):
    e, r, v = sat.sgp4(jd0, fr0 + ts / 86400.0)
    return np.array(r), np.array(v)


def _refine(o1, o2, jd0, fr0, tk):
    f = lambda ts: np.linalg.norm(_state(o1["sat"], jd0, fr0, ts)[0] - _state(o2["sat"], jd0, fr0, ts)[0])
    res = minimize_scalar(f, bounds=(tk - STEP_S, tk + STEP_S), method="bounded", options={"xatol": 0.01})
    r1, v1 = _state(o1["sat"], jd0, fr0, res.x)
    r2, v2 = _state(o2["sat"], jd0, fr0, res.x)
    if res.fun >= MISS_KM or np.linalg.norm(v2 - v1) < MIN_VREL:
        return None
    tca_jd = jd0 + fr0 + res.x / 86400.0
    return {"names": (o1["name"], o2["name"]), "norad": (o1["norad"], o2["norad"]), "t_s": float(res.x),
            "r": (r1, r2), "v": (v1, v2), "age_days": (tca_jd - o1["epoch_jd"], tca_jd - o2["epoch_jd"])}
