import base64
import json
import os
import urllib.request
import pandas as pd
import streamlit as st

GITHUB_REPO = "ahmadanishb-coder/cs-clipper-app"
LOG_FILE = "cs_clipper_ais_log.csv"
CABLES_FILE = "saved_cable_routes.json"

CABLE_COLORS = [
    list((168, 85, 247, 240)),
    list((236, 72, 153, 240)),
    list((139, 92, 246, 240)),
    list((244, 63, 94, 240)),
    list((192, 132, 252, 240)),
]

def github_api_call(path, payload_dict=None):
    token = st.secrets.get("GITHUB_TOKEN", os.environ.get("GITHUB_TOKEN", "")).strip()
    if not token:
        return None
    url = "https://github.com" + GITHUB_REPO + "/contents/" + path
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3+json"}
    if payload_dict is None:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())
    data = json.dumps(payload_dict).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="PUT")
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())

def push_row_to_github(new_row_csv):
    file_info = github_api_call(LOG_FILE)
    if not file_info:
        return False, "Saved for this session only. Add GITHUB_TOKEN in Streamlit Secrets to save permanently."
    current_text = base64.b64decode(file_info["content"]).decode("utf-8").rstrip("\n")
    updated_text = f"{current_text}\n{new_row_csv}\n"
    github_api_call(LOG_FILE, {
        "message": "Log manual waypoint from mobile dashboard",
        "content": base64.b64encode(updated_text.encode("utf-8")).decode("utf-8"),
        "sha": file_info["sha"]
    })
    return True, "Saved permanently to GitHub!"

def load_saved_cables():
    if "cable_library" not in st.session_state:
        if os.path.exists(CABLES_FILE):
            with open(CABLES_FILE, "r", encoding="utf-8") as f:
                st.session_state["cable_library"] = json.load(f)
        else:
            st.session_state["cable_library"] = []
    return st.session_state["cable_library"]

def sync_cables_to_github(cables_list):
    with open(CABLES_FILE, "w", encoding="utf-8") as f:
        json.dump(cables_list, f)
    try:
        file_info = github_api_call(CABLES_FILE)
        payload = {"message": "Update saved cable routes", "content": base64.b64encode(json.dumps(cables_list).encode("utf-8")).decode("utf-8")}
        if file_info and "sha" in file_info:
            payload["sha"] = file_info["sha"]
        github_api_call(CABLES_FILE, payload)
    except Exception:
        pass

def load_telemetry_log():
    if os.path.exists(LOG_FILE):
        df = pd.read_csv(LOG_FILE)
        if not df.empty:
            df["timestamp"] = pd.to_datetime(df["timestamp"])
            if "source" not in df.columns:
                df["source"] = "Logged Data"
            return df
    return pd.DataFrame(columns=["timestamp", "latitude", "longitude", "sog_knots", "nav_status", "source"])
