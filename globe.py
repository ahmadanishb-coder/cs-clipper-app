import pydeck as pdk
import streamlit as st

def render_cesium_globe(df, cable_geojson=None, cesium_ion_token=""):
    segments = []
    for i in range(len(df) - 1):
        r1 = df.iloc[i]
        r2 = df.iloc[i + 1]
        color = [0, 242, 254, 220]
        if r2["op_mode"] == "Cable Laying / Repair":
            color = [255, 159, 28, 240]
        elif r2["op_mode"] == "Port Stay / Station Keeping":
            color = [46, 196, 182, 220]

        segments.append({
            "start": [float(r1["longitude"]), float(r1["latitude"])],
            "end": [float(r2["longitude"]), float(r2["latitude"])],
            "color": color,
            "time": r2["timestamp"].strftime("%Y-%m-%d %H:%M UTC"),
            "mode": r2["op_mode"],
            "zone": f"{r2['country_area']} ({r2['legal_zone']})",
            "km": f"{r2['segment_km']:.1f} km"
        })

    latest = df.iloc[-1]
    latest_df = [{
        "lon": float(latest["longitude"]),
        "lat": float(latest["latitude"]),
        "time": latest["timestamp"].strftime("%Y-%m-%d %H:%M UTC"),
        "mode": latest["op_mode"],
        "zone": f"{latest['country_area']} ({latest['legal_zone']})",
        "km": f"WGS84: {latest['latitude']:.4f}°, {latest['longitude']:.4f}°"
    }]

    layers = [
        pdk.Layer(
            "GreatCircleLayer",
            data=segments,
            get_source_position="start",
            get_target_position="end",
            get_source_color="color",
            get_target_color="color",
            get_width=4,
            pickable=True,
        ),
        pdk.Layer(
            "ScatterplotLayer",
            data=latest_df,
            get_position=["lon", "lat"],
            get_fill_color=[239, 68, 68, 255],
            get_line_color=[255, 255, 255, 255],
            line_width_min_pixels=2,
            stroked=True,
            radius_min_pixels=8,
            pickable=True,
        ),
    ]

    if cable_geojson:
        layers.append(
            pdk.Layer(
                "GeoJsonLayer",
                data=cable_geojson,
                stroked=True,
                filled=False,
                get_line_color=[168, 85, 247, 230],
                get_line_width=3,
                line_width_min_pixels=3,
            )
        )

    center_lat = float(df["latitude"].mean())
    center_lon = float(df["longitude"].mean())
    if center_lon < 0:
        center_lon = float(latest["longitude"])

    view_state = pdk.ViewState(
        latitude=center_lat,
        longitude=center_lon,
        zoom=2.2,
        pitch=0,
        bearing=0,
    )

    deck = pdk.Deck(
        map_style="dark",
        initial_view_state=view_state,
        layers=layers,
        tooltip={
            "html": "<b>CS Clipper</b><br/><b>Time:</b> {time}<br/><b>Mode:</b> {mode}<br/><b>Zone:</b> {zone}<br/><b>Info:</b> {km}",
            "style": {"backgroundColor": "#0f172a", "color": "#f8fafc", "fontSize": "12px"}
        }
    )

    st.pydeck_chart(deck, use_container_width=True)
    st.caption("🗺️ **2D WGS84 Map Controls:** Drag to pan • Scroll/Pinch to zoom • Hover/Tap any track line for segment details | Cyan = Transit • Amber = Cable Ops • Red = Latest Fix")
