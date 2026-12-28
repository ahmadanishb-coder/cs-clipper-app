import base64
import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import pandas as pd
import streamlit as st

GITHUB_REPO = "ahmadanishb-coder/cs-clipper-app"
LOG_FILE = "cs_clipper_ais_log.csv"
CABLES_FILE = "saved_cable_routes.json"
DPR_LOG_FILE = "dpr_history.csv"
CSV_HEADER = "timestamp,latitude,longitude,sog_knots,nav_status,source"

DPR_HEADERS = list((
    "timestamp", "operation_detail", "latitude", "longitude",
    "kp_km", "cable_total_km", "cable_laid_24h_km",
    "cable_laid_todate_km", "cable_remaining_km", "fuel_remaining_m3",
))

CABLE_COLORS = list((
    list((168, 85, 247, 240)),
    list((236, 72, 153, 240)),
    list((139, 92, 246, 240)),
    list((244, 63, 94, 240)),
    list((192, 132, 252, 240)),
))

def _get_github_token() -> str:
    try:
        token = st.secrets.get("GITHUB_TOKEN", "")
        if token:
            return str(token).strip()
    except Exception:
        pass
    return os.environ.get("GITHUB_TOKEN", "").strip()

def _build_api_url(path: str) -> str:
    api_host = ".".join(("api", "github", "com"))
    api_path = f"/repos/{GITHUB_REPO}/contents/{path.lstrip('/')}"
    return urllib.parse.urlunparse(("https", api_host, api_path, "", "", ""))

def github_api_call(path: str, payload_dict: dict | None = None) -> dict | None:
    token = _get_github_token()
    if not token:
        return None
    url = _build_api_url(path)
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "cs-clipper-dashboard",
    }
    if payload_dict is None:
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    data = json.dumps(payload_dict).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="PUT")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))

def push_rows_to_github(new_rows_csv: list[str], commit_msg: str = "Log waypoints from dashboard") -> tuple[bool, str]:
    """Commits 1 or more CSV rows to GitHub in a single atomic API request and updates local CSV."""
    if not new_rows_csv:
        return False, "No rows to save."

    local_lines = list((CSV_HEADER,))
    if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 0:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            local_lines = list((line.strip() for line in f if line.strip()))
    existing_keys = {line.split(",", 1)[0] for line in local_lines[1:]}
    fresh_rows = list((r.strip() for r in new_rows_csv if r.strip().split(",", 1)[0] not in existing_keys))
    if fresh_rows:
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(local_lines + fresh_rows) + "\n")

    if not _get_github_token():
        return False, "Saved locally for this session. Add GITHUB_TOKEN in Streamlit Secrets to persist to GitHub."

    file_info = github_api_call(LOG_FILE)
    if file_info and "content" in file_info:
        remote_text = base64.b64decode(file_info["content"]).decode("utf-8").strip()
        remote_lines = list((line.strip() for line in remote_text.splitlines() if line.strip()))
    else:
        remote_lines = list((CSV_HEADER,))

    remote_keys = {line.split(",", 1)[0] for line in remote_lines[1:]}
    to_append = list((r.strip() for r in new_rows_csv if r.strip().split(",", 1)[0] not in remote_keys))
    if not to_append:
        return True, "Waypoints already synced in GitHub."

    updated_text = "\n".join(remote_lines + to_append) + "\n"
    payload = {
        "message": commit_msg,
        "content": base64.b64encode(updated_text.encode("utf-8")).decode("utf-8"),
    }
    if file_info and "sha" in file_info:
        payload["sha"] = file_info["sha"]

    github_api_call(LOG_FILE, payload)
    return True, f"Saved {len(to_append)} waypoint(s) to AIS log!"

def push_row_to_github(new_row_csv: str) -> tuple[bool, str]:
    return push_rows_to_github(list((new_row_csv,)))

def save_and_verify_dpr_records(parsed_reports: list[dict]) -> tuple[bool, str, int]:
    """Saves DPR KPI records to GitHub dpr_history.csv and verifies they exist on GitHub."""
    if not parsed_reports:
        return False, "No parsed DPR records provided.", 0

    new_df = pd.DataFrame(parsed_reports)
    for col in DPR_HEADERS:
        if col not in new_df.columns:
            new_df[col] = ""
    new_df = new_df[DPR_HEADERS].copy()
    new_df["timestamp"] = new_df["timestamp"].astype(str)

    if os.path.exists(DPR_LOG_FILE) and os.path.getsize(DPR_LOG_FILE) > 0:
        existing_df = pd.read_csv(DPR_LOG_FILE)
        combined = pd.concat([existing_df, new_df], ignore_index=True)
    else:
        combined = new_df

    combined = combined.drop_duplicates(subset=["timestamp"], keep="last").sort_values("timestamp")
    csv_text = combined.to_csv(index=False)
    with open(DPR_LOG_FILE, "w", encoding="utf-8") as f:
        f.write(csv_text)

    if not _get_github_token():
        return False, "Saved locally only (missing GITHUB_TOKEN in Streamlit Secrets).", len(combined)

    file_info = github_api_call(DPR_LOG_FILE)
    if file_info and "content" in file_info:
        remote_text = base64.b64decode(file_info["content"]).decode("utf-8")
        remote_df = pd.read_csv(io.StringIO(remote_text))
        merged = pd.concat([remote_df, new_df], ignore_index=True)
        merged = merged.drop_duplicates(subset=["timestamp"], keep="last").sort_values("timestamp")
        final_csv = merged.to_csv(index=False)
    else:
        merged = combined
        final_csv = csv_text

    payload = {
        "message": f"Sync {len(new_df)} DPR record(s) to historical log",
        "content": base64.b64encode(final_csv.encode("utf-8")).decode("utf-8"),
    }
    if file_info and "sha" in file_info:
        payload["sha"] = file_info["sha"]

    github_api_call(DPR_LOG_FILE, payload)

    verify_info = github_api_call(DPR_LOG_FILE)
    if not verify_info or "content" not in verify_info:
        return False, "Verification failed: could not read back dpr_history.csv from GitHub.", 0

    verified_text = base64.b64decode(verify_info["content"]).decode("utf-8")
    missing_ts = [ts for ts in new_df["timestamp"] if ts not in verified_text]
    if missing_ts:
        return False, f"Verification warning: timestamp(s) {missing_ts} not found after commit.", len(merged)

    return True, f"Verified in GitHub! Total historical DPR records stored: {len(merged)}.", len(merged)

def load_dpr_history() -> pd.DataFrame:
    """Loads persisted DPR KPI records from GitHub/local CSV on startup."""
    if os.path.exists(DPR_LOG_FILE) and os.path.getsize(DPR_LOG_FILE) > 0:
        df = pd.read_csv(DPR_LOG_FILE)
        if not df.empty:
            return df.sort_values("timestamp").reset_index(drop=True)
    try:
        file_info = github_api_call(DPR_LOG_FILE)
        if file_info and "content" in file_info:
            raw = base64.b64decode(file_info["content"]).decode("utf-8")
            with open(DPR_LOG_FILE, "w", encoding="utf-8") as f:
                f.write(raw)
            df = pd.read_csv(io.StringIO(raw))
            if not df.empty:
                return df.sort_values("timestamp").reset_index(drop=True)
    except Exception:
        pass
    return pd.DataFrame(columns=DPR_HEADERS)

def load_saved_cables() -> list[dict]:
    if "cable_library" not in st.session_state:
        if os.path.exists(CABLES_FILE):
            with open(CABLES_FILE, "r", encoding="utf-8") as f:
                st.session_state["cable_library"] = json.load(f)
        else:
            st.session_state["cable_library"] = list()
    return st.session_state["cable_library"]

def sync_cables_to_github(cables_list: list[dict]) -> None:
    compact_json = json.dumps(cables_list, separators=(",", ":"))
    with open(CABLES_FILE, "w", encoding="utf-8") as f:
        f.write(compact_json)
    try:
        if not _get_github_token():
            return
        file_info = github_api_call(CABLES_FILE)
        payload = {
            "message": "Update saved cable routes",
            "content": base64.b64encode(compact_json.encode("utf-8")).decode("utf-8"),
        }
        if file_info and "sha" in file_info:
            payload["sha"] = file_info["sha"]
        github_api_call(CABLES_FILE, payload)
    except Exception as exc:
        st.warning(f"Cable saved locally; GitHub sync failed: {exc}")

def load_telemetry_log() -> pd.DataFrame:
    if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 0:
        df = pd.read_csv(LOG_FILE)
        if not df.empty:
            df["timestamp"] = pd.to_datetime(df["timestamp"])
            if "source" not in df.columns:
                df["source"] = "Logged Data"
            return df
    return pd.DataFrame(columns=list(("timestamp", "latitude", "longitude", "sog_knots", "nav_status", "source")))
