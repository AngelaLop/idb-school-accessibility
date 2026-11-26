"""Formato de entrada del paso 05b: un csv UTF-8 por país, una fila por institución.

Es la tabla de digital_learning_calculator/docs/43_plan_modelo_y_cli.md, sección 3 (lo que se le pide a CIMA), más
adm1_cod y adm2_cod para los países que comparan el punto por código oficial (Colombia, Chile).

Archivo: <salida>/<corte>/<ISO>.csv (por defecto data/schools/calculadora/<corte>/<ISO>.csv).
Obligatorias: id_centro, latitud, longitud y los cuatro nivel_*. Las demás pueden faltar o venir vacías; lo que falte
se completa con CIMA (data/schools/AR/<ISO>/processed) o con el corte anterior, y si no, queda vacío.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ENTRADA = {
    # columna: (obligatoria, para qué)
    "id_centro": (True, "código oficial, único en el país"),
    "nombre": (False, "regla de edificios (nombre parecido)"),
    "direccion": (False, "geocodificación y regla de edificios"),
    "adm1_decl": (False, "departamento declarado (nombre)"),
    "adm2_decl": (False, "municipio declarado (nombre)"),
    "adm1_cod": (False, "código oficial del departamento (Colombia, Chile)"),
    "adm2_cod": (False, "código oficial del municipio o provincia (Colombia, Chile)"),
    "latitud": (True, "WGS84, grados decimales con punto; vacía si no hay"),
    "longitud": (True, "WGS84, grados decimales con punto; vacía si no hay"),
    "origen_coordenada": (False, "ministerio, geocodificada_calle o geocodificada_centroide"),
    "sector": (False, "publico o privado; el paso deja solo publico"),
    "modalidad": (False, "comun, especial o adultos; el paso deja solo comun"),
    "nivel_inicial": (True, "0 o 1"),
    "nivel_primaria": (True, "0 o 1"),
    "nivel_secbaja": (True, "0 o 1"),
    "nivel_secalta": (True, "0 o 1"),
    "turno_manana": (False, "0 o 1"),
    "turno_tarde": (False, "0 o 1"),
    "turno_otros": (False, "0 o 1"),
    "codigo_edificio": (False, "código del local o planta física del ministerio"),
    "matricula_inicial": (False, "entero"),
    "matricula_primaria": (False, "entero"),
    "matricula_secbaja": (False, "entero"),
    "matricula_secalta": (False, "entero"),
    "matricula_basica": (False, "entero, si el país no separa primaria de secundaria baja"),
    "matricula_total": (False, "entero"),
    "docentes_total": (False, "entero"),
    "internet": (False, "1, 0 o vacío"),
    "internet_tipo": (False, "tipo de conexión"),
    "estado": (False, "activa o cerrada; el paso deja solo activa"),
    "fuente": (False, "archivo de origen"),
    "fecha_corte": (False, "fecha del dato (AAAA-MM-DD)"),
}
OBLIGATORIAS = [c for c, (o, _) in ENTRADA.items() if o]
PUBLICO = {"publico", "público", "public", "oficial"}
PRIVADO = {"privado", "private", "particular"}


class FormatoInvalido(ValueError):
    pass


def _activo(s, valores):
    v = s.astype("string").str.strip().str.lower()
    return v.isna() | v.eq("") | v.isin(valores)


def leer_entrada(f: Path, iso: str):
    """Lee y valida el csv de un país. Devuelve (tabla lista para a_institucion, conteos de los filtros)."""
    if not f.exists():
        raise FormatoInvalido(f"No está la base de {iso}: {f}")
    x = pd.read_csv(f, dtype=str, encoding="utf-8-sig", keep_default_na=False, na_values=[""])
    faltan = [c for c in OBLIGATORIAS if c not in x]
    if faltan:
        raise FormatoInvalido(f"{f.name}: faltan columnas obligatorias {faltan}")
    desconocidas = [c for c in x if c not in ENTRADA]
    filtros = {"filas_archivo": len(x), "columnas_no_usadas": ";".join(desconocidas)}
    for c in ENTRADA:
        if c not in x:
            x[c] = pd.NA
    # Filtros de docs/43 §3: público, educación común, activa. Vacío = no se filtra.
    sector = x.sector.astype("string").str.strip().str.lower()
    x["sector"] = np.where(sector.isin(PUBLICO), "Public", np.where(sector.isin(PRIVADO), "Private", pd.NA))
    publico = x.sector.isna() | x.sector.eq("Public")
    comun = _activo(x.modalidad, {"comun", "común", "regular"})
    activa = _activo(x.estado, {"activa", "activo", "funcionando", "1"})
    filtros.update({"fuera_sector_privado": int((~publico).sum()), "fuera_estado": int((publico & ~activa).sum()),
                    "fuera_modalidad": int((publico & activa & ~comun).sum())})
    x = x[publico & comun & activa].copy()
    x["sector"] = x.sector.fillna("Public")
    # Filas sin código no se usan (bases_2025.leer)
    x["id_centro"] = x.id_centro.astype("string").str.strip()
    sin_id = x.id_centro.isna() | x.id_centro.eq("")
    filtros["sin_id_centro"] = int(sin_id.sum())
    x = x[~sin_id].reset_index(drop=True)
    for c in ["latitud", "longitud"]:
        x[c] = pd.to_numeric(x[c].astype("string").str.strip().str.replace(",", ".", regex=False), errors="coerce")
    # Coordenada a medias (latitud sin longitud o al revés): sin coordenada
    media = x.latitud.isna() | x.longitud.isna()
    x.loc[media, ["latitud", "longitud"]] = np.nan
    x = x.rename(columns={"codigo_edificio": "codigo_edificio_min"})
    x["codigo_edificio_min"] = x.codigo_edificio_min.astype("string").str.strip().replace("", pd.NA)
    x["fila_base"] = np.arange(len(x))
    return x, filtros


def escribir_entrada(y: pd.DataFrame, f: Path):
    """Deja una tabla en el formato (columnas en el orden de ENTRADA; las que no trae, vacías)."""
    y = y.copy()
    for c in ENTRADA:
        if c not in y:
            y[c] = pd.NA
    for c in [c for c in ENTRADA if c.startswith(("nivel_", "turno_"))]:
        v = y[c]
        if v.dtype == bool or str(v.dtype) == "boolean":
            y[c] = v.astype("Int64")
    f.parent.mkdir(parents=True, exist_ok=True)
    y[list(ENTRADA)].to_csv(f, index=False, encoding="utf-8")
    return f
