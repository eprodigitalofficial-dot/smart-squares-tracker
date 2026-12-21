#!/usr/bin/env python3
"""Smart Squares tracker builder.

  python3 tools/build.py make-collector      -> writes tools/collect.js from data.json + pallet.json
  python3 tools/build.py update us.txt ca.txt -> rewrites data.json and pallet.json, prints a short report

us.txt / ca.txt are the lines produced by window.SS.run('us') / window.SS.run('ca') (one per line).
"""
import json, os, re, sys, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
PARENTS = {
    "Walk in the Park": "/myinventory/inventory/variations/V2Fsa0luVGhlUGFya19QYXJlbnQ%253D?ngs_redirect=false",
    "Easy Street": "/myinventory/inventory/variations/RWFzeVN0cmVldF9QYXJlbnQ%253D?ngs_redirect=false",
    "In A Snap": "/myinventory/inventory/variations/U1AtSjE3R004UlBUR0ZYWEZORQ%253D%253D?ngs_redirect=false",
}
CHILDREN = {"Walk in the Park": 12, "Easy Street": 21, "In A Snap": 18}
RANK = {"Swap now": 1, "Swap soon": 2, "Selling old stock": 3, "On GS1": 4}


def load(name):
    with open(P(name)) as f:
        return json.load(f)


def save(name, obj):
    with open(P(name), "w") as f:
        json.dump(obj, f, indent=1)
        f.write("\n")


def make_collector():
    d, p = load("data.json"), load("pallet.json")
    skus = []
    for i in d["items"]:
        for k in ("newFbaSku", "newFbmSku", "oldFbaSku", "oldFbmSku"):
            if i.get(k) and i[k] not in skus:
                skus.append(i[k])
    cfg = {"skus": skus, "parents": PARENTS, "pallet": [x["asin"] for x in p["items"]]}
    src = open(P("tools", "collect.template.js")).read().replace("__CONFIG__", json.dumps(cfg, separators=(",", ":")))
    open(P("tools", "collect.js"), "w").write(src)
    print(f"tools/collect.js written: {len(skus)} SKUs, {len(cfg['pallet'])} pallet ASINs, {len(src)} bytes")


def num(x):
    try:
        return int(str(x).replace(",", ""))
    except Exception:
        return None


def config():
    d, p = load("data.json"), load("pallet.json")
    skus = []
    for i in d["items"]:
        for k in ("newFbaSku", "newFbmSku", "oldFbaSku", "oldFbmSku"):
            if i.get(k) and i[k] not in skus:
                skus.append(i[k])
    return skus, list(PARENTS), [x["asin"] for x in p["items"]]


ST = {"A": "Active", "C": "Closed", "O": "Out of stock", "I": "Inactive", "N": "none", "T": "timeout", "X": "?"}


def decode(text):
    """Turn the compact SS.code() string back into the long line format."""
    skus, fams, pal = config()
    out = []
    for tok in text.split():
        k, _, v = tok.partition(":")
        t, idx = k[0], k[1:]
        if t == "M":
            out.append(f"M|{idx}|{v.replace('_', ' ')}|")
        elif t == "s":
            f = v.split(",")
            st = ST.get(f[0], "?")
            out.append(f"S|{skus[int(idx)]}|{st}" + ("|" + "|".join(f[1:]) if len(f) > 1 else ""))
        elif t == "c":
            fam = fams[int(idx)]
            if v == "T":
                out.append(f"C|{fam}|timeout")
            else:
                a, st, q = (v.split(",") + ["", "", ""])[:3]
                out.append(f"C|{fam}|{a}||{ST.get(st, '?')}|{q}")
        elif t == "p":
            a = pal[int(idx)]
            if v == "T":
                out.append(f"P|?|{a}|timeout")
            else:
                key, b = v.split(",")
                sku = ("amzn.gr." if key[0] == "u" else "n:") + key[1:]
                out.append(f"P|?|{a}|{sku}|{b}|")
    return out


def parse(path):
    S, C, Pl, meta = {}, {}, [], None
    text = open(path).read()
    lines = decode(text) if re.match(r"\s*M(us|ca):", text) else text.splitlines()
    for raw in lines:
        f = raw.rstrip("\n").split("|")
        if not f or not f[0]:
            continue
        if f[0] == "M":
            meta = f
        elif f[0] == "S" and len(f) >= 3:
            if f[2] in ("none", "timeout"):
                S[f[1]] = {"st": f[2]}
            else:
                S[f[1]] = {"st": f[2], "oh": num(f[3]), "av": num(f[4]), "inb": num(f[5]), "fbm": num(f[6]) if len(f) > 6 and f[6] not in ("", "?") else None, "isFbm": len(f) > 6 and f[6] != ""}
        elif f[0] == "C" and len(f) >= 6:
            C.setdefault(f[1], []).append({"asin": f[2], "sku": f[3], "st": f[4], "fbm": num(f[5])})
        elif f[0] == "C":
            C.setdefault(f[1], None)
        elif f[0] == "P" and len(f) >= 5 and f[3] != "timeout":
            Pl.append({"mk": f[1], "asin": f[2], "sku": f[3], "b": num(f[4]) or 0, "ship": f[5] if len(f) > 5 else ""})
    return S, C, Pl, meta


def plural(n, w):
    return f"{n} {w}{'' if n == 1 else 's'}"


def update(us_path, ca_path):
    S, C, PUS, mus = parse(us_path)
    _, _, PCA, mca = parse(ca_path) if ca_path and os.path.exists(ca_path) else ({}, {}, [], None)
    report, warn = [], []
    if mus and mus[2] != "United States":
        warn.append(f"US run saw marketplace '{mus[2]}'")
    if mca and mca[2] != "Canada":
        warn.append(f"Canada run saw marketplace '{mca[2]}'")

    # ---------- GS1 page ----------
    d = load("data.json")
    fams_ok = {}
    for fam, n in CHILDREN.items():
        kids = C.get(fam)
        if not kids:
            warn.append(f"could not read the {fam} parent")
            fams_ok[fam] = None
            continue
        bad = [k for k in kids if k["st"] != "Active"]
        if len(kids) != n:
            warn.append(f"{fam} parent has {len(kids)} children (expected {n})")
        for k in bad:
            warn.append(f"{fam} child {k['asin']} ({k['sku']}) is {k['st']}")
        fams_ok[fam] = {k["asin"]: k for k in kids}

    def g(sku):
        return S.get(sku) if sku else None

    for it in d["items"]:
        before = (it.get("action"), it.get("inParent"), it.get("oldAvailable"), it.get("newAvailable"), tuple(it.get("issues", [])))
        kids = fams_ok.get(it["family"])
        o, n = g(it.get("oldFbaSku")), g(it.get("newFbaSku"))
        om, nm = g(it.get("oldFbmSku")), g(it.get("newFbmSku"))
        unread = [s for s in (it.get("oldFbaSku"), it.get("newFbaSku")) if s and (not S.get(s) or S[s]["st"] in ("timeout",))]
        if kids is None or unread:
            warn.append(f"{it['item']}: left as before (couldn't read {', '.join(unread) or 'parent'})")
            continue
        if o and o.get("st") != "none":
            it["oldOnHand"], it["oldAvailable"] = o.get("oh") or 0, o.get("av") or 0
        if n and n.get("st") != "none":
            it["newOnHand"], it["newAvailable"], it["newInbound"], it["newListing"] = n.get("oh") or 0, n.get("av") or 0, n.get("inb") or 0, n.get("st")
        old_in = bool(it.get("oldAsin")) and it["oldAsin"] in kids
        new_in = it["newAsin"] in kids
        it["inParent"] = "Old ASIN" if old_in and not new_in else "GS1 ASIN" if new_in and not old_in else ("Both" if old_in else "Neither")
        oa = it.get("oldAvailable") or 0
        issues = []
        if old_in and new_in:
            act = "Swap now"; issues.append("Both the old and the GS1 ASIN are in the parent. Only one should be.")
        elif not old_in and not new_in:
            act = "Swap now"; issues.append("Neither ASIN is in the parent.")
        elif old_in:
            act = "Swap now" if oa == 0 else "Swap soon" if oa <= 5 else "Selling old stock"
        else:
            act = "On GS1"
            if it.get("oldAsin") and oa > 0:
                issues.append(f"The old ASIN still has {plural(oa, 'FBA unit')} but the GS1 ASIN is already in the parent.")
        # live ASIN: FBA and FBM listings must both be active with stock
        live = "old" if it["inParent"] == "Old ASIN" else "new" if it["inParent"] == "GS1 ASIN" else None
        if live and not (live == "old" and act == "Swap now"):
            fba, fbm = (o, om) if live == "old" else (n, nm)
            fba_sku, fbm_sku = (it.get("oldFbaSku"), it.get("oldFbmSku")) if live == "old" else (it.get("newFbaSku"), it.get("newFbmSku"))
            who = "old ASIN" if live == "old" else "GS1 ASIN"
            if fba and fba.get("st") != "Active":
                issues.append(f"The {who} FBA listing is {fba.get('st', 'missing')}. Reopen it so its {plural(fba.get('av') or 0, 'unit')} can sell.")
            elif fba and not (fba.get("av") or 0):
                issues.append(f"The {who} FBA listing has 0 available units.")
            if not fbm_sku:
                pass
            elif not fbm or fbm.get("st") in ("none", "timeout"):
                issues.append(f"Couldn't find the {who} FBM listing ({fbm_sku}).")
            else:
                if fbm.get("st") != "Active":
                    issues.append(f"The {who} FBM listing is {fbm.get('st')}. It should be active.")
                if not fbm.get("fbm"):
                    issues.append(f"The {who} FBM listing has 0 quantity. It should have stock.")
                it["liveFbmQty"], it["liveFbmListing"] = fbm.get("fbm"), fbm.get("st")
        # the ASIN that is out of the parent should be closed
        other = [("old ASIN", o, om)] if live == "new" else [("GS1 ASIN", n, nm)] if live == "old" else []
        for who, a, b in other:
            if who == "old ASIN" and not it.get("oldAsin"):
                continue
            for kind, x in (("FBA", a), ("FBM", b)):
                if x and x.get("st") == "Active":
                    issues.append(f"The {who} {kind} listing is still Active but the {who} isn't in the parent. It should be closed.")
        it["action"], it["priority"], it["issues"] = act, RANK[act], issues
        # plain note
        if act == "Swap now" and it["inParent"] == "Old ASIN":
            note = f"Old ASIN has 0 FBA units left. Reopen GS1 ASIN {it['newAsin']} and add it to the parent, then take the old ASIN out and close it."
        elif act == "Swap soon":
            note = f"Only {plural(oa, 'unit')} left on the old ASIN. Swap to the GS1 ASIN when it hits 0."
        elif act == "Selling old stock":
            note = "Old ASIN still has FBA stock, so it stays in the parent. GS1 ASIN stays closed and out of the parent until the old stock sells out."
        elif act == "On GS1":
            note = "Old ASIN is closed. GS1 ASIN is live in the parent." if it.get("oldAsin") else "No old duplicate ASIN found. GS1 ASIN is live in the parent."
        else:
            note = ""
        it["note"] = " ".join([note] + issues).strip()
        after = (it["action"], it["inParent"], it.get("oldAvailable"), it.get("newAvailable"), tuple(issues))
        if before != after:
            report.append(f"GS1 {it['item']}: {before[0]} -> {act}; old {before[2]}->{after[2]}, GS1 {before[3]}->{after[3]}" + (f"; issues: {len(issues)}" if issues else ""))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    d["checkedAt"] = now
    save("data.json", d)

    # ---------- Pallet page ----------
    p = load("pallet.json")
    us_by = {}
    for r in PUS:
        if r["mk"] in ("us", "?"):
            us_by.setdefault(r["asin"], {})[r["sku"]] = r["b"]
    used = lambda s: s.startswith("amzn.gr.") or (not s.startswith("n:") and "USED" in s.upper())
    for it in p["items"]:
        a = it["asin"]
        if a not in us_by:
            warn.append(f"Pallet {a}: US not read, left as before")
            continue
        before = (it["status"], it["usTotal"], it["caTotal"])
        u = us_by[a]
        it["usNew"] = sum(v for s, v in u.items() if not used(s))
        it["usUsed"] = sum(v for s, v in u.items() if used(s))
        it["usTotal"] = it["usNew"] + it["usUsed"]
        ca_rows = [r for r in PCA if r["asin"] == a]
        if ca_path and os.path.exists(ca_path) and (ca_rows or any(r["asin"] == a for r in PCA) or True):
            cn = cu = sh = 0
            for r in ca_rows:
                shared = min(r["b"], u.get(r["sku"], 0))
                own = r["b"] - shared
                sh += shared
                if used(r["sku"]):
                    cu += own
                else:
                    cn += own
            it["caNew"], it["caUsed"], it["caTotal"], it["caShared"] = cn, cu, cn + cu, sh
        us, ca = it["usTotal"], it["caTotal"]
        it["status"], it["priority"] = (("Ready for pallet", 1) if not us and not ca else ("Waiting on Canada", 2) if not us else ("Waiting on US", 3) if not ca else ("Waiting on both", 4))
        if it["status"] == "Ready for pallet":
            it["note"] = "Both marketplaces are at 0. Safe to change this listing to a pallet."
        else:
            b = []
            if us:
                b.append(f"US has {plural(us, 'unit')} left" + (f" ({it['usUsed']} used / Amazon Warehouse)" if it["usUsed"] else ""))
            if ca:
                b.append(f"Canada has {plural(ca, 'unit')} of its own" + (f" ({it['caUsed']} used)" if it["caUsed"] else ""))
            note = "; ".join(b) + "."
            if it.get("caShared"):
                note += f" {it['caShared']} of the US units are also offered to Canadian buyers, so they're only counted once (in the US)."
            it["note"] = note + " Keep it as a 10-tile box until both are at 0."
        after = (it["status"], it["usTotal"], it["caTotal"])
        if before != after:
            report.append(f"Pallet {it['color']} {a}: {before[0]} -> {after[0]}; US {before[1]}->{after[1]}, CA {before[2]}->{after[2]}")
    if ca_path and os.path.exists(ca_path):
        p["checkedAt"] = now
    save("pallet.json", p)

    # ---------- short report ----------
    head = []
    sn = [i for i in d["items"] if i["action"] == "Swap now"]
    iss = [i for i in d["items"] if i.get("issues")]
    rp = [i for i in p["items"] if i["status"] == "Ready for pallet"]
    if sn: head.append("SWAP NOW: " + "; ".join(i["item"] for i in sn))
    if rp: head.append("READY FOR PALLET: " + "; ".join(f"{i['color']} {i['asin']}" for i in rp))
    if iss: head.append("LISTING ISSUES: " + "; ".join(f"{i['item']} ({len(i['issues'])})" for i in iss))
    soon = [f"{i['item']} ({i['oldAvailable']} left)" for i in d["items"] if i["action"] == "Swap soon"]
    one = [f"{i['color']} ({i['status']})" for i in p["items"] if i["status"] in ("Waiting on Canada", "Waiting on US")]
    print("\n".join(head) or "No swap-now, pallet-ready or listing issues.")
    print("Swap soon: " + ("; ".join(soon) or "none"))
    print("Pallet, one country left: " + ("; ".join(one) or "none"))
    print("Changes: " + ("\n  " + "\n  ".join(report) if report else "none"))
    if warn:
        print("Warnings:\n  " + "\n  ".join(warn))
    for i in iss:
        print(f"  - {i['item']}: " + " | ".join(i["issues"]))


if __name__ == "__main__":
    if sys.argv[1:2] == ["make-collector"]:
        make_collector()
    elif sys.argv[1:2] == ["update"]:
        update(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    else:
        print(__doc__)
