import json
from datetime import datetime, timedelta
import pandas as pd
import pyproj
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="CS Clipper | 3D WGS84 AIS & Cable Operations Tracker",
    page_icon="🚢",
    layout="wide",
    initial_sidebar_state="collapsed"
)

WGS84_GEOD = pyproj.Geod(ellps="WGS84")

def calculate_wgs84_km(lat1, lon1, lat2, lon2):
    if pd.isna(lat1) or pd.isna(lat2):
        return 0.0
    _, _, dist_meters = WGS84_GEOD.inv(lon1, lat1, lon2, lat2)
    return dist_meters / 1000.0

MARITIME_ZONES = [
    ("Southeast Asia", "Singapore", "Territorial Waters (12 NM)", 1.15, 1.48, 103.60, 104.10),
    ("Southeast Asia", "Indonesia (Batam/Riau)", "Territorial Waters (12 NM)", 0.80, 1.15, 103.80, 104.60),
    ("Southeast Asia", "Malaysia", "Exclusive Economic Zone (EEZ)", 1.48, 7.00, 100.00, 119.00),
    ("Southeast Asia", "Indonesia", "Exclusive Economic Zone (EEZ)", -10.00, 4.50, 95.00, 141.00),
    ("Southeast Asia", "Philippines", "Exclusive Economic Zone (EEZ)", 4.50, 21.00, 116.00, 127.00),
    ("Southeast Asia", "South China Sea", "International Waters (High Seas)", 5.00, 22.00, 110.00, 118.00),
    ("Pacific Ocean", "Japan", "Territorial Waters (12 NM)", 30.00, 36.00, 130.00, 141.00),
    ("Pacific Ocean", "Japan", "Exclusive Economic Zone (EEZ)", 24.00, 45.00, 123.00, 150.00),
    ("Pacific Ocean", "Guam / US", "Exclusive Economic Zone (EEZ)", 12.00, 16.00, 143.00, 147.00),
    ("Pacific Ocean", "North Pacific", "International Waters (High Seas)", 10.00, 50.00, 140.00, -130.00),
]

def classify_maritime_zone(lat, lon):
    for macro, country, legal_type, min_lat, max_lat, min_lon, max_lon in MARITIME_ZONES:
        if min_lat <= lat <= max_lat:
            if min_lon <= max_lon and (min_lon <= lon <= max_lon):
                return macro, country, legal_type
            elif min_lon > max_lon and (lon >= min_lon or lon <= max_lon):
                return macro, country, legal_type
    macro = "Pacific Ocean" if (lon > 125 or lon < -100) else "Southeast Asia"
    return macro, "High Seas", "International Waters (High Seas)"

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
        t1 = datetime.strptime(waypoints[i][0], "%Y-%m-%d %H:%M")
        t2 = datetime.strptime(waypoints[i+1][0], "%Y-%m-%d %H:%M")
        steps = 12
        for s in range(steps):
            frac = s / steps
            t = t1 + (t2 - t1) * frac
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
            rows.append({
                "timestamp": t,
                "latitude": round(lat, 5),
                "longitude": round(lon, 5),
                "sog_knots": waypoints[i][3],
                "nav_status": waypoints[i][4]
            })
    last = waypoints[-1]
    rows.append({
        "timestamp": datetime.strptime(last[0], "%Y-%m-%d %H:%M"),
        "latitude": last[1],
        "longitude": last[2],
        "sog_knots": last[3],
        "nav_status": last[4]
    })
    return pd.DataFrame(rows)

def process_telemetry(df):
    df = df.sort_values("timestamp").reset_index(drop=True)
    df["prev_lat"] = df["latitude"].shift(1)
    df["prev_lon"] = df["longitude"].shift(1)
    df["prev_time"] = df["timestamp"].shift(1)

    df["segment_km"] = df.apply(
        lambda r: calculate_wgs84_km(r["prev_lat"], r["prev_lon"], r["latitude"], r["longitude"]),
        axis=1
    )
    df["segment_hours"] = (df["timestamp"] - df["prev_time"]).dt.total_seconds().fillna(0) / 3600.0
    df["sog_kmh"] = df["sog_knots"] * 1.852

    def get_op_mode(row):
        if "Restricted" in str(row["nav_status"]) or (0.5 < row["sog_knots"] <= 4.5):
            return "Cable Laying / Repair"
        elif row["sog_knots"] <= 0.5 or "Moored" in str(row["nav_status"]):
            return "Port Stay / Station Keeping"
        return "Transit"

    df["op_mode"] = df.apply(get_op_mode, axis=1)
    zones = df.apply(lambda r: classify_maritime_zone(r["latitude"], r["longitude"]), axis=1)
    df["macro_region"] = [z[0] for z in zones]
    df["country_area"] = [z[1] for z in zones]
    df["legal_zone"] = [z[2] for z in zones]
    return df

def render_cesium_globe(df, cable_geojson=None, cesium_ion_token=""):
    coords_payload = []
    for _, row in df.iterrows():
        color = "#00f2fe"
        if row["op_mode"] == "Cable Laying / Repair":
            color = "#ff9f1c"
        elif row["op_mode"] == "Port Stay / Station Keeping":
            color = "#2ec4b6"
        coords_payload.append({
            "lat": row["latitude"],
            "lon": row["longitude"],
            "time": row["timestamp"].strftime("%Y-%m-%d %H:%M UTC"),
            "mode": row["op_mode"],
            "zone": f"{row['country_area']} - {row['legal_zone']}",
            "km": round(row["segment_km"], 2),
            "color": color
        })

    cable_json_str = json.dumps(cable_geojson) if cable_geojson else "null"
    cesium_js = "https://cesium.com"
    cesium_css = "https://cesium.com"
    tile_url = "https://cartocdn.com{z}/{x}/{y}.png"

    html_parts = [
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        f'<script src="{cesium_js}"></script>',
        f'<link href="{cesium_css}" rel="stylesheet">',
        '<style>',
        'html, body, #cesiumContainer { width: 100%; height: 560px; margin: 0; padding: 0; overflow: hidden; background: #0b0f19; font-family: sans-serif; }',
        '#scaleBar { position: absolute; bottom: 28px; right: 12px; z-index: 999; background: rgba(15, 23, 42, 0.85); color: #e2e8f0; padding: 6px 12px; border-radius: 6px; border: 1px solid #334155; font-size: 12px; pointer-events: none; }',
        '#legendBox { position: absolute; top: 12px; left: 12px; z-index: 999; background: rgba(15, 23, 42, 0.85); color: #f8fafc; padding: 8px 12px; border-radius: 8px; border: 1px solid #334155; font-size: 11px; line-height: 1.5; }',
        '.dot { height: 9px; width: 9px; border-radius: 50%; display: inline-block; margin-right: 6px; }',
        '</style></head><body>',
        '<div id="cesiumContainer"></div>',
        '<div id="legendBox"><b>CS Clipper (WGS84 3D Ellipsoid)</b><br>',
        '<span class="dot" style="background:#00f2fe;"></span>Transit<br>',
        '<span class="dot" style="background:#ff9f1c;"></span>Cable Laying / Repair<br>',
        '<span class="dot" style="background:#2ec4b6;"></span>Port Stay<br>',
        '<span class="dot" style="background:#ef4444;"></span>Latest Position<br>',
        '<span class="dot" style="background:#a855f7;"></span>Cable Route (GeoJSON)</div>',
        '<div id="scaleBar">WGS84 Scale: Calculating...</div>',
        '<script>',
        f'const ionToken = "{cesium_ion_token}";',
        'if (ionToken) { Cesium.Ion.defaultAccessToken = ionToken; }',
        'const viewer = new Cesium.Viewer("cesiumContainer", { baseLayerPicker: true, geocoder: false, homeButton: true, sceneModePicker: true, navigationHelpButton: false, animation: false, timeline: false });',
        'if (!ionToken) {',
        '  viewer.imageryLayers.removeAll();',
        f'  viewer.imageryLayers.addImageryProvider(new Cesium.UrlTemplateImageryProvider({{ url: "{tile_url}", credit: "CartoDB / OpenStreetMap" }}));',
        '}',
        f'const trackData = {json.dumps(coords_payload)};',
        f'const cableGeoJson = {cable_json_str};',
        'for (let i = 0; i < trackData.length - 1; i++) {',
        '  const p1 = trackData[i]; const p2 = trackData[i + 1];',
        '  viewer.entities.add({',
        '    name: "CS Clipper Track",',
        '    polyline: { positions: Cesium.Cartesian3.fromDegreesArray([p1.lon, p1.lat, p2.lon, p2.lat]), width: 3.5, material: Cesium.Color.fromCssColorString(p2.color), arcType: Cesium.ArcType.GEODESIC },',
'    description: "Time: " + p2.time + " | Mode: " + p2.mode + " | Zone: " + p2.zone + " | Distance: " + p2.km + " km"',
'  });',
'}',
'if (trackData.length > 0) {',
'  const latest = trackData[trackData.length - 1];',
'  viewer.entities.add({',
'    position: Cesium.Cartesian3.fromDegrees(latest.lon, latest.lat),',
'    point: { pixelSize: 12, color: Cesium.Color.RED, outlineColor: Cesium.Color.WHITE, outlineWidth: 2 },',
'    label: { text: "CS CLIPPER", font: "13px sans-serif", fillColor: Cesium.Color.WHITE, outlineColor: Cesium.Color.BLACK, outlineWidth: 2, style: Cesium.LabelStyle.FILL_AND_OUTLINE, pixelOffset: new Cesium.Cartesian2(0, -18) },',
'    description: "Latest Fix: " + latest.time + " | WGS84: " + latest.lat.toFixed(4) + ", " + latest.lon.toFixed(4) + " | Zone: " + latest.zone',
'  });',
'  viewer.camera.flyTo({ destination: Cesium.Cartesian3.fromDegrees(latest.lon, latest.lat, 4500000.0) });',
'}',
'if (cableGeoJson) {',
'  Cesium.GeoJsonDataSource.load(cableGeoJson, { stroke: Cesium.Color.fromCssColorString("#a855f7"), strokeWidth: 4, clampToGround: true }).then(function(ds) { viewer.dataSources.add(ds); });',
'}',
'function updateScaleBar() {',
'  const w = viewer.scene.canvas.clientWidth; const h = viewer.scene.canvas.clientHeight;',
'  const lPos = viewer.scene.globe.pick(viewer.camera.getPickRay(new Cesium.Cartesian2(w * 0.35, h * 0.5)), viewer.scene);',
'  const rPos = viewer.scene.globe.pick(viewer.camera.getPickRay(new Cesium.Cartesian2(w * 0.65, h * 0.5)), viewer.scene);',
'  if (lPos && rPos) {',
'    const g = new Cesium.EllipsoidGeodesic(Cesium.Cartographic.fromCartesian(lPos), Cesium.Cartographic.fromCartesian(rPos), Cesium.Ellipsoid.WGS84);',
'    document.getElementById("scaleBar").innerText = "WGS84 Span: " + (g.surfaceDistance / 1000.0).toFixed(1) + " km";',
'  }',
'}',
'viewer.camera.changed.addEventListener(updateScaleBar);',
'setTimeout(updateScaleBar, 1200);',
''
]
components.html("\n".join(html_parts), height=570)
st.title("🚢 CS Clipper — 3D WGS84 Cable Operations Tracker")
st.caption("True WGS84 Ellipsoid | Distances in Kilometers (km) | Maritime Legal Zone Analytics")
with st.sidebar:
st.header("1. Data & Imagery")
ion_token = st.text_input("Cesium Ion Token (Optional for Satellite)", type="password")
uploaded_ais = st.file_uploader("Upload AIS CSV", type=["csv"])
uploaded_cable = st.file_uploader("Upload Cable Route (GeoJSON)", type=["geojson", "json"])
st.header("2. Filters")
macro_region = st.radio("Macro Region", ["All Regions", "Southeast Asia", "Pacific Ocean"], index=0)
date_range = st.date_input(
"Date Range",
value=(datetime(2022, 9, 1), datetime(2026, 12, 31)),
min_value=datetime(2022, 9, 1),
max_value=datetime(2026, 12, 31)
)
op_filter = st.multiselect(
"Operational Status",
["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"],
default=["Transit", "Cable Laying / Repair", "Port Stay / Station Keeping"]
)
if uploaded_ais is not None:
raw_df = pd.read_csv(uploaded_ais)
raw_df["timestamp"] = pd.to_datetime(raw_df["timestamp"])
else:
raw_df = generate_sample_ais_data()
cable_geojson = json.load(uploaded_cable) if uploaded_cable is not None else None
df = process_telemetry(raw_df)
if isinstance(date_range, tuple) and len(date_range) == 2:
start_dt = pd.to_datetime(date_range[0])
end_dt = pd.to_datetime(date_range[1]) + timedelta(days=1)
df = df[(df["timestamp"] >= start_dt) & (df["timestamp"] <= end_dt)]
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
else:
st.warning("No telemetry points match the selected filters.")
st.subheader("📊 Maritime Legal Zone Breakdown")
if not df.empty:
col_left, col_right = st.columns(2)
with col_left:
legal_summary = (
df.groupby(["legal_zone", "country_area"], as_index=False)
.agg(Distance_km=("segment_km", "sum"), Duration_hrs=("segment_hours", "sum"))
.sort_values("Distance_km", ascending=False)
)
legal_summary["Distance_km"] = legal_summary["Distance_km"].round(1)
legal_summary["Duration_hrs"] = legal_summary["Duration_hrs"].round(1)
st.dataframe(legal_summary, use_container_width=True, hide_index=True)
with col_right:
zone_totals = df.groupby("legal_zone")["segment_km"].sum().reset_index()
st.bar_chart(zone_totals.set_index("legal_zone")["segment_km"], horizontal=True)
