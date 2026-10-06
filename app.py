import csv, io, sqlite3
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
from screen import screen, _jd

DB = "data/overrides.db"
EVENTS = {}  # id -> raw event, with base assessment, sweep and ranks
START = None
SOURCE = ""


def db():
    c = sqlite3.connect(DB)
    c.execute("create table if not exists overrides (id text primary key, status text, note text, at text)")
    c.execute("create table if not exists audit (n integer primary key autoincrement, event_id text, status text, "
              "note text, at text, pc real, sigma_scale real)")
    return c


def refresh(e):
    e["base"] = pc.assess(e)
    e["sweep"] = pc.sweep(e)


def rank_all():
    evs = list(EVENTS.values())
    for rank, e in enumerate(sorted(evs, key=lambda e: e["base"]["miss_km"]), 1):
        e["rank_dist"] = rank
    for rank, e in enumerate(sorted(evs, key=lambda e: -e["base"]["pc"]), 1):
        e["rank_pc"] = rank


def build():
    global START, SOURCE
    START = datetime.now(timezone.utc)
    jd, fr = _jd(START)
    objs, source = tles.load(jd + fr)
    SOURCE = source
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
    print(f"{len(raw)} events from {len(objs)} objects ({source})")


@asynccontextmanager
async def lifespan(app):
    build()
    yield


app = FastAPI(lifespan=lifespan)


def overrides(eid=None):
    c = db()
    try:
        q, a = ("select id, status, note, at from overrides", ()) if eid is None else \
            ("select id, status, note, at from overrides where id=?", (eid,))
        return {r[0]: dict(zip(("status", "note", "at"), r[1:])) for r in c.execute(q, a)}
    finally:
        c.close()


def override_of(eid):
    return overrides(eid).get(eid)


def summary(e, ovr=None):
    diff = e["rank_dist"] - e["rank_pc"]
    flag = abs(diff) >= max(config.RANK_FLAG, len(EVENTS) // 20)
    loss = e["base"]["pc"] * pc.event_value(e)
    return {"id": e["id"], "tier": e["base"]["tier"], "names": e["names"], "tca": e["tca"].isoformat(),
            "miss_km": e["base"]["miss_km"], "pc": e["base"]["pc"], "rank_dist": e["rank_dist"],
            "rank_pc": e["rank_pc"], "rank_flag": flag, "pc_max": e["sweep"]["pc_max"], "pc_min": e["sweep"]["pc_min"],
            "peak_scale": e["sweep"]["peak_scale"], "sigma_miss_km": e["base"]["sigma_miss_km"],
            "mahalanobis": e["base"]["mahalanobis"], "max_age_days": max(e["age_days"]), "loss": loss, "loss_tier": pc.loss_tier(loss),
            "demo": e.get("demo"), "override": ovr.get(e["id"]) if ovr is not None else override_of(e["id"])}


@app.get("/assumptions")
def assumptions():
    return {"data_source": SOURCE, "statement": "TLEs carry no covariance. All sigma values below are ASSUMED, not measured. "
                         "A real CDM covariance (POST /cdm) replaces them for that event.",
            "classes":
                {k: {"sigma0_rtn_km": v["sigma0"], "growth_km_per_day": v["growth"], "value": v["value"], "source": v["source"]}
                 for k, v in config.CLASSES.items()},
            "class_rule": "station by name keywords, debris if name has DEB or R/B, otherwise active payload",
            "hard_body_radius_km": config.HBR_KM, "miss_threshold_km": config.MISS_KM,
            "horizon_h": config.HORIZON_H, "step_s": config.STEP_S,
            "pc_tiers": {"RED": config.TIER_RED, "AMBER": config.TIER_AMBER},
            "loss_tiers": {"note": "expected loss = Pc x max(object values)", "RED": config.LOSS_RED, "AMBER": config.LOSS_AMBER},
            "sigma_growth": "sigma grows with TLE age at TCA"}


@app.get("/events")
def list_events():
    ovr = overrides()
    return sorted((summary(e, ovr) for e in EVENTS.values()), key=lambda s: s["rank_pc"])


@app.get("/events/{eid}")
def get_event(eid: str, sigma_scale: float = Query(1.0, ge=0.5, le=3.0)):
    e = EVENTS.get(eid)
    if not e:
        raise HTTPException(404, "unknown event")
    a = pc.assess(e, sigma_scale)
    sw = e["sweep"]
    past_peak = sw["pc_max"] > 0 and sigma_scale > sw["peak_scale"] and a["pc"] < sw["pc_max"]
    loss = a["pc"] * pc.event_value(e)
    lt = pc.loss_tier(loss)
    cdm = e.get("cdm") or [None, None]
    return {**summary(e), "sigma_scale": sigma_scale, "pc_scaled": a["pc"], "tier_scaled": a["tier"],
            "sigma_miss_km": a["sigma_miss_km"], "mahalanobis": a["mahalanobis"], "hbr_km": a["hbr_km"],
            "rel_speed_kms": a["rel_speed_kms"], "age_days": e["age_days"], "why": why(e, a, past_peak), "sweep": sw,
            "loss_scaled": loss, "loss_tier_scaled": lt, "action": pc.ACTION[lt], "tasking": tasking(e, a, sigma_scale),
            "cov_source": ["CDM" if cdm[k] is not None else f"assumed {pc.classify(e['names'][k])}" for k in range(2)],
            "ellipses": pc.ellipses(a["C2"], (a["miss_km"], 0.0))}


@app.post("/events/{eid}/verify")
def verify(eid: str, sigma_scale: float = Query(1.0, ge=0.5, le=3.0)):
    e = EVENTS.get(eid)
    if not e:
        raise HTTPException(404, "unknown event")
    return pc.monte_carlo(pc.assess(e, sigma_scale))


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
        if not all(np.isfinite(list(c.model_dump().values()))):
            raise HTTPException(422, "covariance terms must be finite")
        m = np.array([[c.CR_R, c.CT_R, c.CN_R], [c.CT_R, c.CT_T, c.CN_T], [c.CN_R, c.CN_T, c.CN_N]]) / 1e6
        if np.linalg.eigvalsh(m).min() <= 0:
            raise HTTPException(422, "covariance must be positive definite")
        cur[k] = m
    e["cdm"] = cur
    refresh(e)
    rank_all()
    return summary(e)


class Override(BaseModel):
    status: Literal["reviewed", "escalated", "dismissed"]
    note: str = ""
    sigma_scale: float = Field(1.0, ge=0.5, le=3.0)


@app.post("/events/{eid}/override")
def set_override(eid: str, body: Override):
    e = EVENTS.get(eid)
    if not e:
        raise HTTPException(404, "unknown event")
    at = datetime.now(timezone.utc).isoformat()
    c = db()
    with c:
        c.execute("insert or replace into overrides values (?,?,?,?)", (eid, body.status, body.note, at))
        c.execute("insert into audit (event_id, status, note, at, pc, sigma_scale) values (?,?,?,?,?,?)",
                  (eid, body.status, body.note, at, pc.assess(e, body.sigma_scale)["pc"], body.sigma_scale))
    c.close()
    return override_of(eid)


def audit_rows():
    c = db()
    try:
        rows = c.execute("select event_id, status, note, at, pc, sigma_scale from audit order by n desc").fetchall()
    finally:
        c.close()
    keys = ("event_id", "status", "note", "at", "pc_at_decision", "sigma_scale")
    out = []
    for r in rows:
        d = dict(zip(keys, r))
        d["objects"] = " x ".join(EVENTS[d["event_id"]]["names"]) if d["event_id"] in EVENTS else ""
        out.append(d)
    return out


@app.get("/audit")
def audit():
    return audit_rows()


@app.get("/audit.csv")
def audit_csv():
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["at", "event_id", "objects", "status", "note", "pc_at_decision", "sigma_scale"])
    w.writeheader()
    for r in audit_rows():  # neutralise spreadsheet formulas in free text
        w.writerow({k: "'" + v if isinstance(v, str) and v[:1] in tuple("=+-@" + chr(9) + chr(13)) else v for k, v in r.items()})
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=audit.csv"})


@app.get("/")
def index():
    return FileResponse("static/index.html")
