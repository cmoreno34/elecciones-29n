"""Familias políticas comparables entre 2019, 2023 y 2026 (para la base histórica)."""
import re
import unicodedata


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", s).strip()


# Agrupaciones 2026 (catálogo oficial) -> familia
AGRUP26 = {"1": "PSOE", "7": "PP", "67": "PP", "6": "VOX", "13": "IZQ", "12": "IZQ", "30": "IZQ", "77": "IZQ",
           "43": "ERC", "42": "JUNTS", "133": "BILDU", "70": "PNV", "109": "BNG", "28": "CC", "3": "SALF",
           "5": "PACMA", "21": "EXISTE"}


def fam_from_siglas(s, year):
    n = norm(s)
    t = " " + re.sub(r"[^A-Z0-9+]", " ", n) + " "
    if "PSOE" in n or n.startswith("PSC") or "PSDEG" in n or "PSIB" in n or "PSE-EE" in n:
        return "PSOE"
    if n.startswith("VOX"):
        return "VOX"
    if re.match(r"^(PP|P\.P\.)\b", n) or " PP " in t or "U.P.N" in n or n.startswith("UPN") or "NA+" in n or n == "NAVARRA SUMA":
        return "PP"
    if year == 2019 and (n.startswith("CS") or n.startswith("C'S") or n.startswith("C,S") or "CIUDADANOS" in n):
        return "PP"  # Cs desaparecido: su geografía se aproxima a la del PP
    if ("SUMAR" in n or "PODEM" in n or "UNIDAS PODEMOS" in n or n.startswith("UP") and "UPL" not in n and "UPYD" not in n
            or n.startswith("IU") or "ECP" in n or "EN COMU" in n or "COMUNS" in n or "MAS PAIS" in n or "MES COMPROMIS" in n
            or "COMPROMIS" in n or "ELKARREKIN" in n or "EQUO" in n or n.startswith("NC") or "FRENTE AMPLIO" in n
            or "FRONT AMPLI" in n or n == "FA" or "MAS MADRID" in n or "CHA" == n or n.startswith("ARAMES")):
        return "IZQ"
    if n.startswith("ERC") or "ESQUERRA" in n:
        return "ERC"
    if "JXCAT" in n or "JUNTS" in n:
        return "JUNTS"
    if "PNV" in n:
        return "PNV"
    if "BILDU" in n:
        return "BILDU"
    if n.startswith("B.N.G") or n.startswith("BNG"):
        return "BNG"
    if n.startswith("CCA") or n.startswith("CC-") or "COALICION CANARIA" in n:
        return "CC"
    if "PACMA" in n:
        return "PACMA"
    if "EXISTE" in n:
        return "EXISTE"
    if n.startswith("SALF") or "SE ACABO LA FIESTA" in n:
        return "SALF"
    return None
