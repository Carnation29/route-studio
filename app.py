"""Route Studio interactive Streamlit dashboard."""

from dataclasses import asdict
from hashlib import sha256
from html import escape
from pathlib import Path
from random import Random
import json

import plotly.graph_objects as go
import streamlit as st

from cvrp.model import Instance, parse_vrp
from cvrp.solver import DEFAULT_SECONDS, DEFAULT_SEED, solve


COLORS = ("#a995ff", "#60d9c6", "#ffc379", "#73b8ff", "#ff8ead", "#b9e679", "#f499fa",
          "#e8e08a", "#ff9b85", "#83dedf", "#c0a4e6", "#f7a0d5", "#f3d396", "#8ec0ff")
DEMO_TIME = 2.0


def demo_instance():
    rng = Random(17)
    points = {1: (49, 48)}
    demands = {1: 0}
    for cx, cy in ((19, 25), (27, 69), (47, 83), (78, 72), (79, 39), (57, 16)):
        for _ in range(12):
            node = len(points) + 1
            points[node] = round(rng.gauss(cx, 6), 2), round(rng.gauss(cy, 5), 2)
            demands[node] = rng.randint(3, 13)
    return Instance("Sample delivery area", 1, 64, points, demands)


def route_map(instance, result=None, selected=None, labels=False):
    figure = go.Figure()
    def add_nodes(nodes, name, color, route=None):
        x, y = zip(*(instance.coordinates[node] for node in nodes))
        stops = [("Depot" if node == instance.depot else str(index)) for index, node in enumerate(nodes)]
        popup = [[node, instance.demands[node], stop] for node, stop in zip(nodes, stops)]
        figure.add_trace(go.Scatter(
            x=x, y=y, mode="lines+markers+text" if labels and selected else "lines+markers",
            text=[stop if stop != "Depot" else "" for stop in stops] if labels and selected else None,
            textfont=dict(size=10, color="#fff"), textposition="top center",
            line=dict(color=color, width=2.4 if selected else 1.65),
            marker=dict(color=color, size=8 if selected else 6, line=dict(width=.6, color="#22233a")),
            name=name, customdata=popup,
            hovertemplate=("Node %{customdata[0]}<br>Demand %{customdata[1]}<br>Visit %{customdata[2]}"
                           "<extra>" + name + "</extra>") if route else None,
        ))

    if result is not None and result.status == "feasible":
        for index, route in enumerate(result.routes, 1):
            if selected is None or index == selected:
                add_nodes(route, f"Vehicle {index:02}", COLORS[(index - 1) % len(COLORS)], route)
    elif instance.customers:
        nodes = instance.customers
        x, y = zip(*(instance.coordinates[node] for node in nodes))
        figure.add_trace(go.Scatter(
            x=x, y=y, mode="markers", name="Customers",
            customdata=[[node, instance.demands[node]] for node in nodes],
            marker=dict(size=9, color="#9d94f6", opacity=.86, line=dict(width=1, color="#c5bfff")),
            hovertemplate="Customer %{customdata[0]}<br>Demand %{customdata[1]}<extra></extra>",
        ))
    depot_x, depot_y = instance.coordinates[instance.depot]
    figure.add_trace(go.Scatter(
        x=[depot_x], y=[depot_y], mode="markers", name="Depot",
        marker=dict(symbol="diamond", size=15, color="#f8e590", line=dict(width=2, color="#17182e")),
        hovertemplate=f"Depot {instance.depot}<extra></extra>",
    ))
    figure.update_layout(
        height=470, margin=dict(l=48, r=28, t=24, b=50),
        paper_bgcolor="#17182c", plot_bgcolor="#17182c", font=dict(color="#c2bfdc", size=11),
        xaxis=dict(title="X coordinate", gridcolor="#303149", zeroline=False),
        yaxis=dict(title="Y coordinate", gridcolor="#303149", zeroline=False, scaleanchor="x", scaleratio=1),
        legend=dict(orientation="h", y=-0.18, x=0), showlegend=selected is not None,
        dragmode="pan",
    )
    return figure


def status_message(result):
    if result.status == "infeasible":
        st.error("Infeasible under these settings. " + " ".join(result.errors))
    elif result.status == "not_found":
        st.warning("The search found no feasible plan within its limit. Feasibility is undetermined.")
    elif result.status == "invalid":
        st.error("Independent validation failed. " + " ".join(result.errors))


def result_dashboard(instance, result, capacity, run_key):
    cols = st.columns(4)
    values = (
        ("Total distance", f"{result.distance:,}" if result and result.status == "feasible" else "—"),
        ("Vehicles used", str(len(result.routes)) if result and result.status == "feasible" else "—"),
        ("Optimization time", f"{result.elapsed:.2f} s" if result else "—"),
        ("Feasibility", {"feasible": "Verified", "infeasible": "Infeasible", "invalid": "Invalid",
                         "not_found": "Undetermined"}[result.status] if result else "Pending"),
    )
    for col, (label, value) in zip(cols, values):
        col.metric(label, value)
    if result:
        status_message(result)

    has_routes = result is not None and result.status == "feasible" and bool(result.routes)
    map_col, details = st.columns([2.35, 1], gap="medium")
    with details:
        with st.container(border=True):
            st.markdown("### Dispatch details")
            st.caption(f"{len(instance.customers)} customers · Depot {instance.depot} · Capacity {capacity:,}")
            selected = None
            labels = False
            if has_routes:
                selected = st.selectbox(
                    "Vehicle", [None, *range(1, len(result.routes) + 1)],
                    format_func=lambda index: "All vehicles" if index is None else f"Vehicle {index:02}",
                    key=f"vehicle_{run_key}",
                )
                if selected:
                    route = result.routes[selected - 1]
                    record = result.metrics[selected - 1]
                    st.write(f"**Distance** {record.distance:,}")
                    st.write(f"**Load** {record.load:,} / {capacity:,}")
                    st.progress(record.load / capacity, text=f"{record.load / capacity:.1%} capacity used")
                    st.caption("Visit sequence")
                    st.write(" → ".join(map(str, route)))
                    labels = st.toggle("Show visit numbers on map", key=f"labels_{run_key}")
                else:
                    total_load = sum(item.load for item in result.metrics)
                    st.write(f"**Fleet utilization** {total_load / (capacity * len(result.routes)):.1%}")
                    st.caption("Select a vehicle to inspect its load and visit order.")
            elif not result:
                st.write("Optimize the current instance to see vehicle assignments and stop order.")
            if result and result.best_at is not None:
                st.caption(f"Best solution found at {result.best_at:.3f} s")
    with map_col:
        st.markdown("### Route map")
        st.plotly_chart(route_map(instance, result, selected, labels), theme=None, key=f"map_{run_key}",
                        config={"displaylogo": False, "scrollZoom": True})
        st.caption("Drag to pan. Scroll to zoom. Hover over a point for customer details.")
    if result and result.status == "feasible":
        st.markdown("### Vehicle manifest")
        records = [{
            "Vehicle": index, "Stops": len(route) - 2, "Distance": metric.distance, "Load": metric.load,
            "Capacity used": f"{metric.load / capacity:.1%}", "Visit sequence": " → ".join(map(str, route)),
        } for index, (route, metric) in enumerate(zip(result.routes, result.metrics), 1)]
        if records:
            st.dataframe(records, hide_index=True, width="stretch")
        else:
            st.info("This instance contains only the depot.")
        st.download_button("Download routing plan", json.dumps(asdict(result), indent=2),
                           file_name="routing-plan.json", mime="application/json", key=f"download_{run_key}")


def comparison(benchmark, scenario, base_capacity, settings):
    if benchmark is None or scenario is None:
        st.info("Run both plans on this instance to compare their distance, fleet use and utilization.")
        return
    capacity, fleet = settings
    rows = [
        {"Measure": "Per-vehicle capacity", "Benchmark": f"{base_capacity:,}", "Scenario": f"{capacity:,}", "Change": f"{capacity - base_capacity:+,}"},
        {"Measure": "Fleet limit", "Benchmark": "Unrestricted", "Scenario": str(fleet or "Unrestricted"), "Change": "—"},
        {"Measure": "Feasibility", "Benchmark": benchmark.status.replace("_", " ").title(),
         "Scenario": scenario.status.replace("_", " ").title(), "Change": "—"},
    ]
    if benchmark.status == scenario.status == "feasible":
        for label, base, new in (
            ("Total distance", benchmark.distance, scenario.distance),
            ("Vehicles used", len(benchmark.routes), len(scenario.routes)),
        ):
            rows.append({"Measure": label, "Benchmark": f"{base:,}", "Scenario": f"{new:,}", "Change": f"{new - base:+,}"})
        if benchmark.routes and scenario.routes:
            demand = sum(metric.load for metric in benchmark.metrics)
            base_use = demand / (len(benchmark.routes) * base_capacity)
            new_use = demand / (len(scenario.routes) * capacity)
            rows.append({"Measure": "Fleet utilization", "Benchmark": f"{base_use:.1%}",
                         "Scenario": f"{new_use:.1%}", "Change": f"{(new_use - base_use) * 100:+.1f} pp"})
    st.dataframe(rows, hide_index=True, width="stretch")


def main():
    st.set_page_config(page_title="Route Studio", page_icon="↗", layout="wide")
    css = Path(__file__).with_name("dashboard.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    with st.sidebar:
        st.markdown('<div class="brand"><span class="brand-icon">↗</span>Route Studio</div>', unsafe_allow_html=True)
        st.divider()
        st.subheader("Routing input")
        upload = st.file_uploader("Upload an instance", type=["vrp"], help="Single-depot CVRP with EUC_2D distances.")
        st.caption("Using a generated demo until you upload a .vrp file.")
        st.divider()
        st.markdown("**Benchmark settings**")
        st.caption("Original capacity · unrestricted fleet · 30 s limit · seed 42")

    if upload is not None:
        raw = upload.getvalue()
        try:
            instance = parse_vrp(raw.decode("utf-8-sig"), upload.name)
        except (UnicodeDecodeError, ValueError) as exc:
            st.error(f"Unable to open this instance. {exc}")
            return
        file_key = sha256(raw).hexdigest()
    else:
        instance, file_key = demo_instance(), "demo"
    if st.session_state.get("file_key") != file_key:
        st.session_state.update(file_key=file_key, baseline=None, scenario=None, scenario_settings=None)
    st.markdown(
        f'<section class="intro"><h1>Vehicle routing planner</h1>'
        f'<p>{escape(instance.name)} · {len(instance.customers):,} customers · '
        f'{sum(instance.demands.values()):,} total demand</p></section>',
        unsafe_allow_html=True,
    )
    baseline_tab, scenario_tab, compare_tab = st.tabs(["Benchmark plan", "Scenario plan", "Compare plans"])
    with baseline_tab:
        label = "Optimize demo" if file_key == "demo" else "Run benchmark"
        if file_key == "demo":
            st.caption("Generated demo · 2-second optimization preview")
        if st.button(label, type="primary", key="run_base"):
            with st.spinner("Optimizing and validating routes…"):
                seconds = DEMO_TIME if file_key == "demo" else DEFAULT_SECONDS
                st.session_state.baseline = solve(instance, seconds=seconds)
        result_dashboard(instance, st.session_state.baseline, instance.capacity, f"base_{file_key}")

    with scenario_tab:
        with st.form(f"scenario_{file_key}"):
            left, right = st.columns(2)
            capacity = left.number_input("Vehicle capacity", min_value=1, value=instance.capacity, step=1)
            fleet = right.number_input("Maximum vehicles", min_value=0, value=0, step=1,
                                      help="Use 0 for an unrestricted fleet.")
            right.caption("0 means unrestricted fleet.")
            run = st.form_submit_button("Run scenario", type="primary")
        if run:
            with st.spinner("Optimizing scenario…"):
                seconds = DEMO_TIME if file_key == "demo" else DEFAULT_SECONDS
                st.session_state.scenario = solve(instance, capacity=capacity, fleet_limit=fleet or None,
                                                  seconds=seconds, seed=DEFAULT_SEED)
                st.session_state.scenario_settings = capacity, fleet
        settings = st.session_state.scenario_settings
        if settings:
            st.caption(f"Displayed scenario · Capacity {settings[0]:,} · Fleet limit {settings[1] or 'unrestricted'}")
        result_dashboard(instance, st.session_state.scenario, settings[0] if settings else capacity,
                         f"scenario_{file_key}")
    with compare_tab:
        st.markdown("### Operating plan comparison")
        comparison(st.session_state.baseline, st.session_state.scenario, instance.capacity,
                   st.session_state.scenario_settings)


if __name__ == "__main__":
    main()
