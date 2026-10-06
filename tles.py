import os, time
import numpy as np
import requests
from sgp4.api import Satrec, WGS72
from config import N_OBJECTS

# Where we save the downloaded orbit data so we don't download it again and again.
CACHE = os.path.join("data", "tles.txt")
CACHE_MAX_AGE_S = 6 * 3600
# A small backup file kept in the repo, used when the internet is blocked.
SEED = os.path.join("data", "seed_tles.txt")
URL = "https://celestrak.org/NORAD/elements/gp.php?GROUP={}&FORMAT=tle"
# Which CelesTrak lists we download: space stations, two debris clouds, and active satellites.
GROUPS = ["stations", "iridium-33-debris", "cosmos-2251-debris", "active"]


# Download each group one by one. If a group fails we skip it and keep the others.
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
        # Every object is 3 lines: a name and two lines of numbers (the TLE).
        lines = [l.rstrip() for l in r.text.splitlines() if l.strip()]
        # all stations, then the debris groups, then active satellites fill the rest
        cap = len(lines) if g == "stations" else N_OBJECTS - used
        n = min(len(lines) // 3, cap)
        used += n
        texts.append("\n".join(lines[: 3 * n]))
    return "\n".join(texts), failed


# Turn the downloaded text into satellite objects we can calculate with (skipping duplicates).
def _parse(text):
    lines = [l.rstrip() for l in text.splitlines() if l.strip()]
    objs, seen = [], set()
    for i in range(0, len(lines) - 2, 3):
        name, l1, l2 = lines[i].strip(), lines[i + 1], lines[i + 2]
        # SGP4 reads the two TLE lines and builds the orbit model.
        sat = Satrec.twoline2rv(l1, l2)
        if sat.satnum in seen:
            continue
        seen.add(sat.satnum)
        objs.append(_obj(name, sat))
    return objs


# Keep the name, id number, orbit model and the date the TLE was made.
def _obj(name, sat):
    return {"name": name, "norad": sat.satnum, "sat": sat, "epoch_jd": sat.jdsatepoch + sat.jdsatepochF}


def _simulated(now_jd):
    """Small offline fallback: random LEO objects plus a few crossing pairs near their nodes."""
    # Fixed seed so the fake data is the same every time.
    rng = np.random.default_rng(7)
    objs, n = [], 90000

    def make(name, a_km, inc, raan, argp, m0, age_d):
        nonlocal n
        n += 1
        sat = Satrec()
        # Orbit speed worked out from the orbit size and Earth's gravity number.
        no = np.sqrt(398600.8 / a_km**3) * 60.0  # rad/min
        sat.sgp4init(WGS72, "i", n, now_jd - age_d - 2433281.5, 1e-4, 0.0, 0.0, 5e-4,
                     np.radians(argp), np.radians(inc), np.radians(m0), no, np.radians(raan))
        return _obj(name, sat)

    # 40 random objects at different heights and angles.
    for k in range(40):
        objs.append(make(f"SIM-{k:02d}", rng.uniform(6900, 7600), rng.uniform(30, 100),
                         rng.uniform(0, 360), rng.uniform(0, 360), rng.uniform(0, 360), rng.uniform(0.2, 6)))
    # A few pairs placed so they cross each other, to get some close approaches in the fake data.
    for k in range(5):
        a, raan, m0 = rng.uniform(6950, 7300), rng.uniform(0, 360), rng.uniform(0, 360)
        objs.append(make(f"SIM-PAIR{k}A", a, 52, raan, 0, m0, 0.3))
        objs.append(make(f"SIM-PAIR{k}B", a, 57, raan, 0, m0 + 0.08 * (k + 1), rng.uniform(1, 5)))
    return objs


def load(now_jd):
    """Return (objects, source). Order: fresh cache, live download, stale cache, committed seed file, simulation."""
    os.makedirs("data", exist_ok=True)
    # Small helper: read a TLE file if it exists, otherwise give back an empty list.
    read = lambda path: _parse(open(path).read()) if os.path.exists(path) else []
    # 1) If we downloaded less than 6 hours ago, just reuse that.
    if os.path.exists(CACHE) and time.time() - os.path.getmtime(CACHE) < CACHE_MAX_AGE_S:
        objs = read(CACHE)
        if objs:
            return objs, "CelesTrak (cached <6 h)"
    # 2) Otherwise try to download fresh data.
    text, failed = _fetch()
    objs = _parse(text) if text else []
    if objs:
        if not failed:
            with open(CACHE, "w") as f:
                f.write(text)
        return objs, "Live CelesTrak" if not failed else "Live CelesTrak (partial)"
    # 3) Download failed: use the old cache, then the seed file from the repo.
    for path, label in ((CACHE, "CelesTrak (stale cache)"), (SEED, "seed file")):
        objs = read(path)
        if objs:
            return objs, label
    # 4) Last resort: fake data, so the demo never dies.
    return _simulated(now_jd), "Simulated (offline)"
