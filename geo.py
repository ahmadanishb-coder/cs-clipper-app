import math
import pandas as pd

def calculate_wgs84_km(lat1, lon1, lat2, lon2):
    if pd.isna(lat1) or pd.isna(lat2) or (lat1 == lat2 and lon1 == lon2):
        return 0.0
    a, f = 6378137.0, 1 / 298.257223563
    b = (1 - f) * a
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    U1, U2 = math.atan((1 - f) * math.tan(phi1)), math.atan((1 - f) * math.tan(phi2))
    L = math.radians(lon2 - lon1)
    Lambda = L
    sinU1, cosU1, sinU2, cosU2 = math.sin(U1), math.cos(U1), math.sin(U2), math.cos(U2)

    for _ in range(100):
        sinLambda, cosLambda = math.sin(Lambda), math.cos(Lambda)
        sinSigma = math.sqrt((cosU2 * sinLambda) ** 2 + (cosU1 * sinU2 - sinU1 * cosU2 * cosLambda) ** 2)
        if sinSigma == 0:
            return 0.0
        cosSigma = sinU1 * sinU2 + cosU1 * cosU2 * cosLambda
        sigma = math.atan2(sinSigma, cosSigma)
        sinAlpha = cosU1 * cosU2 * sinLambda / sinSigma
        cosSqAlpha = 1 - sinAlpha ** 2
        cos2SigmaM = cosSigma - 2 * sinU1 * sinU2 / cosSqAlpha if cosSqAlpha != 0 else 0
        C = f / 16 * cosSqAlpha * (4 + f * (4 - 3 * cosSqAlpha))
        LambdaPrev = Lambda
        Lambda = L + (1 - C) * f * sinAlpha * (sigma + C * sinSigma * (cos2SigmaM + C * cosSigma * (-1 + 2 * cos2SigmaM ** 2)))
        if abs(Lambda - LambdaPrev) < 1e-12:
            break

    uSq = cosSqAlpha * (a ** 2 - b ** 2) / (b ** 2)
    A = 1 + uSq / 16384 * (4096 + uSq * (-768 + uSq * (320 - 175 * uSq)))
    B = uSq / 1024 * (256 + uSq * (-128 + uSq * (74 - 47 * uSq)))
    deltaSigma = B * sinSigma * (cos2SigmaM + B / 4 * (cosSigma * (-1 + 2 * cos2SigmaM ** 2) - B / 6 * cos2SigmaM * (-3 + 4 * sinSigma ** 2) * (-3 + 4 * cos2SigmaM ** 2)))
    return (b * A * (sigma - deltaSigma)) / 1000.0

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

def calculate_cable_length_km(geojson_obj):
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
