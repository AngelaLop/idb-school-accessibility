"""Paso 05b: base revisada de un país para la calculadora de aprendizaje digital, con id_edificio.

Entrada: <salida>/<corte>/<ISO>.csv en el formato de pipeline/calculadora/formato.py.
Usa, si están: data/schools/AR/<ISO>/processed (base de CIMA: coordenada, calidad, área, turnos),
data/bounderys/LAC (límites del BID), <salida>/<corte>/<ISO>_geocodificadas.csv (paso 05c) y, con --previo,
<salida>/<previo>/<ISO>.parquet (corte anterior).

Salida:
    <salida>/<corte>/<ISO>.parquet               una fila por institución K-12, 61 columnas (dato por escuela)
    results/calculadora/resumen_<corte>.csv      conteos por país (instituciones, edificios, coordenada, filtros)
    results/calculadora/validacion_<corte>.csv   regla de edificios contra el código del ministerio, si hay código

Uso, desde la raíz del repositorio:
    uv run python pipeline/05b_base_calculadora.py --countries SLV,CHL --corte 2025 --previo 2024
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
from pipeline.calculadora.base import procesar  # noqa: E402
from pipeline.calculadora.formato import leer_entrada  # noqa: E402


def leer_geocod(f: Path):
    return pd.read_csv(f, dtype={"id_centro": str}) if f.exists() else None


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
    ap.add_argument("--countries", required=True, help="ISO3 separados por coma")
    ap.add_argument("--corte", required=True, help="año o fecha del corte, por ejemplo 2025")
    ap.add_argument("--previo", default=None, help="corte anterior para completar lo que falte, por ejemplo 2024")
    ap.add_argument("--internet-previo", default="", help="países que toman el internet del corte anterior (ARG,PER)")
    ap.add_argument("--salida", type=Path, default=DATA_ROOT / "schools" / "calculadora",
                    help="carpeta de la base revisada (por defecto data/schools/calculadora)")
    a = ap.parse_args(argv)
    cima_dir = DATA_ROOT / "schools" / "AR"
    inet = {s.strip().upper() for s in a.internet_previo.split(",") if s.strip()}
    res, val = [], []
    for iso in [s.strip().upper() for s in a.countries.split(",") if s.strip()]:
        d = a.salida / a.corte
        x, filtros = leer_entrada(d / f"{iso}.csv", iso)
        previo = a.salida / a.previo / f"{iso}.parquet" if a.previo else None
        geocod = leer_geocod(d / f"{iso}_geocodificadas.csv")
        out, r, v = procesar(iso, a.corte, x, filtros, cima_dir, previo, geocod, iso in inet)
        out.to_parquet(d / f"{iso}.parquet", index=False)
        res.append(r)
        if v:
            val.append(v)
        print(f"{iso}: {r['instituciones_k12']} instituciones K-12, {r['edificios']} edificios, "
              f"{r['sin_coordenada']} sin coordenada, {r['rev_no_buena']} con coordenada no buena -> "
              f"{d / f'{iso}.parquet'}", flush=True)
    R = actualizar(pd.DataFrame(res), RESULTS_ROOT / "calculadora" / f"resumen_{a.corte}.csv", "pais_iso")
    print(R[["pais_iso", "instituciones_k12", "edificios", "sin_coordenada", "rev_buena", "rev_no_buena"]]
          .to_string(index=False))
    if val:
        actualizar(pd.DataFrame(val), RESULTS_ROOT / "calculadora" / f"validacion_{a.corte}.csv", "iso")


if __name__ == "__main__":
    main()
