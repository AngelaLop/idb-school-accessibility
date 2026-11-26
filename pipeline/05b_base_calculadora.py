"""Paso 05b: base de la calculadora de aprendizaje digital del BID desde la base final de CIMA.

Corre después de los Steps 01, 02, 04, 04b (y, si se quiere area_class y cell_id con el punto nuevo, 06 y 07).
Deja las públicas K-12 de cada país en las 61 columnas que usa la calculadora (pipeline/calculadora/base.py).

Entrada (data/schools/AR/<ISO>/processed/): {ISO}_total_cima.csv con id_edificio, {ISO}_atributos.csv y, si está,
{ISO}_schools_with_context.csv.
Salida:
    data/schools/calculadora/<corte>/<ISO>.parquet   dato por escuela: no va a git ni a una página pública
    data/schools/calculadora/<corte>/<ISO>.csv       lo mismo en CSV (UTF-8 con BOM, abre bien en Excel), para revisar
    results/calculadora/resumen_<corte>.csv          conteos por país

Uso, desde la raíz del repositorio:
    uv run python pipeline/05b_base_calculadora.py --countries SLV CHL --corte 2025
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from pipeline._paths import DATA_ROOT, RESULTS_ROOT  # noqa: E402
from pipeline.calculadora.base import armar  # noqa: E402


def actualizar(nuevo: pd.DataFrame, f: Path, k: str):
    """Reemplaza las filas de los países corridos y deja las demás."""
    if f.exists():
        viejo = pd.read_csv(f, dtype={k: str}, encoding="utf-8-sig")
        nuevo = pd.concat([viejo[~viejo[k].isin(nuevo[k])], nuevo]).sort_values(k)
    f.parent.mkdir(parents=True, exist_ok=True)
    nuevo.to_csv(f, index=False, encoding="utf-8-sig")
    return nuevo


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--countries", nargs="+", required=True)
    ap.add_argument("--corte", required=True, help="nombre del corte de la calculadora, por ejemplo 2025")
    ap.add_argument("--previo", default=None, help="corte anterior de la calculadora (para --internet-previo)")
    ap.add_argument("--internet-previo", nargs="*", default=[],
                    help="países sin internet en la base nueva que toman el del corte anterior (ARG PER)")
    ap.add_argument("--salida", type=Path, default=DATA_ROOT / "schools" / "calculadora")
    a = ap.parse_args(argv)
    res = []
    for iso in a.countries:
        proc = DATA_ROOT / "schools" / "AR" / iso / "processed"
        previo = a.salida / a.previo / f"{iso}.parquet" if a.previo else None
        o, r = armar(iso, a.corte, proc, previo, iso in a.internet_previo)
        d = a.salida / a.corte
        d.mkdir(parents=True, exist_ok=True)
        o.to_parquet(d / f"{iso}.parquet", index=False)
        o.to_csv(d / f"{iso}.csv", index=False, encoding="utf-8-sig")
        res.append(r)
        print(f"{iso}: {r['instituciones_k12']:,} instituciones K-12, {r['edificios']:,} edificios, "
              f"{r['sin_coordenada']:,} sin coordenada, {r['coordenada_no_buena']:,} con coordenada no buena "
              f"-> {d / f'{iso}.parquet'} y .csv", flush=True)
    R = actualizar(pd.DataFrame(res), RESULTS_ROOT / "calculadora" / f"resumen_{a.corte}.csv", "pais_iso")
    print(R[["pais_iso", "instituciones_k12", "edificios", "sin_coordenada", "coordenada_no_buena"]]
          .to_string(index=False))


if __name__ == "__main__":
    main()
