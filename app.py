import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Literal

import config, pc, tles
from demo import demo_events
from explain import why
from screen import screen, _jd

DB = "data/overrides.db"
EVENTS = {}  # id -> raw event, with base assessment and ranks
START = None


def db():
    c = sqlite3.connect(DB)
    c.execute("create table if not exists overrides (id text primary key, status text, note text, at text)")
    return c


def build():
    global START
    START = datetime.now(timezone.utc)
    jd, fr = _jd(START)
    objs, source = tles.load(jd + fr)
    raw = screen(objs, START)
    pair_n = {}
    for e in raw:
        key = e["norad"]
        pair_n[key] = pair_n.get(key, 0) + 1
        e["id"] = f"{key[0]}-{key[1]}-{pair_n[key]}"
    raw += demo_events(36 * 3600.0)
    for e in raw:
        e["tca"] = START + timedelta(seconds=e["t_s"])
        e["base"] = pc.assess(e)
        e["sweep"] = pc.sweep(e)
    for rank, e in enumerate(sorted(raw, key=lambda e: e["base"]["miss_km"]), 1):
        e["rank_dist"] = rank
    for rank, e in enumerate(sorted(raw, key=lambda e: -e["base"]["pc"]), 1):
        e["rank_pc"] = rank
    EVENTS.clear()
    EVENTS.update({e["id"]: e for e in raw})
    print(f"{len(raw)} events from {len(objs)} objects ({source})")


@asynccontextmanager
async def lifespan(app):
    build()
    yield


app = FastAPI(lifespan=lifespan)


def overrides(eid=None):
    c = db()
    try:
        q, a = ("select id, status, note, at from overrides", ()) if eid is None else             ("select id, status, note, at from overrides where id=?", (eid,))
        return {r[0]: dict(zip(("status", "note", "at"), r[1:])) for r in c.execute(q, a)}
    finally:
        c.close()


def override_of(eid):
    return overrides(eid).get(eid)


def summary(e, ovr=None):
    diff = e["rank_dist"] - e["rank_pc"]
    flag = abs(diff) >= max(config.RANK_FLAG, len(EVENTS) // 20)
    return {"id": e["id"], "tier": e["base"]["tier"], "names": e["names"], "tca": e["tca"].isoformat(),
            "miss_km": e["base"]["miss_km"], "pc": e["base"]["pc"], "rank_dist": e["rank_dist"],
            "rank_pc": e["rank_pc"], "rank_flag": flag, "pc_max": e["sweep"]["pc_max"], "pc_min": e["sweep"]["pc_min"],
            "peak_scale": e["sweep"]["peak_scale"], "demo": e.get("demo"), "override": ovr.get(e["id"]) if ovr is not None else override_of(e["id"])}


@app.get("/assumptions")
def assumptions():
    return {"sigma0_rtn_km": config.SIGMA0_RTN, "growth_rtn_km_per_day": config.GROWTH_RTN,
            "hard_body_radius_km": config.HBR_KM, "miss_threshold_km": config.MISS_KM,
            "horizon_h": config.HORIZON_H, "step_s": config.STEP_S,
            "tiers": {"RED": config.TIER_RED, "AMBER": config.TIER_AMBER},
            "note": "Covariance assumed (TLEs have none), RTN axes radial/in-track/cross-track; sigma grown with TLE age at TCA."}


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
    center = (a["miss_km"], 0.0)
    sw = e["sweep"]
    past_peak = sw["pc_max"] > 0 and sigma_scale > sw["peak_scale"] and a["pc"] < sw["pc_max"]
    return {**summary(e), "sigma_scale": sigma_scale, "pc_scaled": a["pc"], "tier_scaled": a["tier"],
            "sigma_miss_km": a["sigma_miss_km"], "mahalanobis": a["mahalanobis"], "hbr_km": a["hbr_km"],
            "rel_speed_kms": a["rel_speed_kms"], "age_days": e["age_days"], "why": why(e, a, past_peak), "sweep": sw,
            "ellipses": pc.ellipses(a["C2"], center)}


class Override(BaseModel):
    status: Literal["reviewed", "escalated", "dismissed"]
    note: str = ""


@app.post("/events/{eid}/override")
def set_override(eid: str, body: Override):
    if eid not in EVENTS:
        raise HTTPException(404, "unknown event")
    c = db()
    with c:
        c.execute("insert or replace into overrides values (?,?,?,?)",
                  (eid, body.status, body.note, datetime.now(timezone.utc).isoformat()))
    c.close()
    return override_of(eid)


@app.get("/")
def index():
    return FileResponse("static/index.html")
