import asyncio
import csv
import json
import os
import time
from datetime import datetime, timezone
import websockets

VESSEL_MMSI = "236765000"
CSV_FILE = "cs_clipper_ais_log.csv"
CSV_HEADERS = ["timestamp", "latitude", "longitude", "sog_knots", "nav_status", "source"]
LISTEN_SECONDS = 240  # 4-minute coastal AIS listen window

NAV_STATUS_MAP = {
    0: "Underway using Engine",
    1: "At Anchor",
    2: "Not Under Command",
    3: "Restricted Maneuverability",
    4: "Constrained by Draught",
    5: "Moored / Port Stay",
    6: "Aground",
    7: "Engaged in Fishing",
    8: "Underway Sailing",
    14: "AIS-SART Active",
    15: "Underway / AIS Default",
}


def is_valid_position(lat: float, lon: float) -> bool:
    # Reject AIS sentinel values (91.0, 181.0), Null Island (0, 0), and out-of-bounds coordinates
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return False
    if abs(lat) < 0.0001 and abs(lon) < 0.0001:
        return False
    return True


def parse_ais_timestamp(meta: dict) -> str:
    raw_ts = meta.get("time_utc", "") if isinstance(meta, dict) else ""
    if raw_ts:
        # AISStream format example: "2026-12-28 04:30:15.123456789 +0000 UTC"
        clean_ts = raw_ts.split(".")[0].replace(" +0000 UTC", "").strip()
        try:
            dt = datetime.strptime(clean_ts, "%Y-%m-%d %H:%M:%S")
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def get_last_logged_row() -> list[str] | None:
    if not os.path.isfile(CSV_FILE) or os.path.getsize(CSV_FILE) == 0:
        return None
    with open(CSV_FILE, "r", newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
        return rows[-1] if len(rows) > 1 else None


def append_row(row: list) -> None:
    file_exists = os.path.isfile(CSV_FILE) and os.path.getsize(CSV_FILE) > 0
    last_row = get_last_logged_row()
    if last_row and last_row[0] == str(row[0]):
        print(f"Skipping duplicate timestamp: {row[0]}")
        return

    with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(CSV_HEADERS)
        writer.writerow(row)


async def fetch_and_append() -> None:
    api_key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    if not api_key:
        print("Missing AISSTREAM_API_KEY secret.")
        return

    uri = "wss://stream.aisstream.io/v0/stream"
    subscribe_msg = {
        "APIKey": api_key,
        "BoundingBoxes": [[[-90, -180], [90, 180]]],
        "FiltersShipMMSI": [VESSEL_MMSI],
        "FilterMessageTypes": ["PositionReport", "StandardClassBPositionReport"],
    }

    deadline = time.monotonic() + LISTEN_SECONDS
    try:
        async with websockets.connect(uri, ping_interval=20, ping_timeout=20) as ws:
            await ws.send(json.dumps(subscribe_msg))
            print(f"Listening up to {LISTEN_SECONDS}s for MMSI {VESSEL_MMSI}...")

            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise asyncio.TimeoutError()

                raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
                data = json.loads(raw)

                if "error" in data:
                    print(f"AISStream API error: {data['error']}")
                    return

                msg = data.get("Message", {})
                pos = msg.get("PositionReport") or msg.get("StandardClassBPositionReport")
                if not pos:
                    continue

                lat = round(float(pos.get("Latitude", 91.0)), 5)
                lon = round(float(pos.get("Longitude", 181.0)), 5)
                if not is_valid_position(lat, lon):
                    print(f"Ignored invalid AIS coordinates: ({lat}, {lon})")
                    continue

                sog_raw = float(pos.get("Sog", 0.0))
                sog = 0.0 if sog_raw >= 102.2 else round(sog_raw, 1)  # 102.3 = AIS 'not available'
                status_code = int(pos.get("NavigationalStatus", 15))
                nav_text = NAV_STATUS_MAP.get(status_code, f"AIS Status {status_code}")
                ts = parse_ais_timestamp(data.get("MetaData", {}))

                append_row([ts, lat, lon, sog, nav_text, "Live AIS"])
                print(f"Logged: {ts} UTC | {lat}, {lon} | {sog} kn | {nav_text}")
                return

    except asyncio.TimeoutError:
        print(f"No coastal AIS ping received within {LISTEN_SECONDS}s (vessel offshore or outside terrestrial AIS coverage).")
    except Exception as exc:
        print(f"AIS collector notice: {exc}")


if __name__ == "__main__":
    asyncio.run(fetch_and_append())
