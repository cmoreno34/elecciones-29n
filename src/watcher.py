"""Vigila la carpeta Descargas: recoge las rondas que deja el colector del navegador,
las fusiona en raw/state.json, ejecuta la proyección y publica en GitHub."""
import glob
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "raw")
LIVE = os.path.join(RAW, "live")
DL = os.path.join(os.path.expanduser("~"), "Downloads")
INBOX = os.path.join(RAW, "inbox")  # el colector escribe aquí directamente (File System Access API)
os.makedirs(INBOX, exist_ok=True)
os.makedirs(LIVE, exist_ok=True)
STATE = os.path.join(RAW, "state.json")
NO_PUSH = "--no-push" in sys.argv


def log(m):
    line = time.strftime("%H:%M:%S ") + m
    print(line, flush=True)
    with open(os.path.join(RAW, "watcher.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def sniff(path):
    try:
        with open(path, "rb") as f:
            head = f.read(40)
        if head.startswith(b'{"__elec29n":1'):
            return "round"
        if head.startswith(b'{"__elec29n_static":1'):
            return "static"
    except OSError:
        pass
    return None


def merge_unit(old, new):
    if old and "a" in old and "a" not in new:
        new["a"] = old["a"]
    return new


def merge(state, rd):
    state = state or {"cong": {}, "sen": {}}
    state["ts"] = rd["ts"]
    state["round"] = rd["round"]
    if rd.get("nat"):
        state["nat"] = merge_unit(state.get("nat"), rd["nat"])
    for pc, P in rd["cong"].items():
        oldP = state["cong"].get(pc)
        oldm = {m["c"]: m for m in (oldP or {}).get("munis", [])}
        P["prov"] = merge_unit((oldP or {}).get("prov"), P["prov"])
        P["munis"] = [merge_unit(oldm.get(m["c"]), m) for m in P["munis"]]
        state["cong"][pc] = P
    for k, u in rd["sen"].items():
        state["sen"][k] = merge_unit(state["sen"].get(k), u)
    if rd.get("av"):
        state["av"] = rd["av"]
    return state


def process(path):
    kind = sniff(path)
    if kind == "static":
        shutil.move(path, os.path.join(RAW, "static.json"))
        log("static.json actualizado")
        return False
    with open(path, encoding="utf-8") as f:
        rd = json.load(f)
    dest = os.path.join(LIVE, f"round_{rd['round']:04d}_{rd['ts'].replace(':', '')}.json")
    shutil.move(path, dest)
    try:
        with open(STATE, encoding="utf-8") as f:
            state = json.load(f)
    except FileNotFoundError:
        state = None
    if state is None and not rd.get("withBase"):
        log("ronda sin base y sin estado previo: se ignora (reinicia el colector)")
        return False
    state = merge(state, rd)
    with open(STATE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(STATE + ".tmp", STATE)
    log(f"ronda {rd['round']} fusionada ({len(rd['cong'])} prov. Congreso)")
    return True


def publish():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "src", "project.py")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    log(f"proyección rc={r.returncode} {r.stdout.strip()[-300:]} {r.stderr.strip()[-1500:]}")
    if r.returncode != 0 or NO_PUSH:
        return
    cmds = [["git", "add", "docs"], ["git", "commit", "-q", "-m", f"datos {time.strftime('%H:%M:%S')}"], ["git", "pull", "-q", "--rebase", "-X", "theirs"], ["git", "push", "-q"]]
    for c in cmds:
        rr = subprocess.run(c, cwd=ROOT, capture_output=True, text=True)
        if rr.returncode != 0 and c[1] != "commit":
            log(f"{' '.join(c)} rc={rr.returncode} {rr.stderr.strip()[-300:]}")
    log("publicado")


def keep_awake():
    """Pide a Windows que no suspenda el equipo mientras el vigilante esté en marcha (la pantalla sí puede apagarse)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        log("suspensión del equipo bloqueada mientras corra el vigilante")
    except Exception as e:  # noqa
        log(f"no se pudo bloquear la suspensión: {e}")


if __name__ == "__main__":
    log("watcher arrancado")
    keep_awake()
    seen_bad = set()
    last_push = 0.0
    pending = False
    MIN_GAP = float(os.environ.get("PUSH_GAP", "120"))
    # no publica antes de esta hora (hora local del equipo = hora peninsular española) del día de arranque:
    # cierre de colegios a las 20:00. PUBLISH_FROM= (vacío) lo desactiva
    pf = os.environ.get("PUBLISH_FROM", "20:00")
    publish_from = time.mktime(time.strptime(time.strftime("%Y-%m-%d ") + pf, "%Y-%m-%d %H:%M")) if pf else 0.0
    if time.time() < publish_from:
        log(f"publicación en GitHub en pausa hasta las {pf}")
    while True:
        changed = False
        cands = sorted(glob.glob(os.path.join(INBOX, "*.json")) + glob.glob(os.path.join(DL, "*")), key=os.path.getmtime)
        for p in cands:
            if p in seen_bad or not os.path.isfile(p):
                continue
            try:  # los .tmp del navegador pueden desaparecer en cualquier momento
                if time.time() - os.path.getmtime(p) > 6 * 3600 or os.path.getsize(p) < 30:
                    continue
                k = sniff(p)
                if not k:
                    seen_bad.add(p)
                    continue
                # espera a que el fichero esté completo
                s1 = os.path.getsize(p); time.sleep(1.0)
                if os.path.getsize(p) != s1:
                    continue
            except OSError:
                continue
            try:
                changed |= process(p)
            except Exception as e:  # noqa
                log(f"error procesando {p}: {e}")
                seen_bad.add(p)
        if changed:
            pending = True
        if pending and time.time() >= publish_from and time.time() - last_push >= MIN_GAP:
            publish()
            last_push = time.time()
            pending = False
        time.sleep(5)
