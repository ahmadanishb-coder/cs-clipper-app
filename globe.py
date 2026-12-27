import pydeck as pdk
import streamlit as st

def render_cesium_globe(df, active_cables=None, cesium_ion_token=""):
    layers = []
    center_lat, center_lon, zoom_level = 10.0, 125.0, 2.2

    # 1. Plot All Active Toggled Submarine Cable Routes
    cable_paths = []
    if active_cables:
        for cable in active_cables:
            label = cable.get("name", "Submarine Cable")
            color = cable.get("color", [168, 85, 247, 240])
            geojson = cable.get("geojson", {})
            for feat in geojson.get("features", []):
                geom = feat.get("geometry", {})
                gtype = geom.get("type", "")
                coords = geom.get("coordinates", [])
                if gtype == "LineString" and len(coords) >= 2:
                    cable_paths.append({"path": coords, "name": f"Cable: {label}", "color": color})
                elif gtype == "MultiLineString":
                    for line in coords:
                        if len(line) >= 2:
                            cable_paths.append({"path": line, "name": f"Cable: {label}", "color": color})

    if cable_paths:
        layers.append(
            pdk.Layer(
                "PathLayer",
                data=cable_paths,
                get_path="path",
                get_color="color",
                width_scale=20,
                width_min_pixels=3,
                pickable=True,
            )
        )
        first_path = cable_paths[0]["path"]
        mid_pt = first_path[len(first_path) // 2]
        center_lon, center_lat, zoom_level = float(mid_pt[0]), float(mid_pt[1]), 4.0

    # 2. Plot CS Clipper Vessel Track & Latest Position
    if df is not None and not df.empty:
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
                "name": f"CS Clipper ({r2['op_mode']} - {r2['segment_km']:.1f} km)"
            })

        if segments:
            layers.append(
                pdk.Layer(
                    "GreatCircleLayer",
                    data=segments,
                    get_source_position="start",
                    get_target_position="end",
                    get_source_color="color",
                    get_target_color="color",
                    get_width=4,
                    pickable=True,
                )
            )

        latest = df.iloc[-1]
        latest_df = [{
            "lon": float(latest["longitude"]),
            "lat": float(latest["latitude"]),
            "name": f"CS Clipper Latest: {latest['latitude']:.4f}°, {latest['longitude']:.4f}° ({latest['op_mode']})"
        }]
        layers.append(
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
            )
        )

        center_lat = float(latest["latitude"])
        center_lon = float(latest["longitude"])
        zoom_level = 3.5

    view_state = pdk.ViewState(
        latitude=center_lat,
        longitude=center_lon,
        zoom=zoom_level,
        pitch=0,
        bearing=0,
    )

    deck = pdk.Deck(
        map_style="dark",
        initial_view_state=view_state,
        layers=layers,
        tooltip={
            "html": "<b>{name}</b>",
            "style": {"backgroundColor": "#0f172a", "color": "#f8fafc", "fontSize": "12px"}
        }
    )

    st.pydeck_chart(deck, use_container_width=True)
    st.caption("🗺️ **Map Legend:** Purple/Magenta/Pink = Active Cable Routes • Cyan = Transit • Amber = Cable Ops • Red = Latest Fix")
