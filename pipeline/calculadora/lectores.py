"""Lectores por país: llevan la descarga del ministerio al formato de entrada (formato.ENTRADA).

Solo hacen falta si la base no llega ya en ese formato. Cada lector lee de <salida>/<corte>/crudo/<ISO>/ y replica
los filtros del script de CIMA del país (data/schools/AR/<ISO>/<ISO>_script.qmd o pipeline/01_build_cima.py):
sector público y educación común.

El Salvador sale de digital_learning_calculator/scripts/bases_2025.py (leer_slv) y bases_limpias.py (raw_slv).
Chile es nuevo (26 nov 2026) y sigue process_CHL de pipeline/01_build_cima.py.

Para un país nuevo: escribir leer_<iso>(crudo, datos) que devuelva una tabla con las columnas de formato.ENTRADA
(las que el archivo traiga) y agregarlo a LECTORES.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd


def norm(x):
    if not isinstance(x, str):
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().upper()).strip()


def num(s):
    """Número desde texto; quita espacios y la coma final."""
    if not pd.api.types.is_numeric_dtype(s):
        s = s.astype("string").str.strip().str.rstrip(",").str.strip()
    return pd.to_numeric(s, errors="coerce")


def _uno(crudo: Path, patron: str) -> Path:
    f = sorted(crudo.glob(patron))
    if not f:
        raise FileNotFoundError(f"No hay archivo {patron} en {crudo}")
    return f[-1]


# ---------------------------------------------------------------- El Salvador
def leer_slv(crudo: Path, datos: Path):
    """Matrícula por centro, grado y sexo (MINEDUCYT, xlsx) y coordenadas (centros_sv.csv), sector público.
    Nombre y dirección vacíos se completan con el padrón del georrepositorio (data/schools/AR/SLV/raw)."""
    x = pd.read_excel(_uno(crudo, "MATRICULA*.xlsx"), header=None, dtype=str)
    h = next(i for i in range(30) if norm(str(x.iloc[i, 0])) == "CODIGO")
    grado = x.iloc[h - 1].ffill().map(norm)
    campo = x.iloc[h].map(norm)
    d = x.iloc[h + 1:].reset_index(drop=True)
    d = d[d[0].notna() & d[8].map(norm).eq("PUBLICO")]

    def tot(patron):
        cols = [j for j in range(x.shape[1]) if campo[j] == "TOTAL" and re.search(patron, grado[j])]
        return d[cols].apply(num).sum(axis=1, min_count=1)
    mi = tot(r"^PARVULARIA [456]")
    mp = tot(r"^[1-6](ER|DO|RO|TO|MO|NO)? GRADO")
    mb = tot(r"^[7-9](ER|DO|RO|TO|MO|NO)? GRADO")
    ma = tot(r"BACH")
    c = pd.read_csv(_uno(crudo, "centros_sv.csv"), dtype=str, encoding="latin-1")
    c = c.drop_duplicates("codigo").set_index("codigo")
    d = d.join(c[["latitud", "longitud"]], on=0)
    total = pd.concat([mi, mp, mb, ma], axis=1).sum(axis=1, min_count=1)
    y = pd.DataFrame({
        "id_centro": d[0].astype("string").str.strip(), "nombre": d[1], "direccion": d[7],
        "adm1_decl": d[3], "adm2_decl": d[6], "latitud": num(d.latitud), "longitud": num(d.longitud),
        "sector": "publico", "nivel_inicial": (mi.fillna(0) > 0).astype(int),
        "nivel_primaria": (mp.fillna(0) > 0).astype(int), "nivel_secbaja": (mb.fillna(0) > 0).astype(int),
        "nivel_secalta": (ma.fillna(0) > 0).astype(int), "matricula_inicial": mi, "matricula_primaria": mp,
        "matricula_secbaja": mb, "matricula_secalta": ma, "matricula_total": total,
        "fuente": "MATRICULA-2024-POR-CE_GRADO-Y-SEXO_DOCENTES_publicar-oficial.xlsx y centros_sv.csv",
    }).reset_index(drop=True)
    raw = datos / "schools" / "AR" / "SLV" / "raw" / "CE_2024 El Salvador.xlsx"
    if raw.exists():
        s = pd.read_excel(raw, dtype=str, header=None, skiprows=2)
        s = s[s[0].notna()]
        llave = s[0].astype("string").str.strip().str.removesuffix(".0").str.lstrip("0")
        s = pd.DataFrame({"k": llave, "nombre": s[1], "direccion": s[6]}).drop_duplicates("k").set_index("k")
        k = y.id_centro.str.removesuffix(".0").str.lstrip("0")
        for col in ["nombre", "direccion"]:
            v = y[col].astype("string").str.strip()
            y[col] = y[col].where(v.notna() & v.ne(""), k.map(s[col]))
    return y


# ---------------------------------------------------------------- Chile
# Códigos de enseñanza (Anexo II del directorio): 10 parvularia; 110 básica; 310 a 910 media (HC y TP jóvenes).
# Como CIMA (01_build_cima.py, process_CHL): 110 marca primaria y secundaria baja; media marca secundaria alta.
ENS_MEDIA = {310, 410, 510, 610, 710, 810, 910}


def leer_chl(crudo: Path, datos: Path):
    """Directorio oficial de establecimientos (Mineduc, csv ;) y resumen de matrícula por unidad educativa (turnos).

    Filtro: ESTADO_ESTAB = 1 (funcionando) y COD_DEPE distinto de 4 (particular pagado). El particular subvencionado
    queda como público, igual que CIMA. Solo establecimientos con enseñanza 10, 110 o media de jóvenes.
    Sin dirección ni internet en el archivo. Matrícula: MAT_ENS_1 (parvularia), MAT_ENS_2 (básica regular, en
    matricula_basica porque no separa primaria de secundaria baja), MAT_ENS_5 + MAT_ENS_7 (media de jóvenes).
    Turno (resumen por UE): MAT_JOR_MA mañana; MAT_JOR_TA tarde; MAT_JOR_MT (mañana y tarde, jornada completa) marca
    las dos; MAT_JOR_VE (vespertina o nocturna) es otros."""
    d = pd.read_csv(_uno(crudo, "*Directorio_Oficial_EE*.csv"), sep=";", dtype=str, encoding="utf-8-sig")
    d = d.apply(lambda s: s.str.strip())
    ens = d[[c for c in d if re.fullmatch(r"ENS_\d+", c)]].apply(pd.to_numeric, errors="coerce")
    ini = ens.isin([10]).any(axis=1)
    bas = ens.isin([110]).any(axis=1)
    med = ens.isin(ENS_MEDIA).any(axis=1)
    mat = {k: num(d[f"MAT_ENS_{k}"]) for k in (1, 2, 5, 7)}
    secalta = mat[5].add(mat[7], fill_value=0)
    # El archivo trae la región abreviada (AYP); el nombre sale de los límites del BID por código (CL01 a CL16).
    # adm2_decl es la comuna (sirve para geocodificar); la revisión compara por código de provincia (adm2_cod).
    region = d.NOM_REG_RBD_A
    try:
        import shapefile
        sf = shapefile.Reader(str(datos / "bounderys" / "LAC" / "level 1" / "lac-level-1.shp"), encoding="latin-1")
        campos = [f[0] for f in sf.fields[1:]]
        nombres = {r["ADM1_PCODE"]: r["ADM1_EN"] for r in (dict(zip(campos, x)) for x in sf.iterRecords())
                   if r["ADM0_PCODE"] == "CHL"}
        cod = "CL" + d.COD_REG_RBD.str.zfill(2)
        region = cod.map(nombres).fillna(d.NOM_REG_RBD_A)
    except Exception:  # sin los límites del BID queda la abreviatura
        pass
    y = pd.DataFrame({
        "id_centro": d.RBD, "nombre": d.NOM_RBD, "adm1_decl": region, "adm2_decl": d.NOM_COM_RBD,
        "adm1_cod": d.COD_REG_RBD, "adm2_cod": d.COD_PRO_RBD,
        "latitud": num(d.LATITUD.str.replace(",", ".", regex=False)),
        "longitud": num(d.LONGITUD.str.replace(",", ".", regex=False)),
        "sector": np.where(d.COD_DEPE.eq("4"), "privado", "publico"),
        "modalidad": np.where(ini | bas | med, "comun", "otra"),
        "estado": np.where(d.ESTADO_ESTAB.eq("1"), "activa", "cerrada"),
        "nivel_inicial": ini.astype(int), "nivel_primaria": bas.astype(int), "nivel_secbaja": bas.astype(int),
        "nivel_secalta": med.astype(int),
        "matricula_inicial": mat[1], "matricula_basica": mat[2], "matricula_secalta": secalta,
        "matricula_total": mat[1].add(mat[2], fill_value=0).add(secalta, fill_value=0),
        "fuente": "Directorio_Oficial_EE_2026 (Mineduc)", "fecha_corte": "2026-04-30",
    })
    ue = sorted(crudo.glob("*Resumen_matr*UE*.csv"))
    if ue:
        u = pd.read_csv(ue[-1], sep=";", dtype=str, encoding="utf-8-sig")
        u = u[pd.to_numeric(u.COD_ENSE, errors="coerce").isin({10, 110} | ENS_MEDIA)]
        j = u[["MAT_JOR_MA", "MAT_JOR_TA", "MAT_JOR_MT", "MAT_JOR_VE"]].apply(num).fillna(0).gt(0)
        j["RBD"] = u.RBD.str.strip()
        t = j.groupby("RBD").any()
        y["turno_manana"] = y.id_centro.map(t.MAT_JOR_MA | t.MAT_JOR_MT)
        y["turno_tarde"] = y.id_centro.map(t.MAT_JOR_TA | t.MAT_JOR_MT)
        y["turno_otros"] = y.id_centro.map(t.MAT_JOR_VE)
        for c in ["turno_manana", "turno_tarde", "turno_otros"]:
            y[c] = y[c].astype("boolean").astype("Int64")
    return y


LECTORES = {"SLV": leer_slv, "CHL": leer_chl}
