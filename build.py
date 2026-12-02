"""Build the frozen ETH daily dataset and verify the two delivered formats."""

import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

import pyarrow as pa
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / 'work' / 'raw'
OUTPUT = ROOT / 'outputs'
START = date(2022, 1, 1)
END = date(2026, 11, 13)
DAY = timedelta(days=1)
SCHEMA = pa.schema([
    ('date', pa.date32()),
    ('eth_price_usd', pa.float64()),
    ('eth_return_1d', pa.float64()),
    ('transaction_count', pa.int64()),
    ('active_addresses', pa.int64()),
    ('ethereum_tvl_usd', pa.float64()),
    ('ethereum_dex_volume_usd', pa.float64()),
], metadata={
    'date_timezone': 'UTC',
    'return_definition': 'PriceUSD(t)/PriceUSD(t-1)-1',
    'source_assets': 'Coin Metrics eth; DefiLlama Ethereum',
})


def read_json(filename):
    return json.loads((RAW / filename).read_text(encoding='utf-8'), parse_float=Decimal)


def utc_date(timestamp):
    if not isinstance(timestamp, int) or timestamp % 86400:
        raise ValueError(f'Unexpected DefiLlama timestamp: {timestamp}')
    return datetime.fromtimestamp(timestamp, timezone.utc).date()


def cm_date(row):
    day, time = row['time'].split('T')
    if row['asset'] != 'eth' or time not in ('00:00:00.000000000Z', '00:00:00Z'):
        raise ValueError(f'Unexpected Coin Metrics observation: {row}')
    return date.fromisoformat(day)


def index_unique(pairs):
    index = {}
    for day, value in pairs:
        if day in index:
            raise ValueError(f'Duplicate timestamp: {day}')
        index[day] = value
    return index


def number(value, *, integer=False, positive=False):
    if value is None:
        return None
    value = Decimal(value)
    if not value.is_finite() or value < 0 or (positive and value == 0):
        raise ValueError(f'Unexpected numeric value: {value}')
    if integer:
        if value != value.to_integral_value():
            raise ValueError(f'Expected a whole count: {value}')
        return int(value)
    return value


def build_features():
    cm = read_json('source_manifest.json')
    network = index_unique(
        (cm_date(row), row)
        for page in cm if page['name'] == 'coin_metrics' and page.get('status') == 200
        for row in read_json(page['file'])['data']
    )
    tvl = index_unique((utc_date(row['date']), row['tvl']) for row in read_json('defillama_tvl.json'))
    dex = index_unique((utc_date(day), value) for day, value in
                       read_json('defillama_dex.json')['totalDataChart'])
    rows = []
    for step in range((END - START).days + 1):
        day = START + step * DAY
        metrics = network.get(day, {})
        price = number(metrics.get('PriceUSD'), positive=True)
        prev = number(network.get(day - DAY, {}).get('PriceUSD'), positive=True)
        values = [price, price / prev - 1 if price is not None and prev is not None else None,
                  number(metrics.get('TxCnt'), integer=True),
                  number(metrics.get('AdrActCnt'), integer=True),
                  number(tvl.get(day)), number(dex.get(day))]
        rows.append(dict(zip(SCHEMA.names, [day, *(float(v) if isinstance(v, Decimal) else v for v in values)])))

    with (OUTPUT / 'eth_daily_features.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=SCHEMA.names)
        writer.writeheader()
        writer.writerows(rows)
    table = pa.Table.from_pylist(rows, schema=SCHEMA)
    pq.write_table(table, OUTPUT / 'eth_daily_features.parquet', compression='snappy')
    assert pq.read_table(OUTPUT / 'eth_daily_features.parquet').equals(table, check_metadata=True)
    with (OUTPUT / 'eth_daily_features.csv').open(newline='', encoding='utf-8') as file:
        observed = list(csv.DictReader(file))
    assert observed == [{key: '' if value is None else str(value) for key, value in row.items()}
                        for row in rows], 'CSV and Parquet went out of sync'
    summary = {'start': str(START), 'end': str(END), 'rows': len(rows),
               'missing': {col: table[col].null_count for col in SCHEMA.names},
               'zero_counts': {col: sum(row[col] == 0 for row in rows) for col in SCHEMA.names[1:]},
               'raw_last_dates': {'coin_metrics': str(max(network)), 'defillama_tvl': str(max(tvl)),
                                  'defillama_dex': str(max(dex))},
               'first_row': rows[0], 'last_row': rows[-1]}
    print(json.dumps(summary, default=str, indent=2))


def write_rpc_and_archive():
    rpc_file = 'alchemy_rpc_responses.json'
    checks = read_json(rpc_file)['checks']
    fieldnames = ['endpoint', 'test', 'method', 'outcome', 'http_status', 'rpc_code',
                  'from_block', 'to_block', 'inclusive_blocks', 'result_count', 'attempts',
                  'latency_ms', 'target_rps', 'requests', 'successes', 'rate_limited',
                  'other_errors', 'send_span_s', 'p95_latency_ms', 'detail', 'message']
    with (OUTPUT / 'rpc_feasibility.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(checks)

    source_manifest = read_json('source_manifest.json')
    files = [item['file'] for item in source_manifest if item.get('status') == 200]
    files += ['source_manifest.json', 'coin_metrics_cutoff_probe.json', rpc_file]
    checksums = ''.join(f"{hashlib.sha256((RAW / name).read_bytes()).hexdigest()}  {name}\n"
                        for name in files)
    archive = OUTPUT / 'eth_raw_api_cache.zip'
    with ZipFile(archive, 'w', compression=ZIP_DEFLATED) as zipped:
        for name in files:
            zipped.write(RAW / name, name)
        zipped.writestr('SHA256SUMS.txt', checksums)
    with ZipFile(archive) as zipped:
        assert zipped.testzip() is None
        for name in files:
            assert zipped.read(name) == (RAW / name).read_bytes()


if __name__ == '__main__':
    if sys.argv[1:] == ['rpc']:
        write_rpc_and_archive()
    else:
        build_features()
