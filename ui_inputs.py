from datetime import datetime, timezone
import pandas as pd
import streamlit as st
from dpr_pdf_parser import parse_dpr_pdf
from storage import push_row_to_github

def render_input_forms():
    col_pdf, col_man = st.columns(2)

    with col_pdf.expander("📄 Upload Daily Report PDF(s) (Auto-Extract)", expanded=True):
        pdf_files = st.file_uploader("Drop 1 or more CS Clipper DPR PDFs", type=["pdf"], accept_multiple_files=True)
        if pdf_files and st.button("⚡ Extract & Save DPR Data"):
            added_count = 0
            for pf in pdf_files:
                parsed = parse_dpr_pdf(pf)
                if parsed:
                    st.session_state["latest_dpr_kpis"] = parsed
                    row_dict = {k: parsed[k] for k in ["timestamp", "latitude", "longitude", "sog_knots", "nav_status", "source"]}
                    row_dict["timestamp"] = pd.to_datetime(row_dict["timestamp"])
                    st.session_state.setdefault("manual_rows", []).append(row_dict)
                    csv_line = f"{parsed['timestamp']},{parsed['latitude']:.5f},{parsed['longitude']:.5f},{parsed['sog_knots']:.1f},{parsed['nav_status']},{parsed['source'].replace(',', ';')}"
                    try:
                        push_row_to_github(csv_line)
                    except Exception:
                        pass
                    added_count += 1
            if added_count:
                st.success(f"Extracted {added_count} DPR report(s) and updated map & project KPIs!")
            else:
                st.error("Could not extract coordinates from the uploaded PDF(s).")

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
                st.session_state.setdefault("manual_rows", []).append({"timestamp": pd.to_datetime(ts_str), "latitude": lat_in, "longitude": lon_in, "sog_knots": sog_in, "nav_status": status_in, "source": "Manual Entry"})
                try:
                    ok, msg = push_row_to_github(f"{ts_str},{lat_in:.5f},{lon_in:.5f},{sog_in:.1f},{status_in},Manual Entry")
                    st.success(msg) if ok else st.info(msg)
                except Exception as e:
                    st.warning(f"Session only: {e}")
