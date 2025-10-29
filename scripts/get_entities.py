#!/usr/bin/env python
"""Selección de figuras históricas por región (LATAM/Europa) vía Wikidata.

Provee CLI para elegir región, límites y directorio de salida.
"""
from __future__ import annotations

import os
import sys
import time
import random
import argparse
import logging
from dataclasses import dataclass
from typing import List, Callable, Optional

import pandas as pd
from SPARQLWrapper import SPARQLWrapper, JSON
from dotenv import load_dotenv


WIKIDATA_ENDPOINT = "https://query.wikidata.org/sparql"


LATAM_COUNTRY_QIDS: List[str] = [
    "Q414",  # Argentina
    "Q750",  # Bolivia
    "Q155",  # Brazil
    "Q298",  # Chile
    "Q739",  # Colombia
    "Q800",  # Costa Rica
    "Q241",  # Cuba
    "Q786",  # Dominican Republic
    "Q736",  # Ecuador
    "Q792",  # El Salvador
    "Q774",  # Guatemala
    "Q790",  # Haiti
    "Q783",  # Honduras
    "Q96",   # Mexico
    "Q811",  # Nicaragua
    "Q804",  # Panama
    "Q733",  # Paraguay
    "Q419",  # Peru
    "Q1183", # Puerto Rico
    "Q77",   # Uruguay
    "Q717",  # Venezuela
]


EUROPE_COUNTRY_QIDS: List[str] = [
    "Q222",  # Albania
    "Q228",  # Andorra
    "Q40",   # Austria
    "Q184",  # Belarus
    "Q31",   # Belgium
    "Q225",  # Bosnia and Herzegovina
    "Q219",  # Bulgaria
    "Q224",  # Croatia
    "Q229",  # Cyprus
    "Q213",  # Czechia
    "Q35",   # Denmark
    "Q191",  # Estonia
    "Q33",   # Finland
    "Q142",  # France
    "Q183",  # Germany
    "Q41",   # Greece
    "Q28",   # Hungary
    "Q189",  # Iceland
    "Q27",   # Ireland
    "Q38",   # Italy
    "Q1246", # Kosovo
    "Q211",  # Latvia
    "Q347",  # Liechtenstein
    "Q37",   # Lithuania
    "Q32",   # Luxembourg
    "Q233",  # Malta
    "Q217",  # Moldova
    "Q235",  # Monaco
    "Q236",  # Montenegro
    "Q55",   # Netherlands
    "Q221",  # North Macedonia
    "Q20",   # Norway
    "Q36",   # Poland
    "Q45",   # Portugal
    "Q218",  # Romania
    "Q159",  # Russia
    "Q238",  # San Marino
    "Q403",  # Serbia
    "Q214",  # Slovakia
    "Q215",  # Slovenia
    "Q29",   # Spain
    "Q34",   # Sweden
    "Q39",   # Switzerland
    "Q212",  # Ukraine
    "Q145",  # United Kingdom
    "Q237",  # Vatican City
]


@dataclass
class QueryConfig:
    region_name: str
    country_qids: List[str]
    limit: int = 1500
    timeout_s: int = 300
    max_retries: int = 5
    chunk_size: int = 15


@dataclass
class ProgressTracker:
    total_countries: int
    processed_countries: int = 0
    start_ts: float = time.time()
    log: Callable[[str], None] = print
    progress_file: Optional[str] = None

    def advance(self, n: int) -> None:
        self.processed_countries += n
        pct = (self.processed_countries / max(1, self.total_countries)) * 100.0
        elapsed = time.time() - self.start_ts
        rate = self.processed_countries / max(1e-6, elapsed)
        remaining = max(0.0, self.total_countries - self.processed_countries)
        eta_s = remaining / max(1e-6, rate)
        msg = f"Progress Europe: {self.processed_countries}/{self.total_countries} countries ({pct:.1f}%), ETA ~{eta_s/60:.1f} min"
        self.log(msg, flush=True)
        if self.progress_file:
            try:
                with open(self.progress_file, "w", encoding="utf-8") as f:
                    f.write(msg + "\n")
            except Exception:
                pass


def build_query(country_qids: List[str], limit: int) -> str:
    values = " ".join(f"wd:{qid}" for qid in country_qids)
    return f"""
    SELECT ?item ?itemLabel ?sitelinks (SAMPLE(?country) AS ?anyCountry) ?anyCountryLabel WHERE {{
      VALUES ?country {{ {values} }}
      ?item wdt:P31 wd:Q5 .            # instance of: human
      ?item wdt:P27 ?country .         # citizenship in list
      ?item wdt:P570 ?dateOfDeath .    # deceased
      ?item wikibase:sitelinks ?sitelinks .
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en" }}
    }}
    GROUP BY ?item ?itemLabel ?sitelinks ?anyCountryLabel
    ORDER BY DESC(?sitelinks)
    LIMIT {limit}
    """


def make_client() -> SPARQLWrapper:
    load_dotenv()
    user_agent = os.getenv("WIKIDATA_USER_AGENT", "dataset-latam/0.1 (+https://www.wikidata.org)")
    client = SPARQLWrapper(WIKIDATA_ENDPOINT, agent=user_agent)
    client.setReturnFormat(JSON)
    return client


def run_query(client: SPARQLWrapper, query: str, timeout_s: int, max_retries: int) -> pd.DataFrame:
    client.setQuery(query)
    last_err: Exception | None = None
    for attempt in range(max_retries):
        effective_timeout = min(timeout_s * (2 ** attempt), 600)
        client.setTimeout(effective_timeout)
        # Small courtesy pause + backoff jitter
        sleep_s = (0.2 if attempt == 0 else (2 ** attempt)) + random.uniform(0, 0.5)
        time.sleep(sleep_s)
        try:
            results = client.query().convert()
            break
        except Exception as e:
            last_err = e
            # On final attempt, re-raise
            if attempt == max_retries - 1:
                raise
            # Otherwise, continue loop to retry
            continue
    rows = results.get("results", {}).get("bindings", [])
    records = []
    for r in rows:
        qid = r["item"]["value"].split("/")[-1]
        label = r.get("itemLabel", {}).get("value", "")
        sitelinks = int(r.get("sitelinks", {}).get("value", 0))
        country_qid = r.get("anyCountry", {}).get("value", "").split("/")[-1]
        country_label = r.get("anyCountryLabel", {}).get("value", "")
        records.append({
            "qid": qid,
            "label": label,
            "sitelinks": sitelinks,
            "country": country_qid,
            "country_label": country_label,
        })
    df = pd.DataFrame.from_records(records)
    # Ensure unique persons by qid, keeping top by sitelinks if duplicates
    if not df.empty:
        df = df.sort_values(["sitelinks", "qid"], ascending=[False, True])
        df = df.drop_duplicates(subset=["qid"], keep="first").reset_index(drop=True)
    return df


def _fetch_countries_adaptive(client: SPARQLWrapper, country_qids: List[str], limit: int, timeout_s: int, max_retries: int, depth: int = 0, tracker: ProgressTracker | None = None, on_chunk: Optional[Callable[[pd.DataFrame], None]] = None) -> pd.DataFrame:
    indent = "  " * (depth + 1)
    try:
        print(f"{indent}- Querying {len(country_qids)} countries...", flush=True)
        query = build_query(country_qids, limit)
        df = run_query(client, query, timeout_s=timeout_s, max_retries=max_retries)
        if tracker is not None:
            tracker.advance(len(country_qids))
        if on_chunk is not None and not df.empty:
            on_chunk(df)
        return df
    except Exception as e:
        if len(country_qids) == 1:
            print(f"{indent}! Failed on single country {country_qids[0]}: {e}", flush=True)
            raise
        mid = len(country_qids) // 2
        left = country_qids[:mid]
        right = country_qids[mid:]
        print(f"{indent}Timeout/err, splitting into {len(left)} + {len(right)} countries...", flush=True)
        left_df = _fetch_countries_adaptive(client, left, limit, timeout_s, max_retries, depth=depth + 1, tracker=tracker, on_chunk=on_chunk)
        right_df = _fetch_countries_adaptive(client, right, limit, timeout_s, max_retries, depth=depth + 1, tracker=tracker, on_chunk=on_chunk)
        return pd.concat([left_df, right_df], ignore_index=True)


def _make_partial_writer(output_dir: str, region: str, limit: int) -> Callable[[pd.DataFrame], None]:
    partial_path = os.path.join(output_dir, f"{region}_top{limit}_figures.partial.csv")

    def _write(df_chunk: pd.DataFrame) -> None:
        try:
            if os.path.exists(partial_path):
                current = pd.read_csv(partial_path)
            else:
                current = pd.DataFrame(columns=["qid", "label", "sitelinks", "country", "country_label"])
            combined = pd.concat([current, df_chunk], ignore_index=True)
            if not combined.empty:
                combined = combined.sort_values(["sitelinks", "qid"], ascending=[False, True])
                combined = combined.drop_duplicates(subset=["qid"], keep="first").reset_index(drop=True)
                if len(combined) > limit:
                    combined = combined.head(limit).copy()
            combined.to_csv(partial_path, index=False)
        except Exception:
            pass

    return _write


def fetch_region(config: QueryConfig, output_dir: str) -> pd.DataFrame:
    client = make_client()
    tracker = None
    if config.region_name == "europe":
        tracker = ProgressTracker(total_countries=len(config.country_qids))
        tracker.progress_file = os.path.join(output_dir, "europe_progress.txt")
        on_chunk = _make_partial_writer(output_dir, config.region_name, config.limit)
    else:
        on_chunk = None
    df = _fetch_countries_adaptive(
        client,
        config.country_qids,
        config.limit,
        config.timeout_s,
        config.max_retries,
        tracker=tracker,
        on_chunk=on_chunk,
    )
    if not df.empty:
        df = df.sort_values(["sitelinks", "qid"], ascending=[False, True])
        df = df.drop_duplicates(subset=["qid"], keep="first").reset_index(drop=True)
        if len(df) > config.limit:
            df = df.head(config.limit).copy()
    return df


def execute(region: str, limit: int, timeout: int, output_dir: str) -> None:
    os.makedirs(output_dir, exist_ok=True)
    logging.info("Salida: %s", output_dir)

    if region in ("latam", "both"):
        logging.info("Obteniendo LATAM (top %s)...", limit)
        latam_cfg = QueryConfig(region_name="latam", country_qids=LATAM_COUNTRY_QIDS, limit=limit, timeout_s=timeout)
        latam_df = fetch_region(latam_cfg, output_dir)
        latam_path = os.path.join(output_dir, f"latam_top{limit}_figures.csv")
        latam_df.to_csv(latam_path, index=False)
        logging.info("Guardado %s filas → %s", len(latam_df), latam_path)

    if region in ("europe", "both"):
        logging.info("Obteniendo EUROPE (top %s)...", limit)
        europe_cfg = QueryConfig(region_name="europe", country_qids=EUROPE_COUNTRY_QIDS, limit=limit, timeout_s=timeout)
        europe_df = fetch_region(europe_cfg, output_dir)
        europe_path = os.path.join(output_dir, f"europe_top{limit}_figures.csv")
        europe_df.to_csv(europe_path, index=False)
        logging.info("Guardado %s filas → %s", len(europe_df), europe_path)


def main_cli(default_out: str) -> None:
    parser = argparse.ArgumentParser(description="Selecciona top figuras históricas por región (Wikidata)")
    parser.add_argument("out", nargs="?", default=default_out, help="Directorio de salida (por defecto data/raw)")
    parser.add_argument("--region", choices=["latam", "europe", "both"], default="both", help="Región a procesar")
    parser.add_argument("--limit", type=int, default=1500, help="Límite por región")
    parser.add_argument("--timeout", type=int, default=300, help="Timeout base por consulta (s)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
    out_dir = os.path.abspath(args.out)
    execute(args.region, args.limit, args.timeout, out_dir)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "data", "raw")
    out = os.path.abspath(out)
    main_cli(out)


