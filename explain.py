import numpy as np
from pc import AXES


def why(ev, a, past_peak=False):
    d, sm, m = a["miss_km"], a["sigma_miss_km"], a["mahalanobis"]
    (n1, n2), (g1, g2) = ev["names"], ev["age_days"]
    k, ax, _ = max(a["parts"], key=lambda p: p[2])
    name, age = ev["names"][k], ev["age_days"][k]
    s = f"Miss {d:.2f} km; combined sigma along the miss direction {sm:.2f} km; Mahalanobis distance {m:.2f}. " \
        f"TLE ages at TCA: {n1} {g1:.1f} d, {n2} {g2:.1f} d. "
    if sm > d and d >= 2:
        s += f"Large {AXES[ax]} uncertainty from {age:.0f}-day-old TLE ({name}) inflates Pc despite {d:.1f} km miss."
    elif m >= 4:
        s += f"Tight uncertainty ({AXES[ax]} from {name}, {age:.1f}-day-old TLE) puts the miss {m:.1f} sigma out, so Pc stays low despite only {d:.1f} km miss."
    else:
        s += f"{AXES[ax].capitalize()} uncertainty of {name} ({age:.1f}-day-old TLE) dominates along the miss direction."
    if 0.5 <= m <= 2:
        s += " Raising sigma can lower Pc here: the probability spreads over a larger area."
    if past_peak:
        s += " Low Pc here may reflect poor covariance, not safety."
    return s
