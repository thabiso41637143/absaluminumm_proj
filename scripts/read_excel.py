import openpyxl
import json

# data_only=True returns cached formula results instead of formula strings
wb = openpyxl.load_workbook(
    r'C:\Users\41637\OneDrive\Documents\Coding Projects\Data\Materials.xlsx',
    data_only=True
)
ws = wb['Windows']

rows = []
for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
    code = row[0].value
    if not code:
        continue
    values = [cell.value for cell in row]

    # Detect green fill
    is_green = False
    for cell in row:
        try:
            rgb = cell.fill.fgColor.rgb
            if rgb and rgb not in ('00000000', 'FFFFFFFF', '00FFFFFF'):
                r_hex = rgb[2:4].upper() if len(rgb) == 8 else rgb[0:2].upper()
                g_hex = rgb[4:6].upper() if len(rgb) == 8 else rgb[2:4].upper()
                b_hex = rgb[6:8].upper() if len(rgb) == 8 else rgb[4:6].upper()
                # Green if green channel >> red and blue
                if int(g_hex, 16) > 150 and int(g_hex, 16) > int(r_hex, 16):
                    is_green = True
                    break
        except Exception:
            pass

    def to_num(v):
        if v is None:
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    rows.append({
        "code":        str(code).strip(),
        "description": str(values[1]).strip() if values[1] else "",
        "c28":         to_num(values[2]),
        "c30":         to_num(values[3]),
        "c34":         to_num(values[4]),
        "c38":         to_num(values[5]) if len(values) > 5 else None,
        "is_green":    is_green,
    })

print(f"Total rows: {len(rows)}")
print()
for r in rows:
    flag = " <<< GREEN (already added)" if r["is_green"] else ""
    print(f"  {r['code']:<20} 28={r['c28']} 30={r['c30']} 34={r['c34']} 38={r['c38']}{flag}")
print()

# Output as JSON for the insert script
with open('scripts/windows_data.json', 'w') as f:
    json.dump(rows, f, indent=2)
print("Written to scripts/windows_data.json")
