import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from app import methods, n_range, Params, factors, optimum, sweep

st.set_page_config(page_title = "Microneedle Array", page_icon = "🩸", layout = "wide")

defaults = dict(
    solvers=list(methods), F=0.7, sigma_crit=1.0, clearance=100,
    R_rng=(10, 50), L_rng=(0.5, 1.5), A_rng=(0.5, 3.0),
    mu=3.5, delta_P=15.0, ref_radius=0.35, R_tent=2.0,
    tip_frac=0.10, E=169, k_buckle=2.0, sharp=4,
)
for key, val in defaults.items():
    st.session_state.setdefault(key, val)

def reset_defaults():
    for key, val in defaults.items():
        st.session_state[key] = val

with st.sidebar:
    st.header("Controls")
    st.button("Reset", on_click=reset_defaults)
    solvers = st.multiselect("Solvers", list(methods), key="solvers")

    st.subheader("Bed-of-nails Effect")
    F = st.slider("Insertion force (N)", 0.1, 2.0, step=0.05, key="F",
                  help="Total force pressed onto the array. Shared across all needles.")
    sigma_crit = st.slider("Puncture stress at tip (GPa)", 0.2, 3.0, step=0.1, key="sigma_crit",
                           help="Tip stress needed to break through skin.")

    st.subheader("Design limits")
    R_rng = st.slider("Needle radius (µm)", 5, 100, step=1, key="R_rng")
    L_rng = st.slider("Needle length (mm)", 0.2, 3.0, step=0.05, key="L_rng")
    A_rng = st.slider("Array radius (mm)", 0.3, 5.0, step=0.05, key="A_rng")
    clearance = st.slider("Minimum gap between needles (µm)", 20, 300, step=10, key="clearance")

    with st.expander("Advanced physics"):
        mu = st.slider("Blood viscosity (mPa·s)", 1.0, 10.0, step=0.1, key="mu")
        delta_P = st.slider("Nominal pressure drop (kPa)", 5.0, 40.0, step=0.5, key="delta_P")
        ref_radius = st.slider("Reference tissue radius per needle (mm)", 0.1, 1.0,
                               step=0.05, key="ref_radius",
                               help="Vascular crowding: tissue area per needle vs. this reference.")
        R_tent = st.slider("Skin tenting length (mm)", 0.5, 5.0, step=0.1, key="R_tent")
        tip_frac = st.slider("Tip radius per needle radius", 0.05, 0.30, step=0.01, key="tip_frac")
        E = st.slider("Needle Young's modulus (GPa)", 50, 300, step=1, key="E")
        k_buckle = st.slider("Buckling end factor", 0.5, 2.0, step=0.1, key="k_buckle")
        sharp = st.slider("Gate steepness", 2, 8, step=1, key="sharp")

# Convert display units -> SI for the model
params = dict(
    mu=mu * 1e-3, delta_P=delta_P * 1e3, min_clearance=clearance * 1e-6,
    R_lb=R_rng[0] * 1e-6, R_ub=R_rng[1] * 1e-6,
    L_lb=L_rng[0] * 1e-3, L_ub=L_rng[1] * 1e-3,
    A_lb=A_rng[0] * 1e-3, A_ub=A_rng[1] * 1e-3,
    ref_radius=ref_radius * 1e-3, R_tent=R_tent * 1e-3,
    F=float(F), tip_frac=float(tip_frac), sigma_crit=sigma_crit * 1e9,
    E=E * 1e9, k_buckle=float(k_buckle), sharp=int(sharp),
)
p = Params(**params)

@st.cache_data(show_spinner=False)
def run_sweep(method, params):
    return sweep(method, Params(**params))

@st.cache_data(show_spinner=False)
def peak_for_force(force, params):
    res = sweep("SLSQP", Params(**{**params, "F": float(force)}))
    o = optimum(res)
    return (o["n"], o["flow"]) if o else (None, None)

def at_bounds(o):
    checks = [("needle radius", o["R"], p.R_lb, p.R_ub),
              ("needle length", o["L"], p.L_lb, p.L_ub),
              ("array radius", o["r_arr"], p.A_lb, p.A_ub)]
    return [name for name, v, lo, hi in checks
            if abs(v - lo) <= 1e-6 * hi or abs(v - hi) <= 1e-6 * hi]

st.title("🩸 Microneedle Array Optimizer")
st.caption("Find the needle count, radius, and length, and array radius that maximize "
           "blood flow through microneedle array.")

if not solvers:
    st.info("Pick at least one solver in the sidebar.")
    st.stop()

with st.spinner("Optimizing..."):
    results = {m: run_sweep(m, params) for m in solvers}
opts = {m: optimum(r) for m, r in results.items()}

if all(o is None for o in opts.values()):
    st.error("No feasible design. Widen the array radius range, lower the minimum gap, "
             "or reduce the maximum needle radius.")
    st.stop()

for m, o in opts.items():
    with st.container(border=True):
        st.markdown(f"**{m}**")
        if o is None:
            st.warning("No feasible design found.")
            continue
        c = st.columns(5)
        c[0].metric("Optimal needles", o["n"])
        c[1].metric("Needle radius", f"{o['R'] * 1e6:.2f} µm")
        c[2].metric("Array radius", f"{o['r_arr'] * 1e3:.3f} mm")
        c[3].metric("Needle length", f"{o['L'] * 1e3:.3f} mm")
        c[4].metric("Max flow rate", f"{o['flow']:.2f} nL/s")

found = [o for o in opts.values() if o]
if not found:
    st.error("No feasible design found across the selected solvers.")
    st.stop()

if len(found) == 2:
    a, b = found
    if a["n"] == b["n"] and abs(a["flow"] - b["flow"]) <= 1e-3 * max(a["flow"], b["flow"]):
        st.success("Both solvers agree on the optimum.")
    else:
        st.warning("The solvers disagree. Treat the higher-flow result with caution and "
                   "check the Design details tab.")

edge = at_bounds(found[0])
if edge:
    st.info(f"At its limit: {', '.join(edge)}. Flow scales as R⁴/L, so the optimizer pushes "
            "radius up and length down until a limit stops it. Adjust the limits in the sidebar.")

tab_flow, tab_table, tab_why, tab_sens, tab_about = st.tabs(
    ["Flow vs needles", "Design details", "Why it peaks", "Sensitivity", "About the model"])

with tab_flow:
    styles = {"SLSQP": dict(symbol="circle", dash="solid"),
              "trust-constr": dict(symbol="diamond-open", dash="dot")}
    fig = go.Figure()
    for m, res in results.items():
        fig.add_trace(go.Scatter(
            x=[r["n"] for r in res], y=[r["flow"] for r in res], name=m,
            mode="lines+markers", line=dict(dash=styles[m]["dash"]),
            marker=dict(symbol=styles[m]["symbol"], size=9),
            hovertemplate="n = %{x}<br>%{y:.2f} nL/s<extra>" + m + "</extra>"))
        o = opts[m]
        if o:
            fig.add_trace(go.Scatter(
                x=[o["n"]], y=[o["flow"]], mode="markers", name=f"{m} optimum",
                marker=dict(symbol="star", size=18), hoverinfo="skip"))
    fig.update_layout(xaxis=dict(title="Number of needles", dtick=1),
                      yaxis=dict(title="Maximum flow rate (nL/s)"),
                      hovermode="x unified", height=450, margin=dict(t=20))
    st.plotly_chart(fig)

    for m, res in results.items():
        missing = [n for n in n_range if n not in {r["n"] for r in res}]
        if missing:
            st.caption(f"{m}: no feasible design for n = {', '.join(map(str, missing))}.")

with tab_table:
    df = pd.DataFrame([
        {"Solver": m, "Needles": r["n"], "Flow rate (nL/s)": round(r["flow"], 2),
         "Needle radius (µm)": round(r["R"] * 1e6, 3),
         "Needle length (mm)": round(r["L"] * 1e3, 3),
         "Array radius (mm)": round(r["r_arr"] * 1e3, 3),
         "Optimal": "★" if opts[m] and r["n"] == opts[m]["n"] else ""}
        for m, res in results.items() for r in res])
    st.dataframe(df, hide_index=True)
    st.download_button("Download CSV", df.to_csv(index=False),
                       "microneedle_results.csv", "text/csv")

with tab_why:
    st.write("Each factor multiplies the ideal flow. A factor near 1 is not limiting; "
             "a factor that drops with n is what bends the curve.")
    pick = st.radio("Solver", [m for m, r in results.items() if r], horizontal=True)
    res = results[pick]
    fac = [factors(r["n"], r["R"], r["L"], r["r_arr"], p) for r in res]
    labels = {"vascular": "Vascular supply", "puncture": "Skin puncture (too many needles)",
              "buckle": "Buckling (too few needles)", "tent": "Skin tenting"}
    fig2 = go.Figure()
    for key, label in labels.items():
        fig2.add_trace(go.Scatter(x=[r["n"] for r in res], y=[float(f[key]) for f in fac],
                                  mode="lines+markers", name=label))
    fig2.update_layout(xaxis=dict(title="Number of needles", dtick=1),
                       yaxis=dict(title="Flow multiplier (0-1)", range=[0, 1.05]),
                       hovermode="x unified", height=420, margin=dict(t=20))
    st.plotly_chart(fig2)

with tab_sens:
    st.write("How stable is the optimal needle count when the insertion force changes? "
             "Uses SLSQP with all other settings from the sidebar.")
    f_lo, f_hi = st.slider("Force range (N)", 0.1, 2.0, (0.4, 1.2), step=0.05)
    n_pts = st.slider("Number of points", 5, 25, 9)
    if st.toggle("Run sensitivity sweep"):
        forces = np.linspace(f_lo, f_hi, n_pts)
        bar = st.progress(0.0)
        rows = []
        for i, f in enumerate(forces):
            n_opt, q = peak_for_force(round(float(f), 4), params)
            rows.append({"Force (N)": round(float(f), 3), "Optimal needles": n_opt,
                         "Max flow (nL/s)": None if q is None else round(q, 2)})
            bar.progress((i + 1) / len(forces))
        bar.empty()
        sens = pd.DataFrame(rows)
        ok = sens.dropna()
        if ok.empty:
            st.warning("No feasible design in this force range.")
        else:
            fig3 = go.Figure(go.Scatter(x=ok["Force (N)"], y=ok["Optimal needles"],
                                        mode="lines+markers", line=dict(shape="hv")))
            fig3.add_vline(x=float(F), line_dash="dot",
                           annotation_text="current force", annotation_position="top")
            fig3.update_layout(xaxis=dict(title="Insertion force (N)"),
                               yaxis=dict(title="Optimal needles", dtick=1),
                               height=380, margin=dict(t=30))
            st.plotly_chart(fig3)
            st.dataframe(sens, hide_index=True)

with tab_about:
    st.markdown("**Flow model.** Hagen-Poiseuille flow per needle, scaled by four multipliers:")
    st.latex(r"Q = n\,\frac{\pi R^4 \Delta P}{8\mu L}\;"
             r"f_{\text{vascular}}\,f_{\text{puncture}}\,f_{\text{buckle}}\,f_{\text{tent}}")
    st.markdown(
        "- **Vascular crowding:** less tissue per needle lowers the driving pressure.\n"
        "- **Puncture (too many needles):** the force is shared, so tip stress drops below "
        "the stress needed to break the skin.\n"
        "- **Buckling (too few needles):** each needle carries more load. It only matters "
        "for thin, long needles.\n"
        "- **Skin tenting:** large arrays stretch the skin instead of piercing it.\n\n"
        "**Optimization.** The needle count is an integer, so every value is "
        "solved exactly. For each n, SLSQP and trust-constr maximize flow over R, L and "
        "array radius, with a spacing constraint between neighbours. Each solve uses 3 "
        "starting points.\n\n")