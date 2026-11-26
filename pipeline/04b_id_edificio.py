"""Paso 04b: id_edificio de cada escuela en la base final de CIMA ({ISO}_total_cima.csv).

Corre después de los Steps 02 y 04 (la regla usa la coordenada final y la etiqueta de centroide de CIMA). Usa la
regla de digital_learning_calculator (scripts/bases_limpias.py; código en pipeline/calculadora/edificios.py):
  1. sin coordenada: un edificio por escuela;
  2. código de edificio del ministerio, si la base lo trae ({ISO}_atributos.csv, codigo_edificio);
  3. si no, entre escuelas del mismo punto: dirección parecida -> mismo edificio; dirección distinta -> distintos;
     si no, se juntan salvo que repitan un nivel en el mismo turno (y no tengan nombre parecido);
  4. punto de centroide (cluster_centroid o geocoded_centroid de CIMA, o 5 o más escuelas con direcciones distintas):
     solo se juntan las de dirección parecida. Un punto puesto en el centro del municipio por el Step 04 es un
     edificio por escuela.
La regla se aplica dentro de cada sector: una pública no comparte edificio con una privada.

Escribe id_edificio y regla_edificio al final de {ISO}_total_cima.csv (CIMA_EDIFICIO_COLUMNS). Si el Step 02 se
vuelve a correr y cambia un punto, se vuelve a correr este paso.

Uso, desde la raíz del repositorio:
    uv run python pipeline/04b_id_edificio.py --countries SLV CHL
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from pipeline._paths import DATA_ROOT  # noqa: E402
from pipeline.calculadora.edificios import TUR, edificios, pt  # noqa: E402
from pipeline.constants import CIMA_EDIFICIO_COLUMNS, CIMA_ENRICHED_COLUMNS  # noqa: E402

SECTOR = {"Public": "", "Private": "_PRIV"}


def _bool(s):
    v = s.astype("string").str.strip().str.lower()
    return v.map({"true": True, "1": True, "1.0": True, "false": False, "0": False, "0.0": False}).astype("boolean")


def base_para_regla(cima: pd.DataFrame, atr: pd.DataFrame | None) -> pd.DataFrame:
    y = pd.DataFrame({"id_centro": cima.id_centro.astype("string").str.strip(), "nombre": cima.nombre_centro,
                      "sector": cima.sector, "coordinate_quality": cima.coordinate_quality})
    y["id_fila"] = y.id_centro
    for c in ["nivel_primaria", "nivel_secbaja", "nivel_secalta"]:
        y[c] = pd.to_numeric(cima[c], errors="coerce").fillna(0).gt(0)
    la, lo = pd.to_numeric(cima.latitud, errors="coerce"), pd.to_numeric(cima.longitud, errors="coerce")
    cero = la.eq(0) | lo.eq(0)
    y["latitud"], y["longitud"] = la.mask(cero), lo.mask(cero)
    y["origen_coordenada"] = np.where(y.coordinate_quality.eq("geocoded_centroid"), "geocodificada_centroide", "base")
    y["nivel_inicial"] = False
    y["direccion"] = pd.NA
    y["codigo_edificio_min"] = pd.NA
    for c in TUR:
        y[c] = pd.NA
    if atr is not None:
        a = atr.assign(id_centro=atr.id_centro.astype("string").str.strip()).drop_duplicates("id_centro")
        a = a.set_index("id_centro")
        y["direccion"] = y.id_centro.map(a.direccion)
        y["codigo_edificio_min"] = y.id_centro.map(a.codigo_edificio).astype("string").str.strip().replace("", pd.NA)
        y["nivel_inicial"] = pd.to_numeric(y.id_centro.map(a.nivel_inicial), errors="coerce").fillna(0).gt(0)
        for c in TUR:
            y[c] = _bool(y.id_centro.map(a[c]))
    y["pt"] = pt(y)
    return y


def asignar(iso: str, cima: pd.DataFrame, atr: pd.DataFrame | None) -> pd.DataFrame:
    """id_edificio y regla_edificio por escuela, en el orden de cima."""
    y = base_para_regla(cima, atr)
    usa_codigo = bool(y.codigo_edificio_min.notna().any())
    partes = []
    for s, g in y.groupby(y.sector.fillna("Public"), sort=False):
        r = edificios(g.reset_index().rename(columns={"index": "_orden"}), iso + SECTOR.get(s, "_" + str(s)),
                      usa_codigo)
        partes.append(r[["_orden", "id_edificio", "regla_edificio"]])
    return pd.concat(partes).set_index("_orden").sort_index()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--countries", nargs="+", required=True)
    a = ap.parse_args(argv)
    for iso in a.countries:
        proc = DATA_ROOT / "schools" / "AR" / iso / "processed"
        f = proc / f"{iso}_total_cima.csv"
        cima = pd.read_csv(f, dtype={"id_centro": str}, low_memory=False)
        atr_f = proc / f"{iso}_atributos.csv"
        atr = pd.read_csv(atr_f, dtype=str) if atr_f.exists() else None
        e = asignar(iso, cima, atr)
        cima = cima.drop(columns=[c for c in CIMA_EDIFICIO_COLUMNS if c in cima])
        cima["id_edificio"], cima["regla_edificio"] = e.id_edificio.values, e.regla_edificio.values
        orden = [c for c in CIMA_ENRICHED_COLUMNS if c in cima] + list(CIMA_EDIFICIO_COLUMNS)
        cima = cima[orden + [c for c in cima if c not in orden]]
        cima.to_csv(f, index=False, encoding="utf-8")
        for s, g in cima.groupby("sector"):
            print(f"{iso} {s}: {len(g):,} escuelas, {g.id_edificio.nunique():,} edificios "
                  f"{g.regla_edificio.value_counts().to_dict()}")


if __name__ == "__main__":
    main()
