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
