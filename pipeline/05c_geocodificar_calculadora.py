"""Paso 05c (opcional): geocodificar las instituciones sin punto o con punto dudoso de la base revisada.

Sale de digital_learning_calculator/scripts/geocodificar_2025.py. Misma cascada y umbrales que el paso 04 de este
repositorio: consulta "dirección, municipio, departamento, país" y, solo para las que no tienen punto,
"municipio, departamento, país"; ArcGIS, Photon y Nominatim; resultado fuera del recuadro del país (1 grado de
margen) descartado; puntaje ArcGIS 95 o más = calle, 90 a 95 = centroide, menos de 90 = incierta (no se usa).
Primero busca en los cachés (results/geocode_cache.json del paso 04 y results/calculadora/geocode_cache.json);
solo lo que no está sale a internet.

A quién: revision_coordenada sin_coordenada, adm_no_coincide, centroide, fuera_del_pais, fuera_de_los_limites,
borde o direccion_no_coincide, y las que ya tomaron un punto geocodificado. Necesita dirección o municipio y
departamento declarados.

Salida: <salida>/<corte>/<ISO>_geocodificadas.csv. Después se vuelve a correr el paso 05b para que la base tome los
puntos y la revisión de dirección.

Uso:
    uv run python -u pipeline/05c_geocodificar_calculadora.py --countries CHL --corte 2025 [--solo-cache]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from pipeline._paths import DATA_ROOT, RESULTS_ROOT  # noqa: E402
from pipeline.constants import COUNTRY_BBOX  # noqa: E402

CACHE_CIMA = RESULTS_ROOT / "geocode_cache.json"
CACHE = RESULTS_ROOT / "calculadora" / "geocode_cache.json"
PAIS = {"ARG": "Argentina", "BLZ": "Belize", "BOL": "Bolivia", "BRA": "Brazil", "CHL": "Chile", "COL": "Colombia",
        "CRI": "Costa Rica", "DOM": "Dominican Republic", "ECU": "Ecuador", "GTM": "Guatemala", "HND": "Honduras",
        "JAM": "Jamaica", "MEX": "Mexico", "PAN": "Panama", "PER": "Peru", "PRY": "Paraguay", "SLV": "El Salvador",
        "SUR": "Suriname", "URY": "Uruguay"}
BASURA = {"", "nan", "none", "null", "s/n", "sin dato", "sin direccion", "0", "-", "na", "n/a", "sn", "s/d"}
OBJETIVO = {"sin_coordenada", "adm_no_coincide", "centroide", "fuera_del_pais", "fuera_de_los_limites", "borde",
            "direccion_no_coincide"}


def limpio(v):
    v = "" if v is None or (pd.api.types.is_scalar(v) and pd.isna(v)) else str(v).strip()
    return "" if v.lower() in BASURA else v


def consultas(r, pais):
    calle, a2, a1 = limpio(r.direccion), limpio(r.adm2_decl), limpio(r.adm1_decl)
    q = []
    if calle and a2 and a1:
        q.append((f"{calle}, {a2}, {a1}, {pais}", "street"))
    elif calle and (a2 or a1):
        q.append((f"{calle}, {a2 or a1}, {pais}", "street"))
    sin_punto = pd.isna(r.latitud) or str(r.origen_coordenada).startswith("geocodificada")
    if a2 and a1 and sin_punto:
        q.append((f"{a2}, {a1}, {pais}", "admin"))
    return q


def precision(score, tipo):
    if tipo == "admin":
        return "centroid" if score is None or pd.isna(score) or score >= 90 else "uncertain"
    if score is not None and not pd.isna(score):
        return "street" if score >= 95 else "centroid" if score >= 90 else "uncertain"
    return "uncertain"


def geocodificadores():
    from geopy.extra.rate_limiter import RateLimiter
    from geopy.geocoders import ArcGIS, Nominatim, Photon
    ua = "school-geocoding-research"
    return [("arcgis", RateLimiter(ArcGIS(user_agent=ua).geocode, min_delay_seconds=0.3)),
            ("photon", RateLimiter(Photon(user_agent=ua).geocode, min_delay_seconds=0.35)),
            ("nominatim", RateLimiter(Nominatim(user_agent=ua).geocode, min_delay_seconds=1.1))]


def buscar(qs, iso, cache, cima, geos, contador):
    """La calle primero; si no aparece o sale incierta, el centro del municipio. El caché guarda las fallas (None)."""
    a, b, c, d = COUNTRY_BBOX[iso]
    incierto = None
    for q, tipo in qs:
        q = q.strip(", ")
        res = None
        v = cache[q] if q in cache else cima[q] if q in cima else "falta"
        if v is None:
            continue
        if v != "falta":
            contador["cache"] += 1
            res = q, tipo, v["lat"], v["lon"], v.get("source", "cache"), v.get("score")
        elif geos is not None:
            contador["red"] += 1
            for nombre, f in geos:
                try:
                    loc = f(q)
                except Exception:
                    continue
                if loc and a - 1 <= loc.latitude <= b + 1 and c - 1 <= loc.longitude <= d + 1:
                    score = loc.raw.get("score") if isinstance(loc.raw, dict) else None
                    cache[q] = {"lat": loc.latitude, "lon": loc.longitude, "display": loc.address, "source": nombre,
                                "score": score}
                    res = q, tipo, loc.latitude, loc.longitude, nombre, score
                    break
            else:
                cache[q] = None
        if res is None:
            continue
        if precision(res[5], tipo) != "uncertain":
            return res
        incierto = incierto or res
    return incierto


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--countries", required=True)
    ap.add_argument("--corte", required=True)
    ap.add_argument("--salida", type=Path, default=DATA_ROOT / "schools" / "calculadora")
    ap.add_argument("--solo-cache", action="store_true", help="no sale a internet")
    a = ap.parse_args(argv)
    cima = json.load(open(CACHE_CIMA, encoding="utf-8")) if CACHE_CIMA.exists() else {}
    cache = json.load(open(CACHE, encoding="utf-8")) if CACHE.exists() else {}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    geos = None if a.solo_cache else geocodificadores()
    for iso in [s.strip().upper() for s in a.countries.split(",") if s.strip()]:
        d = a.salida / a.corte
        y = pd.read_parquet(d / f"{iso}.parquet")
        obj = y[y.revision_coordenada.isin(OBJETIVO) |
                y.origen_coordenada.astype("string").str.startswith("geocodificada").fillna(False)]
        filas, cont = [], {"cache": 0, "red": 0}
        t0 = time.time()
        for i, r in enumerate(obj.itertuples(index=False), 1):
            qs = consultas(r, PAIS.get(iso, iso))
            res = buscar(qs, iso, cache, cima, geos, cont) if qs else None
            f = {"id_centro": r.id_centro, "consulta": "", "tipo_consulta": "", "lat_geo": None, "lon_geo": None,
                 "fuente": "", "puntaje": None, "precision_geo": "sin_consulta" if not qs else "no_encontrada"}
            if res:
                q, tipo, la, lo, fu, sc = res
                f.update(consulta=q, tipo_consulta=tipo, lat_geo=la, lon_geo=lo, fuente=fu, puntaje=sc,
                         precision_geo=precision(sc, tipo))
            filas.append(f)
            if i % 200 == 0:
                json.dump(cache, open(CACHE, "w", encoding="utf-8"))
                print(iso, i, "de", len(obj), cont, f"{time.time() - t0:.0f}s", flush=True)
        json.dump(cache, open(CACHE, "w", encoding="utf-8"))
        out = pd.DataFrame(filas, columns=["id_centro", "consulta", "tipo_consulta", "lat_geo", "lon_geo", "fuente",
                                           "puntaje", "precision_geo"])
        out.to_csv(d / f"{iso}_geocodificadas.csv", index=False, encoding="utf-8")
        print(iso, "objetivo", len(obj), out.precision_geo.value_counts().to_dict(), cont, flush=True)


if __name__ == "__main__":
    main()
