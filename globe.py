import json
import streamlit.components.v1 as components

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
    cesium_base = "https://cesium.com"
    cesium_js = f"{cesium_base}/Cesium.js"
    cesium_css = f"{cesium_base}/Widgets/widgets.css"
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
        'const viewer = new Cesium.Viewer("cesiumContainer", { baseLayerPicker: false, geocoder: false, homeButton: true, sceneModePicker: true, navigationHelpButton: false, animation: false, timeline: false });',
        'if (!ionToken) {',
        '  viewer.imageryLayers.removeAll();',
        f'  viewer.imageryLayers.addImageryProvider(new Cesium.UrlTemplateImageryProvider({{ url: "{tile_url}", credit: "CartoDB" }}));',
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
        '</script></body></html>'
    ]
    components.html("\n".join(html_parts), height=570)
