"""Revisión de coordenadas tipo CIMA sobre la base nueva, sin correr los pasos 01 a 04.

Sale de digital_learning_calculator/scripts/revision_coord_2025.py (revisar, estado_adm, Nombres, cruzar, km,
dist_a_declarado, resumen) y de scripts/bases_2025.py (calidad). Usa qc_core de este mismo repositorio.

Chequeos (los de pipeline/02_qc_coordinates.py y qc_core.py, docs/coordinate_quality_spec.md):
  1. Punto contra departamento y municipio declarados (límites del BID, data/bounderys/LAC level 1 y level 2), por
     nombre con qc_core.admin_match o por código si el país está en NIVELES con "codigo" (Colombia, Chile).
  2. Punto contra la dirección geocodificada (paso 05c): con precisión de calle, 10 km o más es "la dirección no
     coincide".
Categorías de revision_coordenada, de la peor a la mejor (la primera que aplica):
  sin_coordenada, fuera_del_pais, fuera_de_los_limites, adm_no_coincide, centroide, direccion_no_coincide,
  geocodificada_calle, geocodificada_centroide, borde, validada, sin_validar.
Coordenada buena revisada = validada, borde, geocodificada_calle, geocodificada_centroide o sin_validar, igual que
la política de inclusión de CIMA (spec, sección 2).

Un país nuevo necesita una entrada en NIVELES (qué columna declarada se compara con cada nivel del BID y cuál decide).
Sin entrada, la revisión usa adm1_decl y adm2_decl contra los niveles 1 y 2 y decide el que diga
COUNTRY_SCOPE[iso]["final_match_level"].
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

import numpy as np
import pandas as pd

from pipeline import qc_core
from pipeline._paths import DATA_ROOT
from pipeline.constants import COUNTRY_BBOX, COUNTRY_SCOPE

LIMITES = DATA_ROOT / "bounderys" / "LAC"

# Columna declarada que se compara con cada nivel del BID; None = no se compara. "final": nivel que decide.
# "codigo": formato del código oficial contra ADM1_PCODE y ADM2_PCODE (columnas adm1_cod y adm2_cod de la entrada).
NIVELES = {
    "ARG": {1: "adm1_decl", 2: "adm2_decl", "final": 2},
    "BLZ": {1: "adm1_decl", 2: None, "final": 1},
    # Chile: región (CL01 a CL16) y provincia (CL011, CL151...), como CHL_script.qmd de CIMA (cod_pro_rbd)
    "CHL": {1: "adm1_decl", 2: "adm2_decl", "final": 2, "codigo": ("CL{:02d}", "CL{:03d}")},
    "COL": {1: "adm1_decl", 2: "adm2_decl", "final": 2, "codigo": ("CO{:02d}", "CO{:05d}")},
    "CRI": {1: "adm1_decl", 2: "adm2_decl", "final": 2},
    "DOM": {1: None, 2: "adm2_decl", "final": 2},
    "ECU": {1: "adm1_decl", 2: "adm2_decl", "final": 2},
    "PAN": {1: None, 2: "adm2_decl", "final": 2},
    "PER": {1: "adm1_decl", 2: "adm2_decl", "final": 2},
    "SLV": {1: "adm1_decl", 2: "adm2_decl", "final": 2},
    "URY": {1: "adm1_decl", 2: None, "final": 1},
}
# Panamá: la región escolar (adm1_decl) no es la provincia, pero cae en una o pocas provincias del BID.
REGION_PAN = {"bocas del toro": ["PA01"], "cocle": ["PA03"], "colon": ["PA04"], "chiriqui": ["PA02"],
              "darien": ["PA05", "PA06"], "herrera": ["PA07"], "los santos": ["PA09"], "panama centro": ["PA12"],
              "panama este": ["PA12"], "panama norte": ["PA12"], "san miguelito": ["PA12"], "panama oeste": ["PA11"],
              "veraguas": ["PA13"], "comarca gunayala": ["PA08"], "comarca ngabe bugle kadri": ["PA10", "PA02", "PA13"],
              "comarca ngabe bugle nedrini": ["PA10", "PA02", "PA13"],
              "comarca ngabe bugle no kribo": ["PA10", "PA01", "PA13"],
              "comarca embera wounaan": ["PA06", "PA05"]}
BUENAS = ["validada", "borde", "geocodificada_calle", "geocodificada_centroide", "sin_validar"]
CATEGORIAS = ["sin_coordenada", "fuera_del_pais", "fuera_de_los_limites", "adm_no_coincide", "centroide",
              "direccion_no_coincide", "geocodificada_calle", "geocodificada_centroide", "borde", "validada",
              "sin_validar"]
DIST_DIRECCION_KM, DIST_BORDE_KM = 10.0, 5.0
NO_COMPARABLE = {"zona no delimitada"}  # Ecuador: zonas en disputa entre provincias en los límites del BID
ALIAS_EXTRA = {("PAN", 2): {"comarca gunayala": "kuna yala"}}
BUENA_CIMA = "cima_incluye"
_poligonos = {}


def niveles(iso):
    if iso in NIVELES:
        return NIVELES[iso]
    fin = str(COUNTRY_SCOPE.get(iso, {}).get("final_match_level", "adm2"))
    return {1: "adm1_decl", 2: "adm2_decl", "final": 1 if fin == "adm1" else 2}


def bbox(iso):
    return COUNTRY_BBOX[iso]


def poligonos(nivel):
    """Límites del BID de un nivel (lac-level-<n>.shp, latin-1, leído como lo lee CIMA)."""
    if nivel not in _poligonos:
        import geopandas as gpd
        import shapefile
        from shapely.geometry import shape
        sf = shapefile.Reader(str(LIMITES / f"level {nivel}" / f"lac-level-{nivel}.shp"), encoding="latin-1")
        campos = [f[0] for f in sf.fields[1:]]
        recs = [dict(zip(campos, r)) for r in sf.iterRecords()]
        geoms = [shape(sf.shape(i).__geo_interface__) for i in range(len(recs))]
        _poligonos[nivel] = gpd.GeoDataFrame(recs, geometry=geoms, crs="EPSG:4326")
    return _poligonos[nivel]


def km(lat1, lon1, lat2, lon2):
    """Distancia sobre la esfera, en km (vectorial)."""
    la1, lo1, la2, lo2 = (np.radians(pd.to_numeric(v, errors="coerce").astype(float)) for v in (lat1, lon1, lat2, lon2))
    a = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(a))


def cruzar(y, iso, nivel):
    """Nombre y código del polígono del BID donde cae cada punto (nivel 1 o 2)."""
    import geopandas as gpd
    p = poligonos(nivel)
    p = p[p.ADM0_PCODE.eq(iso)][[f"ADM{nivel}_EN", f"ADM{nivel}_PCODE", "geometry"]]
    ok = y.latitud.notna() & y.longitud.notna()
    pts = gpd.GeoDataFrame({"_i": y.index[ok]}, geometry=gpd.points_from_xy(y.longitud[ok], y.latitud[ok]),
                           crs="EPSG:4326")
    j = gpd.sjoin(pts, p, how="left", predicate="within").drop_duplicates("_i").set_index("_i")
    return (j[f"ADM{nivel}_EN"].reindex(y.index), j[f"ADM{nivel}_PCODE"].reindex(y.index))


def _norm(x):
    """Nombre comparable: el de CIMA (qc_core.normalize_name) con la ñ que el shapefile del BID trae como ð."""
    return qc_core.normalize_name(str(x).replace("ð", "ñ").replace("Ð", "Ñ")) if pd.notna(x) else ""


def _compacto(n):
    return re.sub(r"[^a-z0-9]", "", n)


class Nombres:
    """Resuelve un nombre declarado a un polígono del BID del país y nivel: alias de CIMA, igual, uno contiene al otro
    o, si no, el más parecido sin puntuación ni espacios con similitud 0,85 o más. None si no está en los límites."""

    def __init__(self, iso, nivel, prefijo=""):
        p = poligonos(nivel)
        p = p[p.ADM0_PCODE.eq(iso) & p[f"ADM{nivel}_PCODE"].astype(str).str.startswith(prefijo)]
        self.alias = {**(qc_core.ADM2_ALIASES if nivel == 2 else qc_core.ADM1_ALIASES).get(iso, {}),
                      **ALIAS_EXTRA.get((iso, nivel), {})}
        self.geo = {}
        for n, g in zip(p[f"ADM{nivel}_EN"].map(_norm), p.geometry):
            self.geo.setdefault(n, g)
        self.cache = {}

    def resolver(self, nombre):
        n = _norm(nombre)
        if n in self.cache:
            return self.cache[n]
        r = None
        if n and n not in NO_COMPARABLE and self.geo:
            a = self.alias.get(n, n)
            if a in self.geo:
                r = a
            elif n in self.geo:
                r = n
            else:
                cont = [k for k in self.geo if n in k or k in n]
                if len(cont) == 1:
                    r = cont[0]
                else:
                    c = _compacto(n)
                    mejor = max(self.geo, key=lambda k: SequenceMatcher(None, c, _compacto(k)).ratio())
                    if SequenceMatcher(None, c, _compacto(mejor)).ratio() >= 0.85:
                        r = mejor
        self.cache[n] = r
        return r


def dist_a_declarado(y, nombres, col):
    """Distancia (km) del punto al límite del polígono declarado (para la marca de borde)."""
    from shapely.geometry import Point
    from shapely.ops import nearest_points
    out = pd.Series(np.nan, index=y.index)
    for i, r in y.iterrows():
        k = nombres.resolver(r[col])
        if k is None or pd.isna(r.latitud):
            continue
        q = nearest_points(nombres.geo[k].boundary, Point(r.longitud, r.latitud))[0]
        out[i] = float(km(pd.Series([r.latitud]), pd.Series([r.longitud]), pd.Series([q.y]), pd.Series([q.x]))[0])
    return out


def _fmt_codigo(s, fmt):
    v = pd.to_numeric(s, errors="coerce")
    return pd.Series([fmt.format(int(x)) if pd.notna(x) else "" for x in v], index=s.index)


def estado_adm(y, iso, nivel):
    """Por fila y nivel: MATCH, MISMATCH, NO_RAW_ADM, NO_DECL_POLYGON, NO_POLYGON o NOT_RUN."""
    cfg = niveles(iso)
    col = cfg.get(nivel)
    vacio = pd.Series(pd.NA, index=y.index, dtype="string")
    if col is None or col not in y:
        return pd.Series("NOT_RUN", index=y.index), vacio, None
    nombre, codigo = cruzar(y, iso, nivel)
    nombres = Nombres(iso, nivel)
    por_prov = nivel == 2 and iso != "DOM"
    prov = cruzar(y, iso, 1)[1].fillna("") if por_prov else pd.Series("", index=y.index)
    if iso == "PAN" and nivel == 2:
        prov = y.adm1_decl.map(lambda v: tuple(REGION_PAN.get(_norm(v), [""])) if pd.notna(v) else ("",))
    en_prov = {}
    if "codigo" in cfg and f"adm{nivel}_cod" in y and y[f"adm{nivel}_cod"].notna().any():
        raw = _fmt_codigo(y[f"adm{nivel}_cod"], cfg["codigo"][nivel - 1])
        st = np.where(raw.eq(""), "NO_RAW_ADM", np.where(codigo.isna(), "NO_POLYGON",
                                                         np.where(raw.eq(codigo.fillna("")), "MATCH", "MISMATCH")))
    else:
        st = []
        for d, p, pv in zip(y[col], nombre, prov):
            if pd.isna(d) or not _norm(d):
                st.append("NO_RAW_ADM")
            elif pd.isna(p):
                st.append("NO_POLYGON")
            elif _norm(p) in NO_COMPARABLE:
                st.append("NO_DECL_POLYGON")
            elif qc_core.admin_match(_norm(d), _norm(p), iso, level=nivel) == "MATCH" or \
                    SequenceMatcher(None, _compacto(_norm(d)), _compacto(_norm(p))).ratio() >= 0.85:
                st.append("MATCH")
            else:
                k = None
                for pp in (pv if isinstance(pv, tuple) else (pv,)):
                    k = en_prov.setdefault(pp, Nombres(iso, nivel, pp)).resolver(d)
                    if k is not None:
                        break
                st.append("NO_DECL_POLYGON" if k is None else "MATCH" if k == _norm(p) else "MISMATCH")
    st = pd.Series(st, index=y.index).where(y.latitud.notna(), "NOT_RUN")
    return st, nombre.astype("string"), nombres


def calidad(y, iso, dist_km=0.1):
    """Coordenada de cada institución frente a CIMA (bases_2025.calidad):
      sin_coordenada; fuera_del_pais (fuera del recuadro del país);
      cima_incluye / cima_en_revision: mismo punto que CIMA (a menos de 100 m) o coordenada tomada de CIMA, con
        include_in_spatial_indicators True / no True;
      nueva_centroide: punto nuevo o movido que la regla de centroide marca;
      nueva_sin_revisar: punto nuevo o movido que pasa los dos chequeos anteriores.
    Devuelve (calidad, mismo punto que CIMA)."""
    lat, lon = y.latitud.astype(float), y.longitud.astype(float)
    lat_c, lon_c = pd.to_numeric(y.lat_cima, errors="coerce"), pd.to_numeric(y.lon_cima, errors="coerce")
    d = np.hypot((lat - lat_c) * 111.32, (lon - lon_c) * 111.32 * np.cos(np.radians(lat)))
    mismo = (d <= dist_km) | y.origen_coordenada.eq("cima_mayo")
    a, b, c, e = bbox(iso)
    fuera = lat.notna() & ~(lat.between(a, b) & lon.between(c, e))
    inc = y.include_in_spatial_indicators.astype("string").str.lower().isin(["true", "1", "1.0"])
    q = np.select([lat.isna() | lon.isna(), fuera, mismo & inc, mismo, y.punto_centroide.fillna(False).astype(bool)],
                  ["sin_coordenada", "fuera_del_pais", BUENA_CIMA, "cima_en_revision", "nueva_centroide"],
                  "nueva_sin_revisar")
    return pd.Series(q, index=y.index), mismo.fillna(False)


def revisar(y, iso, geocod=None):
    """Columnas de la revisión por institución.

    y: latitud, longitud, origen_coordenada, adm1_decl, adm2_decl (adm1_cod, adm2_cod si el país compara por código),
       punto_centroide, coordinate_quality (la de CIMA, solo si el punto es el mismo), calidad_coordenada.
    geocod: salida del paso 05c por id_centro (lat_geo, lon_geo, precision_geo) o None.
    """
    y = y.copy()
    cfg = niveles(iso)
    r = pd.DataFrame(index=y.index)
    nombres = {}
    for n in (1, 2):
        r[f"adm{n}_estado"], r[f"adm{n}_poligono"], nombres[n] = estado_adm(y, iso, n)
    nf = cfg["final"]
    fin = r[f"adm{nf}_estado"]
    no_coincide = fin.eq("MISMATCH") | r.adm1_estado.eq("MISMATCH")
    coincide = (fin.eq("MATCH") | (fin.eq("NO_DECL_POLYGON") & r.adm1_estado.eq("MATCH"))) & ~no_coincide
    r["dist_poligono_declarado_km"] = np.nan
    for n in (nf, 1):
        m = no_coincide & r[f"adm{n}_estado"].eq("MISMATCH") & r.dist_poligono_declarado_km.isna()
        if m.any() and nombres[n] is not None:
            r.loc[m, "dist_poligono_declarado_km"] = dist_a_declarado(y[m], nombres[n], cfg[n])

    r["lat_geo"] = r["lon_geo"] = np.nan
    r["precision_geo"] = pd.Series(pd.NA, index=y.index, dtype="string")
    if geocod is not None and len(geocod):
        g = geocod.drop_duplicates("id_centro").set_index("id_centro")
        idx = y.id_centro.astype("string")
        r["lat_geo"] = idx.map(g.lat_geo).astype(float).values
        r["lon_geo"] = idx.map(g.lon_geo).astype(float).values
        r["precision_geo"] = idx.map(g.precision_geo).astype("string").values
    r["dist_direccion_km"] = km(y.latitud, y.longitud, r.lat_geo, r.lon_geo)
    calle = r.precision_geo.eq("street").fillna(False)
    geocodificada = y.origen_coordenada.astype("string").str.startswith("geocodificada").fillna(False)
    dir_no = (calle & r.dist_direccion_km.ge(DIST_DIRECCION_KM) & ~geocodificada) | \
        y.coordinate_quality.astype("string").eq("geocoder_disagrees").fillna(False)
    dir_si = calle & r.dist_direccion_km.lt(DIST_DIRECCION_KM) & ~geocodificada
    r["revision_direccion"] = np.select(
        [y.latitud.isna(), geocodificada, dir_no, dir_si, r.precision_geo.isin(["centroid", "uncertain"]).fillna(False),
         r.precision_geo.eq("no_encontrada").fillna(False),
         y.direccion.astype("string").str.strip().replace("", pd.NA).isna()],
        ["sin_coordenada", "punto_de_la_direccion", "no_coincide", "coincide", "geocodificacion_imprecisa",
         "no_encontrada", "sin_direccion"],
        "no_revisada")
    borde = no_coincide & r.dist_poligono_declarado_km.lt(DIST_BORDE_KM) & calle & r.dist_direccion_km.lt(DIST_BORDE_KM)

    sin = y.latitud.isna() | y.longitud.isna()
    comparados = [n for n in (1, 2) if cfg.get(n)]
    en_poligono = np.logical_or.reduce([r[f"adm{n}_poligono"].notna() for n in comparados])
    fuera = y.calidad_coordenada.astype("string").eq("fuera_del_pais").fillna(False) & ~en_poligono
    centroide = y.punto_centroide.fillna(False).astype(bool) | \
        y.coordinate_quality.astype("string").isin(["cluster_centroid"]).fillna(False)
    origen = y.origen_coordenada.astype("string")
    sin_poligono = y.latitud.notna() & ~en_poligono
    r["revision_coordenada"] = np.select(
        [sin, fuera, sin_poligono, no_coincide & ~borde, centroide, dir_no,
         origen.eq("geocodificada_calle").fillna(False), origen.eq("geocodificada_centroide").fillna(False), borde,
         coincide],
        CATEGORIAS[:-1], "sin_validar")
    r["coordenada_buena_revisada"] = r.revision_coordenada.isin(BUENAS)
    return r


def resumen(r):
    q = r.revision_coordenada.value_counts()
    d = r.revision_direccion.value_counts()
    return {"rev_buena": int(r.coordenada_buena_revisada.sum()),
            "rev_no_buena": int((~r.coordenada_buena_revisada).sum()),
            **{f"rev_{k}": int(q.get(k, 0)) for k in CATEGORIAS},
            **{f"rev_dir_{k}": int(d.get(k, 0)) for k in ["coincide", "no_coincide", "geocodificacion_imprecisa",
                                                        "no_encontrada", "sin_direccion", "no_revisada",
                                                        "punto_de_la_direccion", "sin_coordenada"]},
            **{f"rev_adm{n}_{k.lower()}": int(r[f"adm{n}_estado"].eq(k).sum()) for n in (1, 2)
               for k in ["MATCH", "MISMATCH", "NO_RAW_ADM", "NO_DECL_POLYGON", "NO_POLYGON", "NOT_RUN"]}}
