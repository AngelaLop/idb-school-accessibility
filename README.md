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
        S05["05 K-12 school base<br/>(id_edificio)"]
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
        CIMA["ISO_total_cima.csv × 22<br/>(47-col schema v2)"]
        K12["LAC_schools_k12_*.csv<br/>529,773 schools"]
        FMMOUT["accessibility_fmm_scl.csv<br/>2,330,256 rows / 22 countries"]
        OSRMOUT["accessibility_osrm_scl.csv<br/>700,050 rows / 19 countries"]
        DASH["dashboard exports<br/>(JSON + sqlite)"]
    end

    RAW --> S01
    S00 --> S01
    S01 --> S02
    BND --> S02
    S02 --> S03
    S02 <--> S04
    S02 --> CIMA
    CIMA --> S05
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
│   ├── 05_base_k_12_clean.py       # id_edificio resolution + 14-col school base
│   ├── 05a_formato_calculadora.py  # Calculadora: ministry download → input format (§11)
│   ├── 05b_base_calculadora.py     # Calculadora: reviewed base with id_edificio, 61 cols (§11)
│   ├── 05c_geocodificar_calculadora.py  # Calculadora: optional geocoding (§11)
│   ├── calculadora/                # Code for 05a–05c (format, readers, building rule, coordinate review)
│   ├── 06_pop_grid.py              # WorldPop 1km grid (pop, area_class, RWI, poverty)
│   ├── 07_friction_clip.py         # Clip MAP friction surfaces per country
│   ├── 07_schools_context.py       # Schools + grid context → LAC K-12 base
│   ├── 09_travel_time_fmm.py       # FMM travel-time rasters (2 modes × 3 levels)
│   ├── 09b_travel_time_osrm.py     # OSRM table queries (cell → K nearest schools)
│   ├── 09b_osrm_build_and_run.sh   # OSRM graph build + server driver (bash/Docker)
│   ├── 10_accessibility_aggregate.py    # FMM → SCL long format
│   ├── 10b_accessibility_aggregate_osrm.py  # OSRM → SCL long format
│   ├── constants.py                # Single source of truth (scope, schema, enums)
│   ├── qc_core.py                  # Shared QC helpers
│   ├── _paths.py                   # DATA_ROOT / RESULTS_ROOT (env-var overridable)
│   └── run_all.py                  # Steps 01–03 in sequence
├── tests/                          # pytest suite (857 tests; data-dependent tests skip without the bundle)
├── notebooks/                      # Colab: OSRM for ARG/MEX/BRA, RWI extraction
├── docs/                           # Methodology, QC specs, audits, limitations log
├── data/                           # NOT in git — the IDB data bundle mounts here (DATA_MANIFEST.md)
├── results/                        # Created by pipeline runs / shipped in the data bundle
├── DATA_MANIFEST.md                # External-input contract (sources, versions, layout)
├── definitions.md                  # Urban/semi-urban/dispersed thresholds
└── pyproject.toml + uv.lock        # Pinned environment (uv)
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
(47 columns) in `pipeline/constants.py`.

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

## 8. Pipeline status (2026-07-03)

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
uv run python pipeline/04_geocode_missing.py --countries {ISO}
uv run python pipeline/05_base_k_12_clean.py --countries all
uv run python pipeline/06_pop_grid.py --countries all
uv run python pipeline/07_schools_context.py --step join   # then: lac, lac-clean
uv run python pipeline/09_travel_time_fmm.py
bash pipeline/09b_osrm_build_and_run.sh                    # needs bash + Docker (or Colab)
uv run python pipeline/10_accessibility_aggregate.py
uv run python pipeline/10b_accessibility_aggregate_osrm.py

# Tests
uv run pytest tests/ -q
```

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
| BID admin polygons | LAC | ADM0/1/2 (12,531 ADM2) | Geographic frame |
| WorldPop 2023 (CN, R2025A) | Global | 100 m + 1 km | School-age population |
| MAP friction (Weiss et al. 2020) | Global | 1 km | FMM travel cost |
| Geofabrik OSM extracts | Per country | Road network | OSRM routing |
| IDB Poverty Maps | LAC | ADM1/ADM2 | Poverty, NBI |
| Meta Relative Wealth Index | Global | ~2.4 km | Wealth proxy |

---

## 11. Base revisada para la calculadora de aprendizaje digital (pasos 05a a 05c)

Estos pasos dejan la base de un país con una fila por institución pública K-12, la coordenada revisada con los
chequeos de CIMA y un `id_edificio`, en las 61 columnas que usa la calculadora de aprendizaje digital del BID
(eje de conectividad por edificio). Corren aparte de los pasos 01 a 10: no cambian los archivos de CIMA ni los
indicadores de accesibilidad.

El código viene del repositorio de la calculadora (`AngelaLop/digital_learning_calculator`, scripts
`bases_limpias.py`, `bases_2025.py`, `revision_coord_2025.py` y `geocodificar_2025.py`). Cada función dice de
dónde sale.

### 11.1 Qué se necesita

- El entorno: `uv sync`. No hay dependencias nuevas.
- Del paquete de datos: `data/bounderys/LAC/` (límites del BID, obligatorio) y, si existe,
  `data/schools/AR/<ISO>/processed/` (base de CIMA del país: completa coordenada, área y turnos). Si los datos
  están en otra carpeta, se indica con `IDB_ACCESS_DATA_ROOT`.
- La base nueva del país.

### 11.2 Paso a paso, desde que llega una base nueva

Los comandos se corren desde la raíz del repositorio. `<ISO>` es el código de tres letras del país y `<corte>` el
año del dato (por ejemplo `2025`).

1. **Ver si la base viene en el formato de entrada** (tabla 11.4: un csv UTF-8, una fila por institución).
   - Si viene: copiarla como `data/schools/calculadora/<corte>/<ISO>.csv` y seguir en el paso 3.
   - Si no viene (descarga del ministerio): copiar los archivos a `data/schools/calculadora/<corte>/crudo/<ISO>/`.
2. **Llevarla al formato** (solo si no venía):

   ```bash
   uv run python pipeline/05a_formato_calculadora.py --countries <ISO> --corte <corte>
   ```

   Hay lector para El Salvador (`SLV`) y Chile (`CHL`). Otro país necesita su lector en
   `pipeline/calculadora/lectores.py`, con los mismos filtros que el script de CIMA del país (sector público y
   educación común). El encabezado de ese archivo dice cómo agregarlo.
3. **Corte anterior** (opcional): si el país ya tiene base revisada de un corte anterior, debe estar en
   `data/schools/calculadora/<previo>/<ISO>.parquet`. Completa nombre, dirección, turnos y área cuando la base
   nueva no los trae.
4. **Base revisada con `id_edificio`**:

   ```bash
   uv run python pipeline/05b_base_calculadora.py --countries <ISO> --corte <corte> --previo <previo>
   ```

   Sin corte anterior, se omite `--previo`. Con `--internet-previo <ISO>`, las instituciones sin dato de internet
   toman el del corte anterior.
5. **Revisar la línea del país** en `results/calculadora/resumen_<corte>.csv` (sección 11.5).
6. **Geocodificar** (solo si `sin_coordenada` o `rev_no_buena` no son cero y la base trae dirección o municipio):

   ```bash
   uv run python -u pipeline/05c_geocodificar_calculadora.py --countries <ISO> --corte <corte>
   ```

   Sale a internet (ArcGIS, Photon y Nominatim, con los umbrales del paso 04). Con `--solo-cache` usa solo los
   cachés. Después se repite el paso 4, que toma los puntos y revisa la dirección.
7. **Entregar** `data/schools/calculadora/<corte>/<ISO>.parquet` y `results/calculadora/resumen_<corte>.csv`. El
   parquet tiene dato por escuela: no va a git ni a una página pública.

### 11.3 Ejemplo: El Salvador y Chile, corte 2025

Prueba del 26 nov 2026. El Salvador ya tenía base 2025 en la calculadora y sirve de control. Chile es nuevo
(directorio oficial 2026 del Mineduc).

```text
# archivos del ministerio
data/schools/calculadora/2025/crudo/SLV/  MATRICULA-2024-POR-CE_GRADO-Y-SEXO_DOCENTES_publicar-oficial.xlsx
                                          centros_sv.csv
data/schools/calculadora/2025/crudo/CHL/  20261013_Directorio_Oficial_EE_2026_20260430_WEB.csv
                                          20261020_Resumen_matrícula_UE_2026_20260430_PUBL.csv
# corte anterior de El Salvador y su geocodificación (vienen de la calculadora)
data/schools/calculadora/2024/SLV.parquet
data/schools/calculadora/2025/SLV_geocodificadas.csv
```

```bash
uv run python pipeline/05a_formato_calculadora.py --countries SLV,CHL --corte 2025
uv run python pipeline/05b_base_calculadora.py --countries SLV,CHL --corte 2025 --previo 2024
```

| País | Instituciones K-12 | Edificios | Sin coordenada | Coordenada no buena | Públicas K-12 en la base de CIMA |
|---|---:|---:|---:|---:|---:|
| El Salvador | 4.890 | 4.885 | 0 | 779 | 4.880 |
| Chile | 7.767 | 7.764 | 0 | 13 | 7.856 |

El Salvador da lo mismo que la base 2025 de la calculadora, celda por celda en las 61 columnas.

### 11.4 Formato de entrada

Un csv UTF-8 por país, una fila por institución, en `data/schools/calculadora/<corte>/<ISO>.csv`. Es lo que se le
pide a CIMA. La lista completa, con el uso de cada columna, está en `ENTRADA` de `pipeline/calculadora/formato.py`.

| Columna | Contenido | Obligatoria |
|---|---|---|
| `id_centro` | código oficial, único en el país | sí |
| `latitud`, `longitud` | WGS84, grados decimales, cada una en su columna; vacías si no hay | sí |
| `nivel_inicial`, `nivel_primaria`, `nivel_secbaja`, `nivel_secalta` | 0 o 1 | sí |
| `nombre`, `direccion` | texto | no; sin ellos la regla de edificios junta más |
| `adm1_decl`, `adm2_decl` | departamento y municipio declarados | no; sin ellos no se revisa la coordenada |
| `adm1_cod`, `adm2_cod` | código oficial del departamento y municipio (Colombia, Chile) | no |
| `origen_coordenada` | `ministerio`, `geocodificada_calle` o `geocodificada_centroide` | no |
| `sector`, `modalidad`, `estado` | `publico` o `privado`, `comun` u otra, `activa` o `cerrada`; el paso deja público, común y activa | no |
| `turno_manana`, `turno_tarde`, `turno_otros` | 0 o 1 | no; sin ellos la regla de edificios junta más |
| `codigo_edificio` | código del local o planta física del ministerio | no; si viene, manda sobre la regla |
| `matricula_inicial` a `matricula_secalta`, `matricula_basica`, `matricula_total`, `docentes_total` | enteros | no |
| `internet`, `internet_tipo` | 1, 0 o vacío; tipo de conexión | no |
| `fuente`, `fecha_corte` | archivo de origen y fecha del dato | no |

### 11.5 Qué revisar en el resumen

- `instituciones_k12` contra el corte anterior y contra `cima_mayo_publicas_k12` (públicas K-12 en la base de CIMA
  del país). Una diferencia grande indica un filtro distinto al de CIMA.
- `filtro_fuera_sector_privado`, `filtro_fuera_estado`, `filtro_fuera_modalidad`, `filtro_sin_id_centro`: cuántas
  filas del archivo salieron y por qué.
- `edificios` e `inst_por_edificio`: cuántas instituciones comparten edificio.
- `sin_coordenada`, `rev_no_buena` y su detalle (`rev_adm_no_coincide`, `rev_fuera_de_los_limites`,
  `rev_centroide`): instituciones cuyo punto no cae donde la base dice.
- Si la base trae código de edificio, `results/calculadora/validacion_<corte>.csv` compara la regla con ese código.

### 11.6 Salida y regla de edificios

`<ISO>.parquet` tiene las 61 columnas de `COLS` en `pipeline/calculadora/base.py`: identificación (`id_centro`,
`id_edificio`, `regla_edificio`), coordenada y su revisión (`origen_coordenada`, `revision_coordenada`,
`coordenada_buena_revisada`), niveles, turnos, matrícula, internet y la base de CIMA cuando el punto es el mismo
(`coordinate_quality`, `area_class`, `cell_id`).

`id_edificio` sale, en este orden: sin coordenada, un edificio por institución; con código de edificio del
ministerio, ese código; si no, la regla de dirección, nivel y turno, y nombre entre las instituciones del mismo
punto, con la regla de centroide (detalle en `pipeline/calculadora/edificios.py`).

---

*License: to be defined with the IDB before any publication. Ministry raw data
is not redistributed through this repository.*
