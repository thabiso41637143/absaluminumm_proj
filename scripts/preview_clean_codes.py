import re, json

def clean_code(code):
    code = re.sub(r'\s+\+', '+', code)   # "PT618 +" -> "PT618+"
    code = re.sub(r'\s+\(', '(',  code)  # "PTT618 (" -> "PTT618("
    code = re.sub(r'\(.*',  '',   code)  # strip from first "(" onward
    return code.strip()

with open('scripts/windows_data.json') as f:
    rows = json.load(f)

print(f"{'Original':<25}  {'Cleaned':<20}")
print('-' * 50)
for r in rows:
    orig    = r['code']
    cleaned = clean_code(orig)
    flag    = ' <-- changed' if orig != cleaned else ''
    print(f"{orig:<25}  {cleaned:<20}{flag}")
