import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
import pandas as pd
import streamlit as st
import websockets
from geo import calculate_wgs84_km, classify_maritime_zone
from globe import render_cesium_globe

VESSEL_NAME = "CS CLIPPER"
VESSEL_IMO = "9236200"
VESSEL_MMSI = "236765000"
LOG_FILE = "cs_clipper_ais_log.csv"

st.set_page_config(page_title="CS Clipper (IMO 9236200) | AIS & DPR Tracker", page_icon="🚢", layout="wide", initial_sidebar_state="collapsed")

async def poll_aisstream(api_key, timeout_sec=12):
    uri = "wss://stream.aisstream.io/v0/stream"
    subscribe_msg = {
        "APIKey": api_key,
        "BoundingBoxes": [[[-90, -180], [90, 180]]],
        "FiltersShipMMSI": [VESSEL_MMSI],
        "FilterMessageTypes": ["PositionReport"]
    }
    async with websockets.connect(uri) as ws:
        await ws.send(json.dumps(subscribe_msg))
        raw = await asyncio.wait_for(ws.recv(), timeout=timeout_sec)
        data = json.loads(raw)
        pos = data["Message"]["PositionReport"]
        return {
            "timestamp": datetime.now(timezone.utc).replace(tzinfo=None),
            "latitude": float(pos["Latitude"]),
            "longitude": float(pos["Longitude"]),
            "sog_knots": float(pos.get("Sog", 0.0)),
            "nav_status": f"AIS NavStatus {pos.get('NavigationalStatus', 0)}",
            "source": "Live AIS (On-Demand)"
        }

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
    df = df.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)
    df["segment_km"] = df.apply(lambda r: calculate_wgs84_km(r["latitude"], r["longitude"], df["latitude"].shift(1).loc[r.name], df["longitude"].shift(1).loc[r.name]), axis=1)
    df["segment_hours"] = (df["timestamp"] - df["timestamp"].shift(1)).dt.total_seconds().fillna(0) / 3600.0
    df["op_mode"] = df.apply(lambda r: "Cable Laying / Repair" if ("Restricted" in str(r["nav_status"]) or 0.5 < r["sog_knots"] <= 4.5) else ("Port Stay / Station Keeping" if r["sog_knots"] <= 0.5 or "Moored" in str(r["nav_status"]) else "Transit"), axis=1)
    zones = df.apply(lambda r: classify_maritime_zone(r["latitude"], r["longitude"]), axis=1)
    df["macro_region"], df["country_area"], df["legal_zone"] = [z[0] for z in zones], [z[1] for z in zones], [z[2] for z in zones]
    return df

st.title(f"🚢 {VESSEL_NAME} (IMO: {VESSEL_IMO} | MMSI: {VESSEL_MMSI})")
st.caption("Unified Historical DPR + Automated 6-Hour Live AIS Dashboard | WGS84 Distance (km)")

with st.sidebar:
    st.header("1. Live AIS & Data Overlays")
    if st.button("🔄 Refresh Latest AIS Log"):
        st.rerun()
    ais_key = st.text_input("AISStream.io API Key (Optional On-Demand)", type="password")
    if st.button("📡 Fetch Live Position Now"):
        if not ais_key:
            st.error("Paste your free AISStream.io API key above first.")
        else:
            try:
                live_ping = asyncio.run(poll_aisstream(ais_key))
                st.session_state["live_ping"] = live_ping
                st.success(f"Live Fix: {live_ping['latitude']:.4f}°, {live_ping['longitude']:.4f}°")
            except Exception:
                st.warning("No coastal AIS ping received in 12s (vessel offshore or AIS standby).")

    uploaded_ais = st.file_uploader("Append Historical DPR CSV", type=["csv"])
    uploaded_cable = st.file_uploader("Upload Cable Route (GeoJSON)", type=["geojson", "json"])

    st.header("2. Filters")
    macro_region = st.radio("Macro Region", ["All Regions", "Southeast Asia", "Pacific Ocean"], index=0)
    date_range = st.date_input("Date Range", value=(datetime(2022, 1, 1), datetime(2026, 12, 31)), min_value=datetime(2022, 1, 1), max_value=datetime(2026, 12, 31))
    op_filter = st.multiselect("Operational Status", ["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"], default=["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"])

raw_df = load_telemetry_log()
if "live_ping" in st.session_state:
    raw_df = pd.concat([raw_df, pd.DataFrame([st.session_state["live_ping"]])], ignore_index=True)
if uploaded_ais is not None:
    extra_df = pd.read_csv(uploaded_ais)
    extra_df["timestamp"] = pd.to_datetime(extra_df["timestamp"])
    if "source" not in extra_df.columns:
        extra_df["source"] = "Uploaded DPR"
    raw_df = pd.concat([raw_df, extra_df], ignore_index=True)

cable_geojson = json.load(uploaded_cable) if uploaded_cable is not None else None
df = process_telemetry(raw_df) if not raw_df.empty else raw_df

if not df.empty:
    if isinstance(date_range, tuple) and len(date_range) == 2:
        df = df[(df["timestamp"] >= pd.to_datetime(date_range[0])) & (df["timestamp"] <= pd.to_datetime(date_range[1]) + timedelta(days=1))]
    if macro_region != "All Regions":
        df = df[df["macro_region"] == macro_region]
    df = df[df["op_mode"].isin(op_filter)]

if not df.empty:
    latest = df.iloc[-1]
    st.info(f"**Latest Position ({latest['source']}):** {latest['timestamp'].strftime('%Y-%m-%d %H:%M UTC')} | **{latest['latitude']:.4f}°, {latest['longitude']:.4f}°** | {latest['country_area']} ({latest['legal_zone']}) | Mode: **{latest['op_mode']}**")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Distance (WGS84)", f"{df['segment_km'].sum():,.1f} km")
    c2.metric("Cable Ops Distance", f"{df[df['op_mode'] == 'Cable Laying / Repair']['segment_km'].sum():,.1f} km")
    c3.metric("Cable Ops Hours", f"{df[df['op_mode'] == 'Cable Laying / Repair']['segment_hours'].sum():,.0f} hrs")
    c4.metric("Transit Distance", f"{df[df['op_mode'] == 'Transit']['segment_km'].sum():,.1f} km")

    render_cesium_globe(df, cable_geojson=cable_geojson)

    st.subheader("📊 Maritime Legal Zone Breakdown")
    col_left, col_right = st.columns(2)
    with col_left:
        legal_summary = df.groupby(["legal_zone", "country_area"], as_index=False).agg(Distance_km=("segment_km", "sum"), Duration_hrs=("segment_hours", "sum")).sort_values("Distance_km", ascending=False)
        legal_summary["Distance_km"], legal_summary["Duration_hrs"] = legal_summary["Distance_km"].round(1), legal_summary["Duration_hrs"].round(1)
        st.dataframe(legal_summary, use_container_width=True, hide_index=True)
    with col_right:
        st.bar_chart(df.groupby("legal_zone")["segment_km"].sum(), horizontal=True)
else:
    st.warning("No telemetry records found yet. Add your DPR rows to cs_clipper_ais_log.csv or run the GitHub Action collector.")
