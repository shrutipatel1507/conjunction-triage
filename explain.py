import numpy as np
from pc import AXES, assess


def why(ev, a, past_peak=False):
    # d = the miss, sm = uncertainty along the miss, m = how many sigma away the miss is.
    d, sm, m = a["miss_km"], a["sigma_miss_km"], a["mahalanobis"]
    (n1, n2), (g1, g2) = ev["names"], ev["age_days"]
    # Find which object and which direction adds the most uncertainty. That's the main reason.
    k, ax, _ = max(a["parts"], key=lambda p: p[2])
    name, age = ev["names"][k], ev["age_days"][k]
    s = f"Miss {d:.2f} km; combined sigma along the miss direction {sm:.2f} km; Mahalanobis distance {m:.2f}. " \
        + ("Covariance supplied by a CDM. " if ev.get("source") == "CDM" else f"TLE ages at TCA: {n1} {g1:.1f} d, {n2} {g2:.1f} d. ")
    # Pick the sentence that fits best: uncertainty bigger than the gap, tiny uncertainty, or normal.
    if sm > d and d >= 2:
        s += f"Large {AXES[ax]} uncertainty from {age:.0f}-day-old TLE ({name}) inflates Pc despite {d:.1f} km miss."
    elif m >= 4:
        s += f"Tight uncertainty ({AXES[ax]} from {name}, {age:.1f}-day-old TLE) puts the miss {m:.1f} sigma out, so Pc stays low despite only {d:.1f} km miss."
    else:
        s += f"{AXES[ax].capitalize()} uncertainty of {name} ({age:.1f}-day-old TLE) dominates along the miss direction."
    # When the miss is about 1 sigma away, more uncertainty can actually lower the chance.
    if 0.5 <= m <= 2:
        s += " Raising sigma can lower Pc here: the probability spreads over a larger area."
    if past_peak:
        s += " Low Pc here may reflect poor covariance, not safety."
    return s


def tasking(ev, a, scale):
    if ev.get("source") == "CDM":
        return None
    """Advice only: effect of a TLE issued now on the object that drives the miss-direction uncertainty."""
    # Work out what would happen with a brand new TLE for the object that adds the most uncertainty.
    k = max(a["parts"], key=lambda p: p[2])[0]
    fresh = ev["t_s"] / 86400  # a TLE issued now would be this old at TCA
    if ev["age_days"][k] <= fresh:
        return None
    b = assess({**ev, "age_days": tuple(fresh if i == k else x for i, x in enumerate(ev["age_days"]))}, scale)
    if b["sigma_miss_km"] >= 0.95 * a["sigma_miss_km"]:
        return None
    up = b["pc"] > a["pc"]
    return (f"A fresh TLE for {ev['names'][k]} would cut sigma along the miss direction from {a['sigma_miss_km']:.2f} to "
            f"{b['sigma_miss_km']:.2f} km, and Pc would {'rise' if up else 'fall'} from {a['pc']:.1e} to {b['pc']:.1e}"
            + (" (a tighter covariance exposes the real risk; it does not make the event worse)." if up else "."))
