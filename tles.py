import os, time
import numpy as np
import requests
from sgp4.api import Satrec, WGS72
from config import N_OBJECTS

CACHE = os.path.join("data", "tles.txt")
CACHE_MAX_AGE_S = 6 * 3600
SEED = os.path.join("data", "seed_tles.txt")
URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP={}&FORMAT=tle"
GROUPS = ["stations", "iridium-33-debris", "cosmos-2251-debris", "active"]


def _fetch():
    texts, used, failed = [], 0, 0
    for g in GROUPS:
        try:
            r = requests.get(URL.format(g), timeout=5)
            r.raise_for_status()
        except Exception as e:  # keep the groups that did load
            print(f"TLE group {g} failed: {e}")
            failed += 1
            continue
        lines = [l.rstrip() for l in r.text.splitlines() if l.strip()]
        # all stations, then the debris groups, then active satellites fill the rest
        cap = len(lines) if g == "stations" else N_OBJECTS - used
        n = min(len(lines) // 3, cap)
        used += n
        texts.append("\n".join(lines[: 3 * n]))
    return "\n".join(texts), failed


def _parse(text):
    lines = [l.rstrip() for l in text.splitlines() if l.strip()]
    objs, seen = [], set()
    for i in range(0, len(lines) - 2, 3):
        name, l1, l2 = lines[i].strip(), lines[i + 1], lines[i + 2]
        sat = Satrec.twoline2rv(l1, l2)
        if sat.satnum in seen:
            continue
        seen.add(sat.satnum)
        objs.append(_obj(name, sat))
    return objs


def _obj(name, sat):
    return {"name": name, "norad": sat.satnum, "sat": sat, "epoch_jd": sat.jdsatepoch + sat.jdsatepochF}


def _simulated(now_jd):
    """Small offline fallback: random LEO objects plus a few crossing pairs near their nodes."""
    rng = np.random.default_rng(7)
    objs, n = [], 90000

    def make(name, a_km, inc, raan, argp, m0, age_d):
        nonlocal n
        n += 1
        sat = Satrec()
        no = np.sqrt(398600.8 / a_km**3) * 60.0  # rad/min
        sat.sgp4init(WGS72, "i", n, now_jd - age_d - 2433281.5, 1e-4, 0.0, 0.0, 5e-4,
                     np.radians(argp), np.radians(inc), np.radians(m0), no, np.radians(raan))
        return _obj(name, sat)

    for k in range(40):
        objs.append(make(f"SIM-{k:02d}", rng.uniform(6900, 7600), rng.uniform(30, 100),
                         rng.uniform(0, 360), rng.uniform(0, 360), rng.uniform(0, 360), rng.uniform(0.2, 6)))
    for k in range(5):
        a, raan, m0 = rng.uniform(6950, 7300), rng.uniform(0, 360), rng.uniform(0, 360)
        objs.append(make(f"SIM-PAIR{k}A", a, 52, raan, 0, m0, 0.3))
        objs.append(make(f"SIM-PAIR{k}B", a, 57, raan, 0, m0 + 0.08 * (k + 1), rng.uniform(1, 5)))
    return objs


def load(now_jd):
    """Return (objects, source). Order: fresh cache, live download, stale cache, committed seed file, simulation."""
    os.makedirs("data", exist_ok=True)
    read = lambda path: _parse(open(path).read()) if os.path.exists(path) else []
    if os.path.exists(CACHE) and time.time() - os.path.getmtime(CACHE) < CACHE_MAX_AGE_S:
        objs = read(CACHE)
        if objs:
            return objs, "CelesTrak (cached <6 h)"
    text, failed = _fetch()
    objs = _parse(text) if text else []
    if objs:
        if not failed:
            with open(CACHE, "w") as f:
                f.write(text)
        return objs, "Live CelesTrak" if not failed else "Live CelesTrak (partial)"
    for path, label in ((CACHE, "CelesTrak (stale cache)"), (SEED, "seed file")):
        objs = read(path)
        if objs:
            return objs, label
    return _simulated(now_jd), "Simulated (offline)"
