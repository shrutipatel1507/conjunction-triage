# All tunable constants. Shown in the UI Assumptions panel via /assumptions.
SIGMA0_RTN = (0.1, 1.0, 0.2)   # 1-sigma at TLE epoch, km: radial, in-track, cross-track
GROWTH_RTN = (0.0, 0.5, 0.0)   # km of 1-sigma growth per day of TLE age
HBR_KM = 0.010                 # combined hard-body radius (10 m)
MISS_KM = 20.0                 # keep pairs with miss below this
HORIZON_H = 72
STEP_S = 60
N_OBJECTS = 300
MIN_VREL = 0.05                # km/s, skip co-orbiting pairs (docked / formation)
TIER_RED = 1e-4
TIER_AMBER = 1e-6
RANK_FLAG = 5                  # flag when |distance rank - Pc rank| >= max(this, 5% of events)
