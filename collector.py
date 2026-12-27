import asyncio
import csv
import json
import os
from datetime import datetime, timezone
import websockets

VESSEL_MMSI = "236765000"
CSV_FILE = "cs_clipper_ais_log.csv"

NAV_STATUS_MAP = {
    0: "Underway using Engine",
    1: "At Anchor",
    3: "Restricted Maneuverability",
    5: "Moored / Port Stay",
    8: "Underway sailing",
}

async def fetch_and_append():
    api_key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    if not api_key:
        print("Missing AISSTREAM_API_KEY secret.")
        return

    uri = "wss://stream.aisstream.io/v0/stream"
    subscribe_msg = {
        "APIKey": api_key,
        "BoundingBoxes": [[[-90, -180], [90, 180]]],
        "FiltersShipMMSI": [VESSEL_MMSI],
        "FilterMessageTypes": ["PositionReport"]
    }

    try:
        async with websockets.connect(uri) as ws:
            await ws.send(json.dumps(subscribe_msg))
            raw = await asyncio.wait_for(ws.recv(), timeout=210)
            data = json.loads(raw)
            pos = data["Message"]["PositionReport"]

            ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            lat = round(float(pos["Latitude"]), 5)
            lon = round(float(pos["Longitude"]), 5)
            sog = round(float(pos.get("Sog", 0.0)), 1)
            status_code = int(pos.get("NavigationalStatus", 0))
            nav_text = NAV_STATUS_MAP.get(status_code, f"AIS Status {status_code}")

            file_exists = os.path.isfile(CSV_FILE)
            with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                if not file_exists:
                    writer.writerow(["timestamp", "latitude", "longitude", "sog_knots", "nav_status", "source"])
                writer.writerow([ts, lat, lon, sog, nav_text, "Live AIS"])
            print(f"Logged: {ts} | {lat}, {lon} | {sog} kn | {nav_text}")
    except asyncio.TimeoutError:
        print("No coastal AIS ping received within 210s (vessel offshore or AIS standby).")

if __name__ == "__main__":
    asyncio.run(fetch_and_append())
