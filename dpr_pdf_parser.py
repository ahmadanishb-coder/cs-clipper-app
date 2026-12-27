import re
from datetime import datetime
from pypdf import PdfReader

def dms_to_decimal(deg_str, min_str, hemi):
    val = float(deg_str) + float(min_str) / 60.0
    if hemi.upper() in ("S", "W"):
        val = -val
    return round(val, 5)

def parse_dpr_pdf(uploaded_pdf):
    """Extracts position, operation, cable laid (km), fuel, and hours from Global Marine DPR PDF."""
    reader = PdfReader(uploaded_pdf)
    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)

    # 1. Extract Date (DD/MM/YYYY)
    date_match = re.search(r"Date\s+(\d{2}/\d{2}/\d{4})", full_text)
    if date_match:
        dt = datetime.strptime(date_match.group(1), "%d/%m/%Y").strftime("%Y-%m-%d 23:59:00")
    else:
        dt = datetime.utcnow().strftime("%Y-%m-%d 12:00:00")

    # 2. Extract Latitude & Longitude (e.g., 33°55.95'N  130°49.65'E)
    lat_match = re.search(r"(\d{1,2})\s*[°\s]\s*(\d{1,2}\.\d+)['\s]*([NS])", full_text)
    lon_match = re.search(r"(\d{1,3})\s*[°\s]\s*(\d{1,2}\.\d+)['\s]*([EW])", full_text)
    if not (lat_match and lon_match):
        return None

    lat = dms_to_decimal(lat_match.group(1), lat_match.group(2), lat_match.group(3))
    lon = dms_to_decimal(lon_match.group(1), lon_match.group(2), lon_match.group(3))

    # 3. Extract Operation & Map to Dashboard Status
    op_match = re.search(r"Operation\s+([^\n]+)", full_text)
    op_raw = op_match.group(1).strip() if op_match else "DPR Report"
    if any(k in op_raw.upper() for k in ("LAY", "PLOUGH", "JOINT", "REPAIR", "RECOVERY", "BUOY")):
        nav_status = "Restricted Maneuverability"
        sog = 2.0
    elif "TRANSIT" in op_raw.upper():
        nav_status = "Underway using Engine"
        sog = 11.0
    else:
        nav_status = "Moored / Port Stay"
        sog = 0.0

    # 4. Extract Cable Laid & Remaining (Section GG) & Fuel Remaining
    laid_match = re.search(r"Total\s+(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)", full_text)
    fuel_match = re.search(r"Fuel on Board.*?(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)\s+(\d+\.\d+)", full_text)

    return {
        "timestamp": dt,
        "latitude": lat,
        "longitude": lon,
        "sog_knots": sog,
        "nav_status": nav_status,
        "source": f"DPR PDF ({op_raw[:28]})",
        "operation_detail": op_raw,
        "cable_total_km": float(laid_match.group(1)) if laid_match else 0.0,
        "cable_laid_24h_km": float(laid_match.group(2)) if laid_match else 0.0,
        "cable_laid_todate_km": float(laid_match.group(3)) if laid_match else 0.0,
        "cable_remaining_km": float(laid_match.group(4)) if laid_match else 0.0,
        "fuel_remaining_m3": float(fuel_match.group(4)) if fuel_match else 0.0,
    }

