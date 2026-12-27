def calculate_cable_length_km(geojson_obj):
    """Calculates total WGS84 geodesic length (in km) of all LineStrings in a cable route."""
    if not geojson_obj or "features" not in geojson_obj:
        return 0.0
    total_km = 0.0
    for feat in geojson_obj["features"]:
        geom = feat.get("geometry", {})
        gtype = geom.get("type", "")
        coords = geom.get("coordinates", [])
        lines = [coords] if gtype == "LineString" else (coords if gtype == "MultiLineString" else [])
        for line in lines:
            for i in range(len(line) - 1):
                lon1, lat1 = float(line[i][0]), float(line[i][1])
                lon2, lat2 = float(line[i + 1][0]), float(line[i + 1][1])
                total_km += calculate_wgs84_km(lat1, lon1, lat2, lon2)
    return round(total_km, 2)
