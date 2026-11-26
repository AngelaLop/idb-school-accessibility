"""Base de la calculadora de aprendizaje digital (paso 05b) desde la base final de CIMA.

Parte de {ISO}_total_cima.csv (Steps 01, 02, 04 y 04b: coordenada revisada e id_edificio) y le pega
{ISO}_atributos.csv (Step 01: dirección, turnos, nivel inicial, matrícula, internet) y, si el punto es el mismo,
el contexto de {ISO}_schools_with_context.csv (area_class, cell_id; Step 07). Deja las públicas K-12 en las 61
columnas de digital_learning_calculator/data/clean/2025/<ISO>.parquet.

La revisión de la coordenada es la de CIMA: revision_coordenada = coordinate_quality y coordenada_buena_revisada =
include_in_spatial_indicators. Las columnas de la revisión propia de la calculadora (adm*_estado, geocodificación)
toman su equivalente de CIMA (qc_adm*_status, latitud_geocoded, geocode_precision, geocode_distance_km).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.calculadora.edificios import CENTROIDE_CIMA, TUR, pt, sid

NIV = ["nivel_inicial", "nivel_primaria", "nivel_secbaja", "nivel_secalta"]
MAT = ["matricula_inicial", "matricula_primaria", "matricula_secbaja", "matricula_secalta", "matricula_total",
       "docentes_total"]
COLS = ["pais_iso", "corte", "id_centro", "id_fila", "id_edificio", "regla_edificio", "id_edificio_d3",
        "codigo_edificio_min", "id_edificio_base", "latitud", "longitud", "origen_coordenada", "n_punto",
        "punto_centroide", "coordinate_quality", "coordinate_source", "include_in_spatial_indicators",
        "calidad_coordenada", "nombre", "direccion", "sector", "adm1_pcode", "adm2_pcode", "area", "area_class",
        "cell_id", *NIV, *TUR, *MAT[:4], "matricula_total", "docentes_total", "internet", "internet_tipo",
        "electricidad", "electricidad_tipo", "n_filas_base", "fila_base",
        "adm1_decl", "adm2_decl", "matricula_basica", "internet_origen", "adm1_estado", "adm2_estado",
        "adm1_poligono", "adm2_poligono", "dist_poligono_declarado_km", "lat_geo", "lon_geo", "precision_geo",
        "dist_direccion_km", "revision_direccion", "revision_coordenada", "coordenada_buena_revisada"]
TEXTO = {"id_centro", "id_fila", "id_edificio", "regla_edificio", "id_edificio_d3", "codigo_edificio_min",
         "id_edificio_base", "origen_coordenada", "coordinate_quality", "coordinate_source",
         "include_in_spatial_indicators", "calidad_coordenada", "nombre", "direccion", "sector", "adm1_pcode",
         "adm2_pcode", "area", "area_class", "cell_id", "internet", "internet_tipo", "electricidad",
         "electricidad_tipo", "adm1_decl", "adm2_decl", "internet_origen", "adm1_estado", "adm2_estado",
         "adm1_poligono", "adm2_poligono", "precision_geo", "revision_direccion", "revision_coordenada"}


def _bool(s):
    v = s.astype("string").str.strip().str.lower()
    return v.map({"true": True, "1": True, "1.0": True, "false": False, "0": False, "0.0": False}).astype("boolean")


def armar(iso: str, corte: str, proc: Path, previo: Path | None = None, internet_previo: bool = False):
    """Devuelve (tabla de 61 columnas con las públicas K-12, resumen del país)."""
    cima = pd.read_csv(proc / f"{iso}_total_cima.csv", dtype=str, low_memory=False)
    if "id_edificio" not in cima or cima.id_edificio.isna().any():
        raise ValueError(f"{iso}: la base CIMA no trae id_edificio; correr pipeline/04b_id_edificio.py")
    atr_f = proc / f"{iso}_atributos.csv"
    atr = pd.read_csv(atr_f, dtype=str).drop_duplicates("id_centro").set_index("id_centro") \
        if atr_f.exists() else pd.DataFrame()
    y = cima[cima.sector.eq("Public")].copy().reset_index(drop=True)
    a = lambda c: y.id_centro.map(atr[c]) if c in atr else pd.Series(pd.NA, index=y.index)  # noqa: E731

    o = pd.DataFrame(index=y.index)
    o["pais_iso"], o["corte"] = iso, corte
    o["id_centro"] = o["id_fila"] = y.id_centro
    o["id_edificio"], o["regla_edificio"] = y.id_edificio, y.regla_edificio
    o["id_edificio_d3"] = y.id_edificio.where(y.regla_edificio.ne("codigo_ministerio"))
    o["codigo_edificio_min"] = a("codigo_edificio")
    o["id_edificio_base"] = pd.NA
    o["latitud"] = pd.to_numeric(y.latitud, errors="coerce")
    o["longitud"] = pd.to_numeric(y.longitud, errors="coerce")
    cero = o.latitud.eq(0) | o.longitud.eq(0)
    o.loc[cero, ["latitud", "longitud"]] = np.nan
    q = y.coordinate_quality
    o["origen_coordenada"] = np.select(
        [o.latitud.isna(), q.eq("geocoded_centroid"), q.eq("geocoded_street")],
        ["sin_coordenada", "geocodificada_centroide", "geocodificada_calle"],
        a("origen_coordenada").fillna("ministerio"))
    p = pt(o)
    o["n_punto"] = p.groupby(p).transform("size").where(p.notna(), 1).astype(int)
    o["punto_centroide"] = y.regla_edificio.eq("D3_centroide")
    o["coordinate_quality"], o["coordinate_source"] = q, y.coordinate_source
    o["include_in_spatial_indicators"] = y.include_in_spatial_indicators
    inc = y.include_in_spatial_indicators.astype("string").str.lower().isin(["true", "1", "1.0"])
    o["calidad_coordenada"] = np.where(o.latitud.isna(), "sin_coordenada",
                                       np.where(inc, "cima_incluye", "cima_en_revision"))
    o["nombre"], o["direccion"], o["sector"] = y.nombre_centro, a("direccion"), "Public"
    o["adm1_pcode"], o["adm2_pcode"] = y.adm1_pcode, y.adm2_pcode
    o["area"] = pd.NA
    # Contexto (Step 07) solo si el punto es el mismo (a menos de 100 m); si no, se vuelve a correr el Step 07
    o["area_class"] = o["cell_id"] = pd.NA
    ctx_f = proc / f"{iso}_schools_with_context.csv"
    if ctx_f.exists():
        w = pd.read_csv(ctx_f, dtype=str, low_memory=False)
        w = w.assign(k=sid(w.id_centro, iso)).drop_duplicates("k").set_index("k")
        k = sid(o.id_centro, iso)
        la, lo = pd.to_numeric(k.map(w.latitud), errors="coerce"), pd.to_numeric(k.map(w.longitud), errors="coerce")
        d = np.hypot((o.latitud - la) * 111.32, (o.longitud - lo) * 111.32 * np.cos(np.radians(o.latitud)))
        mismo = d.le(0.1)
        for c in ["area_class", "cell_id"]:
            if c in w:
                o[c] = k.map(w[c]).where(mismo)
    o["nivel_inicial"] = pd.to_numeric(a("nivel_inicial"), errors="coerce").fillna(0).gt(0)
    for c in ["nivel_primaria", "nivel_secbaja", "nivel_secalta"]:
        o[c] = pd.to_numeric(y[c], errors="coerce").fillna(0).gt(0)
    for c in TUR:
        o[c] = _bool(a(c))
    for c in MAT:
        o[c] = pd.to_numeric(a(c), errors="coerce")
    o["internet"], o["internet_tipo"] = a("internet"), a("internet_tipo")
    o["electricidad"] = o["electricidad_tipo"] = pd.NA
    o["n_filas_base"], o["fila_base"] = 1, np.arange(len(o))
    o["adm1_decl"], o["adm2_decl"] = a("adm1_decl"), a("adm2_decl")
    o["matricula_basica"] = pd.to_numeric(a("matricula_basica"), errors="coerce")
    tiene = o.internet.astype("string").str.strip().replace("", pd.NA).notna()
    o["internet_origen"] = np.where(tiene, "base_2025", "sin_dato")
    if internet_previo and previo is not None and previo.exists():
        pp = pd.read_parquet(previo, columns=["id_centro", "internet", "internet_tipo"])
        pp = pp.assign(k=sid(pp.id_centro, iso))
        pp = pp[pp.internet.astype("string").str.strip().replace("", pd.NA).notna()].drop_duplicates("k").set_index("k")
        k = sid(o.id_centro, iso)
        usa = ~tiene & k.isin(pp.index)
        o.loc[usa, "internet"] = k[usa].map(pp.internet).astype("string").values
        o.loc[usa, "internet_tipo"] = k[usa].map(pp.internet_tipo).astype("string").values
        o.loc[usa, "internet_origen"] = "corte_2024"
    o["adm1_estado"], o["adm2_estado"] = y.qc_adm1_status, y.qc_adm2_status
    o["adm1_poligono"], o["adm2_poligono"] = y.adm1_pcode, y.adm2_pcode
    o["dist_poligono_declarado_km"] = pd.to_numeric(y.qc_distance_to_raw_polygon_km, errors="coerce")
    o["lat_geo"] = pd.to_numeric(y.latitud_geocoded, errors="coerce")
    o["lon_geo"] = pd.to_numeric(y.longitud_geocoded, errors="coerce")
    o["precision_geo"] = y.geocode_precision
    o["dist_direccion_km"] = pd.to_numeric(y.geocode_distance_km, errors="coerce")
    o["revision_direccion"] = y.acceptance
    o["revision_coordenada"] = q
    o["coordenada_buena_revisada"] = inc & o.latitud.notna()
    o = o[COLS]
    for c in TEXTO:
        o[c] = o[c].astype("string")
    k12 = o[["nivel_primaria", "nivel_secbaja", "nivel_secalta"]].any(axis=1)
    sin = o.latitud.isna()
    res = {"pais_iso": iso, "corte": corte, "instituciones_k12": int(k12.sum()),
           "edificios": int(o.id_edificio.nunique()), "sin_coordenada": int(sin.sum()),
           "coordenada_no_buena": int((~o.coordenada_buena_revisada).sum()),
           "inst_por_edificio": round(len(o) / max(o.id_edificio.nunique(), 1), 3),
           "en_punto_centroide": int(o.punto_centroide.sum()),
           "centroide_cima": int(o.coordinate_quality.isin(CENTROIDE_CIMA).sum()),
           "con_direccion": int(o.direccion.notna().sum()), "con_turno": int(o[TUR].notna().any(axis=1).sum()),
           "con_area_class": int(o.area_class.notna().sum()),
           "matricula_total": float(o.matricula_total.sum(min_count=1)),
           "con_internet": int(o.internet.eq("1").sum()), "sin_internet": int(o.internet.eq("0").sum()),
           "privadas_en_cima": int(cima.sector.eq("Private").sum()),
           **{f"regla_{k}": int(v) for k, v in o.regla_edificio.value_counts().items()},
           **{f"cq_{k}": int(v) for k, v in o.coordinate_quality.value_counts().items()}}
    return o, res
