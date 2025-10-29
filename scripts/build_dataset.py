#!/usr/bin/env python
from __future__ import annotations

import os
import sys
import time
import random
from dataclasses import dataclass
from typing import List, Dict, Any, Optional
import argparse
import logging

import pandas as pd
from SPARQLWrapper import SPARQLWrapper, JSON
from dotenv import load_dotenv


WIKIDATA_ENDPOINT = "https://query.wikidata.org/sparql"


# Properties to extract per entity
PROPERTIES: List[str] = [
    "P19",   # place of birth
    "P569",  # date of birth
    "P570",  # date of death
    "P106",  # occupation
    "P69",   # educated at
    "P800",  # notable work
]


@dataclass
class QuerySettings:
    batch_size: int = 40
    timeout_s: int = 120
    max_retries: int = 5
    progress_file: Optional[str] = None
    partial_csv: Optional[str] = None


def make_client() -> SPARQLWrapper:
    load_dotenv()
    user_agent = os.getenv("WIKIDATA_USER_AGENT", "dataset-latam/0.1 (+https://www.wikidata.org)")
    client = SPARQLWrapper(WIKIDATA_ENDPOINT, agent=user_agent)
    client.setReturnFormat(JSON)
    return client


def build_query_for_qids(qids: List[str], properties: List[str]) -> str:
    values_items = " ".join(f"wd:{qid}" for qid in qids)
    values_props = " ".join(f"wdt:{pid}" for pid in properties)
    return f"""
    SELECT ?item ?itemLabel ?qid ?prop ?propId ?propEntity ?propEntityLabel ?value ?valueId ?valueLabel WHERE {{
      VALUES ?item {{ {values_items} }}
      VALUES ?prop {{ {values_props} }}
      OPTIONAL {{ ?item ?prop ?value }}
      BIND(STRAFTER(STR(?item), "/entity/") AS ?qid)
      BIND(STRAFTER(STR(?prop), "/prop/direct/") AS ?propId)
      BIND(IRI(CONCAT("http://www.wikidata.org/entity/", ?propId)) AS ?propEntity)
      BIND(IF(isIRI(?value), STRAFTER(STR(?value), "/entity/"), STR(?value)) AS ?valueId)
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en". }}
    }}
    """


def run_query(client: SPARQLWrapper, query: str, settings: QuerySettings) -> Dict[str, Any]:
    last_err = None
    for attempt in range(settings.max_retries):
        effective_timeout = min(settings.timeout_s * (2 ** attempt), 600)
        client.setTimeout(effective_timeout)
        # courtesy backoff + jitter
        sleep_s = (0.2 if attempt == 0 else (2 ** attempt)) + random.uniform(0, 0.5)
        time.sleep(sleep_s)
        try:
            client.setQuery(query)
            return client.query().convert()
        except Exception as e:
            last_err = e
            if attempt == settings.max_retries - 1:
                raise
            continue
    raise RuntimeError(f"Unreachable; last_err={last_err}")


def parse_results(results: Dict[str, Any]) -> pd.DataFrame:
    rows = results.get("results", {}).get("bindings", [])
    records: List[Dict[str, Any]] = []
    for r in rows:
        qid = r.get("qid", {}).get("value", "")
        item_label = r.get("itemLabel", {}).get("value", "")
        prop_iri = r.get("prop", {}).get("value", "")
        prop_id = r.get("propId", {}).get("value", "")
        prop_label = r.get("propEntityLabel", {}).get("value", "") or r.get("propLabel", {}).get("value", "") or prop_id
        value_raw = r.get("value", {}).get("value", None)
        value_id = r.get("valueId", {}).get("value", None)
        value_label = r.get("valueLabel", {}).get("value", None)
        value_is_iri = prop_iri != "" and value_raw is not None and value_raw.startswith("http")
        value_text = value_label if value_is_iri else value_id
        if value_raw is None:
            continue
        records.append({
            "qid": qid,
            "entity_label": item_label,
            "property_id": prop_id,
            "property_label": prop_label,
            "value_id": value_id if value_is_iri else None,
            "value_text": value_text,
        })
    return pd.DataFrame.from_records(records)


def build_dataset(latam_csv: str, europe_csv: str, output_dir: str, settings: QuerySettings) -> pd.DataFrame:
    os.makedirs(output_dir, exist_ok=True)

    latam_df = pd.read_csv(latam_csv)
    europe_df = pd.read_csv(europe_csv)
    latam_df["region"] = "latam"
    europe_df["region"] = "europe"
    entities = pd.concat([latam_df, europe_df], ignore_index=True)

    qids: List[str] = entities["qid"].astype(str).unique().tolist()
    qid_to_region = dict(zip(entities["qid"], entities["region"]))

    client = make_client()
    all_frames: List[pd.DataFrame] = []
    start_ts = time.time()
    total_batches = ((len(qids) - 1) // settings.batch_size) + 1
    for i in range(0, len(qids), settings.batch_size):
        batch = qids[i:i + settings.batch_size]
        batch_idx = i//settings.batch_size + 1
        logging.info("Batch %s / %s (size=%s)", batch_idx, total_batches, len(batch))
        query = build_query_for_qids(batch, PROPERTIES)
        results = run_query(client, query, settings)
        df = parse_results(results)
        if not df.empty:
            df["region"] = df["qid"].map(qid_to_region)
            all_frames.append(df)

            # Incremental write
            if settings.partial_csv:
                try:
                    if os.path.exists(settings.partial_csv):
                        cur = pd.read_csv(settings.partial_csv)
                    else:
                        cur = pd.DataFrame(columns=["qid", "entity_label", "property_id", "property_label", "value_id", "value_text", "region"])
                    combined = pd.concat([cur, df], ignore_index=True)
                    combined = combined.drop_duplicates(subset=["qid", "property_id", "value_id", "value_text"], keep="first").reset_index(drop=True)
                    combined.to_csv(settings.partial_csv, index=False)
                except Exception:
                    pass

        # Progress/ETA
        if settings.progress_file:
            processed = batch_idx
            elapsed = time.time() - start_ts
            rate = processed / max(1e-6, elapsed)
            remaining = max(0.0, total_batches - processed)
            eta_s = remaining / max(1e-6, rate)
            try:
                with open(settings.progress_file, "w", encoding="utf-8") as f:
                    f.write(f"Batches: {processed}/{total_batches} (~{processed/total_batches*100:.1f}%), ETA ~{eta_s/60:.1f} min\n")
            except Exception:
                pass

    if not all_frames:
        final_df = pd.DataFrame(columns=["qid", "entity_label", "property_id", "property_label", "value_id", "value_text", "region"])
    else:
        final_df = pd.concat(all_frames, ignore_index=True)

    # Save outputs
    csv_path = os.path.join(output_dir, "facts.csv")
    final_df.to_csv(csv_path, index=False)
    try:
        pq_path = os.path.join(output_dir, "facts.parquet")
        final_df.to_parquet(pq_path, index=False)
    except Exception:
        pass

    return final_df


def main() -> None:
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    raw_dir = os.path.join(base_dir, "data", "raw")
    out_dir_default = os.path.join(base_dir, "data", "processed")

    parser = argparse.ArgumentParser(description="Construye dataset de hechos a partir de QIDs (Wikidata)")
    parser.add_argument("--latam_csv", default=os.path.join(raw_dir, "latam_top1500_figures.csv"), help="CSV de QIDs LATAM")
    parser.add_argument("--europe_csv", default=os.path.join(raw_dir, "europe_top1500_figures.csv"), help="CSV de QIDs Europa")
    parser.add_argument("--out", default=out_dir_default, help="Directorio de salida (processed)")
    parser.add_argument("--batch_size", type=int, default=40, help="Tamaño de batch de QIDs")
    parser.add_argument("--timeout", type=int, default=120, help="Timeout base por consulta (s)")
    parser.add_argument("--props", default=",".join(PROPERTIES), help="Lista de propiedades P-IDs separadas por coma")
    parser.add_argument("--progress_file", default=None, help="Ruta a archivo de progreso (opcional)")
    parser.add_argument("--partial_csv", default=None, help="Ruta a CSV parcial (opcional)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)

    # Override globals if props provided
    global PROPERTIES
    PROPERTIES = [p.strip() for p in args.props.split(",") if p.strip()]

    settings = QuerySettings(batch_size=args.batch_size, timeout_s=args.timeout, progress_file=args.progress_file, partial_csv=args.partial_csv)
    build_dataset(args.latam_csv, args.europe_csv, out_dir, settings)


if __name__ == "__main__":
    main()


