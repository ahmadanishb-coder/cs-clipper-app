import json
import re
import zipfile
import xml.etree.ElementTree as ET


def _parse_coords(raw_text: str) -> list[list[float]]:
    if not raw_text:
        return []
    # Normalize spaces right after commas (e.g., "103.8, 1.2, 0" -> "103.8,1.2,0")
    cleaned = re.sub(r",\s+", ",", raw_text.strip())
    coords = []
    for token in cleaned.split():
        parts = token.split(",")
        if len(parts) >= 2:
            try:
                coords.append([float(parts[0]), float(parts[1])])
            except ValueError:
                continue
    return coords


def parse_cable_file(uploaded_file) -> dict | None:
    """Converts uploaded .geojson, .json, .kml, or .kmz cable route files into GeoJSON."""
    if uploaded_file is None:
        return None

    name = uploaded_file.name.lower()
    if name.endswith((".geojson", ".json")):
        return json.load(uploaded_file)

    try:
        if name.endswith(".kmz"):
            with zipfile.ZipFile(uploaded_file, "r") as zf:
                kml_names = sorted(f for f in zf.namelist() if f.lower().endswith(".kml"))
                if not kml_names:
                    return None
                # Prefer doc.kml if present, otherwise first KML in archive
                target = next((f for f in kml_names if f.lower().endswith("doc.kml")), kml_names[0])
                kml_bytes = zf.read(target)
        else:
            kml_bytes = uploaded_file.read()

        root = ET.fromstring(kml_bytes)
    except Exception:
        return None

    features = []
    placemarks = [el for el in root.iter() if el.tag.endswith("Placemark")] or [root]

    for pm in placemarks:
        pm_name_el = next((c for c in pm if c.tag.endswith("name")), None)
        label = (pm_name_el.text.strip() if pm_name_el is not None and pm_name_el.text else uploaded_file.name)

        for elem in pm.iter():
            if elem.tag.endswith("LineString"):
                coord_el = next((c for c in elem.iter() if c.tag.endswith("coordinates")), None)
                coords = _parse_coords(coord_el.text if coord_el is not None else "")
                if len(coords) >= 2:
                    features.append({
                        "type": "Feature",
                        "properties": {"name": label},
                        "geometry": {"type": "LineString", "coordinates": coords},
                    })
            elif elem.tag.endswith("Point"):
                coord_el = next((c for c in elem.iter() if c.tag.endswith("coordinates")), None)
                coords = _parse_coords(coord_el.text if coord_el is not None else "")
                if coords:
                    features.append({
                        "type": "Feature",
                        "properties": {"name": label},
                        "geometry": {"type": "Point", "coordinates": coords[0]},
                    })

    return {"type": "FeatureCollection", "features": features} if features else None
