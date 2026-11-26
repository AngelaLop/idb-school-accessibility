"""Una fila por institución y regla de edificios (id_edificio).

Sale de digital_learning_calculator/scripts/bases_limpias.py (sid, norm, palabras, limpio, texto, a_institucion,
pegar, Conjuntos, par, regla_d3, edificios, validar). La lógica es la misma; solo cambia que el uso del código de
edificio del ministerio ya no depende de una lista de países sino de que la base lo traiga.

Edificio (columna id_edificio), en este orden:
  1. sin coordenada: un edificio por institución;
  2. código de edificio del ministerio, si la base lo trae (Perú CODLOCAL, Rep. Dominicana planta física,
     Paraguay establecimiento);
  3. si no, regla D3 entre instituciones del mismo punto (coordenada a 6 decimales):
       dirección parecida (palabras en común >= 0,8) -> mismo edificio;
       dirección claramente distinta (< 0,5) -> edificios distintos;
       si no, se juntan salvo que repitan un nivel en el mismo turno (y no tengan nombre parecido, >= 0,8);
  4. regla de centroide: si el punto es un centroide de geocodificación, solo se juntan instituciones con dirección
     parecida. Un punto es centroide si CIMA marca la coordenada como cluster_centroid o geocoded_centroid, o si tiene
     5 o más instituciones y al menos dos direcciones claramente distintas.
La regla 3 y 4 se corre también cuando hay código del ministerio, sin mirar el código, para validarla (validar).
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from itertools import combinations

import numpy as np
import pandas as pd

NIV = ["nivel_inicial", "nivel_primaria", "nivel_secbaja", "nivel_secalta"]
K12 = NIV[1:]
TUR = ["turno_manana", "turno_tarde", "turno_otros"]
MAT = ["matricula_inicial", "matricula_primaria", "matricula_secbaja", "matricula_secalta", "matricula_total",
       "docentes_total"]
CENTROIDE_CIMA = {"cluster_centroid", "geocoded_centroid"}
N_CENTROIDE = 5
DIR_PAR, DIR_DISTINTA, NOMBRE_PAR = 0.8, 0.5, 0.8
GENERICAS = set("""S N SN NO NRO NUM NUMERO CALLE CL CLL AV AVE AVDA AVENIDA CARRERA CRA KR CR ZONA ALDEA CASERIO COMUNIDAD
RUTA KM PROV PROVINCIAL NAC NACIONAL PCIAL BARRIO SECTOR PARAJE RURAL URBANA CAMINO VECINAL LOTE MANZANA MZ CASA
DE LA EL LOS LAS DEL Y A EN AL PJE PASAJE COLONIA CANTON ESQ ESQUINA FRENTE CENTRO POBLADO CP JR JIRON VDA VEREDA
NAN NONE""".split())


# ---------------------------------------------------------------- utilidades
def sid(s, iso=""):
    """Llave de cruce: texto sin espacios, sin '.0', sin ceros a la izquierda (Perú: sin el anexo)."""
    s = s.astype("string").str.strip().str.removesuffix(".0")
    if iso == "PER":
        s = s.str.replace(r"-\d+$", "", regex=True)
    return s.str.lstrip("0").replace("", "0")


def norm(x):
    if not isinstance(x, str):
        return ""
    return unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().upper()


def palabras(x):
    return frozenset(t for t in re.sub(r"[^A-Z0-9]", " ", norm(x)).split() if t not in GENERICAS)


def limpio(x):
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", norm(x))).strip()


def texto(s):
    s = s.astype("string").str.strip()
    return s.mask(s.isin(["", "nan", "None", "NaN"]))


def pt(y):
    """Punto de cada fila: latitud y longitud a 6 decimales; vacío si no tiene coordenada."""
    return (y.latitud.round(6).astype(str) + "," + y.longitud.round(6).astype(str)).where(y.latitud.notna())


# ---------------------------------------------------------------- una fila por institución
def a_institucion(x, iso):
    """Una fila por institución y punto. Filas repetidas (Perú: una por tipo de internet) se juntan: niveles con 'o',
    matrícula sumada sobre las filas distintas. Si un id_centro aparece en puntos distintos, cada punto queda como
    fila propia con sufijo (Paraguay). id_centro vacío recibe un código propio."""
    x = x.copy()
    for k in NIV:
        x[k] = pd.to_numeric(x[k], errors="coerce").fillna(0).gt(0) if k in x else False
    for k in MAT:
        if k in x:
            x[k] = pd.to_numeric(x[k], errors="coerce")
    x["latitud"] = pd.to_numeric(x.get("latitud"), errors="coerce")
    x["longitud"] = pd.to_numeric(x.get("longitud"), errors="coerce")
    sin_id = x.id_centro.isna() | texto(x.id_centro).isna()
    x.loc[sin_id, "id_centro"] = [f"{iso}_SINID_{i:05d}" for i in x.loc[sin_id, "fila_base"]]
    x["sid"] = sid(x.id_centro, iso)
    # Coordenada de la institución: la primera que tenga; las filas sin coordenada se pegan a la de su id
    x["pt"] = pt(x)
    n_pt = x.groupby("sid").pt.transform("nunique")
    x["pt"] = x.pt.where(x.pt.notna() | (n_pt != 1), x.groupby("sid").pt.transform("first"))
    x["llave"] = x.sid + "|" + x.pt.fillna("sin_coord")
    mat = [k for k in MAT if k in x]
    otras = [c for c in x.columns if c not in {"llave", "fila_base", *NIV, *mat}]
    distintas = x.drop_duplicates(["llave", *NIV, *mat])
    agg = {**{k: "max" for k in NIV}, **{k: "sum" for k in mat}}
    g = distintas.groupby("llave", sort=False).agg(agg)
    for k in mat:
        g[k] = g[k].where(distintas.groupby("llave", sort=False)[k].count() > 0)
    primero = x.groupby("llave", sort=False)[otras + ["fila_base"]].first()
    if "internet_tipo" in x:
        primero["internet_tipo"] = x.groupby("llave", sort=False).internet_tipo.agg(
            lambda s: "; ".join(sorted(set(s.dropna()))) or None)
    y = primero.join(g).reset_index()
    y["n_filas_base"] = x.groupby("llave", sort=False).size().values
    rep = y.groupby("sid").llave.transform("size") > 1
    y["id_fila"] = y.id_centro.where(~rep, y.id_centro + "#" + (y.groupby("sid").cumcount() + 1).astype(str))
    return y.drop(columns="llave")


def pegar(y, extra, cols):
    """Pega columnas por sid sin pisar lo que la base ya trae."""
    extra = extra.dropna(subset=["sid"]).drop_duplicates("sid")
    cols = [c for c in cols if c in extra]
    y = y.merge(extra[["sid", *cols]].rename(columns={c: c + "__n" for c in cols}), on="sid", how="left")
    for c in cols:
        # igual que en bases_limpias.py (con pandas 3, el tipo "str" no pasa por texto())
        es_texto = y[c + "__n"].dtype == object or str(y[c + "__n"].dtype) == "string"
        nuevo = texto(y.pop(c + "__n")) if es_texto else y.pop(c + "__n")
        y[c] = y[c].where(y[c].notna(), nuevo) if c in y else nuevo
    return y


# ---------------------------------------------------------------- edificios
class Conjuntos:
    def __init__(self, ids):
        self.p = {i: i for i in ids}

    def raiz(self, z):
        while self.p[z] != z:
            self.p[z] = self.p[self.p[z]]
            z = self.p[z]
        return z

    def unir(self, a, b):
        self.p[self.raiz(a)] = self.raiz(b)


def par(u, v):
    con_t = u["tur"] is not None and v["tur"] is not None
    choque = bool(u["niv"] & v["niv"]) and (not con_t or bool(u["tur"] & v["tur"]))
    nom = bool(u["nom"]) and bool(v["nom"]) and SequenceMatcher(None, u["nom"], v["nom"]).ratio() >= NOMBRE_PAR
    hay = bool(u["pal"]) and bool(v["pal"])
    cont = len(u["pal"] & v["pal"]) / min(len(u["pal"]), len(v["pal"])) if hay else None
    return {"dir_par": hay and cont >= DIR_PAR, "dir_distinta": hay and cont < DIR_DISTINTA, "r4": (not choque) or nom}


def regla_d3(y):
    """Devuelve (grupo por fila, punto_centroide por fila) con D3 + regla de centroide, sin usar códigos."""
    y = y.reset_index(drop=True)
    y["_k"] = y.index
    y["niv"] = [frozenset(q for q, v in zip("IPBA", r) if v) for r in y[NIV].itertuples(index=False)]
    tur = y[TUR].fillna(False).astype(bool)
    hay_t = tur.any(axis=1)
    y["tur"] = [frozenset(q for q, v in zip("MTO", r) if v) if h else None
                for r, h in zip(tur.itertuples(index=False), hay_t)]
    y["pal"] = y.direccion.map(palabras)
    y["nom"] = y.nombre.map(limpio)
    cj = Conjuntos(y._k.tolist())
    centroide = pd.Series(False, index=y.index)
    con_pt = y[y.pt.notna()]
    n_pt = con_pt.groupby("pt")._k.transform("size")
    for _, g in con_pt[n_pt > 1].groupby("pt"):
        recs = g[["_k", "niv", "tur", "nom", "pal"]].to_dict("records")
        pares = [(u["_k"], v["_k"], par(u, v)) for u, v in combinations(recs, 2)]
        es_c = g.coordinate_quality.isin(CENTROIDE_CIMA).any() or (
            len(g) >= N_CENTROIDE and any(p["dir_distinta"] for _, _, p in pares))
        centroide[g.index] = es_c
        for a, b, p in pares:
            if p["dir_par"] or (not es_c and p["r4"] and not p["dir_distinta"]):
                cj.unir(a, b)
    grupo = pd.Series([cj.raiz(k) for k in y._k], index=y.index)
    return grupo, centroide


def edificios(y, iso, usa_codigo):
    """id_edificio, id_edificio_d3, regla_edificio, n_punto y punto_centroide.

    usa_codigo: True si la base trae código de edificio del ministerio (en bases_limpias.py, CON_CODIGO)."""
    y = y.reset_index(drop=True)
    # Un punto geocodificado en el centro del municipio no dice dónde está la escuela: no se junta con otras ni cuenta
    # para la regla de centroide; es un edificio por institución, como sin coordenada.
    solo_centro = (y.origen_coordenada.astype("string").eq("geocodificada_centroide").fillna(False)
                   if "origen_coordenada" in y else pd.Series(False, index=y.index))
    grupo, centroide = regla_d3(y.assign(pt=y.pt.where(~solo_centro)))
    y["punto_centroide"] = centroide.values
    y["n_punto"] = y.groupby("pt").id_fila.transform("size").where(y.pt.notna(), 1).astype(int)
    d3 = iso + "_D3_" + grupo.astype(str)
    y["id_edificio_d3"] = d3.where(y.pt.notna() & ~solo_centro, iso + "_SC_" + y.id_fila)
    if usa_codigo:
        tiene = y.codigo_edificio_min.notna() & y.pt.notna()
        y["id_edificio"] = (iso + "_MIN_" + y.codigo_edificio_min.astype("string")).where(tiene, y.id_edificio_d3)
        y["regla_edificio"] = np.where(tiene, "codigo_ministerio", np.where(y.pt.notna(), "D3", "sin_coordenada"))
    else:
        y["id_edificio"] = y.id_edificio_d3
        y["regla_edificio"] = np.where(y.pt.isna(), "sin_coordenada", np.where(
            solo_centro, "centro_del_municipio", np.where(y.punto_centroide, "D3_centroide", "D3")))
    return y


def validar(y, iso):
    """D3 + centroide contra el código del ministerio, en las instituciones con código y coordenada."""
    v = y[y.codigo_edificio_min.notna() & y.pt.notna()]
    if v.empty:
        return None
    mal_j = mal_s = bien = 0
    for _, g in v[v.n_punto > 1].groupby("pt"):
        for (_, a), (_, b) in combinations(g[["id_edificio_d3", "codigo_edificio_min"]].iterrows(), 2):
            r, c = a.id_edificio_d3 == b.id_edificio_d3, a.codigo_edificio_min == b.codigo_edificio_min
            mal_j += r and not c
            mal_s += c and not r
            bien += r == c
    n_cod, n_d3 = v.codigo_edificio_min.nunique(), v.id_edificio_d3.nunique()
    cod_varios_pts = int((v.groupby("codigo_edificio_min").pt.nunique() > 1).sum())
    n_cod_pt = v.groupby("pt").codigo_edificio_min.nunique().sum()
    return {"iso": iso, "instituciones": len(v), "edificios_codigo": n_cod, "edificios_codigo_por_punto": int(n_cod_pt),
            "edificios_regla": n_d3, "dif_pct_vs_codigo_por_punto": round(100 * (n_d3 / n_cod_pt - 1), 2),
            "pares_bien": int(bien), "pares_mal_juntados": int(mal_j), "pares_mal_separados": int(mal_s),
            "codigos_en_varios_puntos": cod_varios_pts}
