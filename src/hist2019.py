"""Parsea los ficheros municipales de Infoelectoral (Congreso 2019-A y 2019-N) a votos por familia."""
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from families import fam_from_siglas  # noqa

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = os.path.join(ROOT, "raw", "hist")


def parse(tag):
    d = os.path.join(H, f"02{tag}_MUNI")
    yymm = tag[2:]
    cands = {}
    with open(os.path.join(d, f"0302{yymm}.DAT"), encoding="latin1") as f:
        for ln in f:
            cands[ln[8:14]] = (ln[14:64].strip(), fam_from_siglas(ln[14:64].strip(), 2019) or "OTH")
    munis = {}
    with open(os.path.join(d, f"0502{yymm}.DAT"), encoding="latin1") as f:
        for ln in f:
            prov, mun, dist = ln[11:13], ln[13:16], ln[16:18]
            if dist != "99" or prov == "99" or mun == "999":
                continue
            g = lambda a, b: int(ln[a - 1:b])  # noqa: E731  (posiciones 1-based)
            censo = g(150, 157)
            blancos, nulos, cand = g(190, 197), g(198, 205), g(206, 213)
            munis[prov + mun] = {"censo": censo, "v": blancos + cand, "t": blancos + nulos + cand, "f": {"BLANK": blancos}}
    with open(os.path.join(d, f"0602{yymm}.DAT"), encoding="latin1") as f:
        for ln in f:
            prov, mun, dist = ln[9:11], ln[11:14], ln[14:16]
            if dist != "99" or prov == "99" or mun == "999":
                continue
            code = prov + mun
            if code not in munis:
                continue
            fam = cands.get(ln[16:22], ("?", "OTH"))[1]
            fv = munis[code]["f"]
            fv[fam] = fv.get(fam, 0) + int(ln[22:30])
    return munis


if __name__ == "__main__":
    out = {}
    for tag, key in (("201911", "19N"), ("201904", "19A")):
        m = parse(tag)
        tot = defaultdict(int)
        for x in m.values():
            for k, v in x["f"].items():
                tot[k] += v
        V = sum(x["v"] for x in m.values())
        print(key, len(m), "munis", {k: round(100 * v / V, 1) for k, v in sorted(tot.items(), key=lambda z: -z[1])[:12]})
        out[key] = m
    with open(os.path.join(H, "h2019.json"), "w", encoding="utf-8") as f:
        json.dump(out, f)
