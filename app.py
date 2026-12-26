import streamlit as st
import pandas as pd
import os
import tempfile
import uuid
from module1 import run_routing
from module2 import run_kitter
import threading
#Related to metrics_tracker
import time
from metrics_tracker import record_metric

solver_lock = threading.Lock()
def safe_read_csv(path, **kwargs):
    try:
        return pd.read_csv(path, **kwargs)
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding = "latin-1", **kwargs)
    except pd.errors.EmptyDataError as exc:
        raise ValueError("The CSV file is empty.") from exc
    except pd.errors.ParserError as exc:
        raise ValueError(f"Could not parse CSV formatting: {exc}") from exc

#Get exact folder where app.py is saved
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
default_inventory = os.path.join(BASE_DIR, "inventory.csv")
default_stops = os.path.join(BASE_DIR, "stops.csv")

if "session_dir" not in st.session_state:
    st.session_state.session_dir = os.path.join(tempfile.gettempdir(), f"logistics_{uuid.uuid4().hex[:8]}")
    os.makedirs(st.session_state.session_dir, exist_ok = True)
session_dir = st.session_state.session_dir

st.set_page_config(page_title = "Logistics Dashboard", layout = "wide")
st.title("Logistics and Distribution Hub")
st.markdown("Module 1 (Vehicle Routing) and Module 2 (Box Packing Optimization) - Template Formats are given in the side bar for each module!")
st.divider()

st.sidebar.header("Different Modes and Settings")
org_name = st.sidebar.text_input(
    "Organization Name (Optional)",
    placeholder = "e.g., Chamblee Food Pantry",
    help = "Optional: Enter your pantry or organization name: "
).strip()
app_options = st.sidebar.selectbox("Select Module", ["Module 1: Vehicle Routing", "Module 2: Packing Boxes Efficiently"])
#====================MODULE 1====================
if app_options == "Module 1: Vehicle Routing":
    st.header("Vehicle Routing Optimizer")
    st.markdown("Optimize delivery routes for supplies (factors in vehicle capacities)")
    st.info("What is a unit? Pick one consistent load-unit such as 1 packed box, 1 crate, or " \
    "10 lbs and use that same unit for both 'Demand' and 'Vehicle Capacity' in the CSV sidebar. Note: Route distances and mileage savings are measured in miles from Latitude/Longitude coordinates)")
    st.info("Enter either street 'Address' OR 'Latitude'/'Longitude coordinates for each stop")
    st.sidebar.subheader("Routing Data Input")
    uploaded_stops = st.sidebar.file_uploader("Upload Custom Stops CSV", type = ["csv"])

    if os.path.exists(default_stops):
        with open(default_stops, "rb") as f:
            stops_bytes = f.read()

        st.sidebar.download_button(
            label = "Download Stops Template",
            data = stops_bytes,
            file_name = "stops_template.csv",
            mime = "text/csv"
        )
    #Sidebar parameters for the routing
    num_vehicles = st.sidebar.number_input("Number of Vehicles", min_value = 1, value = 1)
    vehicle_capacity = st.sidebar.number_input("Vehicle Capacity (Units)", min_value = 1, max_value = 100, value = 5, help = "Max Load one vehicle can carry is measured in the same unit as your CSV's 'Demand Column!")

    if uploaded_stops is not None:
        stops_path = os.path.join(session_dir, "temp_stops.csv")
        with open(stops_path, "wb") as f:
            f.write(uploaded_stops.getbuffer())
    else:
        stops_path = default_stops

    if os.path.exists(stops_path):
        st.subheader("Current Delivery Stops Preview")
        try:
            df_stops = safe_read_csv(stops_path)
        except ValueError as exc:
            st.error(f"Could not read stops CSV: {exc}")
            st.stop()
        st.dataframe(df_stops, width = "stretch", hide_index = True)

        if st.button("Run Vehicle Routing", type = "primary", width = "stretch"):
            start_time = time.perf_counter() 
            used_custom_stops = uploaded_stops is not None
            try: 
                with st.spinner("Calculating optimal delivery route[s]"):
                    map_output_path = os.path.join(session_dir, "route_map.html")
                    with solver_lock:
                        results = run_routing(csv_path = stops_path, num_vehicles = num_vehicles, vehicle_capacity = vehicle_capacity, map_output_path = map_output_path)
            except ValueError as exc:
                duration_sec = round(time.perf_counter() - start_time, 2)
                record_metric(
                    "module1_routing",
                    {
                        "status": "Error",   
                        "used_custom_csv": used_custom_stops,
                        "num_stops": len(df_stops),
                        "num_vehicles": num_vehicles,
                        "vehicle_capacity": vehicle_capacity,
                        "duration_sec": duration_sec,
                    },
                )
                st.error(f"Could not process stops file: {exc}")
                st.stop()

            duration_sec = round(time.perf_counter() - start_time, 2)    
            #Clean and round total distance
            raw_total_distance = results.get("total_distance")
            clean_total_distance = (
                round(raw_total_distance, 4)
                if isinstance(raw_total_distance, (int, float))
                else raw_total_distance
            )
            record_metric(
                "module1_routing",
                {
                    "organization": org_name or "Anonymous",
                    "status": results.get("status"),   
                    "used_custom_csv": used_custom_stops,
                    "num_stops": len(df_stops),
                    "num_vehicles": num_vehicles,
                    "vehicle_capacity": vehicle_capacity,
                    "total_distance": clean_total_distance,
                    "baseline_distance": results.get("baseline_distance"),
                    "miles_saved": results.get("miles_saved"),
                    "route_reduction_pct": results.get("route_reduction_pct"),
                    "total_load": results.get("total_load"),
                    "duration_sec": duration_sec,     
                },
            )
            if results.get("status") == "Success":
                    st.success("Routing Optimization Complete!")

                    col1, col2 = st.columns(2)
                    with col1:
                        st.metric(label = "Total Fleet Distance", value = f"{results.get('total_distance', 0):.2f} miles", border = True)
                    with col2:
                        st.metric(label = "Total Delivered Load", value = f"{results.get('total_load', 0):.2f} units", border = True)

                    st.subheader("Route Details Summary")
                    route_details = results.get("route_details", [])
                    if route_details:
                        df_routes = pd.DataFrame(results.get("route_details")) 
                        st.dataframe(df_routes, width = "stretch", hide_index = True)

                        #Download button for vehicles
                        route_text = "\n".join([
                            f'Driver {r["Vehicle"]}: UNASSIGNED (Not needed for this route)'
                            if r["Distance (miles)"] == 0
                            else f'Driver {r["Vehicle"]}: \nRoute: {r["Route"]} \nTotal Distance: {r["Distance (miles)"]} miles \n Total Load: {r["Load (units)"]} units'
                            for r in route_details
                        ])
                        st.download_button(
                            label = "Download Driver Route Instruction (TXT)",
                            data = route_text,
                            file_name = "driver_route_instructions.txt",
                            mime = "text/plain"
                        )

                    st.subheader("Interactive Route Map")
                    map_file_path = results.get("map_file")   

                    if map_file_path and os.path.exists(map_file_path):
                        with open(map_file_path, "r", encoding = "utf-8") as f:
                            map_html = f.read()
                        st.iframe(map_html, height = 575)
            else:
                st.error("Routing Infeasible: Check your vehicle capacity limits against stop demands")
    else:
        st.warning("No stops file found. Upload a CSV in sidebar or place 'stops.csv' with columns: 'Location_Name', 'Latitude', 'Longitude', 'Demand'.")


#====================MODULE 2====================


if app_options == "Module 2: Packing Boxes Efficiently":
    st.header("Inventory and Box Packing Optimizer")
    st.markdown("This tool helps maximize box capacity while ensuring every box has the necessary items")
    st.info("No exact ruler measurement are needed: assign relative size points in 'size_units'. For example: " \
    "1 = pouch, 3 = standard item, 6 = large blanket. Then, set 'Maximum Box Volume Capacity'.")
    st.sidebar.subheader("Data Input")
    uploaded_file = st.sidebar.file_uploader("Upload Custom Inventory CSV", type = ["csv"])

    if os.path.exists(default_inventory):
        with open(default_inventory, "rb") as f:
            file_bytes = f.read()

        st.sidebar.download_button(
            label = "Download Inventory Template",
            data = file_bytes,
            file_name = "inventory_template.csv",
            mime = "text/csv"
        )

    box_limit = st.sidebar.slider(
        "Maximum Box Volume Capacity",
        min_value = 10,
        max_value = 200,
        value = 15,
        help = "Total size points one box can hold, using the same scale as 'size_units' "
        "in your CSV (e.g., if a box holds 15, it fits 5 3-point items)."
        )

    if uploaded_file is not None:
        inventory_path = os.path.join(session_dir, "temp_inventory.csv")
        with open(inventory_path, "wb") as f:
            f.write(uploaded_file.getbuffer())
    else:
        inventory_path = default_inventory
    if os.path.exists(inventory_path):
        #Table
        st.subheader("Current Inventory Preview")
        try:
            df_preview = safe_read_csv(inventory_path, comment = "#", skipinitialspace = True)
        except ValueError as exc:
            st.error(f"Could not read inventory CSV: {exc}")
            st.stop()
        df_preview.columns = df_preview.columns.str.strip().str.lower()
        st.dataframe(df_preview, width = "stretch", hide_index = True)

        dirty_cols = []
        for col in ("size_units", "quantity_available", "min_per_box", "max_per_box"):
            if col in df_preview.columns:
                raw_non_null = df_preview[col].notna()
                coerced = pd.to_numeric(df_preview[col], errors = "coerce")
                if (raw_non_null & coerced.isna()).any():
                    dirty_cols.append(col)
        if dirty_cols:
            st.info(
                f"Note: Use numbers only in {', '.join(dirty_cols)}. "
                "Non-numeric entries in 'quantity_available' or 'min_per_box' are treated as 0."
            )
        if st.button("Run Optimization", type = "primary", width = "stretch"):
            start_time = time.perf_counter()
            used_custom_inventory = uploaded_file is not None
            with st.spinner("Calculating optimal packing arrangement..."):
                #Display Results
                with solver_lock:
                    results = run_kitter(csv_path = inventory_path, box_volume_limit = box_limit)
            duration_sec = round(time.perf_counter() - start_time , 2)
            raw_status = results.get("status", "Unknown")
            total_boxes = results.get("total_boxes", 0)
            metric_status = (
                "Infeasible"
                if raw_status in ("Optimal", "Feasible", "GapLimit") and total_boxes <= 0
                else raw_status
            )           
            manifest = results.get("manifest") or {}
            units_per_box = (
                sum(float(v) for v in manifest.values() if pd.notna(v))
                if isinstance(manifest, dict)
                else 0.0
            )
            total_items_packed = (
                total_boxes * units_per_box
                if metric_status != "Infeasible" and total_boxes > 0
                else 0.0
            )

            total_available_items = (
                float(
                    pd.to_numeric(df_preview["quantity_available"], errors = "coerce")
                    .fillna(0)
                    .sum()
                )
                if "quantity_available" in df_preview.columns
                else 0.0
            )
            inventory_utilization_pct = (
                round((total_items_packed / total_available_items) * 100, 2)
                if total_available_items > 0
                else 0.0
            )

            record_metric(
                "module2_kitter",
                {
                    "organization": org_name or "Anonymous",
                    "status": metric_status,
                    "used_custom_csv": used_custom_inventory,
                    "num_items": len(df_preview),
                    "box_limit": box_limit,
                    "total_boxes": total_boxes,
                    "inventory_utilization_pct": inventory_utilization_pct,
                    "duration_sec": duration_sec,
                }
            )

            #Check if the solver failed due to too tight of constraints
            status = results.get("status", "Unknown")
            total_boxes = results.get("total_boxes", 0)
            if status == "Error" and results.get("error_msg"):
                st.error(results["error_msg"])
            elif status not in ("Optimal", "Feasible", "GapLimit") or total_boxes <= 0:
                if dirty_cols:
                    st.error("No boxes could be packed because non-numeric entries in " 
                             f"({ ', '.join(dirty_cols)}) were treated as 0, conflicting with "
                             "minimum box requirements or current available stock."
                    )
                else:
                    st.error("No boxes could be packed: Check your minimum item requirements "
                             "against box volume capacity and available inventory."
                             )
            #Otherwise, print success and information
            else:
                st.success("Optimization Complete!")
                column1, column2 = st.columns(2)
                with column1:
                    st.metric(label = "Total Boxes to Pack", value = f"{total_boxes}", border = True)
                with column2:
                    st.metric(label = "Solver Status", value = status, border = True)

                st.subheader("Items per Single Box: ")
                list_df = pd.DataFrame(list(results.get("manifest", {}).items()), columns = ["Items", "Units per Box"])
                st.dataframe(list_df, width = "stretch", hide_index = True)

                #Leftover Inventory Supplies Output
                st.subheader("Remaining Warehouse Inventory")
                manifest_map = {
                    str(k).strip(): v
                    for k, v in (results.get("manifest") or {}).items()
                }
                leftover_df = df_preview[["item_id", "quantity_available"]].copy()
                clean_ids = leftover_df["item_id"].astype(str).str.strip()
                units_per_box_map = clean_ids.map(
                    lambda k: manifest_map.get(k, 0)
                ).fillna(0)
                leftover_df["Used for Boxes"] = units_per_box_map * total_boxes
                leftover_df["Leftover on Shelf"] = (
                    pd.to_numeric(leftover_df["quantity_available"], errors = "coerce").fillna(0)
                    - leftover_df["Used for Boxes"]
                )

                st.dataframe(leftover_df, width = "stretch", hide_index = True)

    else:
        st.warning("No inventory file found. Upload a CSV in sidebar or place 'inventory.csv' with columns: 'item_id', 'size_units', 'quantity_available' (optional: 'min_per_box', 'max_per_box').")