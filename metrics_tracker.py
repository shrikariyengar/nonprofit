import datetime
import json
import uuid
import requests
import streamlit as st

def _get_session_id() -> str:
    #Assigns random id to vistor so no personal info is collected
    if "anon_session_id" not in st.session_state:
        st.session_state.anon_session_id = uuid.uuid4().hex[:10]
    return st.session_state.anon_session_id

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

    #If webhook URL is in secrets, send for permanant storage
    webhook_url = st.secrets.get("METRICS_WEBHOOK_URL", "")
    if webhook_url:
        try:
            requests.post(webhook_url, json = payload, timeout = 2)
        except:
            #Don't let tracker break nonprofit's optimzation run
            pass
