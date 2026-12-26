import pandas as pd
import pulp

def run_kitter(csv_path = "inventory.csv", box_volume_limit = 15):
    #Load in inventory.csv
    df = pd.read_csv(csv_path, comment = "#", skipinitialspace = True)
    #Define the problem first
    df.columns = df.columns.str.strip().str.lower()
    #Validate columns
    required = {"item_id", "quantity_available", "size_units"}
    if not required.issubset(df.columns):
        missing = required - set(df.columns)
        return {
            "status": "Error",
            "total_boxes": 0,
            "manifest": {},
            "error_msg": f"Missing required columns[s]: { ', '.join(missing)}"
        }
    #Normalize item_id and drop the blank IDS
    df["item_id"] = df["item_id"].fillna("").astype(str).str.strip()
    df = df[~df["item_id"].str.lower().isin(["", "nan", "none"])].copy()
    if df.empty:
        return {
            "status": "Error",
            "total_boxes": 0,
            "manifest": {},
            "error_msg": "No valid items found: every row has a blank 'item_id'. Please enter an item name for at least one row.",
        }

    #Coerce numeric fields to avoid TypeError
    df["size_units"] = pd.to_numeric(df["size_units"], errors = "coerce")
    df["quantity_available"] = pd.to_numeric(df["quantity_available"], errors = "coerce").fillna(0)
    if df.empty or df["size_units"].isna().any() or (df["size_units"] <= 0).any():
        return {
            "status": "Error",
            "total_boxes": 0,
            "manifest": {},
            "error_msg": "Each row must have a positive numeric 'size_units' value."
        }
    if "min_per_box" not in df.columns:
        df["min_per_box"] = 0
    else:
        df["min_per_box"] = pd.to_numeric(df["min_per_box"], errors = "coerce").fillna(0)

    if "max_per_box" not in df.columns:
        df["max_per_box"] = 999999
    else:
        df["max_per_box"] = pd.to_numeric(df["max_per_box"], errors = "coerce").fillna(999999)

    df = (
        df.groupby("item_id", as_index = False)
        .agg(
            size_units = ("size_units", "first"),
            quantity_available = ("quantity_available", "sum"),
            min_per_box = ("min_per_box", "max"),
            max_per_box = ("max_per_box", "min"),
        )
    )
    problem = pulp.LpProblem("Nonprofit_Optimization", pulp.LpMaximize)

    BOX_VOLUME_LIMIT = box_volume_limit

    #Declare and initalize the variables that the algorithm is allowed to change
    Boxes = problem.add_variable("Total Boxes", lowBound = 0, cat = "Integer")
    items = problem.add_variable_dicts (
        "Items per Box",
        df["item_id"],
        lowBound = 0,
        cat = "Integer"

    )
    #What next? (Step 2) Constraints
    #Actually tell the algorithm now to maximize B
    total_box_space = pulp.lpSum(row["size_units"] * items[row["item_id"]] for index, row in df.iterrows())
    #Tie-Breaker: If two choices are tied, pick the choice that uses more total space (why we multipled by total_box_space)
    #problem += Boxes + 0.00001 * total_box_space, "Maximize_Total_Boxes"
    problem += Boxes, "Maximize_Total_Boxes"
    #Give the capacity constrain of not going past the space
    problem += total_box_space <= Boxes * BOX_VOLUME_LIMIT, "Box_Capacity"

    #Constraints
    for index, row in df.iterrows():
        #We can't multiply two variables together because it needs to be linear, so Boxes is moved up
        item_name = row["item_id"]

        problem += items[item_name] <= row["quantity_available"], f"Inventory_Limit_{item_name}"

        #For Min and Max (Min is >= because it needs to be greater than or equal to constraint)
        problem += items[item_name] >= row["min_per_box"] * Boxes, f"Min_Per_Box{item_name}"

        problem += items[item_name] <= row["max_per_box"] * Boxes, f"Max_Per_Box{item_name}"

    #Finally, Step 3, solving the problem
    stats = problem.solve(pulp.HiGHS(msg = False))
    status_label = getattr(getattr(stats, "status", stats), "name", str(stats))
    has_solution = getattr(stats, "has_solution", status_label == "Optimal")
    print("Optimization Results")

    #Print Status
    print("Status: ", status_label)

    raw_boxes = pulp.value(Boxes)
    total_boxes = int(round(raw_boxes)) if (has_solution and raw_boxes is not None) else 0
    #Print the Answer (Optimizer)
    print(f"Total Boxes to Pack: {total_boxes}")

    #Breakdown across Items for one box
    print(f"Breakdown of items for a single box: ")
    manifest = {}
    for item_name, var in items.items():
        #Divide so it outputs per box (not total boxes)
        raw_qty = pulp.value(var)
        qty_packed = raw_qty if (has_solution and raw_qty is not None) else 0
        per_box = int(round(qty_packed / total_boxes)) if total_boxes > 0 else 0
        print(f"{item_name}: {per_box} units per box")
        manifest[item_name] = per_box


    #Return data to streamlit
    return {
        "status": status_label,
        "total_boxes": total_boxes,
        "manifest": manifest,
        "error_msg": None,
    }

if __name__ == "__main__":
    print("Running Inventory Optimizer")
    results = run_kitter(csv_path="inventory.csv", box_volume_limit = 15)
    print("Optimization Complete")