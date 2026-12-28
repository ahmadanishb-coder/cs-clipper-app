from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
import streamlit as st
from geo import calculate_cable_length_km, calculate_wgs84_km, classify_maritime_zone
from globe import render_cesium_globe
from kml_parser import parse_cable_file
from storage import CABLE_COLORS, load_dpr_history, load_saved_cables, load_telemetry_log, sync_cables_to_github
from ui_inputs import render_input_forms

st.set_page_config(
    page_title="CS Clipper (IMO 9236200) | Project & AIS Tracker",
    page_icon="🚢",
    layout="wide",
    initial_sidebar_state="auto",
)

@st.cache_data(show_spinner=False)
def process_telemetry(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True).dt.tz_localize(None)
    df = df.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)

    prev_lat = df["latitude"].shift(1)
    prev_lon = df["longitude"].shift(1)
    df["segment_km"] = [
        calculate_wgs84_km(lat, lon, p_lat, p_lon) if pd.notna(p_lat) else 0.0
        for lat, lon, p_lat, p_lon in zip(df["latitude"], df["longitude"], prev_lat, prev_lon)
    ]
    df["segment_hours"] = (df["timestamp"] - df["timestamp"].shift(1)).dt.total_seconds().fillna(0) / 3600.0

    nav_str = df["nav_status"].astype(str)
    sog = pd.to_numeric(df["sog_knots"], errors="coerce").fillna(0.0)
    df["op_mode"] = np.select(
        [
            nav_str.str.contains("Restricted", case=False, na=False) | ((sog > 0.5) & (sog <= 4.5)),
            (sog <= 0.5) | nav_str.str.contains("Moored|Anchor", case=False, na=False),
        ],
        ["Cable Laying / Repair", "Port Stay / Station Keeping"],
        default="Transit",
    )

    zones = [classify_maritime_zone(lat, lon) for lat, lon in zip(df["latitude"], df["longitude"])]
    df["macro_region"] = [z[0] for z in zones]
    df["country_area"] = [z[1] for z in zones]
    df["legal_zone"] = [z[2] for z in zones]
    return df

st.title("🚢 CS CLIPPER (IMO: 9236200 | MMSI: 236765000)")
st.caption("Executive Project Tracker | DPR PDF Auto-Extractor + 6-Hour Live AIS | WGS84 (km)")

render_input_forms()

cables_lib = load_saved_cables()
for item in cables_lib:
    if "length_km" not in item:
        item["length_km"] = calculate_cable_length_km(item.get("geojson"))

with st.sidebar:
    st.header("1. Submarine Cable Routes")
    uploaded_cable = st.file_uploader("Add Cable Route (KML / KMZ / GeoJSON)", type=["kml", "kmz", "geojson", "json"])
    if uploaded_cable is not None:
        default_label = uploaded_cable.name.rsplit(".", 1)[0]
        custom_name = st.text_input("Route Display Name", value=default_label)
        if st.button("➕ Save Route to Library"):
            parsed = parse_cable_file(uploaded_cable)
            if parsed:
                cables_lib.append({
                    "name": custom_name.strip() or default_label,
                    "visible": True,
                    "color": CABLE_COLORS[len(cables_lib) % len(CABLE_COLORS)],
                    "length_km": calculate_cable_length_km(parsed),
                    "geojson": parsed,
                })
                sync_cables_to_github(cables_lib)
                st.rerun()

    if cables_lib:
        st.markdown("**Saved Cable Layers:**")
        changed, to_delete = False, None
        for idx, item in enumerate(cables_lib):
            c_tog, c_txt, c_del = st.columns([0.2, 0.65, 0.15])
            new_vis = c_tog.checkbox("Visible", value=item.get("visible", True), key=f"vis_{idx}", label_visibility="collapsed")
            new_name = c_txt.text_input("Name", value=item["name"], key=f"rename_{idx}", label_visibility="collapsed")
            c_txt.caption(f"📏 **{item.get('length_km', 0):,.2f} km**")
            if c_del.button("🗑️", key=f"del_{idx}"):
                to_delete = idx
            if new_vis != item.get("visible", True) or new_name != item["name"]:
                cables_lib[idx]["visible"], cables_lib[idx]["name"], changed = new_vis, new_name, True
        if to_delete is not None:
            cables_lib.pop(to_delete)
            sync_cables_to_github(cables_lib)
            st.rerun()
        elif changed:
            sync_cables_to_github(cables_lib)

    st.header("2. Filters")
    if st.button("🔄 Refresh AIS Log"):
        st.cache_data.clear()
        st.rerun()
    macro_region = st.radio("Macro Region", ["All Regions", "Southeast Asia", "Pacific Ocean"], index=0)
    date_range = st.date_input(
        "Date Range",
        value=(datetime(2022, 1, 1), datetime(2026, 12, 31)),
        min_value=datetime(2022, 1, 1),
        max_value=datetime(2026, 12, 31),
    )
    op_filter = st.multiselect(
        "Operational Status",
        ["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"],
        default=["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"],
    )

raw_df = load_telemetry_log()
if st.session_state.get("manual_rows"):
    m_df = pd.DataFrame(st.session_state["manual_rows"])
    raw_df = m_df if raw_df.empty else pd.concat([raw_df, m_df], ignore_index=True)

df = process_telemetry(raw_df) if not raw_df.empty else raw_df
if not df.empty:
    if isinstance(date_range, tuple) and len(date_range) == 2:
        df = df[
            (df["timestamp"] >= pd.to_datetime(date_range[0]))
            & (df["timestamp"] <= pd.to_datetime(date_range[1]) + timedelta(days=1))
        ]
    if macro_region != "All Regions":
        df = df[df["macro_region"] == macro_region]
    df = df[df["op_mode"].isin(op_filter)]

dpr_hist_df = load_dpr_history()
if "latest_dpr_kpis" not in st.session_state and not dpr_hist_df.empty:
    st.session_state["latest_dpr_kpis"] = dpr_hist_df.iloc[-1].to_dict()

if "latest_dpr_kpis" in st.session_state:
    dk = st.session_state["latest_dpr_kpis"]
    st.subheader(f"📑 Latest DPR Summary: {dk['operation_detail']}")
    total_km = float(dk.get("cable_total_km", 0) or 0)
    laid_24h = float(dk.get("cable_laid_24h_km", 0) or 0)
    laid_td = float(dk.get("cable_laid_todate_km", 0) or 0)
    rem_km = float(dk.get("cable_remaining_km", 0) or 0)
    fuel_m3 = float(dk.get("fuel_remaining_m3", 0) or 0)
    pct_complete = (laid_td / total_km * 100) if total_km > 0 else 0.0

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total Scope to Lay", f"{total_km:.3f} km")
    k2.metric("Laid Last 24h / To Date", f"{laid_24h:.3f} / {laid_td:.3f} km")
    k3.metric("Remaining Cable", f"{rem_km:.3f} km", f"{pct_complete:.1f}% laid")
    k4.metric("Est. Days Remaining", f"{(rem_km / laid_24h):.1f} d" if laid_24h > 0 else "N/A")
    k5.metric("Fuel Remaining (ROB)", f"{fuel_m3:,.1f} m³")

active_cables = [c for c in cables_lib if c.get("visible", True)]
if not df.empty:
    latest = df.iloc[-1]
    st.info(
        f"**Latest Position ({latest['source']}):** {latest['timestamp'].strftime('%Y-%m-%d %H:%M UTC')} | "
        f"**{latest['latitude']:.4f}°, {latest['longitude']:.4f}°** | {latest['country_area']} ({latest['legal_zone']}) | "
        f"Mode: **{latest['op_mode']}**"
    )
    ops_df = df[df["op_mode"] == "Cable Laying / Repair"]
    ops_km = ops_df["segment_km"].sum()
    ops_hrs = ops_df["segment_hours"].sum()
    avg_lay_rate = (ops_km / ops_hrs) if ops_hrs > 0 else 0.0

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total Track Distance", f"{df['segment_km'].sum():,.1f} km")
    c2.metric("Cable Ops Track", f"{ops_km:,.1f} km")
    c3.metric("Cable Ops Duration", f"{ops_hrs:,.0f} hrs")
    c4.metric("Avg Lay Speed", f"{avg_lay_rate:.2f} km/h")
    c5.metric("Transit Distance", f"{df[df['op_mode'] == 'Transit']['segment_km'].sum():,.1f} km")

if not df.empty or active_cables:
    render_cesium_globe(df, active_cables=active_cables)

if not dpr_hist_df.empty:
    st.subheader("🗂️ Historical Daily Progress Reports (Saved in GitHub)")
    st.dataframe(dpr_hist_df.sort_values("timestamp", ascending=False), use_container_width=True, hide_index=True)

if active_cables:
    st.subheader("🔌 Active Submarine Cable Routes (WGS84 Length)")
    cable_df = pd.DataFrame([
        {
            "Route Name": c["name"],
            "Segments": len(c.get("geojson", {}).get("features", [])),
            "Total Length (km)": round(c.get("length_km", 0), 2),
        }
        for c in active_cables
    ])
    st.dataframe(cable_df, use_container_width=True, hide_index=True)

if not df.empty:
    st.subheader("📊 Maritime Legal Zone Breakdown")
    col_l, col_r = st.columns(2)
    with col_l:
        legal_summary = (
            df.groupby(["legal_zone", "country_area"], as_index=False)
            .agg(Distance_km=("segment_km", "sum"), Duration_hrs=("segment_hours", "sum"))
            .sort_values("Distance_km", ascending=False)
        )
        legal_summary["Distance_km"] = legal_summary["Distance_km"].round(1)
        legal_summary["Duration_hrs"] = legal_summary["Duration_hrs"].round(1)
        st.dataframe(legal_summary, use_container_width=True, hide_index=True)
    with col_r:
        st.bar_chart(df.groupby("legal_zone")["segment_km"].sum(), horizontal=True)

    st.subheader("📋 Logged Waypoint & Telemetry Records")
    log_view = (
        df[["timestamp", "latitude", "longitude", "sog_knots", "op_mode", "country_area", "legal_zone", "segment_km", "source"]]
        .sort_values("timestamp", ascending=False)
        .copy()
    )
    log_view["segment_km"] = log_view["segment_km"].round(2)
    st.dataframe(log_view, use_container_width=True, hide_index=True)
    st.download_button(
        "📥 Download Filtered Report (CSV)",
        data=log_view.to_csv(index=False).encode("utf-8"),
        file_name=f"CS_Clipper_Report_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv",
        mime="text/csv",
    )
elif not active_cables:
    st.warning("No telemetry records or active cable routes selected. Drop a DPR PDF above or add a KML route in the sidebar!")
