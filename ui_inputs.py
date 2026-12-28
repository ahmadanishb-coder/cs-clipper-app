from datetime import datetime, timezone
import pandas as pd
import streamlit as st
from dpr_pdf_parser import parse_dpr_pdf
from storage import push_row_to_github, push_rows_to_github, save_and_verify_dpr_records

def _append_session_row(row: dict) -> None:
    rows = st.session_state.setdefault("manual_rows", [])
    if not any(r["timestamp"] == row["timestamp"] and r["source"] == row["source"] for r in rows):
        rows.append(row)

def render_input_forms() -> None:
    col_pdf, col_man = st.columns(2)

    with col_pdf.expander("📄 Upload Daily Report PDF(s) (Auto-Extract)", expanded=True):
        if "dpr_upload_banner" in st.session_state:
            level, text = st.session_state.pop("dpr_upload_banner")
            getattr(st, level)(text)

        pdf_files = st.file_uploader("Drop 1 or more CS Clipper DPR PDFs", type=["pdf"], accept_multiple_files=True)
        if pdf_files and st.button("⚡ Extract & Save DPR Data"):
            parsed_reports = [res for pf in pdf_files if (res := parse_dpr_pdf(pf)) is not None]
            if not parsed_reports:
                st.error("Could not extract coordinates from the uploaded PDF(s).")
            else:
                parsed_reports.sort(key=lambda r: r["timestamp"])
                st.session_state["latest_dpr_kpis"] = parsed_reports[-1]
                st.session_state["last_extracted_preview"] = parsed_reports

                csv_lines = []
                for p in parsed_reports:
                    row_dict = {k: p[k] for k in ("timestamp", "latitude", "longitude", "sog_knots", "nav_status", "source")}
                    row_dict["timestamp"] = pd.to_datetime(row_dict["timestamp"])
                    _append_session_row(row_dict)

                    clean_src = p["source"].replace(",", ";")
                    csv_lines.append(f"{p['timestamp']},{p['latitude']:.5f},{p['longitude']:.5f},{p['sog_knots']:.1f},{p['nav_status']},{clean_src}")

                st.cache_data.clear()
                try:
                    ok_ais, msg_ais = push_rows_to_github(csv_lines, f"Batch upload {len(csv_lines)} DPR waypoint(s)")
                    ok_dpr, msg_dpr, _ = save_and_verify_dpr_records(parsed_reports)
                    if ok_ais and ok_dpr:
                        st.session_state["dpr_upload_banner"] = ("success", f"✅ {msg_ais} | {msg_dpr}")
                    else:
                        st.session_state["dpr_upload_banner"] = ("warning", f"⚠️ AIS Log: {msg_ais} | DPR History: {msg_dpr}")
                    st.rerun()
                except Exception as exc:
                    st.error(f"❌ GitHub persistence failed: {exc}")

        if "last_extracted_preview" in st.session_state:
            st.caption("🔍 **Last Extracted PDF Values:**")
            st.dataframe(pd.DataFrame(st.session_state["last_extracted_preview"]), use_container_width=True, hide_index=True)

    with col_man.expander("➕ Log Manual Position / Port Call", expanded=False):
        with st.form("manual_entry_form", clear_on_submit=True):
            c_a, c_b = st.columns(2)
            entry_date = c_a.date_input("Date (UTC)", value=datetime.now(timezone.utc).date())
            entry_time = c_b.time_input("Time (UTC)", value=datetime.now(timezone.utc).time().replace(second=0, microsecond=0))
            c_c, c_d = st.columns(2)
            lat_in = c_c.number_input("Latitude (°)", min_value=-90.0, max_value=90.0, value=1.2650, format="%.5f")
            lon_in = c_d.number_input("Longitude (°)", min_value=-180.0, max_value=180.0, value=103.8200, format="%.5f")
            c_e, c_f = st.columns(2)
            sog_in = c_e.number_input("Speed (Knots)", min_value=0.0, max_value=25.0, value=2.5, step=0.1)
            status_in = c_f.selectbox("Activity", ["Restricted Maneuverability", "Underway using Engine", "Moored / Port Stay"])

            if st.form_submit_button("💾 Save Waypoint"):
                ts_str = f"{entry_date} {entry_time.strftime('%H:%M:%S')}"
                _append_session_row({
                    "timestamp": pd.to_datetime(ts_str),
                    "latitude": lat_in,
                    "longitude": lon_in,
                    "sog_knots": sog_in,
                    "nav_status": status_in,
                    "source": "Manual Entry",
                })
                st.cache_data.clear()
                try:
                    ok, msg = push_row_to_github(f"{ts_str},{lat_in:.5f},{lon_in:.5f},{sog_in:.1f},{status_in},Manual Entry")
                    st.success(msg) if ok else st.info(msg)
                except Exception as exc:
                    st.warning(f"Session only: {exc}")
