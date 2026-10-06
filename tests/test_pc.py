import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pc
from demo import demo_events


# Our integral should agree with a brute-force random simulation.
def test_foster_matches_monte_carlo():
    C2, miss, hbr = np.diag([0.5**2, 0.2**2]), 1.0, 0.05
    p = np.random.default_rng(1).multivariate_normal([miss, 0], C2, 2_000_000)
    mc = np.mean(np.hypot(p[:, 0], p[:, 1]) < hbr)
    assert abs(pc.foster_pc(miss, C2, hbr) - mc) / mc < 0.1


# For a far miss, a bigger uncertainty cloud should make a hit more likely.
def test_pc_rises_with_sigma_when_miss_is_far():
    pcs = [pc.foster_pc(5.0, np.diag([s**2, s**2])) for s in (0.5, 1.0, 2.0)]
    assert pcs[0] < pcs[1] < pcs[2]


# The three direction vectors (up, along, sideways) must be proper perpendicular unit vectors.
def test_rtn_axes_are_unit_and_orthogonal():
    ev = demo_events(0)[0]
    Q = pc.rtn_matrix(ev["r"][0], ev["v"][0])
    assert np.allclose(Q.T @ Q, np.eye(3))


# Second formula (Chan) should give the same answer as Foster for a round cloud.
def test_chan_series_matches_foster_for_circular_case():
    C2 = np.diag([0.4**2, 0.4**2])
    for miss in (0.0, 0.5, 1.2):
        f, c = pc.foster_pc(miss, C2, 0.05), pc.chan_pc(miss, C2, 0.05)
        assert abs(f - c) / f < 0.03
