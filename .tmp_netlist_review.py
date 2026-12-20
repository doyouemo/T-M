import re
from pathlib import Path
from collections import defaultdict

p = Path(r"C:\Users\ASUS\Desktop\work\T-M\VNA\hardware\.history\VNA.kicad_sch")
s = p.read_bytes().decode("utf-8").replace("\r\n", "\n")

def parse(s):
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|[()]|[^\s()]+', s)
    stack = [[]]
    for tok in tokens:
        if tok == "(":
            new = []
            stack[-1].append(new)
            stack.append(new)
        elif tok == ")":
            stack.pop()
        else:
            stack[-1].append(tok)
    return stack[0][0]

def unq(t):
    if isinstance(t, str) and len(t) >= 2 and t[0] == '"' and t[-1] == '"':
        return t[1:-1].replace('\\"', '"').replace('\\\\', '\\')
    return t

def children(node, tag):
    return [c for c in node if isinstance(c, list) and c and c[0] == tag]

def child(node, tag):
    for c in node:
        if isinstance(c, list) and c and c[0] == tag:
            return c
    return None

def find_all(node, tag, out=None):
    if out is None:
        out = []
    for c in node:
        if isinstance(c, list) and c:
            if c[0] == tag:
                out.append(c)
            find_all(c, tag, out)
    return out

root = parse(s)
libsyms = {}
libroot = child(root, "lib_symbols")
for sym in children(libroot, "symbol"):
    name = unq(sym[1])
    pins = []
    for pn in find_all(sym, "pin"):
        at = child(pn, "at")
        if not at:
            continue
        x, y = float(at[1]), float(at[2])
        nm = child(pn, "name")
        num = child(pn, "number")
        pins.append((unq(num[1]) if num else "", unq(nm[1]) if nm else "", x, y))
    libsyms[name] = pins

def pin_screen(x0, y0, rot, px, py):
    if rot == 0:
        return (x0 + px, y0 - py)
    if rot == 90:
        return (x0 - py, y0 - px)
    if rot == 180:
        return (x0 - px, y0 + py)
    if rot == 270:
        return (x0 + py, y0 + px)
    raise ValueError(rot)

# union-find over coordinate points
parent = {}
def find(a):
    parent.setdefault(a, a)
    while parent[a] != a:
        parent[a] = parent[parent[a]]
        a = parent[a]
    return a

def union(a, b):
    ra, rb = find(a), find(b)
    if ra != rb:
        parent[rb] = ra

def add_point(p):
    p = (round(p[0], 2), round(p[1], 2))
    find(p)
    return p

def on_segment(p, a, b, eps=0.02):
    # collinear and within bounding box
    if abs((b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0])) > eps:
        return False
    return (min(a[0], b[0]) - eps <= p[0] <= max(a[0], b[0]) + eps and
            min(a[1], b[1]) - eps <= p[1] <= max(a[1], b[1]) + eps)

wires = []
for w in children(root, "wire"):
    pts = child(w, "pts")
    if not pts:
        continue
    ps = []
    for xy in pts[1:]:
        if isinstance(xy, list) and xy[0] == "xy":
            ps.append((float(xy[1]), float(xy[2])))
    for a, b in zip(ps, ps[1:]):
        wires.append((a, b))

junctions = []
for j in children(root, "junction"):
    at = child(j, "at")
    if at:
        junctions.append((float(at[1]), float(at[2])))

labels = defaultdict(list)
for tag in ("label", "global_label", "hierarchical_label"):
    for lab in children(root, tag):
        name = unq(lab[1])
        at = child(lab, "at")
        if at:
            labels[name].append(add_point((float(at[1]), float(at[2]))))

# power symbols and instances
instances = []
for sym in children(root, "symbol"):
    lib = child(sym, "lib_id")
    if not lib:
        continue
    lib_id = unq(lib[1])
    at = child(sym, "at")
    if not at:
        continue
    x0, y0 = float(at[1]), float(at[2])
    rot = int(float(at[3])) if len(at) > 3 else 0
    props = {}
    for pr in children(sym, "property"):
        if len(pr) >= 3:
            props[unq(pr[1])] = unq(pr[2])
    ref = props.get("Reference", "")
    val = props.get("Value", "")
    fp = props.get("Footprint", "")
    pins = []
    for num, nm, px, py in libsyms.get(lib_id, []):
        pins.append((num, nm, pin_screen(x0, y0, rot, px, py)))
    instances.append({"lib": lib_id, "ref": ref, "val": val, "fp": fp, "pins": pins, "x": x0, "y": y0, "rot": rot})

pin_nodes = []
for inst in instances:
    for num, nm, pos in inst["pins"]:
        ppos = add_point(pos)
        pin_nodes.append((inst, num, nm, ppos))
    if inst["lib"].startswith("power:"):
        # power pin is the connection point; use Value as net name
        for num, nm, pos in inst["pins"]:
            labels[inst["val"]].append(add_point(pos))

# union label occurrences with same name
for name, pts in labels.items():
    first = pts[0]
    for q in pts[1:]:
        union(first, q)

# union wire endpoints with each other, and any existing node on segment
for a, b in wires:
    pa, pb = add_point(a), add_point(b)
    union(pa, pb)

# collect all current points (including pins/labels/junctions)
allpts = list(parent.keys())
for j in junctions:
    add_point(j)
allpts = list(parent.keys())
for a, b in wires:
    for q in allpts:
        if on_segment(q, a, b):
            union(q, add_point(a))

# build net -> items
net_items = defaultdict(list)
for inst, num, nm, pos in pin_nodes:
    net_items[find(pos)].append(f"{inst['ref']}.{num}({nm})")
for name, pts in labels.items():
    for q in pts:
        net_items[find(q)].append(f"LABEL:{name}")

# name nets by labels/power
net_names = {}
for name, pts in labels.items():
    for q in pts:
        net_names.setdefault(find(q), []).append(name)

# report U2 pins
print("=== U2 pins ===")
for inst in instances:
    if inst["ref"] == "U2":
        print("U2", inst["val"], inst["fp"], inst["x"], inst["y"], inst["rot"], "pins", len(inst["pins"]))
        for num, nm, pos in inst["pins"]:
            r = find(pos)
            names = sorted(set(net_names.get(r, [])))
            items = net_items.get(r, [])
            print(f"  {num:>3} {nm:<24} -> {names}  ({len(items)} items)")

print("\n=== key component nets ===")
for inst in instances:
    ref = inst["ref"]
    if ref in {"C4","C5","C6","C7","C8","C9","C10","C11","C12","C13","C14","C15","C16","C17","C18","C19","C20","C21","C22","C23","C24","R1","R4","R3","R2","SW1","Y1"}:
        posnets = []
        for num, nm, pos in inst["pins"]:
            r = find(pos)
            names = sorted(set(net_names.get(r, [])))
            posnets.append(f"{num}:{names}")
        print(f"{ref:<4} {inst['val']:<12} fp={inst['fp']:<35} {' '.join(posnets)}")

print("\n=== nets with multiple labels / power names ===")
for r, names in net_names.items():
    uniq = sorted(set(names))
    if any(x in uniq for x in ["+3.3V", "+5V", "GND", "VBUS", "VCAP"]):
        # print small summary
        if uniq and len(uniq) > 0:
            pass

# Write full net report to file
out = []
for r, items in net_items.items():
    names = sorted(set(net_names.get(r, [])))
    out.append("NET " + ",".join(names) + " :: " + "; ".join(sorted(items)))
Path(r"C:\Users\ASUS\Desktop\work\T-M\.tmp_nets.txt").write_text("\n".join(out), encoding="utf-8")
print("wrote net report, nets:", len(out))
