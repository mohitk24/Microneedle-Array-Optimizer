import warnings
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize, Bounds, NonlinearConstraint

# trust-constr emits harmless quasi-Newton warnings near the optimum
warnings.filterwarnings("ignore", message = "delta_grad == 0.0")
warnings.filterwarnings("ignore", message = "Singular Jacobian")

n_range = range(2, 16)
methods = ("SLSQP", "trust-constr")
starts = [np.array(s) for s in ([0.5, 0.5, 0.5], [0.2, 0.8, 0.3], [0.8, 0.2, 0.7])]

@dataclass(frozen = True)
class Params:

    mu: float = 3.5e-3               # Blood viscosity (Pa·s)
    delta_P: float = 15e3            # Nominal pressure drop (Pa)
    min_clearance: float = 100e-6    # Min gap between neighbouring needles (m)
    R_lb: float = 10e-6              # Needle radius bounds (m)
    R_ub: float = 50e-6
    L_lb: float = 0.5e-3             # Needle length bounds (m)
    L_ub: float = 1.5e-3
    A_lb: float = 0.5e-3             # Array radius bounds (m)
    A_ub: float = 3.0e-3
    ref_radius: float = 0.35e-3      # Reference tissue radius per needle (m)
    R_tent: float = 2.0e-3           # Skin tenting length scale (m)
    F: float = 0.7                   # Total insertion force (N)
    tip_frac: float = 0.1            # Tip radius as a fraction of needle radius
    sigma_crit: float = 1.0e9        # Tip stress needed to puncture skin (Pa)
    E: float = 169e9                 # Needle Young's modulus (Pa, silicon)
    k_buckle: float = 2.0            # Cantilever end factor
    sharp: int = 4                   # Steepness of the penetration "gates"

    @property
    def lb(self):
        return np.array([self.R_lb, self.L_lb, self.A_lb])

    @property
    def ub(self):
        return np.array([self.R_ub, self.L_ub, self.A_ub])

def factors(n, R, L, a, p):

    # Vascular crowding: less tissue per needle -> lower driving pressure
    vascular = 1.0 - np.exp(-(np.pi*a**2/n)/(np.pi*p.ref_radius**2))

    # Too many needles: force is shared, tip stress too low to puncture
    sigma_tip = p.F/(n*np.pi*(p.tip_frac*R)**2)
    puncture = 1.0/(1.0 + (p.sigma_crit/sigma_tip)**p.sharp)

    # Too few needles: each carries more load -> buckling / bending
    p_cr = np.pi**2*p.E*(np.pi*R**4/4)/(p.k_buckle*L)**2
    buckle = 1.0/(1.0 + ((p.F/n)/p_cr)**p.sharp)

    # Skin tenting over large arrays
    tent = np.exp(-((a/p.R_tent)**2))
    return dict(vascular=vascular, puncture=puncture, buckle=buckle, tent=tent)

def flow_rate(n, R, L, a, p):
    # Total flow rate (m^3/s)
    f = factors(n, R, L, a, p)
    q_single = np.pi*R**4*p.delta_P*f["vascular"]/(8*p.mu*L)
    return n*q_single*f["puncture"]*f["buckle"]*f["tent"]

def to_phys(z, p):
    # Normalised
    return p.lb + z*(p.ub - p.lb)

def solve(n, method, z0, p):
    def objective(z):
        R, L, a = to_phys(z, p)
        return -flow_rate(n, R, L, a, p)*1e9

    def spacing(z):
        R, L, a = to_phys(z, p)
        chord = 2*a*np.sin(np.pi/n)
        return (chord - (2*R + p.min_clearance))*1e3

    if method == "SLSQP":
        return minimize(objective, z0, method = "SLSQP", bounds = [(0, 1)]*3,
                        constraints = {"type": "ineq", "fun": spacing},
                        options = {"ftol": 1e-12, "maxiter": 500})
    if method == "trust-constr":
        return minimize(objective, z0, method="trust-constr",
                        bounds = Bounds(np.zeros(3), np.ones(3)),
                        constraints = NonlinearConstraint(spacing, 0, np.inf),
                        options = {"xtol": 1e-10, "gtol": 1e-10, "maxiter": 1000})

def best_for_n(n, method, p):

    best = None
    for z0 in starts:
        try:
            res = solve(n, method, z0, p)
        except Exception:
            continue
        if not np.all(np.isfinite(res.x)):
            continue
        R, L, a = to_phys(np.clip(res.x, 0, 1), p)
        if 2*a*np.sin(np.pi/n) - (2*R + p.min_clearance) < -1e-9:
            continue
        flow = flow_rate(n, R, L, a, p)*1e9
        if best is None or flow > best["flow"]:
            best = dict(n = n, flow = float(flow), R = float(R), L = float(L), r_arr = float(a))
    return best

def sweep(method, p):
    results = (best_for_n(n, method, p) for n in n_range)
    return [r for r in results if r]

def optimum(results):
    return max(results, key=lambda r: r["flow"]) if results else None

if __name__ == "__main__":
    for method in methods:
        results = sweep(method, Params())
        print(f"\nFor {method}:")
        for r in results:
            print(f"For {r['n']:2d} needles, Flow rate = {r['flow']:8.3f} nL/s")
        opt = optimum(results)
        print(f"\nOptimal number of needles for {method}: {opt['n']} needles")
        print(f"Needle Radius      : {opt['R']*1e6:6.2f} µm")
        print(f"Array Radius       : {opt['r_arr']*1e3:6.3f} mm")
        print(f"Needle Length      : {opt['L']*1e3:6.3f} mm")
        print(f"Maximum Flow Rate  : {opt['flow']:6.3f} nL/s")