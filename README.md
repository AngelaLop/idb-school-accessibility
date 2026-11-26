# School Accessibility Platform

### Inter-American Development Bank (IDB/BID)

Municipality-level indicators of school accessibility and equity for **22 Latin
American and Caribbean countries** (23 operational — HTI runs through the pipeline
but is excluded from analysis). Covers **529,773 K-12 schools** (public + private)
to support education infrastructure budgeting, planning, and accountability.

> **About this repository.** This is the curated **delivery repository** for the
> IDB: production pipeline, test suite, and methodology documentation. Day-to-day
> development, exploratory exercises (Mapbox, r5py, RWI-vs-poverty pilots) and
> session history live in the working repository (`AngelaLop/accessibility_platform`).
> The `data/` bundle (~68 GB) is distributed separately via IDB storage — see
> `DATA_MANIFEST.md`.

Two travel-time methodologies are computed side by side:

- **FMM** (Fast Marching Method over MAP friction surfaces) — full-coverage
  raster method; systematically optimistic, treated as the *upper bound*.
- **OSRM** (network routing over OpenStreetMap) — road-network travel times;
  the primary methodology for the BID deliverable.

---

## 1. Architecture

```mermaid
flowchart TB
    subgraph inputs["External inputs — data/, ~68 GB, not in git (DATA_MANIFEST.md)"]
        RAW[("Ministry school<br/>registries, 23 countries")]
        NEW[("New ministry files<br/>raw/corte/ (FUENTES_PAIS)")]
        BND[("BID admin polygons<br/>ADM0/1/2")]
        WP[("WorldPop 2023<br/>100m + 1km rasters")]
        POV[("IDB poverty +<br/>Meta RWI")]
        MAP[("MAP friction<br/>surfaces 2019")]
        OSM[("Geofabrik OSM<br/>extracts")]
    end

    subgraph phaseA["Phase A — school data preparation"]
        S00["00 preprocess admin<br/>(URY / CHL, rare)"]
        S01["01 build CIMA"]
        S02["02 QC coordinates<br/>+ schema-v2 finalize"]
        S03["03 coverage vs<br/>official universe"]
        S04["04 geocode missing<br/>(ArcGIS / Photon / Nominatim)"]
        S04b["04b id_edificio<br/>(building rule, §11)"]
        S05["05 K-12 school base<br/>(id_edificio)"]
        S05b["05b calculadora base<br/>(public K-12, 61 cols, §11)"]
    end

    subgraph phaseB["Phase B — context and accessibility"]
        S06["06 population grid<br/>(WorldPop 1km enriched)"]
        S07f["07 friction clip<br/>(per-country MAP)"]
        S07s["07 schools context<br/>(clean + grid join)"]
        S09["09 travel time FMM"]
        S09b["09b travel time OSRM<br/>(bash driver + Colab)"]
        S10["10 aggregate FMM"]
        S10b["10b aggregate OSRM"]
    end

    subgraph outputs["Outputs of record"]
        CIMA["ISO_total_cima.csv × 22<br/>(47-col schema v2 + id_edificio)"]
        ATR["ISO_atributos.csv<br/>(new bases, §11)"]
        CALC["calculadora/corte/ISO.parquet<br/>(digital learning calculator)"]
        K12["LAC_schools_k12_*.csv<br/>529,773 schools"]
        FMMOUT["accessibility_fmm_scl.csv<br/>2,330,256 rows / 22 countries"]
        OSRMOUT["accessibility_osrm_scl.csv<br/>700,050 rows / 19 countries"]
        DASH["dashboard exports<br/>(JSON + sqlite)"]
    end

    RAW --> S01
    NEW --> S01
    S01 --> ATR
    S00 --> S01
    S01 --> S02
    BND --> S02
    S02 --> S03
    S02 <--> S04
    S02 --> CIMA
    S04 --> S04b
    S04b --> CIMA
    ATR --> S02
    ATR --> S04b
    CIMA --> S05
    CIMA --> S05b
    ATR --> S05b
    S05b --> CALC
    S05 --> S07s
    WP --> S06
    POV --> S06
    S06 --> S07s
    S07s --> K12
    MAP --> S07f
    S07f --> S09
    S06 --> S09
    S05 --> S09
    OSM --> S09b
    S06 --> S09b
    S05 --> S09b
    S09 --> S10
    S06 --> S10
    S10 --> FMMOUT
    S09b --> S10b
    S10b --> OSRMOUT
    CIMA --> DASH
```

Exploratory comparisons against third-party routers (Mapbox Matrix API, r5py)
were used to stress-test the methodology but are **not part of the delivery**;
they remain in the development repository.

---

## 2. Repository structure

```
idb-school-accessibility/
├── pipeline/                       # Numbered pipeline scripts (run from project root)
│   ├── 00_preprocess_admin.py      # Reshape URY/CHL admin CSVs (rare)
│   ├── 01_build_cima.py            # Build CIMA files from raw ministry data
│   ├── 02_qc_coordinates.py        # QC + schema-v2 finalize (owns coordinate_quality)
│   ├── 03_coverage_assessment.py   # Coverage vs official universe
│   ├── 04_geocode_missing.py       # Geocoder cascade + centroid fill (score-based QC)
│   ├── 04b_id_edificio.py          # id_edificio by the building rule, into the CIMA file (§11)
│   ├── 05_base_k_12_clean.py       # 14-col school base (takes id_edificio from 04b when present)
│   ├── 05b_base_calculadora.py     # Calculadora base: public K-12, 61 cols, from the CIMA file (§11)
│   ├── 06_pop_grid.py              # WorldPop 1km grid (pop, area_class, RWI, poverty)
│   ├── 07_friction_clip.py         # Clip MAP friction surfaces per country
│   ├── 07_schools_context.py       # Schools + grid context → LAC K-12 base
│   ├── 09_travel_time_fmm.py       # FMM travel-time rasters (2 modes × 3 levels)
│   ├── 09b_travel_time_osrm.py     # OSRM table queries (cell → K nearest schools)
│   ├── 09b_osrm_build_and_run.sh   # OSRM graph build + server driver (bash/Docker)
│   ├── 10_accessibility_aggregate.py    # FMM → SCL long format
│   ├── 10b_accessibility_aggregate_osrm.py  # OSRM → SCL long format
│   ├── constants.py                # Single source of truth (scope, schema, enums, FUENTES_PAIS)
│   ├── fuentes_pais.py             # Step 01 general reader for new ministry files (FUENTES_PAIS, §11)
│   ├── calculadora/                # Standard input format, building rule, calculadora base (§11)
│   ├── qc_core.py                  # Shared QC helpers
│   ├── qc_pre_history.py           # Pre-cleaning events of Step 01, for the dashboard QC matrix
│   ├── country_info_levels.py      # Per-country information table for the dashboard (step 03)
│   ├── export_dashboard_data.py    # Dashboard exports (SQLite + JSON/CSV)
│   ├── maintenance/                # One-off repairs (restore_geocode_ledger.py)
│   ├── _paths.py                   # DATA_ROOT / RESULTS_ROOT (env-var overridable)
│   └── run_all.py                  # Steps 01–03 in sequence
├── tests/                          # pytest suite; data-dependent tests skip without the bundle
├── notebooks/                      # Colab: OSRM for ARG/MEX/BRA, RWI extraction
├── docs/                           # Methodology, QC specs, audits, limitations log
├── data/                           # Folders in git (empty, .gitkeep); files from the IDB data bundle (DATA_MANIFEST.md)
│   └── schools/
│       ├── AR/<ISO>/raw/<corte>/   # New ministry files read by FUENTES_PAIS (§11)
│       ├── AR/<ISO>/processed/     # CIMA files; new bases add <ISO>_atributos.csv and respaldo/ (§11)
│       └── calculadora/<corte>/    # Calculadora base per country, <ISO>.parquet (school-level, §11)
├── results/                        # Folders in git (empty); files from pipeline runs / the data bundle
│   ├── QC/<ISO>_<corte>_cambios.csv     # New base vs previous CIMA base: added, dropped, moved (§11)
│   └── calculadora/resumen_<corte>.csv  # Calculadora base: counts per country (§11)
├── DATA_MANIFEST.md                # External-input contract (sources, versions, layout)
├── definitions.md                  # Urban/semi-urban/dispersed thresholds
└── pyproject.toml + uv.lock        # Pinned environment (uv); dbfread added for .dbf ministry files (PER)
```

---

## 3. Country scope

23 countries run through the pipeline (`PIPELINE_ISOS` in `pipeline/constants.py`);
**22 are published** — HTI is excluded (raw `.xls` unreadable). Validation depth
varies by what each country's raw data supports: 15 countries validate coordinates
at municipality level (`adm2`), 5 at department level (`adm1`, incl. BHS), JAM is
`spatial_only`, BRB `bbox_only`. `COUNTRY_SCOPE` in `pipeline/constants.py` is
authoritative; per-country notes live in `docs/coordinate_quality_spec.md` §7
and `docs/pipeline_history.md`.

---

## 4. Coordinate quality (schema v2)

Every school carries a `coordinate_quality` label from an 11-value taxonomy
resolved worst-flag-first — `missing`, `out_of_bounds`, `swapped`, `adm_mismatch`,
`cluster_centroid`, `geocoder_disagrees`, `boundary_zone`, `geocoded_centroid`,
`geocoded_street`, `gps_validated`, `gps_unverified` — plus two additive scope
columns: `qc_scope_class` (mainland / remote-territory / near-border / outside)
and `include_in_spatial_indicators` (`True` / `False` / blank = review).

Downstream indicator code must consult `qc_scope_class` /
`include_in_spatial_indicators`, not `coordinate_quality` alone (valid island
schools can be `out_of_bounds` under the mainland bbox semantics).

Full spec with per-label rules, counts, and country notes:
**`docs/coordinate_quality_spec.md`**. Column contract: `CIMA_ENRICHED_COLUMNS`
(47 columns) in `pipeline/constants.py`, plus two optional trailing columns,
`id_edificio` and `regla_edificio` (`CIMA_EDIFICIO_COLUMNS`), written by Step 04b
and kept by Step 02 finalize (§11).

---

## 5. Geocoding quality framework

~6% of schools lack GPS from ministry data. Geocoder accuracy was validated
against **550 schools with known GPS** across 11 countries:

| ArcGIS score | Classification | Median error | Action (fill) |
|---|---|---|---|
| ≥ 95 | `street` | 0.2 km | Accept |
| 90–95 | `centroid` | 4.4 km | Accept as centroid precision |
| < 90 | `uncertain` | 8.1 km | **Reject** (leave empty) |

**Key principle: ministry GPS is never replaced.** The geocoder only fills gaps.
Evidence and audit trail ship with the data bundle:
`results/geocoder_ground_truth_all_countries.csv` (validation set) and
`results/geocode_results.csv` (append-only ledger). Outcomes of record live in
each `{ISO}_total_cima.csv`.

---

## 6. Urban / rural classification

Each 1 km WorldPop pixel is classified by density and population
(thresholds in `definitions.md`):

| Class | Density | Population |
|---|---|---|
| Urban | ≥ 300 hab/km² | ≥ 5,000 |
| Semi-urban | ≥ 150 hab/km² | 200–5,000 |
| Dispersed | < 150 hab/km² | < 200 |

Applied in Step 06 and propagated through Steps 07–10, so every accessibility
indicator disaggregates by settlement class. In the SCL output the `dispersed`
class is published under the label `rural` (`AREA_MAP`, Step 10).

---

## 7. Indicators (SCL long format)

Steps 10/10b emit one long/tidy table per methodology
(`results/accessibility/accessibility_{fmm,osrm}_scl.csv`), keyed by
country × admin level × area class × sector × education level × time threshold:

- **% population within 15/30/60 min** of the nearest school (motorized + walking)
- **Mean travel time** (population-weighted)
- Disaggregated by **sector** (public / private / total) and **education level**
  (primary 6–11, lower secondary 12–14, upper secondary 15–17)
- Equity context from Step 06: IDB poverty / NBI rates, Meta RWI

URY publishes at department level only (`ADM1_ONLY_ISOS`): its adm2 units are
unnamed census sections and the education budget is national (ANEP).

---

## 8. Pipeline status (2026-07-03; §11 rows 2026-11-26)

| Step | Scope | Status |
|---|---|---|
| 01 Build CIMA | 23 countries | Done |
| 02 QC + schema v2 | 22 analysis countries | Done (47-col contract, 2026-05-08) |
| 03 Coverage | 22 | Done |
| 04 Geocoding | 13 countries B-1, 4 cascade | Done for delivery; partial re-runs backlog |
| 05 K-12 base | 22 | Done |
| 06 Population grid | 22 (HTI has no WorldPop) | Done, validated ±2% vs World Bank 2023 |
| 07 Friction clip | 23 | Done |
| 07 Schools context | 22 → LAC K-12 base | Done (529,773 schools) |
| 09 FMM | 22 | Done (2,330,256 SCL rows) |
| 09b OSRM | 19 of 22 | ARG / BRA / MEX pending via Colab (`notebooks/colab_osrm_country.ipynb`) |
| 10 / 10b Aggregate | per methodology | Done for computed scopes |
| 01 new bases by dictionary (§11) | 11 countries in `FUENTES_PAIS` | Reader checked in 10 countries against the calculadora 2025 readers; run through 01 to 05b for SLV and CHL only |
| 04b id_edificio (§11) | SLV, CHL | Tested; other countries keep the Step 05 cascade |
| 05b calculadora base (§11) | SLV, CHL | Tested |

---

## 9. Running the pipeline

All scripts run from the project root with [uv](https://docs.astral.sh/uv/) —
`uv sync` restores the pinned environment (`uv.lock` + `.python-version 3.13`).
Data must be in place first: **see `DATA_MANIFEST.md`** (68 GB bundle on IDB
storage; override locations with `IDB_ACCESS_DATA_ROOT` / `IDB_ACCESS_RESULTS_ROOT`).

```bash
# Phase A core (steps 01–03 in sequence)
uv run python pipeline/run_all.py

# On-demand steps
uv run python pipeline/01_build_cima.py --countries {ISO}   # one country (new base by FUENTES_PAIS, §11)
uv run python pipeline/04_geocode_missing.py --countries {ISO}
uv run python pipeline/04b_id_edificio.py --countries {ISO}                       # §11
uv run python pipeline/05_base_k_12_clean.py --countries all
uv run python pipeline/05b_base_calculadora.py --countries {ISO} --corte {corte}   # §11
uv run python pipeline/06_pop_grid.py --countries all
uv run python pipeline/07_schools_context.py --step join   # then: lac, lac-clean
uv run python pipeline/09_travel_time_fmm.py
bash pipeline/09b_osrm_build_and_run.sh                    # needs bash + Docker (or Colab)
uv run python pipeline/10_accessibility_aggregate.py
uv run python pipeline/10b_accessibility_aggregate_osrm.py

# Tests
uv run pytest tests/ -q
```

`run_all.py` runs Step 01 for every country: a country with its files in
`data/schools/AR/<ISO>/raw/<corte>/` is rebuilt from `FUENTES_PAIS` (§11). Use
`01_build_cima.py --sin-diccionario` to force the original `process_<ISO>`.

Reproducibility notes: the Python environment is bit-pinned; the known
provenance gaps (OSM `latest` extracts, untagged OSRM image, per-run manifest)
are documented in `DATA_MANIFEST.md` §6 and
`docs/pipeline_data_audit_2026-05-27.md`. Step 04 calls live geocoding services
and is never re-run to reproduce past results — its outcomes are materialized
in the CIMA files.

---

## 10. Data sources

| Source | Coverage | Resolution | Use |
|---|---|---|---|
| Ministry school registries | 23 countries | School-level | Locations, levels, sector |
| New ministry files 2024 to 2026 (`FUENTES_PAIS`, §11) | 11 countries | School-level | Same, plus address, shifts, enrollment, internet, building code |
| BID admin polygons | LAC | ADM0/1/2 (12,531 ADM2) | Geographic frame |
| WorldPop 2023 (CN, R2025A) | Global | 100 m + 1 km | School-age population |
| MAP friction (Weiss et al. 2020) | Global | 1 km | FMM travel cost |
| Geofabrik OSM extracts | Per country | Road network | OSRM routing |
| IDB Poverty Maps | LAC | ADM1/ADM2 | Poverty, NBI |
| Meta Relative Wealth Index | Global | ~2.4 km | Wealth proxy |

---

## 11. Base nueva de un país y base de la calculadora (pasos 01 a 05b)

Cuando llega una base nueva de un país, entra por el pipeline de CIMA: el Step 01 la lee con un diccionario por
país, los Steps 02 y 04 revisan y completan la coordenada, y el paso 04b le pone a cada escuela su `id_edificio`.
De esa base final de CIMA sale la base de la calculadora de aprendizaje digital del BID (paso 05b): las públicas
K-12 en 61 columnas. Los indicadores de accesibilidad (Steps 06 a 10) se recalculan aparte, con la base ya cerrada.

### 11.1 Qué cambia respecto de la versión 1.0.0

| Paso | Qué hace ahora con una base nueva |
|---|---|
| 01 | Si el país tiene entrada en `FUENTES_PAIS` (`pipeline/constants.py`) y su archivo está en `data/schools/AR/<ISO>/raw/<corte>/`, lo lee el lector general (`pipeline/fuentes_pais.py`) en vez de `process_<ISO>`. Respalda la base anterior en `processed/respaldo/` y escribe `{ISO}_total_cima.csv` (esquema de CIMA), `{ISO}_atributos.csv` (dirección, municipio declarado, turnos, nivel inicial, matrícula, internet, código de edificio) y `results/QC/{ISO}_<corte>_cambios.csv` (altas, bajas, coordenadas movidas). Acepta `--countries`. |
| 02 | Si existe `{ISO}_atributos.csv`, toma de ahí la dirección y el departamento y municipio declarados. Conserva `id_edificio` y `regla_edificio` al final del archivo. |
| 04 | Sin cambios de método. Lee como texto las columnas que llegan vacías en una base recién construida (antes fallaba). |
| 04b (nuevo) | `id_edificio` con la regla de la calculadora, dentro de cada sector: código de edificio del ministerio si lo hay; si no, dirección, nivel y turno, y nombre entre las escuelas del mismo punto, con la regla de centroide. |
| 05 | Si la base CIMA trae `id_edificio` (04b), lo usa (`match_path` = `0_cima_04b`). Si no, el cruce de siempre. |
| 05b (nuevo) | Base de la calculadora: públicas K-12 en 61 columnas, desde la base CIMA y los atributos. |

Solo los países que pasan por el 04b tienen el `id_edificio` de la calculadora. En los demás, el Step 05 sigue
con el cruce de siempre: `id_edificio` de `{ISO}_total.csv`, de `LAC_merged.csv` (por código o por coordenada) o
sintético. Ese `id_edificio` heredado no es el bueno: por eso se construye en el 04b. Pendiente: que el Step 05
tome el `id_edificio` solo del 04b en todos los países, deje de leer `LAC_merged.csv` y se mida cuántos edificios
cambian por país.

Los países sin archivo en `raw/<corte>/` siguen con `process_<ISO>` y no cambian. El paso 8 de
`docs/guia_actualizar_base_pais.md` (editar `process_<ISO>` en el Step 01) queda reemplazado por el diccionario; el
resto de esa guía (perfilar el archivo, comparar cortes, decidir qué hacer con las bajas) sigue valiendo. El Step 03
(cobertura) no se probó con bases del diccionario.

### 11.2 El diccionario `FUENTES_PAIS`

Una entrada por país en `pipeline/constants.py`: archivos, columna y valores del sector, filtros, columnas del
archivo que corresponden a las nuestras, regla de cada nivel y matrícula. En una corrida nueva, lo normal es cambiar
`corte` y el nombre del archivo; si el ministerio renombró una columna, su nombre. Lo que el diccionario no cubre
(matrícula por grado de El Salvador, las tres hojas de Uruguay, la coordenada partida de Rep. Dominicana, las tablas
del censo de Colombia) va en una función corta en `pipeline/fuentes_pais.py`, que toma los nombres de archivo del
diccionario.

Hoy tiene 11 países: Argentina, Belice, Chile, Colombia, Costa Rica, Rep. Dominicana, Ecuador, Panamá, Perú,
El Salvador y Uruguay. Ecuador tiene `"correr": False` (la base 2025 no trae 1.006 códigos). El `corte` de cada
país es el año del archivo: 2024 en Rep. Dominicana; 2026 en Chile, Costa Rica y Panamá; 2025 en los demás.

- Sector: el lector deja públicas y privadas. Si el archivo trae solo públicas (Uruguay, Panamá, Ecuador),
  `"privadas_de_cima": True` conserva las privadas de la base CIMA anterior.
- Sin coordenada en el archivo (Argentina, Colombia): `"coordenada": {"corte_anterior": True}` toma la de la base
  CIMA anterior por código; las que siguen sin punto las completa el Step 04.
- Base en el formato estándar (lo que se le pide a CIMA; columnas en `ENTRADA` de `pipeline/calculadora/formato.py`):
  basta con `"lector": "estandar"` y el nombre del archivo.

### 11.3 Paso a paso, desde que llega una base nueva

Desde la raíz del repositorio. `<ISO>` es el código de tres letras del país.

1. Copiar los archivos del ministerio a `data/schools/AR/<ISO>/raw/<corte>/`.
2. En `FUENTES_PAIS`, poner `corte` y el nombre de los archivos (país nuevo: agregar su entrada).
3. Construir la base y revisar `results/QC/<ISO>_<corte>_cambios.csv` (altas, bajas, coordenadas movidas más de
   100 m):

   ```bash
   uv run python pipeline/01_build_cima.py --countries <ISO>
   ```

4. Revisar coordenadas, geocodificar lo que falta y volver a revisar. El Step 04 sale a internet (ArcGIS, Photon,
   Nominatim) para lo que no está en `results/geocode_cache.json`:

   ```bash
   uv run python pipeline/02_qc_coordinates.py --mode finalize --finalize-only --countries <ISO>
   uv run python pipeline/04_geocode_missing.py --countries <ISO> --dry-run
   uv run python pipeline/04_geocode_missing.py --countries <ISO>
   uv run python pipeline/02_qc_coordinates.py --mode finalize --finalize-only --countries <ISO>
   ```

5. Edificios y base K-12 de CIMA:

   ```bash
   uv run python pipeline/04b_id_edificio.py --countries <ISO>
   uv run python pipeline/05_base_k_12_clean.py --countries <ISO>
   ```

6. Base de la calculadora. `--corte` es el nombre del corte de la calculadora (por ejemplo 2025), no el del
   archivo del ministerio. Deja `data/schools/calculadora/<corte>/<ISO>.parquet` y la misma tabla en `<ISO>.csv`
   para revisarla en Excel (dato por escuela: no va a git ni a una página pública) y una fila por país en `results/calculadora/resumen_<corte>.csv`:

   ```bash
   uv run python pipeline/05b_base_calculadora.py --countries <ISO> --corte <corte>
   ```

7. Contexto y accesibilidad, aparte: Steps 06, 07 y 09 a 10 como en la sección 9. Después del Step 07, repetir el
   05b para que `area_class` y `cell_id` correspondan al punto nuevo.

### 11.4 Prueba con El Salvador y Chile (26 nov 2026)

La prueba corre en una copia de los datos dentro de `data/` y `results/` de este repositorio; el paquete de datos
de CIMA no se toca. Las carpetas ya vienen en el repositorio, vacías (cada una con un `.gitkeep`); los archivos no
van a git. Antes de correr, cada archivo tiene que estar en su carpeta con este nombre exacto:

| Carpeta | Archivo | Qué es | Paso que lo lee |
|---|---|---|---|
| `data/schools/AR/SLV/raw/2025/` | `MATRICULA-2024-POR-CE_GRADO-Y-SEXO_DOCENTES_publicar-oficial.xlsx`, `centros_sv.csv` | matrícula 2024 por centro y coordenadas del ministerio | 01 |
| `data/schools/AR/SLV/raw/` | `CE_2024 El Salvador.xlsx`, `SLV_municipio_centroids.csv` | padrón de CIMA y centro de cada municipio | 01, 04 |
| `data/schools/AR/CHL/raw/2026/` | `20261013_Directorio_Oficial_EE_2026_20260430_WEB.csv`, `20261020_Resumen_matrícula_UE_2026_20260430_PUBL.csv` | directorio 2026 y resumen de matrícula por unidad educativa | 01 |
| `data/schools/AR/<ISO>/processed/` | `<ISO>_total_cima.csv`, `<ISO>_total.csv`, `<ISO>_schools_with_context.csv`, `<ISO>_schools_clean.csv` | base CIMA vigente, del paquete de datos | 01, 02, 04, 04b, 05 |
| `data/schools/AR/` | `LAC_merged.csv` | base regional | 05 |
| `data/bounderys/LAC/level 0/`, `level 1/` y `level 2/` | `lac-level-0.shp`, `lac-level-1.shp`, `lac-level-2.shp` (con sus archivos `.dbf`, `.shx`, `.prj`) | límites de país, departamento y municipio | 02 (los tres), 04 (1 y 2) |
| `results/` | `geocode_cache.json`, `geocode_results.csv` | memoria y registro completo de geocodificación del paquete | 02, 04, pruebas |

El nombre de cada archivo del ministerio y la carpeta del corte (`raw/2025/`, `raw/2026/`) los fija `FUENTES_PAIS`;
si `raw/<corte>/` tiene archivos pero falta alguno de los declarados (por ejemplo, un nombre cambiado), el Step 01
se detiene antes de escribir nada y lista lo que falta y lo que hay. Si la carpeta está vacía, el país sigue con
`process_<ISO>` y el Step 01 lo dice. `results/geocode_results.csv`
tiene que ser el registro completo del paquete: la prueba `test_no_ghost_geocodes` revisa que cada coordenada
geocodificada de la base CIMA tenga su fila ahí. Con `uv sync` se instala `dbfread`.

Para repetir la prueba hay que volver a copiar desde el paquete los archivos de `processed/` y los dos de
`results/`: el Step 01 reemplaza `{ISO}_total_cima.csv` (deja la anterior en `processed/respaldo/` con la fecha del
día) y el Step 04 agrega filas al registro de geocodificación. Las rutas de los Steps 01, 02 y 04 están escritas
desde la raíz del repositorio: `IDB_ACCESS_DATA_ROOT` solo lo respetan los Steps 04b, 05 y 05b, así que la prueba se
corre con los datos en `data/` de este repositorio.

```bash
uv run python pipeline/01_build_cima.py --countries SLV CHL
uv run python pipeline/02_qc_coordinates.py --mode finalize --finalize-only --countries SLV CHL
uv run python pipeline/04_geocode_missing.py --countries SLV CHL
uv run python pipeline/02_qc_coordinates.py --mode finalize --finalize-only --countries SLV CHL
uv run python pipeline/04b_id_edificio.py --countries SLV CHL
uv run python pipeline/05_base_k_12_clean.py --countries SLV,CHL
uv run python pipeline/05b_base_calculadora.py --countries SLV CHL --corte 2025
uv run pytest tests -q
```

Resultado esperado (base de la calculadora, públicas K-12):

| País | Instituciones K-12 | Edificios | Sin coordenada | Coordenada no incluida por CIMA |
|---|---:|---:|---:|---:|
| El Salvador | 4.890 | 4.885 | 0 | 824 |
| Chile | 7.767 | 7.764 | 0 | 9 |

Los tres primeros conteos coinciden con la base 2025 de la calculadora. La última columna cambia porque ahora la
coordenada la revisa CIMA (con la revisión propia de la calculadora eran 779 y 13). Pruebas, después de la corrida: 504 pasan y 84
se saltan por falta de datos de los otros países (26 nov 2026).

### 11.5 Qué revisar

- `results/QC/<ISO>_<corte>_cambios.csv`: bajas (escuelas de la base anterior que no vienen) y coordenadas movidas.
- La línea del país en `results/calculadora/resumen_<corte>.csv`: instituciones, edificios, sin coordenada,
  coordenada no incluida, `regla_*` (escuelas por regla de edificio) y `cq_*` (`coordinate_quality`).
- `results/QC/id_edificio_validation.csv` del Step 05: el país debe tener 0 sintéticos.

---

*License: to be defined with the IDB before any publication. Ministry raw data
is not redistributed through this repository.*
