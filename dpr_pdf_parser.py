import re
from datetime import datetime, timezone
from pypdf import PdfReader

_LAT_RE = re.compile(r"(\d{1,2})\s*[°º?\s]+\s*(\d{1,2}(?:\.\d+)?)['’\s]*([NS])\b", re.I)
_LON_RE = re.compile(r"(\d{1,3})\s*[°º?\s]+\s*(\d{1,2}(?:\.\d+)?)['’\s]*([EW])\b", re.I)
_DATE_RE = re.compile(r"Date[:\s]+(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})", re.I)
_NUM_ROW = lambda label: re.compile(rf"{label}.*?([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)", re.I | re.S)
_CABLE_RE = _NUM_ROW(r"Total")
_FUEL_RE = _NUM_ROW(r"Fuel\s+on\s+Board")
_KP_RE = re.compile(r"\bKP\s*[:=]?\s*([\d,]+\.\d+|\d+)", re.I)

_OP_RULES = [
    (("LAY", "PLOUGH", "JOINT", "REPAIR", "RECOVERY", "BUOY", "ROV", "BURIAL"), "Restricted Maneuverability", 2.0),
    (("TRANSIT", "STEAMING", "MOB", "DEMOB"), "Underway using Engine", 11.0),
]

def _to_dec(deg: str, mins: str, hemi: str) -> float:
    val = float(deg) + float(mins) / 60.0
    return round(-val if hemi.upper() in ("S", "W") else val, 5)

def _f(val: str) -> float:
    return float(val.replace(",", ""))

def _parse_date(text: str) -> str:
    m = _DATE_RE.search(text)
    if m:
        raw = m.group(1).strip()
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(raw, fmt).strftime("%Y-%m-%d 23:59:00")
            except ValueError:
                continue
    return datetime.now(timezone.utc).strftime("%Y-%m-%d 12:00:00")

def parse_dpr_pdf(uploaded_pdf) -> dict | None:
    """Compact parser for Global Marine DPR PDFs (position, KPIs, fuel, KP)."""
    reader = PdfReader(uploaded_pdf)
    text = "\n".join(page.extract_text() or "" for page in reader.pages)

    lat_m, lon_m = _LAT_RE.search(text), _LON_RE.search(text)
    if not (lat_m and lon_m):
        return None

    op_m = re.search(r"Operation[:\s]+([^\n]+)", text, re.I)
    op_raw = op_m.group(1).strip() if op_m else "DPR Report"
    op_up = op_raw.upper()

    nav_status, sog = next(
        ((status, spd) for keys, status, spd in _OP_RULES if any(k in op_up for k in keys)),
        ("Moored / Port Stay", 0.0),
    )

    cable_m = _CABLE_RE.search(text)
    fuel_m = _FUEL_RE.search(text)
    kp_m = _KP_RE.search(text)

    return {
        "timestamp": _parse_date(text),
        "latitude": _to_dec(*lat_m.groups()),
        "longitude": _to_dec(*lon_m.groups()),
        "sog_knots": sog,
        "nav_status": nav_status,
        "source": f"DPR PDF ({op_raw[:28]})",
        "operation_detail": op_raw,
        "kp_km": _f(kp_m.group(1)) if kp_m else None,
        "cable_total_km": _f(cable_m.group(1)) if cable_m else 0.0,
        "cable_laid_24h_km": _f(cable_m.group(2)) if cable_m else 0.0,
        "cable_laid_todate_km": _f(cable_m.group(3)) if cable_m else 0.0,
        "cable_remaining_km": _f(cable_m.group(4)) if cable_m else 0.0,
        "fuel_remaining_m3": _f(fuel_m.group(4)) if fuel_m else 0.0,
    }
