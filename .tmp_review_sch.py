import re
from pathlib import Path

p = Path(r"C:\Users\ASUS\Desktop\work\T-M\VNA\hardware\.history\VNA.kicad_sch")
s = p.read_bytes().decode("utf-8").replace("\r\n", "\n")

def matching_paren(s, start):
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(s)):
        ch = s[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
    raise ValueError("unbalanced")

pos = 0
rows = []
while True:
    idx = s.find("\n\t(symbol\n", pos)
    if idx == -1:
        break
    start = s.find("(", idx)
    end = matching_paren(s, start) + 1
    block = s[start:end]
    lib = re.search(r'\(lib_id "([^"]+)"', block)
    ref = re.search(r'\(property "Reference" "([^"]+)"', block)
    val = re.search(r'\(property "Value" "([^"]*)"', block)
    fp = re.search(r'\(property "Footprint" "([^"]*)"', block)
    at = re.search(r'\n\t\t\(at ([^\n]+)\)', block)
    if lib and ref:
        rows.append((ref.group(1), lib.group(1), val.group(1) if val else "", fp.group(1) if fp else "", at.group(1).strip() if at else ""))
    pos = end

for r in rows:
    if r[0] and (r[0][0] in "CRUSYJ" or r[0].startswith("#PWR")):
        print(f"{r[0]:>5}  {r[1]:<48} {r[2]:<22} fp={r[3]:<45} at={r[4]}")
print("total", len(rows))
