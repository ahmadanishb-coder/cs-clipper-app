import json
import zipfile
import xml.etree.ElementTree as ET

def parse_cable_file(uploaded_file):
    """Converts uploaded .geojson, .json, .kml, or .kmz cable route files into GeoJSON."""
    if uploaded_file is None:
        return None

    name = uploaded_file.name.lower()
    if name.endswith((".geojson", ".json")):
        return json.load(uploaded_file)

    if name.endswith(".kmz"):
        with zipfile.ZipFile(uploaded_file, "r") as zf:
            kml_names = [f for f in zf.namelist() if f.lower().endswith(".kml")]
            if not kml_names:
                return None
            kml_bytes = zf.read(kml_names[0])
    else:
        kml_bytes = uploaded_file.read()

    root = ET.fromstring(kml_bytes)
    features = []

    for elem in root.iter():
        if elem.tag.endswith("LineString"):
            coord_elem = next((c for c in elem.iter() if c.tag.endswith("coordinates")), None)
            if coord_elem is not None and coord_elem.text:
                coords = []
                for token in coord_elem.text.strip().split():
                    parts = token.split(",")
                    if len(parts) >= 2:
                        coords.append([float(parts[0]), float(parts[1])])
                if len(coords) >= 2:
                    features.append({
                        "type": "Feature",
                        "properties": {"name": uploaded_file.name},
                        "geometry": {"type": "LineString", "coordinates": coords}
                    })
        elif elem.tag.endswith("Point"):
            coord_elem = next((c for c in elem.iter() if c.tag.endswith("coordinates")), None)
            if coord_elem is not None and coord_elem.text:
                parts = coord_elem.text.strip().split(",")
                if len(parts) >= 2:
                    features.append({
                        "type": "Feature",
                        "properties": {"name": uploaded_file.name},
                        "geometry": {"type": "Point", "coordinates": [float(parts[0]), float(parts[1])]}
                    })

    return {"type": "FeatureCollection", "features": features} if features else None
