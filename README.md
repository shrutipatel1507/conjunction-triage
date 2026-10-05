# ConjunctionTriage
Ranks satellite conjunctions by collision probability (Pc), not miss distance. Decision support only.

Run: `pip install -r requirements.txt && python -m uvicorn app:app` then open http://localhost:8000 (startup screening takes ~15 s).
Data: CelesTrak TLEs (stations + Iridium/Cosmos debris, ~300 objects) cached in data/tles.txt; simulated set if offline.

Assumptions (all in config.py, shown in the UI):
- No covariance in TLEs, so 1-sigma RTN is 0.1 / 1.0 / 0.2 km at epoch, in-track growing 0.5 km/day of TLE age.
- Foster 2D Pc on the encounter plane, hard-body radius 10 m, Pc tiers RED >= 1e-4, AMBER >= 1e-6.
- Screening: 72 h, 60 s steps, miss < 20 km. DEMO-A / DEMO-B events are injected synthetic cases.

Limitations:
- TLE accuracy is km-class and degrades with age; SGP4 only.
- Covariances are assumed, not measured, so Pc is indicative; use the sigma slider to test sensitivity.
- No real CDMs or maneuver data are used. Overrides are stored in data/overrides.db.
