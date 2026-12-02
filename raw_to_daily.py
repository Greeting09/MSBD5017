"""Rebuild the exact input CSV from the supplied original API cache."""

import argparse
import csv
from datetime import date, timedelta, datetime, timezone
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile


B = Path(__file__).resolve().parents[1]


def rebuild(destination):
    destination = Path(destination).resolve()
    assert destination != (B / "data/eth_daily_features.csv").resolve()
    with ZipFile(B / "data/eth_raw_api_cache.zip") as archive:
        def read(name):
            return json.loads(archive.read(name), parse_float=Decimal)
        for line in archive.read("SHA256SUMS.txt").decode().splitlines():
            checksum, name = line.split("  ", 1)
            assert hashlib.sha256(archive.read(name)).hexdigest() == checksum
        cm = {}
        for page in read("source_manifest.json"):
            if page["name"] == "coin_metrics" and page["status"] == 200:
                for row in read(page["file"])["data"]:
                    day = row["time"][:10]
                    assert day not in cm
                    cm[day] = row
        def day(seconds):
            return datetime.fromtimestamp(seconds, timezone.utc).date().isoformat()
        tvl = {day(r["date"]): r["tvl"] for r in read("defillama_tvl.json")}
        dex = {day(t): value for t, value in read("defillama_dex.json")["totalDataChart"]}
    columns = ["date", "eth_price_usd", "eth_return_1d", "transaction_count",
               "active_addresses", "ethereum_tvl_usd", "ethereum_dex_volume_usd"]
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(columns)
    for offset in range(1778):
        d = date(2022, 1, 1) + timedelta(days=offset)
        s = d.isoformat()
        metrics = cm[s]
        price = Decimal(metrics["PriceUSD"])
        previous = Decimal(cm[(d - timedelta(days=1)).isoformat()]["PriceUSD"])
        writer.writerow([s, float(price), float(price / previous - 1),
                         int(metrics["TxCnt"]), int(metrics["AdrActCnt"]), float(tvl[s]), float(dex[s])])
    payload = output.getvalue().encode("utf-8")
    assert payload == (B / "data/eth_daily_features.csv").read_bytes()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    print("Raw source rebuild matches the handed-over daily CSV byte for byte.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    rebuild(parser.parse_args().output)
