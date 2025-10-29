## Dataset LATAM: Grafo paralelo de figuras históricas (Wikidata)

Este documento reúne en un solo lugar: descripción del dataset, método de construcción, diccionario de datos, ejemplos, fortalezas/debilidades, reproducibilidad y notas prácticas.

### 1) Resumen
- 3.000 figuras históricas: 1.500 LATAM + 1.500 Europa.
- Selección por relevancia usando `wikibase:sitelinks` (proxy robusto de prominencia multilingüe).
- Sólo personas fallecidas (Q5 con P570) y con ciudadanía (P27) en listas de países por región.
- Hechos extraídos por entidad: P19 (lugar de nacimiento), P569 (fecha nac.), P570 (fecha muerte), P106 (ocupación), P69 (educado en), P800 (obra notable).
- Entregables finales: `data/processed/facts.csv` y `facts_enriched.csv` (con URLs).

### 2) Método de construcción
Pipeline en dos pasos con Python + SPARQL:
1. Selección de entidades (scripts/get_entities.py)
   - Consulta a Wikidata para humanos (Q5) con P27 en países de la región y P570 presente.
   - Orden por `sitelinks` desc y límite 1500 por región.
   - Manejo de 504/timeouts: reintentos con backoff y particionado adaptativo por países.
   - Salidas: `data/raw/latam_top1500_figures.csv` y `data/raw/europe_top1500_figures.csv`.
2. Extracción de hechos (scripts/build_dataset.py)
   - Para los 3.000 QIDs, extrae P19, P569, P570, P106, P69, P800.
   - Batching (≈40 QIDs), reintentos, etiquetas en es/en.
   - Salidas: `data/processed/facts.csv` y `facts.parquet`.
   - Enriquecido opcional (scripts/enrich_facts.py): URLs en `facts_enriched.csv`.

CLI útil:
- `python scripts/get_entities.py --region both --limit 1500 --timeout 300 data/raw`
- `python scripts/build_dataset.py --batch_size 40 --timeout 120`
- `python scripts/enrich_facts.py --input data/processed/facts.csv --out_dir data/processed`

Tiempos observados (aprox.): selección 1–10 min; extracción 5–20 min.

### 3) Diccionario de datos (facts.csv)
- qid: QID de la entidad (persona), ej. Q909.
- entity_label: etiqueta humana (es/en).
- property_id: P19, P569, P570, P106, P69, P800.
- property_label: nombre legible de la propiedad (es/en).
- value_id: QID si el valor es entidad (para literales queda vacío).
- value_text: texto (literal) o etiqueta del valor.
- region: `latam` o `europe`.

En `facts_enriched.csv` se agregan:
- entity_url, property_url, value_url (derivadas de los IDs).

### 4) Ejemplos representativos
- Q306 (Sebastián Piñera), P19 → Q2887 (Santiago de Chile).
- Q909 (J. L. Borges), P106 → Escritor.
- Q42 (Douglas Adams), P800 → The Hitchhiker's Guide to the Galaxy.

### 5) Criterios de calidad del enunciado
- Originalidad: grafo paralelo por región; selección por sitelinks para prominencia multilingüe.
- Profundidad: 3.000 entidades, propiedades biográficas y culturales.
- Robustez: fallecidos (P570), dedupe por QID, etiquetas es/en, reintentos/backoff y particionado para consultas.
- Completitud: esquema fijo para todas las entidades; se retienen valores múltiples por propiedad.

### 6) Fortalezas y debilidades
Fortalezas
- Reproducible end-to-end con scripts y parámetros claros.
- Comparabilidad LATAM vs Europa gracias a esquema y selección simétricos.
- Sitelinks reduce sesgos de un solo idioma.

Debilidades / sesgos potenciales
- Sitelinks favorece figuras globales/recientes.
- Ciudadanías múltiples: se muestra una representativa en selección (no afecta extracción de hechos).
- Dependencia de cobertura/calidad de Wikidata.

### 7) Reproducibilidad
Requisitos: Python 3.13; `pip install -r requirements.txt`.
Pasos:
1. Selección: `python scripts/get_entities.py data/raw`
2. Hechos: `python scripts/build_dataset.py`
3. Enriquecido (opcional): `python scripts/enrich_facts.py`

Artefactos finales que se versionan:
- `data/raw/latam_top1500_figures.csv`, `data/raw/europe_top1500_figures.csv`
- `data/processed/facts.csv`, `facts_enriched.csv` (+ sus `.parquet`)

### 8) Decisiones de diseño (resumen)
- Propósito del ranking: usar `wikibase:sitelinks` por robustez y facilidad de obtención.
- Idiomas de etiquetas: `es,en` para facilitar lectura y comparaciones.
- Manejo de timeouts: reintentos exponenciales, timeouts crecientes, y división de países al fallar.
- Filtro a fallecidos: estabiliza datos y evita polémicas contemporáneas.

### 9) Trabajo futuro (ideas)
- Agregar propiedades: P20 (lugar de muerte), P21 (sexo/género).
- Estratificar por siglo de nacimiento/actividad.
- Métricas alternativas de relevancia (ej. PageRank en grafo de Wikidata).

