"""Pruebas del paso 05b (base revisada para la calculadora) con datos inventados; no usan dato por escuela."""
from __future__ import annotations

import pandas as pd
import pytest

from pipeline.calculadora import base, edificios, formato


def _csv(tmp_path, filas, nombre="XXX.csv"):
    f = tmp_path / nombre
    pd.DataFrame(filas).to_csv(f, index=False)
    return f


def _fila(i, **k):
    f = {"id_centro": str(i), "latitud": "13.5", "longitud": "-89.0", "nivel_inicial": 0, "nivel_primaria": 1,
         "nivel_secbaja": 0, "nivel_secalta": 0}
    f.update(k)
    return f


# ---------------------------------------------------------------- formato de entrada
def test_faltan_obligatorias(tmp_path):
    f = _csv(tmp_path, [{"id_centro": "1", "latitud": "1", "longitud": "1"}])
    with pytest.raises(formato.FormatoInvalido):
        formato.leer_entrada(f, "XXX")


def test_filtros_y_coordenada(tmp_path):
    f = _csv(tmp_path, [
        _fila(1, sector="publico"),
        _fila(2, sector="privado"),
        _fila(3, estado="cerrada"),
        _fila(4, modalidad="especial"),
        _fila(5, latitud="13,25", longitud="-89,5"),   # coma decimal
        _fila(6, longitud=""),                          # coordenada a medias
        _fila("", sector="publico"),                    # sin código
    ])
    x, filtros = formato.leer_entrada(f, "XXX")
    assert list(x.id_centro) == ["1", "5", "6"]
    assert filtros == {"filas_archivo": 7, "columnas_no_usadas": "", "fuera_sector_privado": 1, "fuera_estado": 1,
                       "fuera_modalidad": 1, "sin_id_centro": 1}
    assert x.loc[x.id_centro.eq("5"), "latitud"].item() == 13.25
    assert x.loc[x.id_centro.eq("6"), ["latitud", "longitud"]].isna().all(axis=None)
    assert set(x.sector) == {"Public"}


def test_escribir_y_leer(tmp_path):
    y = pd.DataFrame([_fila(1, nivel_primaria=True, turno_manana=True)])
    f = formato.escribir_entrada(y, tmp_path / "2025" / "XXX.csv")
    assert list(pd.read_csv(f).columns) == list(formato.ENTRADA)
    x, _ = formato.leer_entrada(f, "XXX")
    assert x.nivel_primaria.astype(int).tolist() == [1]


# ---------------------------------------------------------------- regla de edificios
def _base(filas):
    y = pd.DataFrame(filas)
    for c in edificios.NIV + edificios.TUR:
        if c not in y:
            y[c] = pd.NA if c in edificios.TUR else False
    for c in ["nombre", "direccion", "codigo_edificio_min", "coordinate_quality", "origen_coordenada"]:
        if c not in y:
            y[c] = pd.NA
    y["id_fila"] = y.id_centro
    y["pt"] = edificios.pt(y)
    return y


def _inst(i, lat=13.5, lon=-89.0, niv="P", **k):
    d = {"id_centro": str(i), "latitud": lat, "longitud": lon,
         **{c: (c[6].upper() in niv if c != "nivel_inicial" else "I" in niv) for c in edificios.NIV}}
    d["nivel_primaria"], d["nivel_secbaja"], d["nivel_secalta"] = "P" in niv, "B" in niv, "A" in niv
    d.update(k)
    return d


def test_niveles_distintos_mismo_punto_un_edificio():
    y = edificios.edificios(_base([_inst(1, niv="P"), _inst(2, niv="A")]), "XXX", usa_codigo=False)
    assert y.id_edificio.nunique() == 1
    assert set(y.regla_edificio) == {"D3"}


def test_mismo_nivel_y_turno_nombres_distintos_dos_edificios():
    y = edificios.edificios(_base([
        _inst(1, niv="P", nombre="Escuela Las Flores", turno_manana=True),
        _inst(2, niv="P", nombre="Centro Escolar Juan Pérez", turno_manana=True)]), "XXX", usa_codigo=False)
    assert y.id_edificio.nunique() == 2


def test_mismo_nivel_turnos_distintos_un_edificio():
    y = edificios.edificios(_base([
        _inst(1, niv="P", nombre="Escuela A", turno_manana=True, turno_tarde=False, turno_otros=False),
        _inst(2, niv="P", nombre="Liceo B", turno_manana=False, turno_tarde=True, turno_otros=False)]),
        "XXX", usa_codigo=False)
    assert y.id_edificio.nunique() == 1


def test_direccion_distinta_separa():
    y = edificios.edificios(_base([
        _inst(1, niv="P", direccion="Avenida Bolivar 123 Barrio Centro"),
        _inst(2, niv="A", direccion="Calle Sucre 9 Colonia Esperanza")]), "XXX", usa_codigo=False)
    assert y.id_edificio.nunique() == 2


def test_centroide_solo_junta_direccion_parecida():
    dirs = ["Calle Uno 1", "Calle Dos 2", "Calle Tres 3", "Calle Cuatro 4", "Calle Uno 1"]
    y = edificios.edificios(_base([_inst(i, niv="PBA"[i % 3], direccion=d) for i, d in enumerate(dirs)]),
                            "XXX", usa_codigo=False)
    assert y.punto_centroide.all()
    assert y.id_edificio.nunique() == 4
    assert set(y.regla_edificio) == {"D3_centroide"}


def test_sin_coordenada_un_edificio_por_institucion():
    nan = float("nan")
    y = edificios.edificios(_base([_inst(1, lat=nan, lon=nan), _inst(2, lat=nan, lon=nan)]), "XXX",
                            usa_codigo=False)
    assert y.id_edificio.nunique() == 2
    assert set(y.regla_edificio) == {"sin_coordenada"}


def test_codigo_del_ministerio_manda():
    y = edificios.edificios(_base([
        _inst(1, niv="P", codigo_edificio_min="L1"), _inst(2, niv="A", codigo_edificio_min="L2"),
        _inst(3, lat=14.0, niv="P", codigo_edificio_min="L1")]), "XXX", usa_codigo=True)
    assert y.id_edificio.tolist() == ["XXX_MIN_L1", "XXX_MIN_L2", "XXX_MIN_L1"]
    assert set(y.regla_edificio) == {"codigo_ministerio"}


# ---------------------------------------------------------------- lector por diccionario (Step 01)
def test_lector_general_sector_filtros_niveles(tmp_path):
    from pipeline import fuentes_pais
    pd.DataFrame({
        "Code": ["1", "2", "3", "4"], "Name": ["A", "B", "C", "D"], "Sector": ["Government", "Private", "Aided", "Government"],
        "Level_": ["Primary", "Secondary", "Preschool", "Tertiary"], "Lat": ["13,5", "13,6", "13,7", "13,8"],
        "Lon": ["-89", "-89", "-89", "-89"]}).to_csv(tmp_path / "base.csv", index=False)
    cfg = {"archivos": {"principal": "base.csv"}, "lectura": {"tipo": "csv"},
           "sector": {"columna": "Sector", "privado": ["Private"]},
           "filtros": {"Level_": ["Preschool", "Primary", "Secondary"]},
           "columnas": {"id_centro": "Code", "nombre": "Name", "latitud": "Lat", "longitud": "Lon"},
           "niveles": {"nivel_inicial": {"valor": ("Level_", ["Preschool"])},
                       "nivel_primaria": {"valor": ("Level_", ["Primary"])},
                       "nivel_secalta": {"valor": ("Level_", ["Secondary"])}},
           "coordenada": {"decimal": ","}, "lector": "general"}
    y = fuentes_pais._cerrar(fuentes_pais.leer_general(cfg, tmp_path), cfg)
    assert y.id_centro.tolist() == ["1", "2", "3"]
    assert y.sector.tolist() == ["publico", "privado", "publico"]
    assert y.nivel_primaria.tolist() == [1, 0, 0] and y.nivel_secalta.tolist() == [0, 1, 0]
    assert y.latitud.tolist() == [13.5, 13.6, 13.7]


def test_lector_estandar(tmp_path):
    from pipeline import fuentes_pais
    pd.DataFrame([_fila(1, sector="publico"), _fila(2, sector="privado"), _fila(3, estado="cerrada")]) \
        .to_csv(tmp_path / "XXX.csv", index=False)
    y = fuentes_pais.estandar({"archivos": {"principal": "XXX.csv"}}, tmp_path)
    assert y.id_centro.tolist() == ["1", "2"]
    assert y.sector.tolist() == ["publico", "privado"]


def test_04b_publica_y_privada_no_comparten_edificio():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("p04b", Path(__file__).parent.parent / "pipeline" / "04b_id_edificio.py")
    p04b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p04b)
    cima = pd.DataFrame({"id_centro": ["1", "2", "3"], "nombre_centro": ["A", "B", "C"],
                         "sector": ["Public", "Private", "Public"], "coordinate_quality": "gps_validated",
                         "nivel_primaria": [1, 1, 0], "nivel_secbaja": 0, "nivel_secalta": [0, 0, 1],
                         "latitud": 13.5, "longitud": -89.0})
    e = p04b.asignar("XXX", cima, None)
    assert e.id_edificio[0] == e.id_edificio[2]       # públicas del mismo punto, niveles distintos
    assert e.id_edificio[1] != e.id_edificio[0]       # la privada queda aparte
    assert e.id_edificio[1].startswith("XXX_PRIV")


# ---------------------------------------------------------------- salida
def test_salida_61_columnas():
    assert len(base.COLS) == 61
    assert len(set(base.COLS)) == 61
    assert base.COLS[:5] == ["pais_iso", "corte", "id_centro", "id_fila", "id_edificio"]


def test_05b_escribe_csv_igual_al_parquet(tmp_path, monkeypatch):
    """El 05b deja <ISO>.csv junto a <ISO>.parquet, con las mismas filas, columnas y códigos (ceros a la izquierda)."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("p05b", Path(__file__).parent.parent / "pipeline" / "05b_base_calculadora.py")
    p05b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p05b)
    o = pd.DataFrame({"codigo": ["00123", "045"], "nombre": ["Escuela Núñez", "Liceo Peñalolén"], "lat": [13.7, -33.4]})
    r = {"pais_iso": "SLV", "instituciones_k12": 2, "edificios": 2, "sin_coordenada": 0, "coordenada_no_buena": 0}
    monkeypatch.setattr(p05b, "armar", lambda *a, **k: (o, r))
    monkeypatch.setattr(p05b, "RESULTS_ROOT", tmp_path / "results")
    p05b.main(["--countries", "SLV", "--corte", "2025", "--salida", str(tmp_path / "calc")])
    pq = pd.read_parquet(tmp_path / "calc" / "2025" / "SLV.parquet")
    csv = pd.read_csv(tmp_path / "calc" / "2025" / "SLV.csv", dtype={"codigo": str}, encoding="utf-8-sig")
    pd.testing.assert_frame_equal(pq, csv)
