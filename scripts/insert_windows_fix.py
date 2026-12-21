"""
Re-inserts the failed batch, inserting row-by-row and renaming the
duplicate code PTT2112(A1) → PTT2412(A1) for the 2400/1200 entry.
"""

import json, re, os, sys
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()
supabase = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

groups     = supabase.table("ItemGroups").select("group_id,group_name").execute().data
windows_id = {g["group_name"]: g["group_id"] for g in groups}.get("Windows")

existing_codes = {r["code"] for r in
                  supabase.table("ItemCatalogue").select("code").execute().data}

_SIZE_RE = re.compile(r'(\d{3,4})[/\\](\d{3,4})')

def parse_size(desc):
    m = _SIZE_RE.search(desc or "")
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)

with open("scripts/windows_data.json") as f:
    rows = json.load(f)

casements = [("28","c28"),("30","c30"),("34","c34"),("38","c38")]

inserted = skipped = 0
inserted_codes = []   # track newly inserted codes so we can add ItemSystems rows

for row in rows:
    if row["is_green"]:
        continue

    base_code   = row["code"].strip()
    description = row["description"].strip()
    length, width = parse_size(description)

    # Fix the duplicate: PTT2112(A1) with 2400/1200 description → PTT2412(A1)
    if base_code == "PTT2112(A1)" and width == 1200 and length == 2400:
        base_code = "PTT2412(A1)"

    for cas_label, cas_key in casements:
        price = row.get(cas_key)
        if not price or float(price) <= 0:
            continue

        code = f"{base_code}-{cas_label}"
        if code in existing_codes:
            skipped += 1
            continue

        payload = {
            "group_id":    windows_id,
            "code":        code,
            "description": description,
            "length_mm":   length,
            "width_mm":    width,
            "quantity":    0,
            "casement":    f"{cas_label} Casement",
            "sketch":      None,
        }
        try:
            supabase.table("ItemCatalogue").insert(payload).execute()
            existing_codes.add(code)
            inserted += 1
            inserted_codes.append({"code": code, "price": round(float(price), 2)})
            print(f"  OK   {code}")
        except Exception as ex:
            print(f"  FAIL {code}: {ex}")

print(f"\nInserted: {inserted}  Skipped (already exist): {skipped}")

# ── insert ItemSystems rows for the newly inserted items ─────────────────────
if inserted_codes:
    print("\nInserting ItemSystems (Conways) rows…")
    all_items      = supabase.table("ItemCatalogue").select("item_id,code")\
        .eq("group_id", windows_id).execute().data
    code_to_id     = {r["code"]: r["item_id"] for r in all_items}
    sys_ok = sys_fail = 0
    for entry in inserted_codes:
        item_id = code_to_id.get(entry["code"])
        if not item_id:
            print(f"  SKIP ItemSystems for {entry['code']} — item_id not found")
            continue
        try:
            supabase.table("ItemSystems").insert({
                "item_id":     item_id,
                "system_name": "Conways",
                "spec":        None,
                "price":       entry["price"],
            }).execute()
            sys_ok += 1
        except Exception as ex:
            print(f"  FAIL ItemSystems {entry['code']}: {ex}")
            sys_fail += 1
    print(f"ItemSystems done. Inserted: {sys_ok}  Errors: {sys_fail}")
