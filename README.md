## Dataset LATAM

Este repositorio construye un dataset de Figuras Históricas como un grafo paralelo entre Latinoamérica y Europa usando Wikidata (SPARQL).

### Requisitos
- Python 3.13 (ya configurado en `.venv`)

### Configuración del entorno
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```


### Estructura
- `scripts/get_entities.py`: obtiene top 1500 figuras por región (LATAM, Europa).
- `scripts/build_dataset.py`: extrae propiedades para cada QID.
- `scripts/enrich_facts.py`: agrega URLs derivadas.
- `data/raw/`: salidas CSV por región.
- `data/processed/`: dataset final y enriquecido.
- `descripcion_dataset.md`: documento principal con método, diccionario y detalles.

### Uso
```bash
source .venv/bin/activate
python scripts/get_entities.py data/raw
```

Genera:
- `data/raw/latam_top1500_figures.csv`
- `data/raw/europe_top1500_figures.csv`

Columnas: `qid`, `label`, `sitelinks`, `country`, `country_label`.

### Construcción del dataset de hechos (Script 2)
- Propiedades extraídas por entidad: P19, P569, P570, P106, P69, P800.

```bash
source .venv/bin/activate
python scripts/build_dataset.py
```

Salidas:
- `data/processed/facts.csv` (tripletas aplanadas por entidad y propiedad)
- `data/processed/facts.parquet` (si `pyarrow` está disponible)

Columnas: `qid`, `entity_label`, `property_id`, `property_label`, `value_id`, `value_text`, `region`.

### Notas
- Se filtra por `Humano (Q5)` con `ciudadanía (P27)` en listas predefinidas y `fecha de muerte (P570)` presente.
- Se usa `wikibase:sitelinks` para ordenar por relevancia y `SAMPLE(?country)` para asignar un país representativo cuando hay múltiples ciudadanías.

### Reproducibilidad y tiempos
- Script 1 (selección): 1–10 minutos (según carga del endpoint)
- Script 2 (hechos): 5–20 minutos (observado ~75 batches × 40 QIDs)



### Makefile (atajos opcionales)
Requiere GNU Make (suele venir instalado por defecto).

- `make setup`: crea `.venv` e instala `requirements.txt`
- `make get-entities`: obtiene LATAM y Europa → `data/raw/`
- `make build`: construye `data/processed/facts.*`
- `make enrich`: agrega URLs → `facts_enriched.*`
- `make clean`: limpia logs/partials/pids

Alternativa: puedes ejecutar los scripts directamente con Python si no deseas usar `make`.