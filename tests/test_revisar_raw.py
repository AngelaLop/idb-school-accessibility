"""Step 01 con archivos del ministerio que no coinciden con FUENTES_PAIS.

Si raw/<corte>/ tiene archivos pero falta alguno de los declarados (por ejemplo, el principal con otro nombre), el
Step 01 se detiene antes de escribir nada. Antes seguía con process_<ISO> sin avisar."""
import os
import subprocess
import sys
from pathlib import Path

from pipeline.constants import FUENTES_PAIS
from pipeline.fuentes_pais import estado, faltantes

ROOT = Path(__file__).resolve().parent.parent
ISO = "CHL"


def raw(datos):
    d = datos / "schools" / "AR" / ISO / "raw" / FUENTES_PAIS[ISO]["corte"]
    d.mkdir(parents=True)
    (d / ".gitkeep").touch()
    return d


def poner(d, nombres):
    for n in nombres:
        (d / n).write_text("x", encoding="utf-8")


def test_carpeta_solo_con_gitkeep_es_vacia(tmp_path):
    raw(tmp_path)
    assert estado(ISO, tmp_path) == "vacia"


def test_todos_los_archivos_es_lista(tmp_path):
    poner(raw(tmp_path), FUENTES_PAIS[ISO]["archivos"].values())
    assert estado(ISO, tmp_path) == "lista"
    assert faltantes(ISO, tmp_path) == []


def test_principal_renombrado_es_incompleta(tmp_path):
    a = FUENTES_PAIS[ISO]["archivos"]
    poner(raw(tmp_path), [v for k, v in a.items() if k != "principal"] + ["otro_nombre.csv"])
    assert estado(ISO, tmp_path) == "incompleta"
    assert faltantes(ISO, tmp_path) == [a["principal"]]


def test_step01_se_detiene_sin_escribir(tmp_path):
    a = FUENTES_PAIS[ISO]["archivos"]
    d = raw(tmp_path / "data")
    poner(d, [v for k, v in a.items() if k != "principal"] + ["otro_nombre.csv"])
    proc = tmp_path / "data" / "schools" / "AR" / ISO / "processed"
    proc.mkdir()
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, str(ROOT / "pipeline" / "01_build_cima.py"), "--countries", ISO],
                       cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 1, r.stdout + r.stderr
    assert f"falta: {a['principal']}" in r.stdout
    assert "hay:   otro_nombre.csv" in r.stdout
    assert list(proc.iterdir()) == []


def test_step01_pais_con_error_sale_con_1(tmp_path):
    """Archivos con el nombre correcto pero ilegibles: el país falla y el Step 01 termina con código 1 (antes 0)."""
    poner(raw(tmp_path / "data"), FUENTES_PAIS[ISO]["archivos"].values())
    proc = tmp_path / "data" / "schools" / "AR" / ISO / "processed"
    proc.mkdir()
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, str(ROOT / "pipeline" / "01_build_cima.py"), "--countries", ISO],
                       cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", env=env)
    assert r.returncode == 1, r.stdout + r.stderr
    assert f"Step 01 terminó con error en {ISO}" in r.stdout
    assert list(proc.iterdir()) == []


def test_respaldo_no_se_pisa(tmp_path, monkeypatch):
    """Dos corridas el mismo día: el respaldo de la primera (la base original) sigue ahí."""
    import importlib.util
    import pandas as pd
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(ROOT / "pipeline"))
    spec = importlib.util.spec_from_file_location("p01", ROOT / "pipeline" / "01_build_cima.py")
    p01 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p01)
    import pipeline.fuentes_pais as fp
    cima = pd.DataFrame({"id_centro": ["1"], "sector": ["Public"], "latitud": [1.0]})
    cambios = pd.DataFrame({"id_centro": ["1"], "cambio": ["igual"]})
    monkeypatch.setattr(fp, "construir_cima", lambda iso, datos: (cima, pd.DataFrame({"id_centro": ["1"]}), cambios))
    proc = tmp_path / "data" / "schools" / "AR" / ISO / "processed"
    proc.mkdir(parents=True)

    def guardar(df, iso):
        df.to_csv(proc / f"{iso}_total_cima.csv", index=False)
    monkeypatch.setattr(p01, "save_cima", guardar)
    monkeypatch.setattr(p01, "record", lambda *a, **k: None)
    (proc / f"{ISO}_total_cima.csv").write_text("original", encoding="utf-8")
    p01.process_fuente(ISO)
    p01.process_fuente(ISO)
    assert not p01.errors, p01.errors
    textos = [f.read_text(encoding="utf-8") for f in (proc / "respaldo").glob(f"{ISO}_total_cima_*.csv")]
    assert len(textos) == 2 and "original" in textos
