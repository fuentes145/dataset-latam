#!/usr/bin/env python
from __future__ import annotations

import os
import sys
import argparse
import logging
import pandas as pd


def add_links(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["entity_url"] = "https://www.wikidata.org/wiki/" + df["qid"].astype(str)
    df["property_url"] = "https://www.wikidata.org/wiki/Property:" + df["property_id"].astype(str)
    def value_url(row):
        vid = str(row.get("value_id") or "")
        return "https://www.wikidata.org/wiki/" + vid if vid.startswith("Q") else ""
    df["value_url"] = df.apply(value_url, axis=1)
    return df


def main() -> None:
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    processed_dir_default = os.path.join(base_dir, "data", "processed")

    parser = argparse.ArgumentParser(description="Enriquece facts.csv con columnas de URLs")
    parser.add_argument("--input", default=os.path.join(processed_dir_default, "facts.csv"), help="Ruta a facts.csv")
    parser.add_argument("--out_dir", default=processed_dir_default, help="Directorio de salida")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")

    if not os.path.exists(args.input):
        raise FileNotFoundError(f"Missing {args.input}. Run build_dataset.py first.")
    df = pd.read_csv(args.input)
    df2 = add_links(df)
    os.makedirs(args.out_dir, exist_ok=True)
    out_csv = os.path.join(args.out_dir, "facts_enriched.csv")
    df2.to_csv(out_csv, index=False)
    try:
        out_pq = os.path.join(args.out_dir, "facts_enriched.parquet")
        df2.to_parquet(out_pq, index=False)
    except Exception:
        pass
    logging.info("Escrito %s filas → %s", len(df2), out_csv)


if __name__ == "__main__":
    main()



