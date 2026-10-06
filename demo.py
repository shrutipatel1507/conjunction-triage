import numpy as np

V = 7.546  # km/s, circular at r = 7000 km
R0 = np.array([7000.0, 0, 0])
Y, Z = np.array([0, 1.0, 0]), np.array([0, 0, 1.0])


def demo_events(t_s):
    """Two injected events built from synthetic states at TCA, run through the same Pc code."""
    u = (Y + Z) / np.sqrt(2)
    a = {"id": "demo-a", "hbr_km": 0.010, "demo": "DEMO: ~5 km miss, huge uncertainty (old TLEs) - ranks high",
         "names": ("DEMO-A1 (old TLE)", "DEMO-A2 (old TLE)"), "norad": (0, 0), "t_s": t_s,
         "r": (R0, R0 + 5.0 * u), "v": (V * Y, V * Z), "age_days": (9.0, 7.0)}
    b = {"id": "demo-b", "hbr_km": 0.010, "demo": "DEMO: 2.5 km miss, tiny uncertainty (fresh TLEs) - ranks low",
         "names": ("DEMO-B1 (fresh TLE)", "DEMO-B2 (fresh TLE)"), "norad": (0, 0), "t_s": t_s + 3600,
         "r": (R0, R0 + np.array([2.5, 0, 0])), "v": (V * Y, -V * Y), "age_days": (0.3, 0.3)}
    return [a, b]
