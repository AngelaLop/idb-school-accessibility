"""La estructura de data/ y results/ viene en el repositorio (carpetas vacías con .gitkeep), sin los archivos.

Cada país de FUENTES_PAIS tiene su raw/<corte>/ y su processed/, para que los archivos del ministerio y la base
CIMA tengan dónde ir antes de correr los Steps 01 a 05b (README §11.4)."""
import subprocess
from pathlib import Path

import pytest

from pipeline.constants import FUENTES_PAIS

ROOT = Path(__file__).resolve().parent.parent

FIJAS = ["data/bounderys/LAC/level 0", "data/bounderys/LAC/level 1", "data/bounderys/LAC/level 2", "data/schools/calculadora",
         "results/QC", "results/calculadora"]


def carpetas():
    out = list(FIJAS)
    for iso, cfg in sorted(FUENTES_PAIS.items()):
        out += [f"data/schools/AR/{iso}/raw/{cfg['corte']}", f"data/schools/AR/{iso}/processed"]
    return out


def en_git():
    r = subprocess.run(["git", "ls-files", "data", "results"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("sin git")
    return set(r.stdout.splitlines())


@pytest.mark.parametrize("carpeta", carpetas())
def test_carpeta_en_el_repo(carpeta):
    assert f"{carpeta}/.gitkeep" in en_git(), f"falta {carpeta}/.gitkeep en git"


def test_git_solo_guarda_gitkeep():
    otros = [f for f in en_git() if not f.endswith("/.gitkeep")]
    assert not otros, f"archivos de datos en git: {otros[:5]}"
