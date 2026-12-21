"""
Two updates in one script:
  1. Clean codes  — strip (A1)/(A2)/(A3)/(A) from every Windows item code
  2. Set fields   — description="Window", system="Conways", quantity=100
                    (system column removed by migration 20250903; skip if gone)

Run from project root:
    py -3.11 scripts/update_windows_fields.py
"""

import os, re, sys
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()
supabase = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

# ── get Windows group_id ─────────────────────────────────────────────────────
groups     = supabase.table("ItemGroups").select("group_id,group_name").execute().data
windows_id = {g["group_name"]: g["group_id"] for g in groups}.get("Windows")
if not windows_id:
    sys.exit("'Windows' group not found.")
print(f"Windows group_id = {windows_id}")

# ── fetch all Windows items ──────────────────────────────────────────────────
items = supabase.table("ItemCatalogue")\
    .select("item_id,code")\
    .eq("group_id", windows_id)\
    .execute().data
print(f"Total Windows items: {len(items)}")

# ── detect which columns still exist ────────────────────────────────────────
# After migration 20250903 'system' and 'price' are dropped.
# Fetch one row to check available columns.
sample = supabase.table("ItemCatalogue").select("*")\
    .eq("group_id", windows_id).limit(1).execute().data
available_cols = set(sample[0].keys()) if sample else set()
has_system = "system" in available_cols

def clean_code(code):
    """Strip (A1)/(A2)/(A3)/(A) and stray spaces from a raw Excel code,
    preserving the casement suffix (-28, -30, etc.) appended by the import."""
    # Split on the last hyphen before a casement number, e.g. "PT96(A3)-28"
    parts = code.rsplit("-", 1)
    base  = parts[0]
    suffix = f"-{parts[1]}" if len(parts) == 2 else ""

    base = re.sub(r'\s+\+', '+', base)   # "PT618 +" -> "PT618+"
    base = re.sub(r'\s+\(',  '(', base)  # "PTT618 (" -> "PTT618("
    base = re.sub(r'\(.*',   '',  base)  # strip from first "(" onward
    base = base.strip()
    return base + suffix

# ── build update payloads ────────────────────────────────────────────────────
to_update = []
for item in items:
    old_code  = item["code"]
    new_code  = clean_code(old_code)
    payload   = {"code": new_code, "description": "Window", "quantity": 100}
    if has_system:
        payload["system"] = "Conways"
    if new_code != old_code or True:   # always update description + qty too
        to_update.append((item["item_id"], old_code, new_code, payload))

print(f"Rows to update: {len(to_update)}")
print(f"'system' column present: {has_system}")

# Preview first 5
for item_id, old, new, _ in to_update[:5]:
    print(f"  {old:<30} -> {new}")

# ── apply updates one by one (codes must be unique — do them atomically) ─────
updated = errors = 0
for item_id, old_code, new_code, payload in to_update:
    try:
        supabase.table("ItemCatalogue")\
            .update(payload)\
            .eq("item_id", item_id)\
            .execute()
        updated += 1
    except Exception as ex:
        print(f"  ERROR {old_code} -> {new_code}: {ex}")
        errors += 1

print(f"\nDone. Updated: {updated}  Errors: {errors}")
