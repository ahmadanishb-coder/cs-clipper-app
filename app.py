import asyncio
import json
from datetime import datetime, timedelta, timezone
import pandas as pd
import streamlit as st
import websockets
from geo import calculate_wgs84_km, classify_maritime_zone
from globe import render_cesium_globe

VESSEL_NAME = "CS CLIPPER"
VESSEL_IMO = "9236200"
VESSEL_MMSI = 236765000

st.set_page_config(page_title="CS Clipper (IMO 9236200) | AIS Tracker", page_icon="🚢", layout="wide", initial_sidebar_state="collapsed")

async def poll_aisstream(api_key, timeout_sec=12):
    uri = "wss://stream.aisstream.io/v0/stream"
    subscribe_msg = {
        "APIKey": api_key,
        "BoundingBoxes": [[[-90, -180], [90, 180]]],
        "FiltersShipMMSI": [str(VESSEL_MMSI)],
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
            "nav_status": f"AIS NavStatus {pos.get('NavigationalStatus', 0)}"
        }

@st.cache_data
def generate_sample_ais_data():
    waypoints = [
        ("2022-09-10 08:00", 1.265, 103.820, 0.2, "Moored / Port Stay"),
        ("2023-05-03 09:00", 14.580, 120.950, 0.5, "Moored / Port Stay"),
        ("2023-08-19 16:00", 18.200, 124.500, 2.1, "Restricted Maneuverability"),
        ("2024-03-12 07:00", 34.650, 135.180, 0.1, "Moored / Port Stay"),
        ("2024-06-25 15:00", 33.800, 139.500, 2.8, "Restricted Maneuverability"),
        ("2025-01-18 13:00", 13.450, 144.650, 0.3, "Moored / Port Stay"),
        ("2026-06-07 10:00", 18.600, 121.080, 2.5, "Restricted Maneuverability"),
        ("2026-09-15 21:00", 35.443, 139.638, 10.5, "Underway using Engine"),
        ("2026-12-05 05:37", 35.053, 129.000, 0.0, "Moored / Port Stay"),
        ("2026-12-22 18:51", 33.920, 130.820, 0.0, "Moored / Port Stay"),
    ]
    rows = []
    for i in range(len(waypoints) - 1):
        t1, t2 = datetime.strptime(waypoints[i][0], "%Y-%m-%d %H:%M"), datetime.strptime(waypoints[i+1][0], "%Y-%m-%d %H:%M")
        for s in range(10):
            frac = s / 10
            lat = waypoints[i][1] + (waypoints[i+1][1] - waypoints[i][1]) * frac
            lon = waypoints[i][2] + (waypoints[i+1][2] - waypoints[i][2]) * frac
            rows.append({"timestamp": t1 + (t2 - t1) * frac, "latitude": round(lat, 5), "longitude": round(lon, 5), "sog_knots": waypoints[i][3], "nav_status": waypoints[i][4]})
    last = waypoints[-1]
    rows.append({"timestamp": datetime.strptime(last[0], "%Y-%m-%d %H:%M"), "latitude": last[1], "longitude": last[2], "sog_knots": last[3], "nav_status": last[4]})
    return pd.DataFrame(rows)

def process_telemetry(df):
    df = df.sort_values("timestamp").reset_index(drop=True)
    df["segment_km"] = df.apply(lambda r: calculate_wgs84_km(r["latitude"], r["longitude"], df["latitude"].shift(1).loc[r.name], df["longitude"].shift(1).loc[r.name]), axis=1)
    df["segment_hours"] = (df["timestamp"] - df["timestamp"].shift(1)).dt.total_seconds().fillna(0) / 3600.0
    df["op_mode"] = df.apply(lambda r: "Cable Laying / Repair" if ("Restricted" in str(r["nav_status"]) or 0.5 < r["sog_knots"] <= 4.5) else ("Port Stay / Station Keeping" if r["sog_knots"] <= 0.5 or "Moored" in str(r["nav_status"]) else "Transit"), axis=1)
    zones = df.apply(lambda r: classify_maritime_zone(r["latitude"], r["longitude"]), axis=1)
    df["macro_region"], df["country_area"], df["legal_zone"] = [z[0] for z in zones], [z[1] for z in zones], [z[2] for z in zones]
    return df

st.title(f"🚢 {VESSEL_NAME} (IMO: {VESSEL_IMO} | MMSI: {VESSEL_MMSI})")
st.caption("Call Sign: ZDSZ6 | Flag: Gibraltar | WGS84 Ellipsoid Distance (km) & Maritime Zones")

with st.sidebar:
    st.header("1. Live AIS & Data Upload")
    ais_key = st.text_input("AISStream.io API Key", type="password")
    if st.button("📡 Fetch Live Position (MMSI 236765000)"):
        if not ais_key:
            st.error("Paste your free AISStream.io API key above first.")
        else:
            try:
                live_ping = asyncio.run(poll_aisstream(ais_key))
                st.session_state["live_ping"] = live_ping
                st.success(f"Live Fix: {live_ping['latitude']:.4f}°, {live_ping['longitude']:.4f}°")
            except Exception:
                st.warning("No coastal AIS ping received in 12s (vessel may be in deep ocean or moored with AIS off).")

    uploaded_ais = st.file_uploader("Upload Historical AIS CSV", type=["csv"])
    uploaded_cable = st.file_uploader("Upload Cable Route (GeoJSON)", type=["geojson", "json"])

    st.header("2. Filters")
    macro_region = st.radio("Macro Region", ["All Regions", "Southeast Asia", "Pacific Ocean"], index=0)
    date_range = st.date_input("Date Range", value=(datetime(2022, 9, 1), datetime(2026, 12, 31)), min_value=datetime(2022, 9, 1), max_value=datetime(2026, 12, 31))
    op_filter = st.multiselect("Operational Status", ["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"], default=["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"])

raw_df = pd.read_csv(uploaded_ais).assign(timestamp=lambda d: pd.to_datetime(d["timestamp"])) if uploaded_ais else generate_sample_ais_data()
if "live_ping" in st.session_state:
    raw_df = pd.concat([raw_df, pd.DataFrame([st.session_state["live_ping"]])], ignore_index=True)

cable_geojson = json.load(uploaded_cable) if uploaded_cable else None
df = process_telemetry(raw_df)

if isinstance(date_range, tuple) and len(date_range) == 2:
    df = df[(df["timestamp"] >= pd.to_datetime(date_range[0])) & (df["timestamp"] <= pd.to_datetime(date_range[1]) + timedelta(days=1))]
if macro_region != "All Regions":
    df = df[df["macro_region"] == macro_region]
df = df[df["op_mode"].isin(op_filter)]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Distance (WGS84)", f"{df['segment_km'].sum():,.1f} km")
c2.metric("Cable Ops Distance", f"{df[df['op_mode'] == 'Cable Laying / Repair']['segment_km'].sum():,.1f} km")
c3.metric("Cable Ops Hours", f"{df[df['op_mode'] == 'Cable Laying / Repair']['segment_hours'].sum():,.0f} hrs")
c4.metric("Transit Distance", f"{df[df['op_mode'] == 'Transit']['segment_km'].sum():,.1f} km")

if not df.empty:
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
    st.warning("No telemetry points match the selected filters.")
