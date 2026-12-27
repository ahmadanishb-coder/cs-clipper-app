import base64
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
import pandas as pd
import streamlit as st
from geo import calculate_wgs84_km, classify_maritime_zone
from globe import render_cesium_globe
from kml_parser import parse_cable_file

VESSEL_NAME = "CS CLIPPER"
VESSEL_IMO = "9236200"
VESSEL_MMSI = "236765000"
GITHUB_REPO = "ahmadanishb-coder/cs-clipper-app"
LOG_FILE = "cs_clipper_ais_log.csv"

st.set_page_config(page_title="CS Clipper (IMO 9236200) | AIS & DPR Tracker", page_icon="🚢", layout="wide", initial_sidebar_state="collapsed")

def push_row_to_github(new_row_csv):
    token = st.secrets.get("GITHUB_TOKEN", os.environ.get("GITHUB_TOKEN", "")).strip()
    if not token:
        return False, "Saved for this session only. Add GITHUB_TOKEN in Streamlit Secrets to save permanently to GitHub."
    api_url = "https://github.com" + GITHUB_REPO + "/contents/" + LOG_FILE
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3+json"}
    req = urllib.request.Request(api_url, headers=headers)
    with urllib.request.urlopen(req) as resp:
        file_info = json.loads(resp.read().decode())
    current_text = base64.b64decode(file_info["content"]).decode("utf-8").rstrip("\n")
    updated_text = f"{current_text}\n{new_row_csv}\n"
    payload = json.dumps({
        "message": "Log manual waypoint from mobile dashboard",
        "content": base64.b64encode(updated_text.encode("utf-8")).decode("utf-8"),
        "sha": file_info["sha"]
    }).encode("utf-8")
    put_req = urllib.request.Request(api_url, data=payload, headers=headers, method="PUT")
    urllib.request.urlopen(put_req)
    return True, "Saved permanently to GitHub cs_clipper_ais_log.csv!"

def load_telemetry_log():
    if os.path.exists(LOG_FILE):
        df = pd.read_csv(LOG_FILE)
        if not df.empty:
            df["timestamp"] = pd.to_datetime(df["timestamp"])
            if "source" not in df.columns:
                df["source"] = "Logged Data"
            return df
    return pd.DataFrame(columns=["timestamp", "latitude", "longitude", "sog_knots", "nav_status", "source"])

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

st.title(f"🚢 {VESSEL_NAME} (IMO: {VESSEL_IMO} | MMSI: {VESSEL_MMSI})")
st.caption("Unified Historical DPR + Automated 6-Hour Live AIS Dashboard | WGS84 Distance (km)")

with st.expander("➕ Log Manual Position / Port Call (Mobile Entry)", expanded=False):
    with st.form("manual_entry_form", clear_on_submit=True):
        col_a, col_b = st.columns(2)
        entry_date = col_a.date_input("Date (UTC)", value=datetime.now(timezone.utc).date())
        entry_time = col_b.time_input("Time (UTC)", value=datetime.now(timezone.utc).time().replace(second=0, microsecond=0))
        col_c, col_d = st.columns(2)
        lat_in = col_c.number_input("Latitude (Decimal °, e.g. 1.2650)", min_value=-90.0, max_value=90.0, value=1.2650, format="%.5f")
        lon_in = col_d.number_input("Longitude (Decimal °, e.g. 103.8200)", min_value=-180.0, max_value=180.0, value=103.8200, format="%.5f")
        col_e, col_f = st.columns(2)
        sog_in = col_e.number_input("Speed (Knots)", min_value=0.0, max_value=25.0, value=2.5, step=0.1)
        status_in = col_f.selectbox("Activity / Nav Status", ["Restricted Maneuverability", "Underway using Engine", "Moored / Port Stay"])
        submitted = st.form_submit_button("💾 Save Waypoint to Log")
        if submitted:
            ts_str = f"{entry_date} {entry_time.strftime('%H:%M:%S')}"
            new_row = {"timestamp": pd.to_datetime(ts_str), "latitude": lat_in, "longitude": lon_in, "sog_knots": sog_in, "nav_status": status_in, "source": "Manual Entry"}
            st.session_state.setdefault("manual_rows", []).append(new_row)
            csv_line = f"{ts_str},{lat_in:.5f},{lon_in:.5f},{sog_in:.1f},{status_in},Manual Entry"
            try:
                ok, msg = push_row_to_github(csv_line)
                st.success(msg) if ok else st.info(msg)
            except Exception as e:
                st.warning(f"Added to session view (GitHub sync skipped: {e})")

with st.sidebar:
    st.header("1. Data & Overlays")
    if st.button("🔄 Refresh Latest AIS Log"):
        st.rerun()
    uploaded_ais = st.file_uploader("Append Historical DPR CSV", type=["csv"])
    uploaded_cable = st.file_uploader("Upload Cable Route (KML / KMZ / GeoJSON)", type=["kml", "kmz", "geojson", "json"])

    st.header("2. Filters")
    macro_region = st.radio("Macro Region", ["All Regions", "Southeast Asia", "Pacific Ocean"], index=0)
    date_range = st.date_input("Date Range", value=(datetime(2022, 1, 1), datetime(2026, 12, 31)), min_value=datetime(2022, 1, 1), max_value=datetime(2026, 12, 31))
    op_filter = st.multiselect("Operational Status", ["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"], default=["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"])

raw_df = load_telemetry_log()
if "manual_rows" in st.session_state and st.session_state["manual_rows"]:
    manual_df = pd.DataFrame(st.session_state["manual_rows"])
    raw_df = manual_df if raw_df.empty else pd.concat([raw_df, manual_df], ignore_index=True)

if uploaded_ais is not None:
    extra_df = pd.read_csv(uploaded_ais)
    extra_df["timestamp"] = pd.to_datetime(extra_df["timestamp"])
    if "source" not in extra_df.columns:
        extra_df["source"] = "Uploaded DPR"
    raw_df = extra_df if raw_df.empty else pd.concat([raw_df, extra_df], ignore_index=True)

cable_geojson = parse_cable_file(uploaded_cable)
df = process_telemetry(raw_df) if not raw_df.empty else raw_df

if not df.empty:
    if isinstance(date_range, tuple) and len(date_range) == 2:
        df = df[(df["timestamp"] >= pd.to_datetime(date_range[0])) & (df["timestamp"] <= pd.to_datetime(date_range[1]) + timedelta(days=1))]
    if macro_region != "All Regions":
        df = df[df["macro_region"] == macro_region]
    df = df[df["op_mode"].isin(op_filter)]

if cable_geojson is not None:
    st.success(f"🟣 Loaded **{len(cable_geojson.get('features', []))}** cable route segment(s) from **{uploaded_cable.name}**.")
elif uploaded_cable is not None:
    st.error("Could not find any LineString coordinates inside that KML/KMZ file. Make sure it contains path/route lines.")

if not df.empty:
    latest = df.iloc[-1]
    st.info(f"**Latest Position ({latest['source']}):** {latest['timestamp'].strftime('%Y-%m-%d %H:%M UTC')} | **{latest['latitude']:.4f}°, {latest['longitude']:.4f}°** | {latest['country_area']} ({latest['legal_zone']}) | Mode: **{latest['op_mode']}**")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Distance (WGS84)", f"{df['segment_km'].sum():,.1f} km")
    c2.metric("Cable Ops Distance", f"{df[df['op_mode'] == 'Cable Laying / Repair']['segment_km'].sum():,.1f} km")
    c3.metric("Cable Ops Hours", f"{df[df['op_mode'] == 'Cable Laying / Repair']['segment_hours'].sum():,.0f} hrs")
    c4.metric("Transit Distance", f"{df[df['op_mode'] == 'Transit']['segment_km'].sum():,.1f} km")

if not df.empty or cable_geojson is not None:
    render_cesium_globe(df, cable_geojson=cable_geojson)

if not df.empty:
    st.subheader("📊 Maritime Legal Zone Breakdown")
    col_left, col_right = st.columns(2)
    with col_left:
        legal_summary = df.groupby(["legal_zone", "country_area"], as_index=False).agg(Distance_km=("segment_km", "sum"), Duration_hrs=("segment_hours", "sum")).sort_values("Distance_km", ascending=False)
        legal_summary["Distance_km"], legal_summary["Duration_hrs"] = legal_summary["Distance_km"].round(1), legal_summary["Duration_hrs"].round(1)
        st.dataframe(legal_summary, use_container_width=True, hide_index=True)
    with col_right:
        st.bar_chart(df.groupby("legal_zone")["segment_km"].sum(), horizontal=True)

    st.subheader("📋 Logged Waypoint & Telemetry Records")
    display_cols = ["timestamp", "latitude", "longitude", "sog_knots", "op_mode", "country_area", "legal_zone", "segment_km", "source"]
    log_view = df[display_cols].sort_values("timestamp", ascending=False).copy()
    log_view["segment_km"] = log_view["segment_km"].round(2)
    st.dataframe(log_view, use_container_width=True, hide_index=True)

    csv_export = log_view.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="📥 Download Filtered Waypoint & Distance Report (CSV)",
        data=csv_export,
        file_name=f"CS_Clipper_Report_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv",
        mime="text/csv"
    )
elif cable_geojson is None:
    st.warning("No telemetry records found yet. Log a waypoint above or upload a KML cable route in the sidebar!")
