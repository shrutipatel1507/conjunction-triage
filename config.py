# All tunable constants. Shown in the UI Assumptions panel via /assumptions.
# How wrong we think an orbit position is right when the TLE was made (in km).
# R = up/down, T = along the path, N = sideways. TLEs come with no error numbers, so these are our own assumptions.
SIGMA0_RTN = (0.1, 1.0, 0.2)   # 1-sigma at TLE epoch, km: radial, in-track, cross-track
# Orbit data gets older and less accurate every day (mostly along the path), so the error grows by this much per day.
GROWTH_RTN = (0.0, 0.5, 0.0)   # km of 1-sigma growth per day of TLE age
# 'Hard-body radius' = how big the two objects are together. It only counts as a hit if they get this close.
HBR_KM = 0.010                 # combined hard-body radius (10 m)
# We only keep close approaches that pass closer than this.
MISS_KM = 20.0                 # keep pairs with miss below this
# How far ahead we look (hours) and how often we check positions (seconds).
HORIZON_H = 72
STEP_S = 60
# Max number of objects we load from CelesTrak.
N_OBJECTS = 2000
# Two objects moving together (like a docked pair) aren't a real crash risk, so we skip them.
MIN_VREL = 0.05                # km/s, skip co-orbiting pairs (docked / formation)
# Risk levels: HIGH if the chance of collision is 1 in 10,000 or worse, MEDIUM if 1 in a million or worse.
TIER_RED = 1e-4
TIER_AMBER = 1e-6
# If the rank by distance and the rank by risk are this far apart, we flag it.
RANK_FLAG = 5                  # flag when |distance rank - Pc rank| >= max(this, 5% of events)

# Per object class: 1-sigma RTN at epoch (km), growth per day of TLE age, and consequence value.
# TLEs carry no covariance, so every number here is an assumption, not a measurement.
CLASSES = {
    "station": {"sigma0": (0.05, 0.3, 0.1), "growth": (0.0, 0.2, 0.0), "value": 100, "hbr": 0.050,
                "source": "Assumed: crewed stations are tracked and updated very often, so tighter than a generic TLE."},
    "payload": {"sigma0": SIGMA0_RTN, "growth": GROWTH_RTN, "value": 10, "hbr": 0.005,
                "source": "Assumed: order of magnitude of commonly quoted LEO TLE error (~1 km in-track at epoch, growing with age)."},
    "debris": {"sigma0": (0.15, 1.5, 0.3), "growth": (0.0, 0.75, 0.0), "value": 1, "hbr": 0.001,
               "source": "Assumed: debris and rocket bodies are tracked less often, so wider and faster-growing than a payload."},
}
# If a name contains one of these words we treat the object as a space station / visiting vehicle.
STATION_KEYS = ("ISS", "CSS", "ZARYA", "NAUKA", "POISK", "TIANHE", "WENTIAN", "MENGTIAN", "SHENZHOU", "TIANZHOU",
                "PROGRESS", "SOYUZ", "CYGNUS", "DRAGON", "HTV")
# Expected loss = chance of collision x how valuable the object is. These are the cut-offs for its levels.
LOSS_RED = 1e-3                # expected loss = Pc x max(object values)
LOSS_AMBER = 1e-5
