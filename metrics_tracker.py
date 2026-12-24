import datetime
import json
import uuid
import requests
import streamlit as st
from google.oauth2.service_account import Credentials
import gspread

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]
def _get_session_id() -> str:
    #Assigns random id to vistor so no personal info is collected
    if "anon_session_id" not in st.session_state:
        st.session_state.anon_session_id = uuid.uuid4().hex[:10]
    return st.session_state.anon_session_id

def _append_to_sheet(payload: dict) -> None:
    try: 
        if "gcp_service_account" not in st.secrets:
            return
        creds_info = dict(st.secrets["gcp_service_account"])
        creds = Credentials.from_service_account_info(creds_info, scopes = SCOPES)
        client = gspread.authorize(creds)
        sheet_name = st.secrets.get("telemetry", {}).get("sheet_name", "Logistics Metrics Tracker")
        worksheet = client.open(sheet_name).sheet1

        details = payload.get("details", {})
        row = [
            payload.get("timestamp_utc", ""),
            payload.get("session_id", ""),
            payload.get("event", ""),
            details.get("status", ""),
            details.get("used_custom_csv", ""),
            details.get("duration_sec", ""),
            json.dumps(details),
        ]
        safe_row = ["" if v is None else v for v in row]
        worksheet.append_row(safe_row, value_input_option = "USER_ENTERED")
    except Exception as exc:
        print(f"METRIC_SHEET_ERROR: {exc}", flush = True)

def record_metric(event_type: str, details: dict) -> None:
    #Logs summary to console 
    payload = {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "session_id": _get_session_id(),
        "event": event_type,
        "details": details
    }

    #Prints to logs for testing
    print(f"METRIC: {json.dumps(payload)}", flush = True)

    #Append to Google Sheets
    _append_to_sheet(payload)

    #If webhook URL is in secrets, send for permanant storage
    webhook_url = st.secrets.get("METRICS_WEBHOOK_URL", "")
    if webhook_url:
        try:
            requests.post(webhook_url, json = payload, timeout = 2)
        except Exception:
            #Don't let tracker break nonprofit's optimzation run
            pass
