# All tunable constants. Shown in the UI Assumptions panel via /assumptions.
SIGMA0_RTN = (0.1, 1.0, 0.2)   # 1-sigma at TLE epoch, km: radial, in-track, cross-track
GROWTH_RTN = (0.0, 0.5, 0.0)   # km of 1-sigma growth per day of TLE age
HBR_KM = 0.010                 # combined hard-body radius (10 m)
MISS_KM = 20.0                 # keep pairs with miss below this
HORIZON_H = 72
STEP_S = 60
N_OBJECTS = 2000
MIN_VREL = 0.05                # km/s, skip co-orbiting pairs (docked / formation)
TIER_RED = 1e-4
TIER_AMBER = 1e-6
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
STATION_KEYS = ("ISS", "CSS", "ZARYA", "NAUKA", "POISK", "TIANHE", "WENTIAN", "MENGTIAN", "SHENZHOU", "TIANZHOU",
                "PROGRESS", "SOYUZ", "CYGNUS", "DRAGON", "HTV")
LOSS_RED = 1e-3                # expected loss = Pc x max(object values)
LOSS_AMBER = 1e-5
