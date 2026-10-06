import os
for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
import csv, hashlib, io, json, sqlite3, threading, time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

import config, pc, tles
from demo import demo_events
from explain import why, tasking
from screen import screen, _jd, closest, stats as screen_stats
from sgp4.api import Satrec

# The small database file where operator decisions and the audit log are saved.
DB = "data/overrides.db"
# Starting value of the audit hash chain (64 zeros).
GENESIS = "0" * 64


# Each audit row gets a fingerprint (SHA-256) of the previous fingerprint plus its own data. Change an old row and the chain breaks.
def audit_hash(prev, fields):  # SHA-256 over the previous hash plus this row, so edits or deletions break the chain
    return hashlib.sha256((prev + json.dumps(list(fields), separators=(",", ":"))).encode()).hexdigest()
# Data kept in memory while the server runs: all events, start time, data source, extra checked pairs.
EVENTS = {}  # id -> raw event, with base assessment, sweep and ranks
START = None
SOURCE = ""
OBJS = []  # all loaded TLE objects
ANALYSES = {}  # ad-hoc two-object checks, not in the ranked list
SCALE = {}  # objects, pairs after prefilter, startup seconds


# Open the database and make sure the tables and columns exist (this also upgrades old databases).
def db():
    c = sqlite3.connect(DB)
    c.execute("create table if not exists overrides (id text primary key, status text, note text, at text)")
    c.execute("create table if not exists audit (n integer primary key autoincrement, event_id text, status text, "
              "note text, at text, pc real, sigma_scale real)")
    for t in ("overrides", "audit"):  # older databases lack these columns
        have = [r[1] for r in c.execute(f"pragma table_info({t})")]
        for col in ("tca", "operator"):
            if col not in have:
                c.execute(f"alter table {t} add column {col} text")
    if "hash" not in [r[1] for r in c.execute("pragma table_info(audit)")]:
        c.execute("alter table audit add column prev_hash text")
        c.execute("alter table audit add column hash text")
    if not c.execute("select 1 from audit where hash is not null limit 1").fetchone():  # old database: chain its rows once
        prev = GENESIS
        for r in c.execute("select n, event_id, status, note, at, pc, sigma_scale, tca, operator from audit order by n").fetchall():
            h = audit_hash(prev, r[1:])
            c.execute("update audit set prev_hash=?, hash=? where n=?", (prev, h, r[0]))
            prev = h
        c.commit()
    return c


def tkey(e):  # TCA rounded to the minute: an override only applies to the same encounter
    return (e["tca"] + timedelta(seconds=30)).strftime("%Y-%m-%d %H:%M")


# Work out the main numbers for one event: the base risk, plus the uncertainty sweep (skipped when the risk is negligible, to keep startup quick).
def refresh(e):
    e["base"] = pc.assess(e)
    e.pop("sweep", None)
    e["pc_hi"] = e["base"]["pc"]
    if e["pc_hi"] < 1e-12:  # check x3 first: skip the full sweep only if Pc stays negligible there too
        e["pc_hi"] = max(e["pc_hi"], pc.assess(e, 3.0)["pc"])
    if e["pc_hi"] >= 1e-12:  # skipped events get their sweep on demand
        e["sweep"] = pc.sweep(e)


# Get the sweep for an event, calculating it only the first time someone asks.
def sweep_of(e):
    if "sweep" not in e:
        e["sweep"] = pc.sweep(e)
    return e["sweep"]


# Give every event two ranks: one by miss distance and one by risk (Pc).
def rank_all():
    evs = list(EVENTS.values())
    for rank, e in enumerate(sorted(evs, key=lambda e: e["base"]["miss_km"]), 1):
        e["rank_dist"] = rank
    for rank, e in enumerate(sorted(evs, key=lambda e: -e["base"]["pc"]), 1):
        e["rank_pc"] = rank


# Runs once at startup: load orbit data, find close approaches, add the demo events, calculate risk and rank everything.
def build():
    global START, SOURCE, OBJS
    t0 = time.time()
    START = datetime.now(timezone.utc)
    jd, fr = _jd(START)
    objs, source = tles.load(jd + fr)
    SOURCE = f"{source}, {len(objs)} objects"
    OBJS = objs
    raw = screen(objs, START)
    pair_n = {}
    for e in raw:
        key = e["norad"]
        pair_n[key] = pair_n.get(key, 0) + 1
        e["id"] = f"{key[0]}-{key[1]}-{pair_n[key]}"
    raw += demo_events(36 * 3600.0)
    for e in raw:
        e["tca"] = START + timedelta(seconds=e["t_s"])
        refresh(e)
    EVENTS.clear()
    EVENTS.update({e["id"]: e for e in raw})
    rank_all()
    SCALE.update(objects=len(objs), pairs_after_prefilter=screen_stats["pairs"], startup_s=round(time.time() - t0, 1))
    print(f"{len(raw)} events from {len(objs)} objects ({source}), {SCALE}")


@asynccontextmanager
# FastAPI runs this when the server starts: build all the data, then start the background proof calculation.
async def lifespan(app):
    build()
    proof_refresh()
    yield


app = FastAPI(lifespan=lifespan)


# Read the operator decisions from the database (ignoring ones that belong to a different encounter).
def overrides(eid=None):
    c = db()
    try:
        q, a = ("select id, status, note, at, operator, tca from overrides", ()) if eid is None else \
            ("select id, status, note, at, operator, tca from overrides where id=?", (eid,))
        out = {}
        for r in c.execute(q, a):
            e = EVENTS.get(r[0])
            if e and (e.get("demo") or r[5] == tkey(e)):  # stale (different TCA) overrides are ignored
                out[r[0]] = dict(zip(("status", "note", "at", "operator"), r[1:5]))
        return out
    finally:
        c.close()


def override_of(eid):
    return overrides(eid).get(eid)


# The short version of an event that the list on the page needs.
def summary(e, ovr=None):
    diff = e["rank_dist"] - e["rank_pc"]
    flag = abs(diff) >= max(config.RANK_FLAG, len(EVENTS) // 20)
    loss = e["base"]["pc"] * pc.event_value(e)
    return {"id": e["id"], "tier": e["base"]["tier"], "names": e["names"], "norad": e["norad"], "types": [pc.classify(n) for n in e["names"]], "tca": e["tca"].isoformat(),
            "miss_km": e["base"]["miss_km"], "pc": e["base"]["pc"], "rank_dist": e["rank_dist"],
            "rank_pc": e["rank_pc"], "rank_flag": flag, "pc_max": e["sweep"]["pc_max"] if "sweep" in e else e["pc_hi"], "pc_min": e.get("sweep", {}).get("pc_min"),
            "peak_scale": e.get("sweep", {}).get("peak_scale"), "sigma_miss_km": e["base"]["sigma_miss_km"],
            "mahalanobis": e["base"]["mahalanobis"], "max_age_days": max(e["age_days"]), "loss": loss, "loss_tier": pc.loss_tier(loss),
            "demo": e.get("demo"), "source": e.get("source", "TLE"), "override": ovr.get(e["id"]) if ovr is not None else override_of(e["id"])}


# ---- API endpoints: the web page calls these ----
# Lists every assumption (sigma values, sizes, thresholds) so nothing is hidden.
@app.get("/assumptions")
def assumptions():
    return {"data_source": SOURCE, "statement": "TLEs carry no covariance. All sigma values below are ASSUMED, not measured. "
                         "A real CDM covariance (POST /cdm) replaces them for that event.",
            "classes":
                {k: {"sigma0_rtn_km": v["sigma0"], "growth_km_per_day": v["growth"], "value": v["value"], "hbr_km": v["hbr"], "source": v["source"]}
                 for k, v in config.CLASSES.items()},
            "class_rule": "station by name keywords, debris if name has DEB or R/B, otherwise active payload",
            "hard_body_radius": "sum of the two objects class radii (station 50 m, payload 5 m, debris 1 m, assumed); demo events use 10 m", "scale": SCALE, "miss_threshold_km": config.MISS_KM,
            "horizon_h": config.HORIZON_H, "step_s": config.STEP_S,
            "pc_tiers": {"RED": config.TIER_RED, "AMBER": config.TIER_AMBER},
            "loss_tiers": {"note": "expected loss = Pc x max(object values)", "RED": config.LOSS_RED, "AMBER": config.LOSS_AMBER},
            "sigma_growth": "sigma grows with TLE age at TCA"}


# All events, highest risk first.
@app.get("/events")
def list_events():
    ovr = overrides()
    return sorted((summary(e, ovr) for e in EVENTS.values()), key=lambda s: s["rank_pc"])


# Full details of one event. sigma_scale is the uncertainty slider on the page (0.5x to 3x).
@app.get("/events/{eid}")
def get_event(eid: str, sigma_scale: float = Query(1.0, ge=0.5, le=3.0)):
    e = EVENTS.get(eid)
    if not e:
        raise HTTPException(404, "unknown event")
    a = pc.assess(e, sigma_scale)
    sw = sweep_of(e)
    past_peak = sw["pc_max"] > 0 and sigma_scale > sw["peak_scale"] and a["pc"] < sw["pc_max"]
    loss = a["pc"] * pc.event_value(e)
    lt = pc.loss_tier(loss)
    cdm = e.get("cdm") or [None, None]
    return {**summary(e), "pc_max": sw["pc_max"], "pc_min": sw["pc_min"], "peak_scale": sw["peak_scale"], "sigma_scale": sigma_scale, "pc_scaled": a["pc"], "tier_scaled": a["tier"],
            "sigma_miss_km": a["sigma_miss_km"], "mahalanobis": a["mahalanobis"], "hbr_km": a["hbr_km"],
            "rel_speed_kms": a["rel_speed_kms"], "age_days": e["age_days"], "why": why(e, a, past_peak), "sweep": sw,
            "loss_scaled": loss, "loss_tier_scaled": lt, "action": pc.ACTION[lt], "tasking": tasking(e, a, sigma_scale),
            "cov_source": ["CDM" if cdm[k] is not None else f"assumed {pc.classify(e['names'][k])}" for k in range(2)],
            "ellipses": pc.ellipses(a["C2"], (a["miss_km"], 0.0))}


# 'What if we manoeuvre?': a rough estimate of how a small burn changes the miss and the risk. Advice only.
@app.get("/events/{eid}/whatif")
def whatif(eid: str, dv: float = Query(0.02, ge=-0.2, le=0.2), hours: float = Query(24, gt=0, le=72),
           sigma_scale: float = Query(1.0, ge=0.5, le=3.0)):
    """Advice-only estimate: an in-track burn of dv m/s by object 1, `hours` before TCA, as a linear in-track shift."""
    e = EVENTS.get(eid)
    if not e:
        raise HTTPException(404, "unknown event")
    t = min(hours * 3600, e["t_s"])
    if t < 600:
        raise HTTPException(422, "closest approach is too near for a manoeuvre estimate")
    T1 = pc.rtn_matrix(e["r"][0], e["v"][0])[:, 1]

    def after(x):  # a prograde burn lengthens the period, so the object lags by about 3 * dv * t at TCA
        return pc.assess({**e, "r": (e["r"][0] - 3 * (x / 1000) * t * T1, e["r"][1])}, sigma_scale)

    a0, a1, grid = pc.assess(e, sigma_scale), after(dv), np.linspace(-0.1, 0.1, 41)
    return {"name": e["names"][0], "dv": dv, "hours": t / 3600, "miss_before": a0["miss_km"], "miss_after": a1["miss_km"],
            "pc_before": a0["pc"], "pc_after": a1["pc"], "tier_after": a1["tier"],
            "curve": {"dv": grid.tolist(), "pc": [after(x)["pc"] for x in grid]}}


# Double-checks the Foster result with a Monte Carlo simulation and the Chan formula.
@app.post("/events/{eid}/verify")
def verify(eid: str, sigma_scale: float = Query(1.0, ge=0.5, le=3.0), samples: int = Query(2_000_000)):
    if samples not in (2_000_000, 20_000_000):
        raise HTTPException(422, "samples must be 2000000 or 20000000")
    e = EVENTS.get(eid) or ANALYSES.get(eid)
    if not e:
        raise HTTPException(404, "unknown event")
    return pc.monte_carlo(pc.assess(e, sigma_scale), samples)


# Search box suggestions: find objects by name or NORAD id.
@app.get("/objects")
def find_objects(q: str = Query("", max_length=60)):
    q = q.strip().upper()
    return [{"name": o["name"], "norad": o["norad"]} for o in OBJS
            if q and (q in o["name"].upper() or str(o["norad"]).startswith(q))][:15]


# Shapes of the data the 'Check a pair' page sends us.
class Obj(BaseModel):
    query: Optional[str] = Field(None, max_length=80)  # name or NORAD id
    tle: Optional[list[str]] = Field(None, min_length=2, max_length=2)  # optional custom TLE lines
    name: str = Field("CUSTOM", max_length=80)
    age_days: Optional[float] = Field(None, ge=0, le=60)  # optional override of TLE age at TCA


class Analyze(BaseModel):
    obj1: Obj
    obj2: Obj
    sigma_scale: float = Field(1.0, ge=0.5, le=3.0)


# Turn what the user typed (a name, a NORAD id or pasted TLE lines) into an object we can use.
def resolve(o):
    if o.tle:
        try:
            sat = Satrec.twoline2rv(o.tle[0], o.tle[1])
        except Exception:
            raise HTTPException(422, "could not read the TLE lines")
        return {"name": o.name, "norad": sat.satnum, "sat": sat, "epoch_jd": sat.jdsatepoch + sat.jdsatepochF}
    q = (o.query or "").strip().upper()
    if not q:
        raise HTTPException(422, "give an object name or NORAD id")
    hits = [x for x in OBJS if str(x["norad"]) == q] or [x for x in OBJS if x["name"].upper() == q] \
        or [x for x in OBJS if q in x["name"].upper()]
    if not hits:
        raise HTTPException(404, f"no tracked object matches {o.query}")
    return hits[0]


# Build the answer for the pair checker, including 'is this pair also in the main list?'.
def analysis_view(e, scale):
    a = pc.assess(e, scale)
    close = a["miss_km"] < config.MISS_KM
    same = [x for x in EVENTS.values() if set(x["norad"]) == set(e["norad"])]
    best = min(same, key=lambda x: abs(x["t_s"] - e["t_s"]), default=None)
    return {"id": e["id"], "names": e["names"], "tca": e["tca"].isoformat(), "miss_km": a["miss_km"], "pc": a["pc"],
            "tier": a["tier"], "hbr_km": a["hbr_km"], "sigma_scale": scale, "conjunction": close, "age_days": e["age_days"],
            "why": why(e, a), "ellipses": pc.ellipses(a["C2"], (a["miss_km"], 0.0)),
            "message": None if close else f"No conjunction below {config.MISS_KM:.0f} km; risk negligible. "
                                          f"Minimum distance over {config.HORIZON_H} h: {a['miss3d_km']:.1f} km.",
            "main_list": {"id": best["id"], "rank": best["rank_pc"], "of": len(EVENTS)} if best else None}


# Check any two objects: find their closest approach and risk. It is not added to the main list unless the user asks.
@app.post("/analyze")
def analyze(body: Analyze):
    o1, o2 = resolve(body.obj1), resolve(body.obj2)
    if o1["norad"] == o2["norad"]:
        raise HTTPException(422, "pick two different objects")
    c = closest(o1, o2, START)
    if c is None:
        raise HTTPException(422, "cannot analyse: SGP4 failed or the objects fly together")
    e = {**c, "age_days": tuple(x if x is not None else c["age_days"][k] for k, x in enumerate((body.obj1.age_days, body.obj2.age_days))),
         "tca": START + timedelta(seconds=c["t_s"]), "id": f"an-{len(ANALYSES) + sum(k.startswith('an-') for k in EVENTS) + 1}"}
    ANALYSES[e["id"]] = e
    return analysis_view(e, body.sigma_scale)


# Recalculate a checked pair when the slider moves.
@app.get("/analyze/{aid}")
def analyze_again(aid: str, sigma_scale: float = Query(1.0, ge=0.5, le=3.0)):
    if aid not in ANALYSES:
        raise HTTPException(404, "unknown check")
    return analysis_view(ANALYSES[aid], sigma_scale)


# The 'Add to triage list' button: puts the checked pair into the main list.
@app.post("/analyze/{aid}/add")
def analyze_add(aid: str):
    e = ANALYSES.get(aid)
    if not e:
        raise HTTPException(404, "unknown check")
    refresh(e)
    EVENTS[aid] = e
    rank_all()
    proof_refresh()
    return summary(e)


# The 'does ranking by risk help?' calculation is slow, so we do it once in the background and reuse it (the lock stops two runs at the same time).
PROOF = {}
PROOF_LOCK = threading.Lock()
PROOF_VER = 0


def proof_data():
    """Simulated collisions per event. One computation at a time: other callers wait on the lock instead of recomputing."""
    with PROOF_LOCK:
        evs = [e for e in EVENTS.values() if not e.get("demo")]  # injected demo events are synthetic
        if PROOF.get("ver") != PROOF_VER or PROOF.get("n") != len(evs):
            N = 200_000
            for f in (1, 3, 10, 30):  # inflate the radius only if simulated collisions would be too few
                p = np.array([e["base"]["pc"] if f == 1 else pc.foster_pc(e["base"]["miss_km"], e["base"]["C2"], e["base"]["hbr_km"] * f) for e in evs])
                if N * p.sum() >= 500:
                    break
            rng = np.random.default_rng(0)
            hits = np.zeros(len(evs))
            for i in np.nonzero(N * p >= 0.01)[0]:  # events with ~zero expected hits are not sampled
                b = evs[i]["base"]
                x = rng.multivariate_normal([b["miss_km"], 0.0], b["C2"], N)
                hits[i] = int((np.hypot(x[:, 0], x[:, 1]) < b["hbr_km"] * f).sum())
            PROOF.update(ver=PROOF_VER, n=len(evs), N=N, f=f, hits=hits, evs=evs)
        return PROOF["hits"], PROOF["evs"], PROOF["N"], PROOF["f"]


def proof_refresh():  # recompute in the background whenever the event set or a covariance changes
    global PROOF_VER
    PROOF_VER += 1
    threading.Thread(target=proof_data, daemon=True).start()


# Data for the proof chart: how many alerts you must read to catch 90% of the simulated risk, in risk order versus distance order.
@app.get("/triage-proof")
def triage_proof():
    """Simulate true relative positions from each event's covariance, count collisions, compare the two orderings."""
    hits, evs, N, f = proof_data()
    if hits.sum() == 0:
        raise HTTPException(404, "no simulated collisions")
    out = {"events": len(evs), "samples": N, "radius_scale": f, "hits": int(hits.sum())}
    for name, key in (("distance", "rank_dist"), ("pc", "rank_pc")):
        cum = np.cumsum(hits[np.argsort([e[key] for e in evs])]) / hits.sum()
        xs = np.unique(np.round(np.geomspace(1, len(evs), 120)).astype(int))
        out[name] = {"x": xs.tolist(), "y": cum[xs - 1].tolist(), "need90": int(np.argmax(cum >= 0.9)) + 1}
    return out


# Real uncertainty numbers from a CDM (an official warning message) can replace our assumed ones.
class Cov(BaseModel):  # CCSDS CDM RTN position covariance terms, m^2
    CR_R: float
    CT_R: float
    CT_T: float
    CN_R: float
    CN_T: float
    CN_N: float


class CDM(BaseModel):
    event_id: str
    object1: Optional[Cov] = None
    object2: Optional[Cov] = None


# Check a covariance is valid (finite numbers, positive-definite) and convert it from m^2 to km^2.
def cov_km2(c):
    if not all(np.isfinite(list(c.model_dump().values()))):
        raise HTTPException(422, "covariance terms must be finite")
    m = np.array([[c.CR_R, c.CT_R, c.CN_R], [c.CT_R, c.CT_T, c.CN_T], [c.CN_R, c.CN_T, c.CN_N]]) / 1e6
    if np.linalg.eigvalsh(m).min() <= 0:
        raise HTTPException(422, "covariance must be positive definite")
    return m


# Replace the assumed uncertainty of an event with real covariance from a CDM.
@app.post("/cdm")
def import_cdm(body: CDM):
    e = EVENTS.get(body.event_id)
    if not e:
        raise HTTPException(404, "unknown event")
    if e.get("demo"):
        raise HTTPException(400, "demo events are fixed")
    cur = list(e.get("cdm") or [None, None])
    for k, c in enumerate((body.object1, body.object2)):
        if c is None:
            continue
        cur[k] = cov_km2(c)
    e["cdm"] = cur
    refresh(e)
    rank_all()
    proof_refresh()
    return summary(e)


class CdmObj(BaseModel):
    name: str = Field(max_length=80)
    position_km: list[float] = Field(min_length=3, max_length=3)  # inertial frame
    velocity_kms: list[float] = Field(min_length=3, max_length=3)
    cov_rtn_m2: Cov


class CdmIngest(BaseModel):
    tca: datetime
    object1: CdmObj
    object2: CdmObj


# Create a brand-new event from a CDM message (checked for valid numbers and a closest-approach time within the next 72 h).
@app.post("/cdm/ingest")
def ingest_cdm(body: CdmIngest):
    objs = (body.object1, body.object2)
    r = [np.array(o.position_km) for o in objs]
    v = [np.array(o.velocity_kms) for o in objs]
    if not all(np.isfinite(x).all() for x in r + v) or min(np.linalg.norm(x) for x in r) == 0:
        raise HTTPException(422, "positions and velocities must be finite and non-zero")
    if np.linalg.norm(v[1] - v[0]) < config.MIN_VREL:
        raise HTTPException(422, "relative velocity too small")
    covs = [cov_km2(o.cov_rtn_m2) for o in objs]
    tca = body.tca if body.tca.tzinfo else body.tca.replace(tzinfo=timezone.utc)
    if not datetime.now(timezone.utc) <= tca <= START + timedelta(hours=config.HORIZON_H):
        raise HTTPException(422, f"TCA must be in the future and within the {config.HORIZON_H} h horizon")
    e = {"id": f"cdm-{sum(k.startswith('cdm-') for k in EVENTS) + 1}", "source": "CDM", "names": (objs[0].name, objs[1].name),
         "norad": (0, 0), "tca": tca, "t_s": (tca - START).total_seconds(), "r": tuple(r), "v": tuple(v),
         "age_days": (0.0, 0.0), "cdm": covs}
    refresh(e)
    EVENTS[e["id"]] = e
    rank_all()
    proof_refresh()
    return summary(e)


# An operator decision: keep watching, escalate or dismiss, with an optional note and name.
class Override(BaseModel):
    status: Literal["reviewed", "escalated", "dismissed"]
    note: str = ""
    sigma_scale: float = Field(1.0, ge=0.5, le=3.0)
    operator: str = Field("", max_length=60)


# Save the decision and add it to the tamper-evident audit log. It never changes the computed risk.
@app.post("/events/{eid}/override")
def set_override(eid: str, body: Override):
    e = EVENTS.get(eid)
    if not e:
        raise HTTPException(404, "unknown event")
    at = datetime.now(timezone.utc).isoformat()
    c = db()
    with c:
        c.execute("insert or replace into overrides (id, status, note, at, tca, operator) values (?,?,?,?,?,?)",
                  (eid, body.status, body.note, at, tkey(e), body.operator))
        prev = (c.execute("select hash from audit order by n desc limit 1").fetchone() or [GENESIS])[0]
        row = (eid, body.status, body.note, at, pc.assess(e, body.sigma_scale)["pc"], body.sigma_scale, tkey(e), body.operator)
        c.execute("insert into audit (event_id, status, note, at, pc, sigma_scale, tca, operator, prev_hash, hash) values (?,?,?,?,?,?,?,?,?,?)",
                  row + (prev, audit_hash(prev, row)))
    c.close()
    return override_of(eid)


# Read the audit log, newest first.
def audit_rows():
    c = db()
    try:
        rows = c.execute("select event_id, status, note, at, pc, sigma_scale, tca, operator, prev_hash, hash from audit order by n desc").fetchall()
    finally:
        c.close()
    keys = ("event_id", "status", "note", "at", "pc_at_decision", "sigma_scale", "tca", "operator", "prev_hash", "hash")
    out = []
    for r in rows:
        d = dict(zip(keys, r))
        d["objects"] = " x ".join(EVENTS[d["event_id"]]["names"]) if d["event_id"] in EVENTS else ""
        out.append(d)
    return out


@app.get("/audit")
def audit():
    return audit_rows()


# Walk through the audit log and check every fingerprint still matches (this catches edited or deleted rows).
@app.get("/audit/verify")
def audit_verify():
    c = db()
    try:
        rows = c.execute("select n, event_id, status, note, at, pc, sigma_scale, tca, operator, prev_hash, hash from audit order by n").fetchall()
    finally:
        c.close()
    prev = GENESIS
    for r in rows:
        if r[9] != prev or r[10] != audit_hash(prev, r[1:9]):
            return {"ok": False, "rows": len(rows), "first_broken_row": r[0], "head": rows[-1][10] or GENESIS}
        prev = r[10]
    return {"ok": True, "rows": len(rows), "head": prev}


# Download the audit log as a spreadsheet file.
@app.get("/audit.csv")
def audit_csv():
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["at", "event_id", "objects", "operator", "status", "note", "pc_at_decision", "sigma_scale", "tca", "hash"], extrasaction="ignore")
    w.writeheader()
    for r in audit_rows():  # neutralise spreadsheet formulas in free text
        w.writerow({k: "'" + v if isinstance(v, str) and v[:1] in tuple("=+-@" + chr(9) + chr(13)) else v for k, v in r.items()})
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=audit.csv"})


# Serve the web page.
@app.get("/")
def index():
    return FileResponse("static/index.html")
