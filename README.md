# ConjunctionTriage
Ranks satellite close approaches by collision probability (Pc), not miss distance. Decision support only: a human decides.
Built with AI assistance (Claude Code), reviewed and committed by the team.

## Run
`pip install -r requirements.txt && python -m uvicorn app:app`, open http://localhost:8000 (startup ~30 s for ~2000 objects).
Tests: `python -m pytest tests`. If offline, a small simulated set is used. Delete data/tles.txt to force a fresh download.

## Pipeline
```
CelesTrak TLEs -> SGP4 (72 h, 60 s) -> prefilter (perigee/apogee) -> KD-tree screen + TCA refine (miss < 20 km)
  -> RTN covariance per object (assumed, grows with TLE age) -> project on encounter plane
  -> Foster Pc (per-class hard-body radius) -> rank by Pc -> "why flagged" text -> dashboard
```

## How uncertainty enters the score
TLEs carry no covariance, so each object gets an assumed 1-sigma in radial / in-track / cross-track, by class (station, payload, debris), growing with TLE age. Both covariances are added and projected onto the plane perpendicular to the relative velocity. A wider cloud spreads the probability: Pc can rise for a big miss and fall for a small one.
A real CDM covariance replaces the assumed one (`POST /cdm`, or `POST /cdm/ingest` to create an event from a CDM).

## Features
- **Dilution:** Pc is swept over sigma x0.5-3. Pc max (sigma x0.5-3) is the worst case; a low Pc past the peak may mean poor covariance, not safety.
- **Verify:** Monte Carlo (2M or 20M samples) and an independent Chan-series Pc check Foster. If 10 m is too small for the samples, the radius is enlarged and the page says so.
- **Loss:** expected loss = Pc x object value (crewed > active > debris), with advice-only actions.
- **Audit:** overrides (reviewed / escalated / dismissed) store time, operator, note and Pc at decision, with CSV export. The computed Pc never changes.

## Demo script
1. Distance-ranked list vs risk-ranked list. 2. Open DEMO-A: 5 km miss, ranks near the top by risk. 3. Read "Why flagged". 4. Move the slider, see the Pc curve. 5. Run Verify. 6. Escalate, then open the Audit log.

## Limitations
TLE accuracy is km-class and decays with age. Covariances and hard-body radii are assumptions, not measurements. No real CDM feed. Classes come from object names. Results shift slightly between restarts because screening starts at "now".
