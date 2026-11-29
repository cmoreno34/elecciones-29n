"""Proyección de final de escrutinio (Congreso + Senado) a partir del estado acumulado.

Método A (municipio a municipio):
  * Base histórica por municipio y familia: 100% 2023 (pesos configurables; antes 70% 2023 + 20% 2019-N + 10% 2019-A).
  * En lo ya escrutado se compara voto observado con el esperado por la base -> swing proporcional por familia,
    con contracción jerárquica provincia -> comunidad -> España (sirve para proyectar con muy poco escrutado).
  * Lo no escrutado = base del municipio x swing; municipios parciales mezclan su propio voto observado.
  * D'Hondt por circunscripción con umbral 3%; Monte Carlo para horquillas; sensibilidad a los pesos.
"""
import glob
import json
import math
import os
import re
import sys
import time
from collections import defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from families import AGRUP26, fam_from_siglas, norm  # noqa

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
OUT = os.environ.get("ELEC_OUT") or os.path.join(ROOT, "docs", "data")
os.makedirs(OUT, exist_ok=True)

BASE_W = (1.0, 0.0, 0.0)  # base solo 2023 (antes 70% 2023 + 20% 2019-N + 10% 2019-A)
SENS_W = [(1.0, 0.0, 0.0), (0.70, 0.20, 0.10), (0.80, 0.20, 0.0), (0.60, 0.25, 0.15), (0.50, 0.30, 0.20), (0.34, 0.33, 0.33)]
KAPPA = 0.05      # fuerza del prior jerárquico (fracción del censo del ámbito)
NDRAWS = 400
# anchura del ruido log-normal del voto pendiente (nacional, comunidad, provincia)
SIG_NAT, SIG_CCAA, SIG_PROV = 0.15, 0.10, 0.12
USE_TREND = os.environ.get("ELEC_TREND", "1") != "0"  # proyección central = tendencia del recuento
EPS = 1e-3

CCAA = {"04": "AN", "11": "AN", "14": "AN", "18": "AN", "21": "AN", "23": "AN", "29": "AN", "41": "AN",
        "22": "AR", "44": "AR", "50": "AR", "33": "AS", "07": "IB", "35": "CN", "38": "CN", "39": "CB",
        "05": "CL", "09": "CL", "24": "CL", "34": "CL", "37": "CL", "40": "CL", "42": "CL", "47": "CL", "49": "CL",
        "02": "CM", "13": "CM", "16": "CM", "19": "CM", "45": "CM", "08": "CT", "17": "CT", "25": "CT", "43": "CT",
        "03": "VC", "12": "VC", "46": "VC", "06": "EX", "10": "EX", "15": "GA", "27": "GA", "32": "GA", "36": "GA",
        "28": "MD", "30": "MC", "31": "NC", "01": "PV", "20": "PV", "48": "PV", "26": "RI", "51": "CE", "52": "ML"}


def load(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


# ---------------------------------------------------------------- catálogo y familias
static = load(os.path.join(RAW, "static.json")) or load(os.path.join(ROOT, "data", "static.json"))
CAT = {}
for e in static["cat"]["elecciones"]:
    for conv, v in e["convocatoria"].items():
        CAT[(e["eleccion"], conv)] = v["partidos"]
C26, C23 = CAT[(2, "11-26")], CAT[(2, "07-23")]
S26 = CAT.get((3, "11-26"), {})


def fam26(code, cat=C26):
    p = cat.get(str(code))
    if not p:
        return "OTH"
    return AGRUP26.get(str(p.get("agrupacion"))) or fam_from_siglas(p.get("siglas"), 2026) or "OTH"


def fam23(code, enf):
    p = C23.get(str(code))
    f = fam_from_siglas(p["siglas"], 2023) if p else None
    if not f and enf:
        f = fam26(enf)
    return f or "OTH"


def agrup26(code, cat=C26):
    p = cat.get(str(code))
    return str(p.get("agrupacion", code)) if p else str(code)


def info26(code, cat=C26):
    p = cat.get(str(code), {})
    return {"siglas": p.get("siglas", str(code)), "color": p.get("color", "#999999"), "nombre": p.get("nombre", "")}


# ---------------------------------------------------------------- datos
state = load(os.environ.get("ELEC_STATE") or os.path.join(RAW, "state.json"))
H19 = load(os.path.join(RAW, "hist", "h2019.json")) or load(os.path.join(ROOT, "data", "h2019.json"))
if not state:
    sys.exit("sin estado")


def dhondt(votes, seats, valid, thr=0.03):
    """votes: dict cand->votos. Devuelve dict cand->escaños y info del último escaño."""
    elig = {c: v for c, v in votes.items() if v > 0 and v >= thr * valid}
    if not elig or seats == 0:
        return {}, None
    q = []
    for c, v in elig.items():
        for d in range(1, seats + 1):
            q.append((v / d, c, d))
    q.sort(reverse=True)
    res = defaultdict(int)
    for _, c, _ in q[:seats]:
        res[c] += 1
    last = q[seats - 1]
    nxt = next((x for x in q[seats:] if x[1] != last[1]), None)
    info = None
    if nxt:
        # votos que le faltan al siguiente para quitar el último escaño
        need = last[0] * nxt[2] - nxt[0] * nxt[2]
        info = {"last": last[1], "next": nxt[1], "votes_needed": int(math.ceil(need))}
    return dict(res), info


def seats_matrix(V, seats, thr=0.03):
    """V: (D, K) votos por simulación y candidatura (última columna = blanco). Devuelve escaños (D, K-1)."""
    D, K = V.shape
    parties = V[:, :-1]
    valid = V.sum(1, keepdims=True)
    elig = parties >= thr * valid
    pv = np.where(elig, parties, 0.0)
    divs = np.arange(1, seats + 1)
    Q = pv[:, :, None] / divs[None, None, :]
    Qf = Q.reshape(D, -1)
    idx = np.argpartition(-Qf, seats - 1, axis=1)[:, :seats]
    owner = idx // seats
    out = np.zeros((D, K - 1), dtype=np.int16)
    for j in range(seats):
        np.add.at(out, (np.arange(D), owner[:, j]), 1)
    return out


def build_base(munis, prov, w):
    """Base por municipio: dict code -> (turnout, {familia: share}) con las familias del 2026 en la provincia."""
    base = {}
    for m in munis:
        code = m["c"]
        comps = []
        a = m.get("a")
        if a and a.get("v"):
            f = defaultdict(float)
            f["BLANK"] += a.get("b") or 0
            for c23, (v, enf) in a["p"].items():
                f[fam23(c23, enf)] += v
            comps.append((w[0], (a.get("t") or 0) / max(a.get("ce") or 1, 1), f, a["v"]))
        for wi, key in ((w[1], "19N"), (w[2], "19A")):
            h = H19.get(key, {}).get(code)
            if h and h["v"] and wi > 0:
                comps.append((wi, h["t"] / max(h["censo"], 1), h["f"], h["v"]))
        if not comps:
            continue
        W = sum(c[0] for c in comps)
        if W <= 0:
            continue
        tb = sum(c[0] * c[1] for c in comps) / W
        sh = defaultdict(float)
        for wi, _, f, V in comps:
            for k, v in f.items():
                sh[k] += wi / W * v / V
        base[code] = (min(max(tb, 0.2), 0.95), sh)
    return base


def project(w, ndraws=0):
    cong = state["cong"]
    provs = {}
    # ---------- 1) por provincia: familias presentes, base, observado y esperado
    for pc, P in cong.items():
        cands = sorted({c for m in P["munis"] for c in (m.get("e") or {}).get("p", {})} |
                       set((P["prov"].get("e") or {}).get("p", {}).keys()) | set(P["prov"].get("pl") or []))
        cands = [c for c in cands if c != "00"]
        fams = sorted({fam26(c) for c in cands} | {"BLANK"})
        base = build_base(P["munis"], P["prov"], w)
        rows = []
        for m in P["munis"]:
            if m.get("cera") or m["c"].endswith("999") or m["c"] not in base:
                continue
            tb, sh = base[m["c"]]
            b = np.array([sh.get(f, 0.0) for f in fams]) + EPS
            b /= b.sum()
            e = m.get("e") or {}
            C = m.get("cn") or 0
            E = min(e.get("ce") or 0, C) if C else 0
            obs = defaultdict(float)
            obs["BLANK"] = e.get("b") or 0
            for c, v in (e.get("p") or {}).items():
                obs[fam26(c)] += v
            o = np.array([obs.get(f, 0.0) for f in fams])
            rows.append({"c": m["c"], "C": C, "E": E, "tb": tb, "b": b, "o": o, "ov": o.sum(),
                         "cand_obs": e.get("p") or {}})
        provs[pc] = {"fams": fams, "cands": cands, "rows": rows}
    # ---------- 2) sumas jerárquicas O/X
    allf = sorted({f for p in provs.values() for f in p["fams"]})
    fi = {f: i for i, f in enumerate(allf)}

    def agg(keys):
        O = np.zeros(len(allf)); X = np.zeros(len(allf)); T = np.zeros(len(allf)); ov = 0.0; xv = 0.0; Ce = 0.0; Ct = 0.0
        for pc in keys:
            p = provs[pc]
            ix = [fi[f] for f in p["fams"]]
            for r in p["rows"]:
                ex = r["E"] * r["tb"]
                T[ix] += r["C"] * r["tb"] * r["b"]
                Ct += r["C"]
                if r["E"] > 0 and r["ov"] > 0:
                    O[ix] += r["o"]; X[ix] += ex * r["b"] * (r["ov"] / max(ex, 1)) ; ov += r["ov"]; xv += ex; Ce += r["E"]
        return O, X, T, ov, xv, Ce, Ct
    # X se calcula con los votos válidos observados (swing de reparto); la participación va aparte (ov/xv).
    natO, natX, natT, natov, natxv, natCe, natCt = agg(list(provs))
    prior_n = 0.002 * natT
    r_nat = (natO + prior_n) / (natX + prior_n)
    t_nat = (natov + 0.002 * natCt * 0.66) / (natxv + 0.002 * natCt * 0.66) if natCt else 1.0
    f_nat = natCe / natCt if natCt else 0.0
    by_cc = defaultdict(list)
    for pc in provs:
        by_cc[CCAA.get(pc, "XX")].append(pc)
    r_cc, t_cc = {}, {}
    for cc, ks in by_cc.items():
        O, X, T, ov, xv, Ce, Ct = agg(ks)
        k = KAPPA * T
        r_cc[cc] = np.where(X + k > 0, (O + k * r_nat) / np.maximum(X + k, 1e-9), r_nat)
        kt = KAPPA * Ct * 0.66
        t_cc[cc] = (ov + kt * t_nat) / (xv + kt)
    # ---------- 3) proyección por provincia
    results = {}
    rng = np.random.default_rng(29)
    for pc, p in provs.items():
        ix = [fi[f] for f in p["fams"]]
        O, X, T, ov, xv, Ce, Ct = agg([pc])
        cc = CCAA.get(pc, "XX")
        k = KAPPA * T
        r_p = np.where(X + k > 0, (O + k * r_cc[cc]) / np.maximum(X + k, 1e-9), r_cc[cc])[ix]
        kt = KAPPA * Ct * 0.66
        t_p = (ov + kt * t_cc[cc]) / (xv + kt)
        f_p = Ce / Ct if Ct else 0.0
        nf = len(p["fams"])
        projF = np.zeros(nf); obsF = np.zeros(nf)
        remF_parts = []  # (votos restantes, shares sin swing de municipio) para Monte Carlo
        for r in p["rows"]:
            obsF += r["o"]
            U = r["C"] - r["E"]
            if U <= 0:
                continue
            fm = r["E"] / r["C"] if r["C"] else 0
            s_sw = r["b"] * r_p; s_sw /= s_sw.sum()
            turn = r["tb"] * t_p
            if fm > 0 and r["ov"] > 0:
                s_obs = r["o"] / r["ov"]
                s = fm * s_obs + (1 - fm) * s_sw
                turn = fm * (r["ov"] / r["E"]) + (1 - fm) * turn
            else:
                s = s_sw
            vU = U * turn
            projF += vU * s
            remF_parts.append((vU, r["b"], fm, r["o"] / r["ov"] if r["ov"] > 0 else None))
        projF += obsF
        # ---------- reparto dentro de familia -> candidaturas 2026
        cand_obs = defaultdict(float)
        for r in p["rows"]:
            for c, v in r["cand_obs"].items():
                cand_obs[c] += v
        results[pc] = {"fams": p["fams"], "projF": projF, "obsF": obsF, "f": f_p, "r": r_p, "t": t_p,
                       "cand_obs": dict(cand_obs), "cands": p["cands"], "rem": remF_parts, "ix": ix}
    # proporciones nacionales dentro de familia (prior)
    nat_split = defaultdict(lambda: defaultdict(float))
    for pc, R in results.items():
        for c, v in R["cand_obs"].items():
            nat_split[fam26(c)][agrup26(c)] += v

    def split(R):
        out = {}
        famc = defaultdict(list)
        for c in R["cands"]:
            famc[fam26(c)].append(c)
        for j, f in enumerate(R["fams"]):
            if f == "BLANK":
                continue
            cs = famc.get(f, [])
            if not cs:
                continue
            tot_obs = sum(R["cand_obs"].get(c, 0) for c in cs)
            prior = {c: nat_split[f].get(agrup26(c), 0) for c in cs}
            ps = sum(prior.values())
            K = 0.02 * R["projF"][j] + 1
            wts = {}
            for c in cs:
                pr = prior[c] / ps if ps > 0 else 1 / len(cs)
                wts[c] = (R["cand_obs"].get(c, 0) + K * pr) / (tot_obs + K)
            sw = sum(wts.values())
            for c in cs:
                out[c] = wts[c] / sw
        return out
    return results, split, {"f_nat": f_nat, "r_nat": dict(zip(allf, r_nat.round(4).tolist())), "t_nat": t_nat}


# ---------------------------------------------------------------- tendencia del recuento
# Para cada provincia se toma la evolución del % de cada candidatura a lo largo de las rondas guardadas
# (raw/live) frente al % de censo escrutado, se ajusta una recta ponderada (más peso a lo más reciente) y se
# prolonga hasta el 100 % escrutado. Necesita >= TREND_MIN_PTS puntos que cubran >= TREND_MIN_SPAN de censo.
TREND_MIN_PTS, TREND_MIN_SPAN, TREND_MAX_DELTA = 3, 0.05, 0.12


def trend_series():
    series = defaultdict(list)  # pc -> [(f, {cand: share})]
    files = sorted(glob.glob(os.path.join(RAW, "live", "*.json")), key=os.path.getmtime)
    for fn in files:
        try:
            with open(fn, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        for pc, P in (d.get("cong") or {}).items():
            pr = P.get("prov") or {}
            e = pr.get("e") or {}
            cn = pr.get("cn") or 0
            if not cn or not e.get("ce") or not e.get("v"):
                continue
            f = e["ce"] / cn
            sh = {c: v / e["v"] for c, v in (e.get("p") or {}).items()}
            if series[pc] and abs(series[pc][-1][0] - f) < 1e-6:
                continue
            series[pc].append((f, sh))
    return series


def trend_shares(pts):
    """Recta ponderada share = a + b·f por candidatura y extrapolación a f = 1."""
    pts = [p for p in pts if p[0] > 0.01]
    if len(pts) < TREND_MIN_PTS or pts[-1][0] - pts[0][0] < TREND_MIN_SPAN:
        return None
    f_now = pts[-1][0]
    fs = np.array([p[0] for p in pts]); w = fs / fs.max()  # más peso a lo más avanzado
    out = {}
    for c in pts[-1][1]:
        ys = np.array([p[1].get(c, 0.0) for p in pts])
        W = w.sum(); fm = (w * fs).sum() / W; ym = (w * ys).sum() / W
        var = (w * (fs - fm) ** 2).sum()
        b = (w * (fs - fm) * (ys - ym)).sum() / var if var > 0 else 0.0
        now = pts[-1][1].get(c, 0.0)
        pred = now + b * (1 - f_now)  # prolonga la recta desde el último dato
        lim = TREND_MAX_DELTA * (1 - f_now)
        out[c] = max(min(pred, now + lim), max(now - lim, 0.0))
    return out


TREND = {}
try:
    TREND = {pc: t for pc, pts in trend_series().items() if (t := trend_shares(pts))}
except Exception as _e:  # noqa
    print(f"tendencia no disponible: {_e}")


def seats_of(pc):
    return state["cong"][pc]["prov"].get("k") or SEATS.get(pc, 0)


# Escaños por circunscripción (Congreso 2026, RD de convocatoria = mismos que 2023)
SEATS = {"04": 6, "11": 9, "14": 5, "18": 7, "21": 5, "23": 5, "29": 11, "41": 12, "22": 3, "44": 3, "50": 7, "33": 7,
         "07": 8, "35": 8, "38": 7, "39": 5, "05": 3, "09": 4, "24": 4, "34": 3, "37": 4, "40": 3, "42": 2, "47": 5,
         "49": 3, "02": 4, "13": 5, "16": 3, "19": 3, "45": 6, "08": 32, "17": 6, "25": 4, "43": 6, "03": 12, "12": 5,
         "46": 16, "06": 5, "10": 4, "15": 8, "27": 4, "32": 4, "36": 7, "28": 38, "30": 10, "31": 5, "01": 4, "20": 6,
         "48": 8, "26": 4, "51": 1, "52": 1}


def run():
    t0 = time.time()
    results, split, meta = project(BASE_W)
    nat = state.get("nat") or {}
    nat_e = nat.get("e") or {}
    # ---------------- Congreso central + Monte Carlo
    party = defaultdict(lambda: {"proj_votes": 0.0, "obs_votes": 0, "seats_c": 0, "obs_seats": 0, "draws": None})
    prov_out = []
    draws_tot = defaultdict(lambda: np.zeros(NDRAWS, dtype=np.int32))
    rng = np.random.default_rng(2026)
    # Incertidumbre del voto pendiente: el voto que falta (grandes ciudades, Madrid, Canarias…) no se parece
    # al ya contado, así que se usa ruido común nacional + por comunidad + por provincia, bastante más ancho
    # que un simple error de muestreo. Escala con la fracción del censo que falta por escrutar.
    sig_nat = SIG_NAT * (1 - meta["f_nat"]) + 0.01
    nat_noise = {}
    cc_noise = {}
    tot_valid_proj = 0.0
    for pc, R in results.items():
        S = seats_of(pc)
        sp = split(R)
        fams = R["fams"]
        candv = {}
        for c, s in sp.items():
            candv[c] = R["projF"][fams.index(fam26(c))] * s
        blank = R["projF"][fams.index("BLANK")]
        valid = sum(candv.values()) + blank
        tot_valid_proj += valid
        tr = TREND.get(pc) if USE_TREND else None
        if tr:  # sustituye el reparto del modelo por la tendencia del recuento (mismo total de votos válidos)
            tot = sum(candv.values())
            msh = {c: v / tot for c, v in candv.items()} if tot else {}
            sh = {c: tr.get(c, msh.get(c, 0.0)) for c in candv}
            ssum = sum(sh.values()) or 1.0
            candv = {c: tot * v / ssum for c, v in sh.items()}
        seats, last = dhondt(candv, S, valid)
        # Monte Carlo: ruido log-normal en el voto restante por familia (común nacional + provincial)
        cands = list(candv)
        f_p = R["f"]
        obs_c = np.array([R["cand_obs"].get(c, 0.0) for c in cands])
        obs_blank = R["obsF"][fams.index("BLANK")]
        rem_c = np.array([candv[c] for c in cands]) - obs_c
        rem_b = blank - obs_blank
        famidx = [fams.index(fam26(c)) for c in cands]
        sig_p = SIG_PROV * (1 - f_p) + 0.01
        sig_c = SIG_CCAA * (1 - f_p)
        cc = CCAA.get(pc, "XX")
        for f in fams:
            if f not in nat_noise:
                nat_noise[f] = rng.standard_normal(NDRAWS)
            if (cc, f) not in cc_noise:
                cc_noise[(cc, f)] = rng.standard_normal(NDRAWS)
        zp = rng.standard_normal((NDRAWS, len(fams)))
        mult = np.exp(sig_nat * np.stack([nat_noise[f] for f in fams], 1)
                      + sig_c * np.stack([cc_noise[(cc, f)] for f in fams], 1) + sig_p * zp)  # (D, F)
        remD = np.clip(rem_c[None, :], 0, None) * mult[:, famidx]
        Vd = np.concatenate([obs_c[None, :] + remD, (obs_blank + max(rem_b, 0) * mult[:, [fams.index("BLANK")]])], 1)
        if S > 0 and len(cands):
            sm = seats_matrix(Vd, S)
            for j, c in enumerate(cands):
                draws_tot[agrup26(c)] += sm[:, j]
        cp = []
        prov_obs_e = (state["cong"][pc]["prov"].get("e") or {})
        obs_valid = prov_obs_e.get("v") or 0
        for c in cands:
            g = agrup26(c)
            a = party[g]
            a["proj_votes"] += candv[c]
            a["obs_votes"] += R["cand_obs"].get(c, 0)
            a["seats_c"] += seats.get(c, 0)
            a["obs_seats"] += (prov_obs_e.get("s") or {}).get(c, 0)
            cp.append({"id": g, "code": c, **info26(c), "proj_pct": round(100 * candv[c] / valid, 2) if valid else 0,
                       "obs_pct": round(100 * R["cand_obs"].get(c, 0) / obs_valid, 2) if obs_valid else 0,
                       "seats": seats.get(c, 0), "obs_seats": (prov_obs_e.get("s") or {}).get(c, 0)})
        cp.sort(key=lambda x: -x["proj_pct"])
        pinfo = state["cong"][pc]["prov"]
        prov_out.append({"code": pc, "name": pinfo.get("n"), "seats": S, "f": round(100 * R["f"], 2),
                         "turnout_proj": round(100 * (valid + 0) / max(sum(r for r in [state['cong'][pc]['prov'].get('cn') or 1]), 1), 2),
                         "parties": [x for x in cp if x["proj_pct"] >= 0.5 or x["seats"] or x["obs_seats"]][:12],
                         "last_seat": {"last": agrup26(last["last"]), "next": agrup26(last["next"]),
                                       "votes_needed": last["votes_needed"]} if last else None})
    # ---------------- sensibilidad a pesos (central)
    sens = []
    for w in SENS_W:
        res_w, split_w, _ = project(w) if w != BASE_W else (results, split, meta)
        tot = defaultdict(int)
        for pc, R in res_w.items():
            sp = split_w(R)
            candv = {c: R["projF"][R["fams"].index(fam26(c))] * s for c, s in sp.items()}
            valid = sum(candv.values()) + R["projF"][R["fams"].index("BLANK")]
            st, _ = dhondt(candv, seats_of(pc), valid)
            for c, n in st.items():
                tot[agrup26(c)] += n
        sens.append({"w": [round(x * 100) for x in w], "seats": dict(tot)})
    # ---------------- Senado
    senate = senate_projection(results, split)
    # ---------------- salida
    parties = []
    obs_valid_nat = nat_e.get("v") or 0
    for g, a in party.items():
        d = draws_tot.get(g)
        inf = info26(next((c for c in C26 if agrup26(c) == g), g))
        if g in C26:
            inf = info26(g)
        lo, hi, med = (int(np.percentile(d, 5)), int(np.percentile(d, 95)), int(np.median(d))) if d is not None else (0, 0, 0)
        parties.append({"id": g, **inf, "fam": fam26(g),
                        "proj_votes": int(a["proj_votes"]), "proj_pct": round(100 * a["proj_votes"] / tot_valid_proj, 2),
                        "obs_votes": int(a["obs_votes"]), "obs_pct": round(100 * a["obs_votes"] / obs_valid_nat, 2) if obs_valid_nat else 0,
                        "seats": a["seats_c"], "seats_lo": lo, "seats_hi": hi, "seats_med": med, "obs_seats": a["obs_seats"],
                        "sen_proj": senate["by_party"].get(g, 0), "sen_obs": senate["obs_by_party"].get(g, 0),
                        "p_maj": None})
    parties.sort(key=lambda x: (-x["seats"], -x["proj_votes"]))
    bloc_ids = {"7", "67", "6"}
    bloc_draws = sum((draws_tot[g] for g in bloc_ids if g in draws_tot), np.zeros(NDRAWS))
    bloc = {"ids": sorted(bloc_ids),
            "proj_pct": round(sum(p["proj_pct"] for p in parties if p["id"] in bloc_ids), 2),
            "obs_pct": round(sum(p["obs_pct"] for p in parties if p["id"] in bloc_ids), 2),
            "seats": sum(p["seats"] for p in parties if p["id"] in bloc_ids),
            "seats_lo": int(np.percentile(bloc_draws, 5)), "seats_hi": int(np.percentile(bloc_draws, 95)),
            "p_majority": round(float((bloc_draws >= 176).mean()) * 100, 1),
            "obs_seats": sum(p["obs_seats"] for p in parties if p["id"] in bloc_ids),
            "sen_proj": sum(p["sen_proj"] for p in parties if p["id"] in bloc_ids),
            "sen_obs": sum(p["sen_obs"] for p in parties if p["id"] in bloc_ids)}
    e = nat_e
    out = {"updated": state.get("ts"), "generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "round": state.get("round"),
           "escrutado_pct": round(100 * meta["f_nat"], 2),
           "mesas_pct": round(100 * (e.get("me") or 0) / max(nat.get("nm") or 61033, 1), 2),
           "obs": {"votantes": e.get("t") or 0, "validos": e.get("v") or 0, "blancos": e.get("b") or 0, "nulos": e.get("n") or 0,
                   "participacion": round(100 * (e.get("t") or 0) / e["ce"], 2) if e.get("ce") else None},
           "turnout_ratio": round(meta["t_nat"], 4), "swing_nat": meta["r_nat"],
           "parties": parties, "bloc": bloc, "provinces": sorted(prov_out, key=lambda x: x["name"] or ""),
           "sensitivity": sens, "senate": senate, "weights": [round(x * 100) for x in BASE_W], "method": "tendencia" if (USE_TREND and TREND) else "modelo", "trend_provs": len(TREND), "ndraws": NDRAWS}
    out["turnout"] = turnout_projection(meta["f_nat"], out["obs"]["participacion"])
    hist = load(os.path.join(OUT, "history.json"), [])
    snap = {"t": out["updated"], "f": out["escrutado_pct"], "seats": {p["id"]: p["seats"] for p in parties if p["seats"]},
            "pct": {p["id"]: p["proj_pct"] for p in parties if p["proj_pct"] >= 1}, "bloc": bloc["seats"], "bloc_pct": bloc["proj_pct"]}
    if not hist or hist[-1]["t"] != snap["t"]:
        hist.append(snap)
    with open(os.path.join(OUT, "history.json"), "w", encoding="utf-8") as f:
        json.dump(hist[-400:], f, ensure_ascii=False)
    with open(os.path.join(OUT, "latest.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print(f"ok {time.time()-t0:.1f}s escrutado {out['escrutado_pct']}%  " +
          " ".join(f"{p['siglas']}:{p['seats']}" for p in parties[:8]) + f"  bloque PP+VOX {bloc['seats']} ({bloc['proj_pct']}%)")


# ---------------------------------------------------------------- participación
# Tras el último avance oficial, una fracción k de los electores que aún no habían votado acaba votando.
# Referencia histórica a las 18:00: k ≈ 0,30–0,38 (central 0,34). 2023 (julio, voto por correo récord, que no
# entra en los avances) da k más alto, así que de 2023 solo se toma el patrón relativo entre provincias.
TURN_K18 = (0.30, 0.34, 0.38)


def _k23(u, hora):
    row = next((a for a in u.get("av") or [] if a[0] == hora), None)
    f23 = u.get("f23")
    if not row or row[3] is None or not f23 or row[3] >= 100:
        return None
    return (f23 - row[3]) / (100 - row[3])


def _turn_unit(u, knat23, obs_part, f_obs):
    rows = [a for a in u.get("av") or [] if a[1] is not None and (a[2] or 0) >= 95]
    if not rows:
        return None
    h, p, _, p23 = rows[-1]
    k23 = _k23(u, h)
    if h == "18:00":
        rel = min(max(k23 / knat23, 0.7), 1.3) if k23 and knat23 else 1.0
        ks = [k * rel for k in TURN_K18]
    else:  # solo hay avance de mediodía: conversión de 2023 a esa hora, ±10 %
        k = k23 if k23 else 0.5
        ks = [k * 0.9, k, min(k * 1.1, 0.95)]
    lo, mid, hi = (p + k * (100 - p) for k in ks)
    w = min(max(f_obs, 0.0), 1.0) ** 2 if obs_part else 0.0  # el escrutinio parcial pesa poco al principio
    if w:
        lo, mid, hi = ((1 - w) * x + w * obs_part for x in (lo, mid, hi))
    return {"proj": round(mid, 2), "lo": round(lo, 2), "hi": round(hi, 2), "hora": h, "av": round(p, 2),
            "av23": p23, "f23": u.get("f23"), "obs": obs_part, "w_obs": round(w, 3)}


def turnout_projection(f_nat, nat_obs_part):
    av = state.get("av")
    if not av or not av.get("nat"):
        return None
    nat_rows = [a for a in av["nat"].get("av") or [] if a[1] is not None and (a[2] or 0) >= 95]
    if not nat_rows:
        return None
    knat23 = _k23(av["nat"], nat_rows[-1][0])
    nat = _turn_unit(av["nat"], knat23, nat_obs_part, f_nat)
    nat["avances"] = [{"hora": a[0], "part": a[1], "part23": a[3]} for a in av["nat"].get("av") or []]
    prov = {}
    for pc, u in (av.get("prov") or {}).items():
        P = (state["cong"].get(pc) or {}).get("prov") or {}
        e = P.get("e") or {}
        obs = round(100 * (e.get("t") or 0) / e["ce"], 2) if e.get("ce") else None
        f = (e.get("ce") or 0) / P["cn"] if P.get("cn") else 0.0
        r = _turn_unit(u, knat23, obs, f)
        if r:
            r["name"] = u.get("n")
            prov[pc] = r
    return {"nat": nat, "prov": prov, "k18": list(TURN_K18)}


SEN_SEATS_ISLAND = {"MALLORCA": 3, "GRAN CANARIA": 3, "TENERIFE": 3}
CT_PROVS = {"08", "17", "25", "43"}


# Grupos de voto del Congreso que alimentan las listas del Senado. La izquierda se separa por
# agrupación: SDP = PSOE + Frente Amplio (+ Compromís); Podemos va aparte salvo donde la lista lo incluye.
GROUP_AGR = {"12": "POD", "13": "FA", "30": "CAN", "77": "COMP"}
GROUP_DISP = {"POD": "12", "FA": "13", "CAN": "30", "COMP": "77"}
LEFT_MARKERS = {"SDP", "SUMAR", "MES", "IU", "EU", "EUIB", "EUPV", "MS", "GXF", "COMPROMIS", "COMUNS", "ECP", "CHA",
                "MM", "EM", "EZAN", "IUN", "BATZARRE", "PODEM", "PODEMOS", "ARA"}
# votos por elector según escaños (LOREG art. 166)
SEN_VOTES = {4: 3, 3: 2, 2: 2, 1: 1}
# fracción de los votos sobrantes que van al aliado cuando el propio partido presenta menos candidatos que votos
SEN_TRANSFER = {("VOX", "PP"): 0.8, ("PP", "VOX"): 0.8, ("POD", "LEFT"): 0.5}


def cgroup(c, cat=C26):
    return GROUP_AGR.get(agrup26(c, cat)) or fam26(c, cat)


def sen_groups(pcode, prov):
    """Grupos del Congreso cuyo voto recibe una lista del Senado."""
    p = S26.get(str(pcode), {})
    sg, nm = norm(p.get("siglas")), norm(p.get("nombre"))
    a = str(p.get("agrupacion"))
    if a in GROUP_AGR:
        return (GROUP_AGR[a],)
    if "ERC" in sg and "BILDU" in sg:
        return ("ERC",) if prov in CT_PROVS else ("BILDU",)
    f = fam26(pcode, S26)
    if a == "84" or "SENADO DE PROGRESO" in sg + " " + nm or f == "PSOE":
        toks = set(re.split(r"[^A-Z0-9]+", sg))
        g = ["PSOE"]
        if toks & LEFT_MARKERS or a == "84":
            g += ["FA", "COMP"]
        if toks & {"PODEM", "PODEMOS"}:
            g.append("POD")
        return tuple(g)
    return (f,)


def sen_bloc(groups):
    if "PSOE" in groups:
        return "LEFT"
    return groups[0] if len(groups) == 1 else None


def senate_projection(results, split):
    sen = state.get("sen") or {}
    circs = []
    by_party = defaultdict(int); obs_by_party = defaultdict(int)
    for k, u in sen.items():
        nm = (u.get("n") or "").upper()
        if k.endswith("_30"):
            pc = k[:2]
            nseats = u.get("k") or (2 if pc in ("51", "52") else 4)
        else:
            pc = "07" if k.startswith("07") else ("35" if k.startswith("35") else "38")
            nseats = u.get("k") or SEN_SEATS_ISLAND.get(nm, 1)
        R = results.get(pc)
        e = u.get("e") or {}
        C = u.get("cn") or 0
        E = e.get("ce") or 0
        cands = {}; cinfo = {}
        for pcode, lst in (e.get("c") or {}).items():
            for order, (cid, cname, v, el) in enumerate(lst):
                cands[(pcode, cid)] = v or 0
                cinfo[(pcode, cid)] = (cname, order)
        obs_elected = {pcode: n for pcode, n in (e.get("s") or {}).items()}
        if R is None or not cands:
            continue
        fams = R["fams"]
        Ccong = state["cong"][pc]["prov"].get("cn") or 1
        Econg = max(R["f"] * Ccong, 1)
        # voto proyectado y observado del Congreso por grupo
        sp = split(R)
        gproj = defaultdict(float); gobs = defaultdict(float)
        for c, s in sp.items():
            g = cgroup(c)
            gproj[g] += R["projF"][fams.index(fam26(c))] * s
            gobs[g] += R["cand_obs"].get(c, 0)
        main_id = {}
        for c in R["cands"]:
            main_id.setdefault(fam26(c), agrup26(c))

        def disp(pcode):
            g = sen_groups(pcode, pc)[0]
            return GROUP_DISP.get(g) or main_id.get(g) or ("S" + agrup26(pcode, S26))
        groups = {pcode: sen_groups(pcode, pc) for (pcode, _) in cands}
        ncand = defaultdict(int)
        for (pcode, _) in cands:
            ncand[pcode] += 1
        lists_by_gs = defaultdict(set)
        for pcode, gs in groups.items():
            lists_by_gs[gs].add(pcode)
        bloc_n = defaultdict(int)  # candidatos por bloque (para votos sobrantes)
        bloc_lists = defaultdict(list)
        for pcode, gs in groups.items():
            b = sen_bloc(gs)
            if b:
                bloc_n[b] += ncand[pcode]; bloc_lists[b].append(pcode)
        m = SEN_VOTES.get(nseats, min(nseats, 3))
        # votos recibidos por transferencia de aliados (por candidato de la lista receptora)
        transfer = defaultdict(float)
        for (don, rec), alpha in SEN_TRANSFER.items():
            Vd = sum(gproj.get(g, 0.0) for g in (("PSOE", "FA", "COMP") if don == "LEFT" else (don,)))
            spare = max(m - bloc_n.get(don, 0), 0)
            nr = bloc_n.get(rec, 0)
            if Vd <= 0 or spare <= 0 or nr <= 0:
                continue
            for pcode in bloc_lists[rec]:
                transfer[pcode] += Vd * alpha * min(spare, nr) / nr
        proj = {}
        for key, v in cands.items():
            pcode = key[0]
            gs = groups[pcode]
            pf = sum(gproj.get(g, 0.0) for g in gs) / max(len(lists_by_gs[gs]), 1)
            of = sum(gobs.get(g, 0.0) for g in gs) / max(len(lists_by_gs[gs]), 1)
            if E > 0 and v > 0 and of > 0:
                proj[key] = v / E * C * (pf / Ccong) / (of / Econg)
            elif "OTH" in gs:
                proj[key] = 0.0
            else:
                order = cinfo[key][1]
                own = pf * min(1.0, m / max(ncand[pcode], 1))
                proj[key] = (own + transfer.get(pcode, 0.0)) / Ccong * C * (1 - 0.004 * order)
        ranked = sorted(proj.items(), key=lambda x: -x[1])
        elected = ranked[:nseats]
        res = defaultdict(int)
        for key, _ in elected:
            res[disp(key[0])] += 1
        for g, n in res.items():
            by_party[g] += n
        obs_d = defaultdict(int)
        for pcode, n in obs_elected.items():
            obs_d[disp(pcode)] += n
            obs_by_party[disp(pcode)] += n
        circs.append({"key": k, "name": u.get("n"), "prov": pc, "seats": nseats, "f": round(100 * E / C, 2) if C else 0,
                      "result": dict(res), "obs": dict(obs_d),
                      "elected": [{"party": disp(key[0]), "siglas": info26(key[0], S26)["siglas"], "name": cinfo[key][0],
                                   "votes": int(v)} for key, v in elected],
                      "first_out": {"party": disp(ranked[nseats][0][0]), "siglas": info26(ranked[nseats][0][0], S26)["siglas"],
                                    "name": cinfo[ranked[nseats][0]][0], "votes": int(ranked[nseats][1])} if len(ranked) > nseats else None,
                      "margin": int(ranked[nseats - 1][1] - ranked[nseats][1]) if len(ranked) > nseats else None})
    return {"by_party": dict(by_party), "obs_by_party": dict(obs_by_party), "total": sum(by_party.values()), "circs": circs}


if __name__ == "__main__":
    run()
