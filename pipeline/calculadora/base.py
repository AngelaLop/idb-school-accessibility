"""Base revisada de un país: universo K-12, coordenada revisada e id_edificio (paso 05b).

Sale de digital_learning_calculator/scripts/bases_limpias.py (caracteristicas, procesar, internet_previo,
coord_archivo_cima, coord_geocodificada, resumen_2025). Cambios: la base se lee del formato de entrada
(formato.leer_entrada) en vez de un lector por país; las rutas salen de pipeline/_paths.py; los países con
código de edificio son los que lo traen en la base; el internet del corte anterior se pide con una opción.

Características que se pegan por id_centro cuando la base no las trae (sin pisar lo que trae):
  1. data/schools/AR/<ISO>/processed/<ISO>_total.csv: turnos;
  2. <ISO>_schools_with_context.csv y <ISO>_total_cima.csv (CIMA): sector, adm1/adm2, calidad de la coordenada,
     area_class, cell_id, coordenada de CIMA, nombre;
  3. con --previo, la base revisada del corte anterior (<salida>/<previo>/<ISO>.parquet), para lo que siga vacío.
Coordenada: la de la base; si no trae, la de CIMA (origen cima_mayo); si no, la del archivo de coordenadas de CIMA
(Colombia y Argentina, si pasa la revisión); si no, la geocodificada (paso 05c) con precisión de calle o centroide.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.calculadora import revision as rc
from pipeline.calculadora.edificios import (CENTROIDE_CIMA, K12, N_CENTROIDE, TUR, a_institucion,
                                            edificios, pegar, pt, sid, texto, validar)

# CIMA identifica a Paraguay por establecimiento (edificio), no por institución
CIMA_POR_EDIFICIO = {"PRY"}
# Columnas que se completan con el corte anterior si quedan vacías
ATRIBUTOS = ["nombre", "direccion", "codigo_edificio_min", "sector", "adm1_pcode", "adm2_pcode", "area_class",
             "coordinate_quality", *TUR]
NIV = ["nivel_inicial", "nivel_primaria", "nivel_secbaja", "nivel_secalta"]

# Salida: las 61 columnas de digital_learning_calculator/data/clean/2025/<ISO>.parquet, en el mismo orden
COLS = ["pais_iso", "corte", "id_centro", "id_fila", "id_edificio", "regla_edificio", "id_edificio_d3",
        "codigo_edificio_min", "id_edificio_base", "latitud", "longitud", "origen_coordenada", "n_punto",
        "punto_centroide", "coordinate_quality", "coordinate_source", "include_in_spatial_indicators",
        "calidad_coordenada", "nombre", "direccion", "sector", "adm1_pcode", "adm2_pcode", "area", "area_class",
        "cell_id", *NIV, *TUR, "matricula_inicial", "matricula_primaria", "matricula_secbaja", "matricula_secalta",
        "matricula_total", "docentes_total", "internet", "internet_tipo", "electricidad", "electricidad_tipo",
        "n_filas_base", "fila_base",
        "adm1_decl", "adm2_decl", "matricula_basica", "internet_origen", "adm1_estado", "adm2_estado",
        "adm1_poligono", "adm2_poligono", "dist_poligono_declarado_km", "lat_geo", "lon_geo", "precision_geo",
        "dist_direccion_km", "revision_direccion", "revision_coordenada", "coordenada_buena_revisada"]
NUMERICAS = {"pais_iso", "corte", "matricula_basica", "dist_poligono_declarado_km", "lat_geo", "lon_geo", "dist_direccion_km",
             "coordenada_buena_revisada", "latitud", "longitud", "n_punto", "punto_centroide", *NIV, *TUR,
             "matricula_inicial", "matricula_primaria", "matricula_secbaja", "matricula_secalta", "matricula_total",
             "docentes_total", "n_filas_base", "fila_base"}

# Archivo de coordenadas del georrepositorio de CIMA, con punto para sedes que no pasaron a la base de CIMA
ARCHIVO_COORD_CIMA = {"COL": ("raw/Colombia_CE_coordenadas.csv", "CODIGO_SEDE", "LATITUD", "LONGITUD"),
                      "ARG": ("raw/ARG_coord_EDU.xlsx", "Cueanexo", "Latitud", "Longitud")}


def _leer_csv(f, **kw):
    return pd.read_csv(f, dtype=str, low_memory=False, **kw) if f.exists() else None


def caracteristicas(y, iso, cima_dir: Path, previo: Path | None):
    fuentes = {}
    p = cima_dir / iso / "processed"
    t = _leer_csv(p / f"{iso}_total.csv")
    if t is not None:
        t = t.assign(sid=sid(t.id_centro, iso))
        tc = [k for k in TUR if k in t]
        for k in tc:
            t[k] = pd.to_numeric(t[k], errors="coerce").fillna(0).gt(0)
        fuentes["processed"] = y.sid.isin(t.sid).mean()
        y = pegar(y, t, tc)
    cols_w = ["sector", "adm1_pcode", "adm2_pcode", "area_class", "coordinate_quality", "coordinate_source",
              "cell_id", "lat_cima", "lon_cima", "include_in_spatial_indicators"]
    w = _leer_csv(p / f"{iso}_schools_with_context.csv")
    fuentes["cima_publicas_k12"] = np.nan
    if w is not None:
        w = w.assign(sid=sid(w.id_centro, iso))
        k12_w = w[[c for c in K12 if c in w]].apply(pd.to_numeric, errors="coerce").fillna(0).gt(0).any(axis=1)
        fuentes["cima_publicas_k12"] = int((k12_w & w.sector.str.lower().eq("public")).sum())
        w = w.rename(columns={"latitud": "lat_cima", "longitud": "lon_cima"})
        if iso in CIMA_POR_EDIFICIO:
            llave = sid(y.codigo_edificio_min.fillna("sin"))
            fuentes["cima"] = llave.isin(w.sid).mean()
            tmp = y[["sid"]].assign(_e=llave.values).merge(
                w[["sid", *cols_w]].rename(columns={"sid": "_e"}).drop_duplicates("_e"), on="_e",
                how="left").drop(columns="_e")
            y = pegar(y, tmp.drop_duplicates("sid"), cols_w)
        else:
            fuentes["cima"] = y.sid.isin(w.sid).mean()
            y = pegar(y, w, cols_w)
            q = _leer_csv(p / f"{iso}_total_cima.csv", usecols=lambda c: c in {"id_centro", "nombre_centro", "sector"})
            if q is not None:
                q = q.assign(sid=sid(q.id_centro, iso)).rename(columns={"nombre_centro": "nombre"})
                q["nombre"] = texto(q.nombre)
                y = pegar(y, q, ["nombre", "sector"])
    if previo is not None and previo.exists():
        pp = pd.read_parquet(previo)
        pp["sid"] = sid(pp.id_centro, iso)
        y = pegar(y, pp, ATRIBUTOS)
        fuentes["previo"] = y.sid.isin(pp.sid).mean()
    for c in ATRIBUTOS + ["coordinate_source", "cell_id", "lat_cima", "lon_cima", "include_in_spatial_indicators"]:
        if c not in y:
            y[c] = pd.NA
    # Coordenada: la de la base; si no trae, la de CIMA (marcada en origen_coordenada).
    # Latitud o longitud 0 = sin coordenada, en CIMA y en la base.
    lat_c, lon_c = pd.to_numeric(y.lat_cima, errors="coerce"), pd.to_numeric(y.lon_cima, errors="coerce")
    cero_c = lat_c.eq(0) | lon_c.eq(0)
    lat_c, lon_c = lat_c.mask(cero_c), lon_c.mask(cero_c)
    cero = pd.to_numeric(y.latitud, errors="coerce").eq(0) | pd.to_numeric(y.longitud, errors="coerce").eq(0)
    y.loc[cero, ["latitud", "longitud"]] = np.nan
    usa_cima = y.latitud.isna() & lat_c.notna() & lon_c.notna()
    y["origen_coordenada"] = np.where(y.latitud.notna(), "base", np.where(usa_cima, "cima_mayo", "sin_coordenada"))
    y.loc[usa_cima, "latitud"], y.loc[usa_cima, "longitud"] = lat_c[usa_cima], lon_c[usa_cima]
    y["pt"] = pt(y)
    for k in TUR:
        v = y[k].astype("string").str.strip().str.lower()
        y[k] = v.map({"true": True, "1": True, "1.0": True, "false": False, "0": False, "0.0": False}).astype("boolean")
    return y, fuentes


def internet_previo(y, iso, previo: Path | None, usar_previo: bool):
    """Internet del corte anterior por código para las instituciones que no lo traen (solo con --internet-previo).
    internet_origen: base, corte_anterior o sin_dato."""
    y = y.copy()
    for c in ["internet", "internet_tipo"]:
        if c not in y:
            y[c] = pd.NA
    tiene = y.internet.astype("string").str.strip().replace("", pd.NA).notna()
    y["internet_origen"] = np.where(tiene, "base_2025", "sin_dato")
    if usar_previo and previo is not None and previo.exists():
        pp = pd.read_parquet(previo, columns=["id_centro", "internet", "internet_tipo"])
        pp["sid"] = sid(pp.id_centro, iso)
        pp = pp[pp.internet.astype("string").str.strip().replace("", pd.NA).notna()].drop_duplicates("sid")
        pp = pp.set_index("sid")
        usa = ~tiene & y.sid.isin(pp.index)
        y.loc[usa, "internet"] = y.loc[usa, "sid"].map(pp.internet).astype("string").values
        y.loc[usa, "internet_tipo"] = y.loc[usa, "sid"].map(pp.internet_tipo).astype("string").values
        y.loc[usa, "internet_origen"] = "corte_2024"
    return y


def _leer_archivo_coord(f, cols):
    if f.suffix == ".xlsx":
        crudo = pd.read_excel(f, header=None, nrows=30, dtype=str)
        fila = next(i for i, r in crudo.iterrows() if r.astype(str).str.strip().isin(cols).sum() == len(cols))
        c = pd.read_excel(f, header=fila, dtype=str)
        c.columns = [str(k).strip() for k in c.columns]
        return c[cols]
    return pd.read_csv(f, sep=";", dtype=str, encoding="latin-1", usecols=cols)


def coord_archivo_cima(y, iso, cima_dir: Path, geocod=None):
    """Sin coordenada: el punto del archivo de coordenadas de CIMA si cae en el municipio declarado, la dirección
    geocodificada a nivel de calle no queda a 10 km o más y el punto no lo comparten 5 o más instituciones."""
    if iso not in ARCHIVO_COORD_CIMA:
        return y
    archivo, cid, cla, clo = ARCHIVO_COORD_CIMA[iso]
    f = cima_dir / iso / archivo
    if not f.exists():
        return y
    c = _leer_archivo_coord(f, [cid, cla, clo])

    def num(v):
        return pd.to_numeric(v.astype("string").str.replace(",", ".", regex=False), errors="coerce")
    c = c.assign(sid=sid(c[cid], iso), la=num(c[cla]), lo=num(c[clo]))
    a, b, w, e = rc.bbox(iso)
    c = c[c.la.between(a, b) & c.lo.between(w, e) & c.la.ne(0) & c.lo.ne(0)].drop_duplicates("sid").set_index("sid")
    y = y.copy()
    cand = y.latitud.isna() & y.sid.isin(c.index)
    if not cand.any():
        return y
    t = y[cand].copy()
    t["latitud"], t["longitud"] = t.sid.map(c.la).values, t.sid.map(c.lo).values
    st, _, _ = rc.estado_adm(t, iso, rc.niveles(iso)["final"])
    ok = st.eq("MATCH")
    if geocod is not None and len(geocod):
        g = geocod[geocod.precision_geo.eq("street")].drop_duplicates("id_centro").set_index("id_centro")
        ids = t.id_centro.astype("string")
        d = rc.km(t.latitud, t.longitud, ids.map(g.lat_geo).astype(float).values,
                  ids.map(g.lon_geo).astype(float).values)
        ok &= ~pd.Series(d, index=t.index).ge(rc.DIST_DIRECCION_KM)
    p = t.latitud.round(6).astype(str) + "," + t.longitud.round(6).astype(str)
    ya = y.pt.dropna().value_counts() if "pt" in y else pd.Series(dtype=int)
    n = p.map(ya).fillna(0) + p.map(p.value_counts())
    ok &= n.lt(N_CENTROIDE)
    idx = ok[ok].index
    y.loc[idx, "latitud"], y.loc[idx, "longitud"] = t.loc[idx, "latitud"], t.loc[idx, "longitud"]
    y.loc[idx, "origen_coordenada"] = "cima_archivo"
    print(f"  {iso}: archivo de coordenadas de CIMA, {int(cand.sum())} candidatas, {len(idx)} pasan y se usan")
    y["pt"] = pt(y)
    return y


def coord_geocodificada(y, geocod):
    """Sin coordenada: el punto de la dirección geocodificada (paso 05c) si la precisión es de calle o centroide."""
    if geocod is None or not len(geocod):
        return y
    y = y.copy()
    g = geocod[geocod.precision_geo.isin(["street", "centroid"])].drop_duplicates("id_centro").set_index("id_centro")
    ids = y.id_centro.astype("string")
    usa = y.latitud.isna() & ids.isin(g.index)
    y.loc[usa, "latitud"] = ids[usa].map(g.lat_geo).astype(float).values
    y.loc[usa, "longitud"] = ids[usa].map(g.lon_geo).astype(float).values
    y.loc[usa, "origen_coordenada"] = np.where(ids[usa].map(g.precision_geo).eq("street"), "geocodificada_calle",
                                                "geocodificada_centroide")
    y["pt"] = pt(y)
    return y


def procesar(iso, corte, x, filtros, cima_dir: Path, previo: Path | None, geocod=None, usar_internet_previo=False):
    """x: salida de formato.leer_entrada. Devuelve (tabla de 61 columnas, resumen, validación o None)."""
    usa_codigo = bool(x.codigo_edificio_min.notna().any())
    fuente = texto(x.fuente).dropna()
    con_internet = bool(texto(x.internet).notna().any())
    y = a_institucion(x, iso)
    y["k12"] = y[K12].any(axis=1)
    solo_inicial = int((~y.k12).sum())
    y = y[y.k12].copy()
    y, fuentes = caracteristicas(y, iso, cima_dir, previo)
    y = internet_previo(y, iso, previo, usar_internet_previo)
    y = coord_archivo_cima(y, iso, cima_dir, geocod)
    y = coord_geocodificada(y, geocod)
    # La etiqueta de CIMA vale solo si el punto es el mismo que CIMA revisó; si no, la coordenada queda sin revisar
    y["punto_centroide"] = False
    _, mismo = rc.calidad(y, iso)
    for c in ["coordinate_quality", "include_in_spatial_indicators", "coordinate_source"]:
        y[c] = y[c].where(mismo)
    y = edificios(y, iso, usa_codigo)
    y["calidad_coordenada"], _ = rc.calidad(y, iso)
    r = rc.revisar(y, iso, geocod)
    y = pd.concat([y.drop(columns=[c for c in r if c in y]), r], axis=1)
    y["pais_iso"], y["corte"] = iso, corte
    for c in COLS:
        if c not in y:
            y[c] = pd.NA
    out = y[COLS].copy()
    out["matricula_basica"] = pd.to_numeric(out.matricula_basica, errors="coerce")
    for c in COLS:
        if c not in NUMERICAS:
            out[c] = out[c].astype("string")
    sin_pt = y.pt.isna()
    q = y.calidad_coordenada.value_counts()
    inet = y.internet.astype("string")
    buena = int(q.get(rc.BUENA_CIMA, 0) + q.get("nueva_sin_revisar", 0))
    res = {
        "pais_iso": iso, "corte": corte, "filas_base": len(x), "ids_base": x.id_centro.nunique(),
        "instituciones": len(y) + solo_inicial, "solo_inicial": solo_inicial, "instituciones_k12": len(y),
        "ids_k12": y.id_centro.nunique(), "sin_coordenada": int(sin_pt.sum()),
        "coordenada_de_cima": int(y.origen_coordenada.eq("cima_mayo").sum()),
        "edificios": out.id_edificio.nunique(), "edificios_d3": out.id_edificio_d3.nunique(),
        "edificios_punto": int(y.pt.nunique() + sin_pt.sum()), "edificios_base": int(y.id_edificio_base.nunique()),
        "inst_por_edificio": round(len(y) / out.id_edificio.nunique(), 3) if len(y) else np.nan,
        "en_punto_centroide": int(y.punto_centroide.sum()),
        "centroide_cima": int(y.coordinate_quality.isin(CENTROIDE_CIMA).sum()),
        "con_codigo_min": int(y.codigo_edificio_min.notna().sum()), "con_direccion": int(y.direccion.notna().sum()),
        "con_nombre": int(y.nombre.notna().sum()), "con_turno": int(y[TUR].notna().any(axis=1).sum()),
        "con_area_class": int(y.area_class.notna().sum()),
        "sector_publico": int(y.sector.str.lower().eq("public").sum()),
        "sector_privado": int(y.sector.str.lower().eq("private").sum()), "sector_vacio": int(y.sector.isna().sum()),
        "matricula_total": float(y.matricula_total.sum(min_count=1)) if "matricula_total" in y else np.nan,
        "cima_mayo_publicas_k12": fuentes.pop("cima_publicas_k12"),
        "coord_buena": buena, "coord_no_buena": int(len(y) - buena),
        **{f"coord_{k}": int(q.get(k, 0)) for k in [rc.BUENA_CIMA, "nueva_sin_revisar", "cima_en_revision",
                                                 "nueva_centroide", "fuera_del_pais", "sin_coordenada"]},
        "internet_variable": "en la base" if con_internet else "no trae",
        "con_internet": int(inet.eq("1").sum()), "sin_internet": int(inet.eq("0").sum()),
        "internet_vacio": int(inet.isna().sum()),
        "fuente": fuente.iloc[0] if len(fuente) else "",
        "regla_edificio_pais": "código del ministerio" if usa_codigo else "regla D3",
        **{f"cruce_{k}": round(v, 4) for k, v in fuentes.items()},
        "internet_de_2024": int(y.internet_origen.eq("corte_2024").sum()),
        "coordenada_geocodificada": int(y.origen_coordenada.astype("string").str.startswith("geocodificada")
                                        .fillna(False).sum()),
        **rc.resumen(r),
        **{f"filtro_{k}": v for k, v in filtros.items()},
    }
    return out, res, validar(y, iso) if usa_codigo else None
