"""Backtest: simula un escrutinio con los resultados 2023 (reasignados a candidaturas 2026),
contando primero los municipios pequeños. Si el método funciona, la proyección con poco escrutado
debe acercarse al reparto final de 2023 (PP 137, PSOE 121, VOX 33, SUMAR 31...)."""
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
os.environ.setdefault("ELEC_STATE", os.path.join(RAW, "state.json"))
import project as pj  # noqa  (carga catálogo y estado)

frac = float(sys.argv[1]) if len(sys.argv) > 1 else 0.2
rnd = random.Random(1)
state = json.load(open(os.path.join(RAW, "state.json"), encoding="utf-8"))
for pc, P in state["cong"].items():
    pl = [c for c in (P["prov"].get("pl") or []) if c != "00"]
    byag = {pj.agrup26(c): c for c in pl}
    izq = next((c for c in pl if pj.fam26(c) == "IZQ" and pj.agrup26(c) in ("13", "30", "77")), None)
    ppc = next((c for c in pl if pj.fam26(c) == "PP"), None)
    order = sorted(P["munis"], key=lambda m: (m.get("cn") or 0) * rnd.uniform(0.3, 3.0))
    C = sum(m.get("cn") or 0 for m in P["munis"])
    acc = 0
    tot = {}
    for m in order:
        a = m.get("a")
        cn = m.get("cn") or 0
        if not a or not cn or not a.get("ce"):
            m["e"] = {"ce": 0, "p": {}, "b": 0, "v": 0}
            continue
        f = min(max((frac * C - acc) / cn, 0), 1.0)
        acc += cn * f
        sc = cn * f / a["ce"]
        p = {}
        for c23, (v, enf) in a["p"].items():
            tgt = byag.get(enf) if enf in byag else (izq if pj.fam23(c23, enf) == "IZQ" else (ppc if pj.fam23(c23, enf) == "PP" else None))
            if tgt:
                p[tgt] = p.get(tgt, 0) + round(v * sc)
        m["e"] = {"ce": round(cn * f), "p": {k: v for k, v in p.items() if v}, "b": round((a.get("b") or 0) * sc),
                  "v": sum(p.values()) + round((a.get("b") or 0) * sc), "t": round((a.get("t") or 0) * sc)}
        for k, v in p.items():
            tot[k] = tot.get(k, 0) + v
    P["prov"]["e"] = {"ce": round(acc), "p": tot, "v": sum(tot.values()), "b": sum(m["e"].get("b", 0) for m in P["munis"])}
nat_ce = sum(P["prov"]["e"]["ce"] for P in state["cong"].values())
state["nat"]["e"] = {"ce": nat_ce, "v": sum(P["prov"]["e"]["v"] for P in state["cong"].values()), "t": 0, "b": 0, "n": 0, "me": 0}
json.dump(state, open(os.path.join(RAW, "state_sim.json"), "w", encoding="utf-8"))
print("simulado", frac)
