"""Paso 05a (solo si la base no llega en el formato de entrada): descarga del ministerio -> formato de entrada.

Lee los archivos del ministerio en <salida>/<corte>/crudo/<ISO>/ con el lector del país
(pipeline/calculadora/lectores.py) y escribe <salida>/<corte>/<ISO>.csv con las columnas de
pipeline/calculadora/formato.py (docs/43, sección 3, de digital_learning_calculator).

Si CIMA entrega la base ya en ese formato, este paso no se corre: el csv se copia directo a <salida>/<corte>/<ISO>.csv.

Uso, desde la raíz del repositorio:
    uv run python pipeline/05a_formato_calculadora.py --countries SLV,CHL --corte 2025
    uv run python pipeline/05a_formato_calculadora.py --countries CHL --corte 2025 --salida data/calculadora
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from pipeline._paths import DATA_ROOT  # noqa: E402
from pipeline.calculadora.formato import escribir_entrada  # noqa: E402
from pipeline.calculadora.lectores import LECTORES  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--countries", required=True, help="ISO3 separados por coma, por ejemplo SLV,CHL")
    ap.add_argument("--corte", required=True, help="año o fecha del corte, por ejemplo 2025")
    ap.add_argument("--salida", type=Path, default=DATA_ROOT / "schools" / "calculadora",
                    help="carpeta de la base revisada (por defecto data/schools/calculadora)")
    a = ap.parse_args(argv)
    for iso in [s.strip().upper() for s in a.countries.split(",") if s.strip()]:
        if iso not in LECTORES:
            print(f"{iso}: no hay lector en pipeline/calculadora/lectores.py; la base tiene que llegar en el formato")
            continue
        crudo = a.salida / a.corte / "crudo" / iso
        y = LECTORES[iso](crudo, DATA_ROOT)
        f = escribir_entrada(y, a.salida / a.corte / f"{iso}.csv")
        print(f"{iso}: {len(y)} filas -> {f}")


if __name__ == "__main__":
    main()
