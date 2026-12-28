# Inside ui_inputs.py -> render_input_forms()
from storage import push_row_to_github, push_rows_to_github

# ... inside if pdf_files and st.button("⚡ Extract & Save DPR Data"):
csv_lines = []
for p in parsed_reports:
    row_dict = {k: p[k] for k in ("timestamp", "latitude", "longitude", "sog_knots", "nav_status", "source")}
    row_dict["timestamp"] = pd.to_datetime(row_dict["timestamp"])
    _append_session_row(row_dict)
    clean_src = p["source"].replace(",", ";")
    csv_lines.append(f"{p['timestamp']},{p['latitude']:.5f},{p['longitude']:.5f},{p['sog_knots']:.1f},{p['nav_status']},{clean_src}")

st.cache_data.clear()
try:
    ok, msg = push_rows_to_github(csv_lines, f"Batch upload {len(csv_lines)} DPR waypoint(s)")
    st.success(f"Extracted {len(parsed_reports)} DPR report(s). {msg}")
except Exception as exc:
    st.warning(f"Extracted {len(parsed_reports)} DPR report(s) (session only — GitHub error: {exc})")
