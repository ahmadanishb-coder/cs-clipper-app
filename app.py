import json
from datetime import datetime, timedelta
import pandas as pd
import streamlit as st
from geo import calculate_wgs84_km, classify_maritime_zone
from globe import render_cesium_globe

st.set_page_config(page_title="CS Clipper | 3D WGS84 Tracker", page_icon="🚢", layout="wide", initial_sidebar_state="collapsed")

@st.cache_data
def generate_sample_ais_data():
    waypoints = [
        ("2022-09-10 08:00", 1.265, 103.820, 0.2, "Moored / Port Stay"),
        ("2022-10-15 12:00", 1.120, 104.150, 11.5, "Underway using Engine"),
        ("2022-11-20 06:00", 4.200, 108.500, 2.4, "Restricted Maneuverability"),
        ("2023-02-14 14:00", 12.500, 114.200, 12.8, "Underway using Engine"),
        ("2023-05-03 09:00", 14.580, 120.950, 0.5, "Moored / Port Stay"),
        ("2023-08-19 16:00", 18.200, 124.500, 2.1, "Restricted Maneuverability"),
        ("2023-11-28 11:00", 26.200, 127.650, 11.2, "Underway using Engine"),
        ("2024-03-12 07:00", 34.650, 135.180, 0.1, "Moored / Port Stay"),
        ("2024-06-25 15:00", 33.800, 139.500, 2.8, "Restricted Maneuverability"),
        ("2024-09-30 10:00", 24.500, 144.800, 13.1, "Underway using Engine"),
        ("2025-01-18 13:00", 13.450, 144.650, 0.3, "Moored / Port Stay"),
        ("2025-04-22 08:00", 15.100, 148.200, 2.2, "Restricted Maneuverability"),
        ("2025-08-11 19:00", 21.300, 165.000, 12.4, "Underway using Engine"),
        ("2025-11-05 09:00", 21.310, -157.860, 0.2, "Moored / Port Stay"),
        ("2026-02-19 14:00", 14.000, 172.000, 12.9, "Underway using Engine"),
        ("2026-06-07 10:00", 6.500, 126.800, 2.5, "Restricted Maneuverability"),
        ("2026-09-14 12:00", 1.350, 104.300, 10.5, "Underway using Engine"),
        ("2026-12-27 18:00", 1.260, 103.840, 0.0, "Moored / Port Stay"),
    ]
    rows = []
    for i in range(len(waypoints) - 1):
        t1, t2 = datetime.strptime(waypoints[i][0], "%Y-%m-%d %H:%M"), datetime.strptime(waypoints[i+1][0], "%Y-%m-%d %H:%M")
        for s in range(12):
            frac = s / 12
            lat = waypoints[i][1] + (waypoints[i+1][1] - waypoints[i][1]) * frac
            lon1, lon2 = waypoints[i][2], waypoints[i+1][2]
            if abs(lon2 - lon1) > 180:
                lon1_adj = lon1 if lon1 >= 0 else lon1 + 360
                lon2_adj = lon2 if lon2 >= 0 else lon2 + 360
                lon = lon1_adj + (lon2_adj - lon1_adj) * frac
                if lon > 180:
                    lon -= 360
            else:
                lon = lon1 + (lon2 - lon1) * frac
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

st.title("🚢 CS Clipper — 3D WGS84 Cable Operations Tracker")
st.caption("True WGS84 Ellipsoid | Distances in Kilometers (km) | Maritime Legal Zone Analytics")

with st.sidebar:
    st.header("1. Data & Imagery")
    ion_token = st.text_input("Cesium Ion Token (Optional)", type="password")
    uploaded_ais = st.file_uploader("Upload AIS CSV", type=["csv"])
    uploaded_cable = st.file_uploader("Upload Cable Route (GeoJSON)", type=["geojson", "json"])
    st.header("2. Filters")
    macro_region = st.radio("Macro Region", ["All Regions", "Southeast Asia", "Pacific Ocean"], index=0)
    date_range = st.date_input("Date Range", value=(datetime(2022, 9, 1), datetime(2026, 12, 31)), min_value=datetime(2022, 9, 1), max_value=datetime(2026, 12, 31))
    op_filter = st.multiselect("Operational Status", ["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"], default=["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"])

raw_df = pd.read_csv(uploaded_ais).assign(timestamp=lambda d: pd.to_datetime(d["timestamp"])) if uploaded_ais else generate_sample_ais_data()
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
    render_cesium_globe(df, cable_geojson=cable_geojson, cesium_ion_token=ion_token)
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
