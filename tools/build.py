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
    "Walk in the Park": "/myinventory/inventory/variations/V2Fsa0luVGhlUGFya19QYXJlbnQ%253D?fulfilledBy=all&page=1&pageSize=50&sort=date_created_desc&status=all&ngs_redirect=false",
    "Easy Street": "/myinventory/inventory/variations/RWFzeVN0cmVldF9QYXJlbnQ%253D?fulfilledBy=all&page=1&pageSize=50&sort=date_created_desc&status=all&ngs_redirect=false",
    "In A Snap": "/myinventory/inventory/variations/U1AtSjE3R004UlBUR0ZYWEZORQ%253D%253D?fulfilledBy=all&page=1&pageSize=50&sort=date_created_desc&status=all&ngs_redirect=false",
}
ONE_TILES = {"Walk in the Park": 4, "Easy Street": 7, "In A Snap": 6}
CHILDREN = {"Walk in the Park": 12, "Easy Street": 21, "In A Snap": 18}  # replaced per run by expected_children()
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
    def expected_children(fam):
        # 1-tile ASINs + every GS1 ASIN that should be in + every old duplicate ASIN (always in, closed once switched)
        n = ONE_TILES[fam]
        for i in d["items"]:
            if i["family"] != fam:
                continue
            if not i.get("oldAsin"):
                n += 1
            else:
                x = S.get(i.get("oldFbaSku") or "") or {}
                oa = x.get("av") if x.get("st") not in (None, "none", "timeout") else i.get("oldAvailable")
                n += 1 + (0 if (oa or 0) > 0 else 1)
        return n
    def gs1_optional(fam):
        # GS1 ASINs that may be in the parent (closed) while the old one is still selling
        c = 0
        for i in d["items"]:
            if i["family"] == fam and i.get("oldAsin"):
                x = S.get(i.get("oldFbaSku") or "") or {}
                oa = x.get("av") if x.get("st") not in (None, "none", "timeout") else i.get("oldAvailable")
                c += 1 if (oa or 0) > 0 else 0
        return c
    for fam in CHILDREN:
        n = expected_children(fam)
        kids = C.get(fam)
        if not kids:
            warn.append(f"could not read the {fam} parent")
            fams_ok[fam] = None
            continue
        known_old = {a for i in d["items"] if i["family"] == fam and i.get("oldAsin") for a in (i["oldAsin"], i["newAsin"])}
        bad = [k for k in kids if k["st"] != "Active" and k["asin"] not in known_old]
        hi = n + gs1_optional(fam)
        if not (n <= len(kids) <= hi):
            warn.append(f"{fam} parent has {len(kids)} children (expected {n}" + (f" to {hi}" if hi != n else "") + ")")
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
        oa = it.get("oldAvailable") or 0
        issues = []
        dup = bool(it.get("oldAsin"))
        # Rules (Dec 25): old ASINs always stay in the parent (via the FBM SKU) so reviews, ratings and rank count.
        #  - old ASIN has FBA stock -> old is live (active); GS1 stays closed and out of the parent.
        #  - old ASIN at 0 FBA     -> GS1 is live in the parent; old stays in the parent but closed (FBA + FBM).
        if not dup:
            live = "new"
            act = "On GS1"
            if not new_in:
                act = "Swap now"; issues.append("The GS1 ASIN isn't in the parent. Add it.")
        elif oa > 0:
            live = "old"
            act = "Swap soon" if oa <= 5 else "Selling old stock"
            if not old_in:
                issues.append(f"The old ASIN still has {plural(oa, 'FBA unit')} but isn't in the parent. Add it back so it can sell.")
        else:
            live = "new"
            act = "On GS1" if new_in else "Swap now"
            if not old_in:
                issues.append("The old ASIN isn't in the parent. Add it back" + (" (through its FBM SKU)" if it.get("oldFbmSku") else "") + " and keep it closed, so its reviews, ratings and rank count for the parent.")
        it["inParent"] = "Old ASIN" if live == "old" else "GS1 ASIN"
        it["oldInParent"] = old_in if dup else None
        it["newInParent"] = new_in
        # live ASIN: FBA and FBM listings must both be active with stock
        if not (live == "new" and act == "Swap now"):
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
        # the ASIN that isn't live must be closed (FBA and FBM)
        if dup:
            who, a, b = ("old ASIN", o, om) if live == "new" else ("GS1 ASIN", n, nm)
            for kind, x in (("FBA", a), ("FBM", b)):
                if x and x.get("st") == "Active":
                    issues.append(f"The {who} {kind} listing is still Active. It should be closed so there are no duplicate live listings.")
        if dup:
            other_asin = it["oldAsin"] if live == "new" else it["newAsin"]
            k = kids.get(other_asin)
            if k and k.get("st") == "Active" and not any("should be closed" in x for x in issues):
                who = "old ASIN" if live == "new" else "GS1 ASIN"
                issues.append(f"The {who} ({other_asin}) shows as Active in the parent through SKU {k.get('sku') or 'not shown'}. It should be closed so there are no duplicate live listings.")
        it["action"], it["priority"], it["issues"] = act, RANK[act], issues
        # plain note
        if act == "Swap now" and dup:
            note = f"Old ASIN has 0 FBA units left. Reopen GS1 ASIN {it['newAsin']} and add it to the parent. Keep the old ASIN in the parent but close it."
        elif act == "Swap now":
            note = "Add the GS1 ASIN to the parent."
        elif act == "Swap soon":
            note = f"Only {plural(oa, 'unit')} left on the old ASIN. Swap to the GS1 ASIN when it hits 0."
        elif act == "Selling old stock":
            note = "Old ASIN still has FBA stock, so it stays live in the parent. GS1 ASIN stays closed and out of the parent until the old stock sells out."
        elif dup:
            note = "GS1 ASIN is live in the parent. Old ASIN stays in the parent, closed."
        else:
            note = "No old duplicate ASIN. GS1 ASIN is live in the parent."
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
