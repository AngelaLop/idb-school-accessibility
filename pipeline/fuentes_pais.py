"""Lector general de bases nuevas por diccionario (FUENTES_PAIS en pipeline/constants.py).

Devuelve una tabla en el formato estándar (pipeline/calculadora/formato.py, ENTRADA): una fila por institución (o por
fila del archivo; el Step 01 las junta), públicas y privadas, con `sector` = publico / privado.

El lector "general" hace lo que dice el diccionario: leer el archivo, filtrar, marcar el sector, renombrar columnas,
armar niveles y matrícula. Lo que el diccionario no cubre va en una función corta por país (LECTORES y EXTRAS),
traída de digital_learning_calculator/scripts/bases_2025.py. Los nombres de archivo salen siempre del diccionario.

Archivos: data/schools/AR/<ISO>/raw/<corte>/ (DATA_ROOT de pipeline/_paths.py).
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline._paths import DATA_ROOT
from pipeline.constants import COUNTRY_BBOX, FUENTES_PAIS

NIVELES = ["nivel_inicial", "nivel_primaria", "nivel_secbaja", "nivel_secalta"]


# ---------------------------------------------------------------- utilidades
def norm(x):
    if not isinstance(x, str):
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().upper()).strip()


def num(s):
    """Número desde texto; quita espacios y la coma final ("18.032553,")."""
    if not pd.api.types.is_numeric_dtype(s):
        s = s.astype("string").str.strip().str.rstrip(",").str.strip()
    return pd.to_numeric(s, errors="coerce")


def carpeta(iso: str, datos: Path = DATA_ROOT) -> Path:
    return datos / "schools" / "AR" / iso / "raw" / FUENTES_PAIS[iso]["corte"]


def _unicos(nombres):
    """Nombres de columna repetidos con sufijo .1, .2 (como pandas): la primera aparición queda sin sufijo."""
    vistos, out = {}, []
    for n in nombres:
        n = str(n).strip()
        if n in vistos:
            vistos[n] += 1
            out.append(f"{n}.{vistos[n]}")
        else:
            vistos[n] = 0
            out.append(n)
    return out


def leer_tabla(f: Path, lectura: dict) -> pd.DataFrame:
    tipo = lectura.get("tipo") or {".csv": "csv", ".xlsx": "excel", ".xls": "excel", ".dbf": "dbf"}[f.suffix.lower()]
    enc = lectura.get("encabezado", 0)
    if tipo == "dbf":
        from dbfread import DBF
        x = pd.DataFrame(iter(DBF(f, encoding=lectura.get("encoding", "latin-1"))))
    elif tipo == "csv":
        x = pd.read_csv(f, dtype=str, sep=lectura.get("separador", ","), encoding=lectura.get("encoding", "utf-8"),
                        low_memory=False)
    else:
        hoja = lectura.get("hoja", 0)
        if isinstance(enc, str):  # fila que contiene este texto
            crudo = pd.read_excel(f, sheet_name=hoja, header=None, dtype=str)
            h = next(i for i in range(min(40, len(crudo))) if enc in crudo.iloc[i].astype(str).tolist())
            x = crudo.iloc[h + 1:].reset_index(drop=True)
            x.columns = _unicos(crudo.iloc[h].tolist())
        else:
            x = pd.read_excel(f, sheet_name=hoja, header=enc, dtype=str)
    if lectura.get("normalizar"):
        x.columns = [norm(str(c)) for c in x.columns]
    return x


def _filtrar(x, filtros):
    ok = pd.Series(True, index=x.index)
    for col, regla in (filtros or {}).items():
        v = x[col].astype("string").str.strip()
        if isinstance(regla, dict) and "empieza" in regla:
            ok &= v.fillna("").str.startswith(regla["empieza"])
        elif isinstance(regla, dict) and "no" in regla:
            ok &= ~v.isin(regla["no"])
        else:
            ok &= v.isin(regla)
    return x[ok]


def _sector(x, regla):
    """publico / privado según el diccionario."""
    if regla.get("solo_publico"):
        return pd.Series("publico", index=x.index)
    v = x[regla["columna"]].astype("string").str.strip().map(lambda s: norm(s) if isinstance(s, str) else "")
    if "publico" in regla:
        es = v.isin([norm(p) for p in regla["publico"]])
    else:
        es = ~v.isin([norm(p) for p in regla["privado"]])
    return pd.Series(np.where(es, "publico", "privado"), index=x.index)


def _nivel(x, regla):
    (tipo, arg), = regla.items()
    if tipo == "marca":
        return pd.concat([x[c].astype("string").str.strip().eq("1") for c in arg], axis=1).any(axis=1).fillna(False)
    if tipo == "valor":
        col, valores = arg
        return x[col].astype("string").str.strip().isin(valores).fillna(False)
    if tipo == "contiene":
        col, patron = arg
        return x[col].map(norm).str.contains(patron)
    if tipo == "codigos":
        patron, codigos = arg
        cols = [c for c in x if re.fullmatch(patron, str(c))]
        return x[cols].apply(pd.to_numeric, errors="coerce").isin(codigos).any(axis=1)
    raise ValueError(f"regla de nivel desconocida: {regla}")


def _suma(x, cols):
    cols = [cols] if isinstance(cols, str) else cols
    return pd.concat([num(x[c]) for c in cols], axis=1).sum(axis=1, min_count=1)


def _cerrar(y, cfg):
    """Tipos y columnas fijas de la salida."""
    y = y.copy()
    y["id_centro"] = y.id_centro.astype("string").str.strip()
    for k in ["latitud", "longitud"]:
        if k not in y:
            y[k] = np.nan
    for k in NIVELES:
        y[k] = y[k].astype("boolean").fillna(False).astype(int) if k in y else 0
    for k in ["fuente", "fecha_corte"]:
        if k not in y or y[k].isna().all():
            y[k] = cfg.get(k, pd.NA)
    return y.reset_index(drop=True)


# ---------------------------------------------------------------- lector general
def leer_general(cfg, d: Path):
    x = leer_tabla(d / cfg["archivos"]["principal"], cfg.get("lectura", {}))
    x = x.apply(lambda s: s.str.strip() if s.dtype == object or str(s.dtype) in ("string", "str") else s)
    x = _filtrar(x, cfg.get("filtros"))
    y = pd.DataFrame({k: x[v] for k, v in cfg.get("columnas", {}).items()}, index=x.index)
    y["sector"] = _sector(x, cfg["sector"])
    for k, regla in cfg.get("niveles", {}).items():
        y[k] = _nivel(x, regla)
    for k, cols in cfg.get("matricula", {}).items():
        y[k] = _suma(x, cols)
    dec = cfg.get("coordenada", {}).get("decimal")
    for c in ["latitud", "longitud"]:
        if c in y:
            v = y[c].astype("string")
            y[c] = num(v.str.replace(dec, ".", regex=False) if dec else v)
    if cfg.get("solo_con_nivel"):
        y = y[y[[k for k in NIVELES if k in y]].any(axis=1)]
        x = x.loc[y.index]
    if cfg.get("unico"):
        y = y.drop_duplicates("id_centro")
        x = x.loc[y.index]
    if cfg.get("extra"):
        y = EXTRAS[cfg["extra"]](y, x, cfg, d)
    return y


# ---------------------------------------------------------------- extras (después del lector general)
def chl_region_y_turnos(y, x, cfg, d):
    """Nombre de la región desde los límites del BID por código (CL01 a CL16; el archivo la trae abreviada) y turnos
    del resumen de matrícula por unidad educativa: MA mañana, TA tarde, MT (jornada completa) las dos, VE otros."""
    y = y.copy()
    y["adm1_decl"] = x.NOM_REG_RBD_A
    try:
        import shapefile
        sf = shapefile.Reader(str(DATA_ROOT / "bounderys" / "LAC" / "level 1" / "lac-level-1.shp"), encoding="latin-1")
        campos = [f[0] for f in sf.fields[1:]]
        nombres = {r["ADM1_PCODE"]: r["ADM1_EN"] for r in (dict(zip(campos, v)) for v in sf.iterRecords())
                   if r["ADM0_PCODE"] == "CHL"}
        y["adm1_decl"] = ("CL" + x.COD_REG_RBD.str.zfill(2)).map(nombres).fillna(x.NOM_REG_RBD_A)
    except Exception:
        pass
    f = d / cfg["archivos"].get("turnos", "")
    if cfg["archivos"].get("turnos") and f.exists():
        u = pd.read_csv(f, sep=";", dtype=str, encoding="utf-8-sig")
        media = set(cfg["niveles"]["nivel_secalta"]["codigos"][1])
        u = u[pd.to_numeric(u.COD_ENSE, errors="coerce").isin({10, 110} | media)]
        j = u[["MAT_JOR_MA", "MAT_JOR_TA", "MAT_JOR_MT", "MAT_JOR_VE"]].apply(num).fillna(0).gt(0)
        j["RBD"] = u.RBD.str.strip()
        t = j.groupby("RBD").any()
        y["turno_manana"] = y.id_centro.map(t.MAT_JOR_MA | t.MAT_JOR_MT)
        y["turno_tarde"] = y.id_centro.map(t.MAT_JOR_TA | t.MAT_JOR_MT)
        y["turno_otros"] = y.id_centro.map(t.MAT_JOR_VE)
        for c in ["turno_manana", "turno_tarde", "turno_otros"]:
            y[c] = y[c].astype("boolean").astype("Int64")
    return y


def ecu_matricula_web(y, x, cfg, d):
    """Matrícula de la página de cada escuela (digital_learning_calculator/scripts/ecu_matricula_web.py): inicial,
    básica (1.º a 10.º, sin separar) y bachillerato; total_estudiantes del archivo corta en 997."""
    y = y.copy()
    f = d / cfg["archivos"].get("matricula_web", "")
    if cfg["archivos"].get("matricula_web") and f.exists():
        w = pd.read_csv(f, dtype=str)
        w = w[w.estado_lectura.eq("ok")].drop_duplicates("amie").set_index("amie")
        g = lambda k: num(y.id_centro.map(w[k]))  # noqa: E731
        y["matricula_inicial"], y["matricula_basica"], y["matricula_secalta"] = (
            g("estudiantes_inicial"), g("estudiantes_egb"), g("estudiantes_bach"))
        y["matricula_total"] = y[["matricula_inicial", "matricula_basica", "matricula_secalta"]].sum(axis=1, min_count=1)
    return y


EXTRAS = {"chl_region_y_turnos": chl_region_y_turnos, "ecu_matricula_web": ecu_matricula_web}


# ---------------------------------------------------------------- lectores propios (lo que el diccionario no cubre)
def col_c600(cfg, d):
    """Censo C600 del DANE: cuatro tablas por sede (carátula, servicio, matrícula, TIC). Sin CLEI (nivel 05) ni
    jornada 1. Sin coordenada: se toma de la base CIMA anterior por código."""
    a = cfg["archivos"]
    car = pd.read_csv(d / a["principal"], dtype=str,
                      usecols=["SEDE_CODIGO", "ESTADO_ID", "NOVEDAD_ID", "SECTOR_ID", "SEDE_NOMBRE", "SEDE_DIRECCION",
                               "DEPTO", "MUNI", "CODIGOINTERNODEPTO", "CODIGOINTERNOMUNI"])
    car = _filtrar(car, cfg["filtros"])
    car["sector"] = _sector(car, cfg["sector"])
    ca = pd.read_csv(d / a["servicio"], dtype=str,
                     usecols=["SEDE_CODIGO", "JORNADA_CODIGO", "JORNADA_NOMBRE", "NIVELENSE_CODIGO"])
    ca = ca[ca.NIVELENSE_CODIGO.ne("05") & ca.JORNADA_CODIGO.ne("1")]
    niv = ca.assign(i=ca.NIVELENSE_CODIGO.eq("01"), p=ca.NIVELENSE_CODIGO.eq("02"), b=ca.NIVELENSE_CODIGO.eq("03"),
                    a=ca.NIVELENSE_CODIGO.eq("04"), m=ca.JORNADA_NOMBRE.eq("Mañana"), t=ca.JORNADA_NOMBRE.eq("Tarde"),
                    o=~ca.JORNADA_NOMBRE.isin(["Mañana", "Tarde"])).groupby("SEDE_CODIGO")[list("ipbamto")].max()
    ma = pd.read_csv(d / a["matricula"], dtype=str,
                     usecols=["SEDE_CODIGO", "JORNADA_CODIGO", "NIVELENSE_CODIGO", "SEDEALUM_CANTIDAD"])
    ma = ma[ma.NIVELENSE_CODIGO.ne("05") & ma.JORNADA_CODIGO.ne("1")]
    ma["n"] = num(ma.SEDEALUM_CANTIDAD)
    mt = ma.pivot_table(index="SEDE_CODIGO", columns="NIVELENSE_CODIGO", values="n", aggfunc="sum")
    tic = pd.read_csv(d / a["tic"], dtype=str, usecols=["SEDE_CODIGO", "SEDETE_INTERNET"])
    tic = tic.drop_duplicates("SEDE_CODIGO").set_index("SEDE_CODIGO")
    x = car.drop_duplicates("SEDE_CODIGO").set_index("SEDE_CODIGO").join(niv).join(mt).join(tic)
    f = lambda k: x[k].fillna(False).astype(bool)  # noqa: E731
    m = lambda k: x[k] if k in x else np.nan  # noqa: E731
    return pd.DataFrame({
        "id_centro": x.index, "nombre": x.SEDE_NOMBRE, "direccion": x.SEDE_DIRECCION, "latitud": np.nan,
        "longitud": np.nan, "adm1_decl": x.DEPTO, "adm2_decl": x.MUNI, "adm1_cod": x.CODIGOINTERNODEPTO,
        "adm2_cod": x.CODIGOINTERNOMUNI, "sector": x.sector, "nivel_inicial": f("i"), "nivel_primaria": f("p"),
        "nivel_secbaja": f("b"), "nivel_secalta": f("a"), "turno_manana": x.m, "turno_tarde": x.t, "turno_otros": x.o,
        "matricula_inicial": m("01"), "matricula_primaria": m("02"), "matricula_secbaja": m("03"),
        "matricula_secalta": m("04"),
        "matricula_total": x[[k for k in ["01", "02", "03", "04"] if k in x]].sum(axis=1, min_count=1),
        "internet": x.SEDETE_INTERNET.map({"1": "1", "0": "0"})})


def cri_nomina(cfg, d):
    """Nómina de centros 2026 y georreferencia (por CODSABER). Código: CODPRES, o CODSABER si CODPRES es 0000 o se
    repite dentro del sector. Niveles por la matrícula de cada ciclo."""
    x = leer_tabla(d / cfg["archivos"]["principal"], cfg["lectura"])
    x["sector"] = _sector(x, cfg["sector"])
    rep = x.groupby("sector").CODPRES.transform(lambda s: s.duplicated(keep=False)) | \
        x.CODPRES.fillna("0000").str.strip().eq("0000")
    x = x.assign(id=x.CODPRES.where(~rep, x.CODSABER))
    g = leer_tabla(d / cfg["archivos"]["georreferencia"], {"tipo": "excel", "normalizar": True})
    g = g.drop_duplicates("CODSABER").set_index("CODSABER")
    x = x.join(g[["LAT", "LON", "DIRECCION"]], on="CODSABER")
    cmi, c12 = "CICLO MATERNO INFANTIL Y CICLO DE TRANSICION", "I Y II CICLOS EDUCACION GENERAL BASICA"
    c3, ct = "III CICLO Y EDUCACION DIVERSIFICADA", "EDUCACION TECNICA"
    mi, mp, ms, mt = num(x[cmi]), num(x[c12]), num(x[c3]), num(x[ct])
    sec = ms.fillna(0) + mt.fillna(0)
    return pd.DataFrame({
        "id_centro": x.id, "nombre": x.NOMBRE, "direccion": x.DIRECCION, "latitud": num(x.LAT),
        "longitud": num(x.LON), "adm1_decl": x.PROVINCIA, "adm2_decl": x.CANTON, "sector": x.sector,
        "nivel_inicial": mi.fillna(0) > 0, "nivel_primaria": mp.fillna(0) > 0, "nivel_secbaja": sec > 0,
        "nivel_secalta": sec > 0, "matricula_inicial": mi, "matricula_primaria": mp,
        "matricula_secbaja": sec.where(ms.notna() | mt.notna()),
        "matricula_total": pd.concat([mi, mp, ms, mt], axis=1).sum(axis=1, min_count=1)})


def _coord_dom(lat, lon):
    """El par "latitud,longitud" viene cortado entre las dos celdas ("17.7995,-7" y "1.3944" son 17.7995, -71.3944):
    se pegan las dos celdas y se parte en la coma. Fuera del recuadro del país: sin coordenada."""
    a, b = lat.astype("string").str.strip().fillna(""), lon.astype("string").str.strip().fillna("")
    t = (a + b).where((a + b).str.contains(","), a + "," + b)
    par = t.str.split(",", n=1)
    la, lo = num(par.str[0]), num(par.str[1].str.replace(",", "", regex=False))
    y0, y1, x0, x1 = COUNTRY_BBOX["DOM"]
    malo = (a.eq("") & b.eq("")) | ~(la.between(y0, y1) & lo.between(x0, x1))
    return la.mask(malo), lo.mask(malo)


def dom_centros(cfg, d):
    """Una fila por centro y nivel: se junta por código; planta física = código de edificio."""
    x = leer_tabla(d / cfg["archivos"]["principal"], cfg["lectura"])
    x = _filtrar(x, cfg["filtros"])
    lat, lon = _coord_dom(x["COORDENADAS LATITUD"], x["COORDENADAS LONGITUD"])
    x = x.assign(id=x.CENTROS.str.split(" - ").str[0].str.strip(), nombre=x.CENTROS.str.split(" - ", n=1).str[1],
                 la=lat, lo=lon, plt=x["PLANTA FISICA"].str.split(" - ").str[0].str.strip(), niv=x.NIVEL.map(norm),
                 mat=num(x.MATRICULA), sector=_sector(x, cfg["sector"]))
    g = x.groupby("id", sort=False)
    y = g.agg(nombre=("nombre", "first"), plt=("plt", "first"), lat=("la", "first"), lon=("lo", "first"),
              niv=("niv", lambda s: " ".join(s.dropna())), prov=("PROVINCIA", "first"), sector=("sector", "first"),
              mat=("mat", lambda s: s.sum(min_count=1)))
    return pd.DataFrame({
        "id_centro": y.index, "nombre": y.nombre, "latitud": num(y.lat), "longitud": num(y.lon), "adm2_decl": y.prov,
        "sector": y.sector, "nivel_inicial": y.niv.str.contains("INICIAL"),
        "nivel_primaria": y.niv.str.contains("PRIMARI"), "nivel_secbaja": y.niv.str.contains("SECUNDARI"),
        "nivel_secalta": y.niv.str.contains("SECUNDARI"), "matricula_total": y.mat, "codigo_edificio": y.plt})


def pan_centros(cfg, d):
    """Centros 2026 de MEDUCA: subsistema regular, activos. La región escolar no es la provincia."""
    p = leer_tabla(d / cfg["archivos"]["principal"], cfg["lectura"])
    p = _filtrar(p, cfg["filtros"])
    o = p.OFERTA_ACADEMICA.map(norm)
    mi = num(p.MT_INICIAL).fillna(0) + num(p.MT_PREESCOLAR).fillna(0)
    mp, mb, ma = num(p.PRIMARIA), num(p.PREMEDIA), num(p.MEDIA)
    y = pd.DataFrame({
        "id_centro": p.CODIGO_SIACE, "nombre": p.NOMBRE_CENTRO, "latitud": num(p.Y), "longitud": num(p.X),
        "adm1_decl": p.REGION_ESCOLAR.str.replace(r"^\d+\.\s*", "", regex=True), "adm2_decl": p.DISTRITO,
        "sector": _sector(p, cfg["sector"]),
        "nivel_inicial": o.str.contains("INICIAL|PREESCOLAR") | (mi > 0),
        "nivel_primaria": o.str.contains("PRIMARIA") | (mp.fillna(0) > 0),
        "nivel_secbaja": o.str.contains("PREMEDIA") | (mb.fillna(0) > 0),
        "nivel_secalta": o.str.contains(r"\bMEDIA ") | o.str.endswith("MEDIA") & ~o.str.endswith("PREMEDIA") |
        (ma.fillna(0) > 0),
        "matricula_inicial": mi, "matricula_primaria": mp, "matricula_secbaja": mb, "matricula_secalta": ma,
        "matricula_total": num(p.MAT_2026),
        "internet": p.T10_INTERNET.fillna("").str.strip().eq("SI").map({True: "1", False: "0"})})
    return y.drop_duplicates()


def per_padron(cfg, d):
    """Padrón 2025 y matrícula del cuadro C201 (D01 a D30). Secundaria: grados 1 y 2 (D01 a D04) a secundaria baja,
    3 a 5 (D05 a D10) a secundaria alta. Local escolar (CODLOCAL) = código de edificio."""
    p = leer_tabla(d / cfg["archivos"]["principal"], cfg["lectura"])
    p = _filtrar(p, cfg["filtros"])
    p["sector"] = _sector(p, cfg["sector"])
    m = leer_tabla(d / cfg["archivos"]["matricula"], cfg["lectura"])
    m = m[m.NIV_MOD.isin(cfg["filtros"]["NIV_MOD"]) & m.CUADRO.eq("C201")].copy()
    m["tot"] = m[[f"D{i:02d}" for i in range(1, 31)]].apply(num).sum(axis=1)
    m["bj"] = m[["D01", "D02", "D03", "D04"]].apply(num).sum(axis=1).where(m.NIV_MOD.eq("F0"), 0)
    m["al"] = m[["D05", "D06", "D07", "D08", "D09", "D10"]].apply(num).sum(axis=1).where(m.NIV_MOD.eq("F0"), 0)
    mm = m.groupby("COD_MOD").agg(tot=("tot", "sum"), bj=("bj", "sum"), al=("al", "sum"),
                                 man=("TIPDATO", lambda s: s.eq("01").any()), tar=("TIPDATO", lambda s: s.eq("02").any()))
    p = p.join(mm, on="COD_MOD")
    f0 = p.NIV_MOD.eq("F0")
    sin_m = p.tot.isna()
    tur = lambda k: p[k].where(~sin_m).astype("boolean")  # noqa: E731
    return pd.DataFrame({
        "id_centro": p.COD_MOD, "nombre": p.CEN_EDU, "direccion": p.DIR_CEN, "latitud": num(p.NLAT_IE),
        "longitud": num(p.NLONG_IE), "adm1_decl": p.D_DPTO, "adm2_decl": p.D_PROV, "sector": p.sector,
        "nivel_inicial": p.NIV_MOD.isin(["A2", "A3"]), "nivel_primaria": p.NIV_MOD.eq("B0"),
        "nivel_secbaja": f0 & (sin_m | (p.bj.fillna(0) > 0)), "nivel_secalta": f0 & (sin_m | (p.al.fillna(0) > 0)),
        "matricula_inicial": p.tot.where(p.NIV_MOD.isin(["A2", "A3"])),
        "matricula_primaria": p.tot.where(p.NIV_MOD.eq("B0")), "matricula_secbaja": p.bj.where(f0),
        "matricula_secalta": p.al.where(f0), "matricula_total": p.tot, "turno_manana": tur("man"),
        "turno_tarde": tur("tar"), "codigo_edificio": p.CODLOCAL.astype("string").str.strip()})


def slv_matricula(cfg, d):
    """Matrícula por centro, grado y sexo (encabezado en dos filas: grado y campo) y coordenadas por código. Nombre y
    dirección vacíos se completan con el padrón del georrepositorio (raw/CE_2024 El Salvador.xlsx)."""
    a = cfg["archivos"]
    x = pd.read_excel(d / a["principal"], header=None, dtype=str)
    h = next(i for i in range(30) if norm(str(x.iloc[i, 0])) == "CODIGO")
    grado = x.iloc[h - 1].ffill().map(norm)
    campo = x.iloc[h].map(norm)
    t = x.iloc[h + 1:].reset_index(drop=True)
    sec = t[cfg["sector"]["columna"]].map(norm)
    t = t[t[0].notna() & sec.isin(["PUBLICO", "PRIVADO"])]

    def tot(patron):
        cols = [j for j in range(x.shape[1]) if campo[j] == "TOTAL" and re.search(patron, grado[j])]
        return t[cols].apply(num).sum(axis=1, min_count=1)
    mi, mp = tot(r"^PARVULARIA [456]"), tot(r"^[1-6](ER|DO|RO|TO|MO|NO)? GRADO")
    mb, ma = tot(r"^[7-9](ER|DO|RO|TO|MO|NO)? GRADO"), tot(r"BACH")
    c = pd.read_csv(d / a["coordenadas"], dtype=str, encoding="latin-1").drop_duplicates("codigo").set_index("codigo")
    t = t.join(c[["latitud", "longitud"]], on=0)
    y = pd.DataFrame({
        "id_centro": t[0].astype("string").str.strip(), "nombre": t[1], "direccion": t[7], "adm1_decl": t[3],
        "adm2_decl": t[6], "latitud": num(t.latitud), "longitud": num(t.longitud),
        "sector": np.where(t[cfg["sector"]["columna"]].map(norm).eq("PUBLICO"), "publico", "privado"),
        "nivel_inicial": mi.fillna(0) > 0, "nivel_primaria": mp.fillna(0) > 0, "nivel_secbaja": mb.fillna(0) > 0,
        "nivel_secalta": ma.fillna(0) > 0, "matricula_inicial": mi, "matricula_primaria": mp,
        "matricula_secbaja": mb, "matricula_secalta": ma,
        "matricula_total": pd.concat([mi, mp, mb, ma], axis=1).sum(axis=1, min_count=1)})
    raw = d / a["padron_cima"]
    if raw.exists():
        s = pd.read_excel(raw, dtype=str, header=None, skiprows=2)
        s = s[s[0].notna()]
        k = s[0].astype("string").str.strip().str.removesuffix(".0").str.lstrip("0")
        s = pd.DataFrame({"k": k, "nombre": s[1], "direccion": s[6]}).drop_duplicates("k").set_index("k")
        ky = y.id_centro.str.removesuffix(".0").str.lstrip("0")
        for col in ["nombre", "direccion"]:
            v = y[col].astype("string").str.strip()
            y[col] = y[col].where(v.notna() & v.ne(""), ky.map(s[col]))
    return y


def ury_hojas(cfg, d):
    """Tres hojas: escuelas_jardines (DGEIP, sin escuela especial), liceos (una fila por grado y plan, centro =
    Ruee_Calculado) y escuelas_tecnicas (una fila por curso, centro = Ruee; solo con educación media). Los códigos
    de las tres hojas no se cruzan. Las hojas de secundaria no traen matrícula ni turno descrito (liceos)."""
    x = pd.read_excel(d / cfg["archivos"]["principal"], sheet_name=None, dtype=str)
    u = x["escuelas_jardines"]
    t = u.Tipo_de_Educacion.map(norm)
    u = u[u.Subsistema.eq("DGEIP") & ~t.eq("ESCUELA ESPECIAL")]
    t, tu = u.Tipo_de_Educacion.map(norm), u.Turno.map(norm)
    prim = pd.DataFrame({
        "id_centro": u.RUEE, "nombre": u.Nombre, "direccion": (u.Direccion.fillna("") + " " + u.NroPuerta.fillna("")).str.strip(),
        "latitud": num(u.lat), "longitud": num(u.lon), "adm1_decl": u.Departamento,
        "nivel_inicial": t.eq("JARDIN DE INFANTES"), "nivel_primaria": t.eq("ESCUELAS COMUNES"),
        "nivel_secbaja": False, "nivel_secalta": False, "matricula_total": num(u.MatrIcula),
        "turno_manana": tu.isin(["MATUTINO", "DOBLE TURNO"]), "turno_tarde": tu.isin(["VESPERTINO", "DOBLE TURNO"]),
        "turno_otros": tu.isin(["TIEMPO COMPLETO", "EXTENDIDO", "ESPECIAL"])})
    li = x["liceos"].copy()
    li["cb"], li["bach"] = li.OFERTA_CICLOBASICO.eq("1"), li.OFERTA_BACHILLERGRAL.eq("1")
    li["dir"] = (li.Calle.fillna("") + " " + li.Nro_de_puerta.fillna("")).str.strip()
    g = li.groupby("Ruee_Calculado").agg(nombre=("Nombre", "first"), dir=("dir", "first"), lat=("lat", "first"),
                                         lon=("lon", "first"), dep=("Departamento", "first"), cb=("cb", "any"),
                                         bach=("bach", "any")).reset_index()
    lic = pd.DataFrame({
        "id_centro": g.Ruee_Calculado, "nombre": g.nombre, "direccion": g.dir, "latitud": num(g.lat),
        "longitud": num(g.lon), "adm1_decl": g.dep, "nivel_inicial": False, "nivel_primaria": False,
        "nivel_secbaja": g.cb, "nivel_secalta": g.bach, "matricula_total": np.nan})
    te = x["escuelas_tecnicas"].copy()
    niv, tt = te.Descripcion_Nivel.map(norm), te.TurnoDescripcion.map(norm)
    te["mb"], te["ms"] = niv.eq("EDUCACION MEDIA BASICA"), niv.eq("EDUCACION MEDIA SUPERIOR")
    te["tm"], te["tv"] = tt.str.contains("MATUTINO|DOBLE"), tt.str.contains("VESPERTINO|DOBLE")
    te["to"] = tt.str.contains("NOCTURNO")
    te["dir"] = (te.Calle.fillna("") + " " + te.NroPuerta.fillna("")).str.strip()
    g = te.groupby("Ruee").agg(nombre=("Descripcion_Escuela", "first"), dir=("dir", "first"), lat=("lat", "first"),
                               lon=("lon", "first"), dep=("Departamento", "first"), mb=("mb", "any"), ms=("ms", "any"),
                               tm=("tm", "any"), tv=("tv", "any"), to=("to", "any")).reset_index()
    g = g[g.mb | g.ms]
    utu = pd.DataFrame({
        "id_centro": g.Ruee, "nombre": g.nombre, "direccion": g.dir, "latitud": num(g.lat), "longitud": num(g.lon),
        "adm1_decl": g.dep, "nivel_inicial": False, "nivel_primaria": False, "nivel_secbaja": g.mb,
        "nivel_secalta": g.ms, "matricula_total": np.nan, "turno_manana": g.tm, "turno_tarde": g.tv,
        "turno_otros": g.to})
    y = pd.concat([prim, lic, utu], ignore_index=True)
    y["sector"] = "publico"
    return y


def estandar(cfg, d):
    """Base que ya llega en el formato estándar (pipeline/calculadora/formato.py, ENTRADA): un csv UTF-8 por país,
    una fila por institución, con los nombres de columna fijos. No hace falta configurar columnas: el diccionario
    solo dice el archivo. Se quedan las filas de modalidad común (o vacía) y activas (o vacía)."""
    from pipeline.calculadora.formato import ENTRADA, PRIVADO, PUBLICO
    x = pd.read_csv(d / cfg["archivos"]["principal"], dtype=str, encoding="utf-8-sig", keep_default_na=False,
                    na_values=[""])
    faltan = [c for c, (oblig, _) in ENTRADA.items() if oblig and c not in x]
    if faltan:
        raise ValueError(f"{cfg['archivos']['principal']}: faltan columnas obligatorias {faltan}")
    for c in ENTRADA:
        if c not in x:
            x[c] = pd.NA
    mod = x.modalidad.astype("string").str.strip().str.lower()
    est = x.estado.astype("string").str.strip().str.lower()
    x = x[(mod.isna() | mod.isin(["comun", "común", "regular"])) & (est.isna() | est.isin(["activa", "activo", "1"]))]
    sec = x.sector.astype("string").str.strip().str.lower()
    x = x.assign(sector=np.where(sec.isin(PRIVADO), "privado", "publico"))
    for c in ["latitud", "longitud"]:
        x[c] = num(x[c].astype("string").str.replace(",", ".", regex=False))
    return x.rename(columns={})


LECTORES = {"general": leer_general, "estandar": estandar, "col_c600": col_c600, "cri_nomina": cri_nomina, "dom_centros": dom_centros,
            "pan_centros": pan_centros, "per_padron": per_padron, "slv_matricula": slv_matricula,
            "ury_hojas": ury_hojas}


def faltantes(iso: str, datos: Path = DATA_ROOT) -> list:
    """Archivos de FUENTES_PAIS[iso]['archivos'] que no están en raw/<corte>/ (rutas relativas a esa carpeta)."""
    d = carpeta(iso, datos)
    return [v for v in FUENTES_PAIS[iso]["archivos"].values() if not (d / v).exists()]


def en_carpeta(iso: str, datos: Path = DATA_ROOT) -> list:
    """Archivos que hay en raw/<corte>/, sin el .gitkeep de la estructura del repositorio."""
    d = carpeta(iso, datos)
    return sorted(p.name for p in d.iterdir() if p.name != ".gitkeep") if d.is_dir() else []


def estado(iso: str, datos: Path = DATA_ROOT) -> str:
    """Qué hace el Step 01 con el país.

    'fuera': no está en FUENTES_PAIS o tiene "correr": False (usa process_<ISO>).
    'vacia': raw/<corte>/ no tiene archivos (usa process_<ISO>).
    'incompleta': raw/<corte>/ tiene archivos pero falta alguno de los declarados (el Step 01 se detiene).
    'lista': están todos los archivos declarados (lector por diccionario)."""
    cfg = FUENTES_PAIS.get(iso)
    if not cfg or not cfg.get("correr", True):
        return "fuera"
    if not en_carpeta(iso, datos):
        return "vacia"
    return "incompleta" if faltantes(iso, datos) else "lista"


def disponible(iso: str, datos: Path = DATA_ROOT) -> bool:
    """El país tiene entrada en FUENTES_PAIS, se corre y están todos sus archivos en raw/<corte>/."""
    return estado(iso, datos) == "lista"


def _llave(s, iso):
    """Código comparable entre cortes: sin espacios, sin '.0', sin ceros a la izquierda; Perú sin el anexo."""
    s = s.astype("string").str.strip().str.removesuffix(".0")
    if iso == "PER":
        s = s.str.replace(r"-\d+$", "", regex=True)
    return s.str.lstrip("0").replace("", "0")


def construir_cima(iso: str, datos: Path = DATA_ROOT):
    """Base CIMA (esquema SCHEMA) y atributos (ATRIBUTOS_COLUMNS) de la base nueva, K-12, públicas y privadas.

    - Una fila por código: niveles con "o", matrícula sumada sobre filas distintas, lo demás de la primera fila.
    - Sin coordenada en el archivo ("corte_anterior"): la de la base CIMA anterior por código (schools_with_context,
      o total_cima), con latitud o longitud 0 = sin coordenada. origen_coordenada: ministerio o cima_anterior.
    - "privadas_de_cima": las privadas de la base CIMA anterior que no están en el archivo se conservan.
    Devuelve (cima, atributos, cambios contra la base CIMA anterior)."""
    from pipeline.constants import ATRIBUTOS_COLUMNS
    cfg = FUENTES_PAIS[iso]
    proc = datos / "schools" / "AR" / iso / "processed"
    y = leer_pais(iso, datos)
    mat = [c for c in y if c.startswith(("matricula_", "docentes_"))]
    for c in mat:
        y[c] = pd.to_numeric(y[c], errors="coerce")
    distintas = y.drop_duplicates()
    agg = {**{k: "max" for k in NIVELES}, **{k: (lambda s: s.sum(min_count=1)) for k in mat}}
    g = distintas.groupby("id_centro", sort=False).agg(agg)
    otras = [c for c in y if c not in {*NIVELES, *mat}]
    y = y.groupby("id_centro", sort=False)[[c for c in otras if c != "id_centro"]].first().join(g).reset_index()
    y = y[y[["nivel_primaria", "nivel_secbaja", "nivel_secalta"]].gt(0).any(axis=1)].copy()

    # Base CIMA anterior (antes de reemplazarla)
    prev = pd.read_csv(proc / f"{iso}_total_cima.csv", dtype=str, low_memory=False) \
        if (proc / f"{iso}_total_cima.csv").exists() else None
    ctx = pd.read_csv(proc / f"{iso}_schools_with_context.csv", dtype=str, low_memory=False) \
        if (proc / f"{iso}_schools_with_context.csv").exists() else None

    y["origen_coordenada"] = np.where(y.latitud.notna(), "ministerio", pd.NA)
    if cfg.get("coordenada", {}).get("corte_anterior"):
        for ant in [t for t in (ctx, prev) if t is not None]:
            a = ant.assign(k=_llave(ant.id_centro, iso), la=pd.to_numeric(ant.latitud, errors="coerce"),
                           lo=pd.to_numeric(ant.longitud, errors="coerce"))
            a = a[a.la.notna() & a.lo.notna() & a.la.ne(0) & a.lo.ne(0)].drop_duplicates("k").set_index("k")
            k = _llave(y.id_centro, iso)
            usa = y.latitud.isna() & k.isin(a.index)
            y.loc[usa, "latitud"] = k[usa].map(a.la).values
            y.loc[usa, "longitud"] = k[usa].map(a.lo).values
            y.loc[usa, "origen_coordenada"] = "cima_anterior"

    y["sector"] = y.sector.map({"publico": "Public", "privado": "Private"})
    y["fuente"] = y.fuente.fillna(cfg.get("fuente"))
    if cfg.get("privadas_de_cima") and prev is not None:
        p = prev[prev.sector.eq("Private") & ~_llave(prev.id_centro, iso).isin(_llave(y.id_centro, iso))].copy()
        p = p.rename(columns={"nombre_centro": "nombre"})
        for c in ["latitud", "longitud", "nivel_primaria", "nivel_secbaja", "nivel_secalta"]:
            p[c] = pd.to_numeric(p[c], errors="coerce")
        p["origen_coordenada"] = "cima_anterior"
        p["fuente"] = "base CIMA anterior (el archivo nuevo no trae privadas)"
        y = pd.concat([y, p[[c for c in p if c in y.columns]]], ignore_index=True)

    for c in ["nivel_primaria", "nivel_secbaja", "nivel_secalta"]:
        y[c] = y[c].fillna(0).astype(int)
    cima = pd.DataFrame({
        "id_centro": y.id_centro, "nombre_centro": y.nombre, "sector": y.sector,
        "nivel_primaria": y.nivel_primaria, "nivel_secbaja": y.nivel_secbaja, "nivel_secalta": y.nivel_secalta,
        "latitud": y.latitud, "longitud": y.longitud, "adm0_pcode": iso, "id_national": y.id_centro,
        "year": cfg["corte"]})
    atr = y.copy()
    for c in ATRIBUTOS_COLUMNS:
        if c not in atr:
            atr[c] = pd.NA
    atr = atr[list(ATRIBUTOS_COLUMNS)]

    # Cambios contra la base CIMA anterior (regla de la guía: nada se reemplaza en silencio)
    cambios = pd.DataFrame()
    if prev is not None:
        a = prev.assign(k=_llave(prev.id_centro, iso), la=pd.to_numeric(prev.latitud, errors="coerce"),
                        lo=pd.to_numeric(prev.longitud, errors="coerce")).drop_duplicates("k").set_index("k")
        b = cima.assign(k=_llave(cima.id_centro, iso)).drop_duplicates("k").set_index("k")
        todos = a.index.union(b.index)
        cambios = pd.DataFrame(index=todos)
        cambios["id_centro_anterior"] = a.id_centro.reindex(todos)
        cambios["id_centro_nuevo"] = b.id_centro.reindex(todos)
        cambios["sector"] = b.sector.reindex(todos).fillna(a.sector.reindex(todos))
        bl, bo = (pd.to_numeric(b[c].reindex(todos), errors="coerce").astype(float) for c in ("latitud", "longitud"))
        al, ao = a.la.reindex(todos).astype(float), a.lo.reindex(todos).astype(float)
        d = pd.Series(np.hypot((bl - al) * 111.32, (bo - ao) * 111.32 * np.cos(np.radians(al))), index=todos)
        cambios["dist_km"] = d.round(3)
        en_a, en_b = cambios.id_centro_anterior.notna(), cambios.id_centro_nuevo.notna()
        cambios["cambio"] = np.select(
            [(en_b & ~en_a).values, (en_a & ~en_b).values, (d.isna() & en_a & en_b).values, d.le(0.1).values],
            ["alta", "baja", "sin_coordenada_en_un_corte", "igual"], "coordenada_movida")
        cambios = cambios.reset_index(drop=True)
    return cima.reset_index(drop=True), atr.reset_index(drop=True), cambios


def leer_pais(iso: str, datos: Path = DATA_ROOT) -> pd.DataFrame:
    """Base nueva del país en el formato estándar, públicas y privadas."""
    cfg = FUENTES_PAIS[iso]
    y = LECTORES[cfg["lector"]](cfg, carpeta(iso, datos))
    y = _cerrar(y, cfg)
    y = y[y.id_centro.notna() & y.id_centro.str.len().gt(0)]
    lat, lon = pd.to_numeric(y.get("latitud"), errors="coerce"), pd.to_numeric(y.get("longitud"), errors="coerce")
    media = lat.isna() | lon.isna()
    y = y.assign(latitud=lat.mask(media), longitud=lon.mask(media))
    return y.reset_index(drop=True)
