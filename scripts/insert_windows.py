"""
Reads scripts/windows_data.json and inserts the remaining Windows items
into ItemCatalogue via Supabase.

Each Excel row produces UP TO 4 catalogue rows — one per casement size
(28, 30, 34, 38) — skipping any casement where the price is None/0.

The green row (PT96(A3)) is already in the DB, so we skip it.

Run from the project root:
    py -3.11 scripts/insert_windows.py
"""

import json
import re
import os
import sys
from dotenv import load_dotenv
from supabase import create_client

# ── load env ────────────────────────────────────────────────────────────────
load_dotenv()
url = os.getenv("SUPABASE_URL")
key = os.getenv("SUPABASE_KEY")
if not url or not key:
    sys.exit("SUPABASE_URL / SUPABASE_KEY not found in .env")

supabase = create_client(url, key)

# ── fetch Windows group_id ───────────────────────────────────────────────────
groups = supabase.table("ItemGroups").select("group_id,group_name").execute().data
group_map = {g["group_name"]: g["group_id"] for g in groups}
windows_id = group_map.get("Windows")
if not windows_id:
    sys.exit("'Windows' group not found in ItemGroups — run the migration first.")
print(f"Windows group_id = {windows_id}")

# ── fetch already-existing codes so we don't duplicate ──────────────────────
existing = supabase.table("ItemCatalogue").select("code").execute().data
existing_codes = {r["code"] for r in existing}
print(f"Existing codes in DB: {len(existing_codes)}")

# ── parse description → length_mm, width_mm ──────────────────────────────────
_SIZE_RE = re.compile(r'(\d{3,4})[/\\](\d{3,4})')

def parse_size(description):
    m = _SIZE_RE.search(description or "")
    if m:
        return int(m.group(1)), int(m.group(2))
    return None, None

# ── load data ────────────────────────────────────────────────────────────────
with open("scripts/windows_data.json") as f:
    rows = json.load(f)

casements = [
    ("28", "c28"),
    ("30", "c30"),
    ("34", "c34"),
    ("38", "c38"),
]

to_insert = []
skipped_green = []
skipped_existing = []
prices_to_insert = []  # parallel list: code → price for ItemSystems

for row in rows:
    if row["is_green"]:
        skipped_green.append(row["code"])
        continue

    base_code   = row["code"].strip()
    description = row["description"].strip()
    length, width = parse_size(description)

    for cas_label, cas_key in casements:
        price = row.get(cas_key)
        if price is None or float(price) <= 0:
            continue

        # Unique code per casement variant: e.g. PT126(A3)-28
        code = f"{base_code}-{cas_label}"

        if code in existing_codes:
            skipped_existing.append(code)
            continue

        to_insert.append({
            "group_id":    windows_id,
            "code":        code,
            "description": description,
            "length_mm":   length,
            "width_mm":    width,
            "quantity":    0,
            "casement":    f"{cas_label} Casement",
            "sketch":      None,
        })
        # Store the price separately — inserted into ItemSystems after ItemCatalogue
        prices_to_insert.append({
            "code":        code,
            "price":       round(float(price), 2),
        })

print(f"\nSkipped (green / already in DB): {skipped_green}")
print(f"Skipped (code already exists):   {len(skipped_existing)}")
print(f"Rows to insert:                  {len(to_insert)}")

if not to_insert:
    print("Nothing to insert.")
    sys.exit(0)

# Preview first 5
print("\nFirst 5 to insert:")
for r in to_insert[:5]:
    print(f"  {r['code']:<25} | {r['description']:<35} | {r['length_mm']}x{r['width_mm']} | {r['casement']} | R{r['price']}")

# ── insert in batches of 50 ──────────────────────────────────────────────────
BATCH = 50
inserted = 0
errors   = []

for i in range(0, len(to_insert), BATCH):
    batch = to_insert[i:i + BATCH]
    try:
        supabase.table("ItemCatalogue").insert(batch).execute()
        inserted += len(batch)
        print(f"  Inserted batch {i//BATCH + 1}: {len(batch)} rows  (total so far: {inserted})")
    except Exception as ex:
        err = str(ex)
        print(f"  ERROR on batch {i//BATCH + 1}: {err}")
        errors.append(err)

print(f"\nDone. Inserted: {inserted}  Errors: {len(errors)}")
if errors:
    for e in errors:
        print(f"  - {e}")

# ── insert ItemSystems rows (Conways, price from Excel) ──────────────────────
# Fetch freshly-inserted item_ids by code
print("\nInserting ItemSystems (Conways) rows…")
all_items = supabase.table("ItemCatalogue").select("item_id,code")\
    .eq("group_id", windows_id).execute().data
code_to_item_id = {r["code"]: r["item_id"] for r in all_items}

sys_rows = []
for p in prices_to_insert:
    item_id = code_to_item_id.get(p["code"])
    if not item_id:
        continue
    sys_rows.append({
        "item_id":     item_id,
        "system_name": "Conways",
        "spec":        None,
        "price":       p["price"],
    })

sys_inserted = sys_errors = 0
for i in range(0, len(sys_rows), BATCH):
    batch = sys_rows[i:i + BATCH]
    try:
        supabase.table("ItemSystems").insert(batch).execute()
        sys_inserted += len(batch)
        print(f"  ItemSystems batch {i//BATCH + 1}: {len(batch)} rows")
    except Exception as ex:
        print(f"  ItemSystems ERROR batch {i//BATCH + 1}: {ex}")
        sys_errors += 1

print(f"ItemSystems done. Inserted: {sys_inserted}  Errors: {sys_errors}")
