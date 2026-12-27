from datetime import datetime, timedelta, timezone
import pandas as pd
import streamlit as st
from geo import calculate_cable_length_km, calculate_wgs84_km, classify_maritime_zone
from globe import render_cesium_globe
from kml_parser import parse_cable_file
from storage import CABLE_COLORS, load_saved_cables, load_telemetry_log, push_row_to_github, sync_cables_to_github

st.set_page_config(page_title="CS Clipper (IMO 9236200) | AIS & DPR Tracker", page_icon="🚢", layout="wide", initial_sidebar_state="collapsed")

def process_telemetry(df):
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)
    df["segment_km"] = df.apply(lambda r: calculate_wgs84_km(r["latitude"], r["longitude"], df["latitude"].shift(1).loc[r.name], df["longitude"].shift(1).loc[r.name]), axis=1)
    df["segment_hours"] = (df["timestamp"] - df["timestamp"].shift(1)).dt.total_seconds().fillna(0) / 3600.0
    df["op_mode"] = df.apply(lambda r: "Cable Laying / Repair" if ("Restricted" in str(r["nav_status"]) or 0.5 < r["sog_knots"] <= 4.5) else ("Port Stay / Station Keeping" if r["sog_knots"] <= 0.5 or "Moored" in str(r["nav_status"]) else "Transit"), axis=1)
    zones = df.apply(lambda r: classify_maritime_zone(r["latitude"], r["longitude"]), axis=1)
    df["macro_region"], df["country_area"], df["legal_zone"] = [z[0] for z in zones], [z[1] for z in zones], [z[2] for z in zones]
    return df

st.title("🚢 CS CLIPPER (IMO: 9236200 | MMSI: 236765000)")
st.caption("Unified Historical DPR + Automated 6-Hour Live AIS Dashboard | WGS84 Distance (km)")

with st.expander("➕ Log Manual Position / Port Call (Mobile Entry)", expanded=False):
    with st.form("manual_entry_form", clear_on_submit=True):
        col_a, col_b = st.columns(2)
        entry_date = col_a.date_input("Date (UTC)", value=datetime.now(timezone.utc).date())
        entry_time = col_b.time_input("Time (UTC)", value=datetime.now(timezone.utc).time().replace(second=0, microsecond=0))
        col_c, col_d = st.columns(2)
        lat_in = col_c.number_input("Latitude (Decimal °)", min_value=-90.0, max_value=90.0, value=1.2650, format="%.5f")
        lon_in = col_d.number_input("Longitude (Decimal °)", min_value=-180.0, max_value=180.0, value=103.8200, format="%.5f")
        col_e, col_f = st.columns(2)
        sog_in = col_e.number_input("Speed (Knots)", min_value=0.0, max_value=25.0, value=2.5, step=0.1)
        status_in = col_f.selectbox("Activity / Nav Status", ["Restricted Maneuverability", "Underway using Engine", "Moored / Port Stay"])
        if st.form_submit_button("💾 Save Waypoint to Log"):
            ts_str = f"{entry_date} {entry_time.strftime('%H:%M:%S')}"
            st.session_state.setdefault("manual_rows", []).append({"timestamp": pd.to_datetime(ts_str), "latitude": lat_in, "longitude": lon_in, "sog_knots": sog_in, "nav_status": status_in, "source": "Manual Entry"})
            try:
                ok, msg = push_row_to_github(f"{ts_str},{lat_in:.5f},{lon_in:.5f},{sog_in:.1f},{status_in},Manual Entry")
                st.success(msg) if ok else st.info(msg)
            except Exception as e:
                st.warning(f"Added to session view (GitHub sync skipped: {e})")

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
                length_km = calculate_cable_length_km(parsed)
                cables_lib.append({"name": custom_name.strip() or default_label, "visible": True, "color": CABLE_COLORS[len(cables_lib) % len(CABLE_COLORS)], "length_km": length_km, "geojson": parsed})
                sync_cables_to_github(cables_lib)
                st.rerun()
            else:
                st.error("No LineString coordinates found in that file.")

    if cables_lib:
        st.markdown("**Saved Cable Layers (Toggle & Rename):**")
        changed, to_delete = False, None
        for idx, item in enumerate(cables_lib):
            c_tog, c_txt, c_del = st.columns([0.2, 0.65, 0.15])
            new_vis = c_tog.checkbox("", value=item.get("visible", True), key=f"vis_{idx}")
            new_name = c_txt.text_input("", value=item["name"], key=f"rename_{idx}", label_visibility="collapsed")
            c_txt.caption(f"📏 Length: **{item.get('length_km', 0):,.2f} km** (WGS84)")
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

    st.header("2. Vessel Data & Filters")
    if st.button("🔄 Refresh Latest AIS Log"):
        st.rerun()
    uploaded_ais = st.file_uploader("Append Historical DPR CSV", type=["csv"])
    macro_region = st.radio("Macro Region", ["All Regions", "Southeast Asia", "Pacific Ocean"], index=0)
    date_range = st.date_input("Date Range", value=(datetime(2022, 1, 1), datetime(2026, 12, 31)), min_value=datetime(2022, 1, 1), max_value=datetime(2026, 12, 31))
    op_filter = st.multiselect("Operational Status", ["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"], default=["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"])

raw_df = load_telemetry_log()
if st.session_state.get("manual_rows"):
    m_df = pd.DataFrame(st.session_state["manual_rows"])
    raw_df = m_df if raw_df.empty else pd.concat([raw_df, m_df], ignore_index=True)
if uploaded_ais is not None:
    e_df = pd.read_csv(uploaded_ais).assign(timestamp=lambda d: pd.to_datetime(d["timestamp"]), source=lambda d: d["source"] if "source" in d.columns else "Uploaded DPR")
    raw_df = e_df if raw_df.empty else pd.concat([raw_df, e_df], ignore_index=True)

df = process_telemetry(raw_df) if not raw_df.empty else raw_df
if not df.empty:
    if isinstance(date_range, tuple) and len(date_range) == 2:
        df = df[(df["timestamp"] >= pd.to_datetime(date_range[0])) & (df["timestamp"] <= pd.to_datetime(date_range[1]) + timedelta(days=1))]
    if macro_region != "All Regions":
        df = df[df["macro_region"] == macro_region]
    df = df[df["op_mode"].isin(op_filter)]

active_cables = [c for c in cables_lib if c.get("visible", True)]
if not df.empty:
    latest = df.iloc[-1]
    st.info(f"**Latest Position ({latest['source']}):** {latest['timestamp'].strftime('%Y-%m-%d %H:%M UTC')} | **{latest['latitude']:.4f}°, {latest['longitude']:.4f}°** | {latest['country_area']} ({latest['legal_zone']}) | Mode: **{latest['op_mode']}**")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Distance (WGS84)", f"{df['segment_km'].sum():,.1f} km")
    c2.metric("Cable Ops Distance", f"{df[df['op_mode'] == 'Cable Laying / Repair']['segment_km'].sum():,.1f} km")
    c3.metric("Cable Ops Hours", f"{df[df['op_mode'] == 'Cable Laying / Repair']['segment_hours'].sum():,.0f} hrs")
    c4.metric("Transit Distance", f"{df[df['op_mode'] == 'Transit']['segment_km'].sum():,.1f} km")

if not df.empty or active_cables:
    render_cesium_globe(df, active_cables=active_cables)

if active_cables:
    st.subheader("🔌 Active Submarine Cable Routes (WGS84 Length)")
    cable_rows = [{"Route Name": c["name"], "Segments": len(c.get("geojson", {}).get("features", [])), "Total Length (km)": round(c.get("length_km", 0), 2)} for c in active_cables]
    cable_df = pd.DataFrame(cable_rows)
    st.dataframe(cable_df, use_container_width=True, hide_index=True)
    st.caption(f"**Combined Active Cable Length:** {cable_df['Total Length (km)'].sum():,.2f} km")

if not df.empty:
    st.subheader("📊 Maritime Legal Zone Breakdown")
    col_l, col_r = st.columns(2)
    with col_l:
        legal_summary = df.groupby(["legal_zone", "country_area"], as_index=False).agg(Distance_km=("segment_km", "sum"), Duration_hrs=("segment_hours", "sum")).sort_values("Distance_km", ascending=False)
        legal_summary["Distance_km"], legal_summary["Duration_hrs"] = legal_summary["Distance_km"].round(1), legal_summary["Duration_hrs"].round(1)
        st.dataframe(legal_summary, use_container_width=True, hide_index=True)
    with col_r:
        st.bar_chart(df.groupby("legal_zone")["segment_km"].sum(), horizontal=True)
    st.subheader("📋 Logged Waypoint & Telemetry Records")
    log_view = df[["timestamp", "latitude", "longitude", "sog_knots", "op_mode", "country_area", "legal_zone", "segment_km", "source"]].sort_values("timestamp", ascending=False).copy()
    log_view["segment_km"] = log_view["segment_km"].round(2)
    st.dataframe(log_view, use_container_width=True, hide_index=True)
    st.download_button("📥 Download Filtered Waypoint & Distance Report (CSV)", data=log_view.to_csv(index=False).encode("utf-8"), file_name=f"CS_Clipper_Report_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv", mime="text/csv")
elif not active_cables:
    st.warning("No telemetry records or active cable routes selected. Log a waypoint above or add a KML route in the sidebar!")
