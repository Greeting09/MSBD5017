import { createHash } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { parseArgs } from 'node:util';

const dayMs = 86_400_000;
const start = '2022-01-01';
const end = '2026-11-13';
const priceSeed = '2021-12-31';
const cmBase = 'https://community-api.coinmetrics.io/v4/timeseries/asset-metrics';
const query = new URLSearchParams({assets: 'eth', metrics: 'PriceUSD,TxCnt,AdrActCnt',
  frequency: '1d', start_time: priceSeed, end_time: end, page_size: '10000'});
const sources = [
  {name: 'coin_metrics', url: cmBase + '?' + query, rows: json => json.data},
  {name: 'defillama_tvl', url: 'https://api.llama.fi/v2/historicalChainTvl/Ethereum', rows: json => json},
  {name: 'defillama_dex',
    url: 'https://api.llama.fi/overview/dexs/Ethereum?excludeTotalDataChart=false&excludeTotalDataChartBreakdown=true&dataType=dailyVolume',
    rows: json => json.totalDataChart},
];
const {values: options} = parseArgs({options: {
  'raw-dir': {type: 'string', default: 'work/raw_recheck'},
  'verify-csv': {type: 'string'},
  'offline': {type: 'boolean', default: false},
}});
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const utcDay = milliseconds => new Date(milliseconds).toISOString().slice(0, 10);

async function download(url) {
  for (let attempt = 0; ; attempt++) {
    const response = await fetch(url, {signal: AbortSignal.timeout(45_000), redirect: 'error'});
    if (response.ok) {
      const bytes = Buffer.from(await response.arrayBuffer());
      return {bytes, status: response.status, http_date: response.headers.get('date'),
        fetched_at_utc: new Date().toISOString()};
    }
    if (attempt === 3 || ![429, 500, 502, 503, 504].includes(response.status)) {
      throw new Error(`HTTP ${response.status} from ${url}`);
    }
    const retryAfter = response.headers.get('retry-after');
    const delay = retryAfter === null ? 0 : /^\d+$/.test(retryAfter)
      ? Number(retryAfter) * 1000 : Date.parse(retryAfter) - Date.now();
    await response.body?.cancel();
    if (delay > 30_000) throw new Error(`Server requested a later retry for ${url}`);
    await sleep(Math.max(1000 * 2 ** attempt, delay || 0));
  }
}

async function collect() {
  await mkdir(options['raw-dir'], {recursive: true});
  const manifest = (await Promise.all(sources.map(async source => {
    const pages = [];
    let url = source.url;
    while (url) {
      const page = pages.length + 1;
      if (page > 30 || pages.some(entry => entry.url === url)) {
        throw new Error(`Invalid pagination for ${source.name}`);
      }
      const {bytes, ...metadata} = await download(url);
      const json = JSON.parse(bytes);
      const rows = source.rows(json);
      if (!Array.isArray(rows) || rows.length === 0) {
        throw new Error(`Missing daily series in ${source.name}`);
      }
      const file = source.name + (page === 1 ? '' : '_' + page) + '.json';
      await writeFile(join(options['raw-dir'], file), bytes);
      pages.push({name: source.name, page, url, file, ...metadata,
        bytes: bytes.length, sha256: sha256(bytes), rows: rows.length});
      url = source.name === 'coin_metrics' ? json.next_page_url : undefined;
      if (url && !url.startsWith(cmBase + '?')) throw new Error('Unexpected pagination URL');
    }
    return pages;
  }))).flat();
  await writeFile(join(options['raw-dir'], 'source_manifest.json'), JSON.stringify(manifest, null, 2) + '\n');
  for (const entry of manifest) console.log(`${entry.file}: ${entry.rows} records; HTTP ${entry.status}`);
  return manifest;
}

function index(rows, dateOf) {
  const result = new Map();
  for (const row of rows) {
    const date = dateOf(row);
    if (result.has(date)) throw new Error(`Duplicate UTC date ${date}`);
    result.set(date, row);
  }
  return result;
}

function llamaDay(seconds) {
  if (!Number.isInteger(seconds) || seconds % 86400 !== 0) throw new Error('Expected UTC midnight');
  return utcDay(seconds * 1000);
}

async function verify(manifest) {
  const sourceRows = await Promise.all(sources.map(async source => {
    const pages = manifest.filter(entry => entry.name === source.name && entry.status === 200);
    if (!pages.length) throw new Error(`Missing ${source.name} in source manifest`);
    return (await Promise.all(pages.map(async entry => {
      const bytes = await readFile(join(options['raw-dir'], entry.file));
      if ((entry.sha256 && sha256(bytes) !== entry.sha256) || bytes.length !== entry.bytes) {
        throw new Error(`Cache check failed for ${entry.file}`);
      }
      return source.rows(JSON.parse(bytes));
    }))).flat();
  }));
  const network = index(sourceRows[0], row => {
    if (row.asset !== 'eth' || !/^\d{4}-\d{2}-\d{2}T00:00:00(?:\.0+)?Z$/.test(row.time)) {
      throw new Error('Expected ETH observation labeled at UTC midnight');
    }
    return row.time.slice(0, 10);
  });
  const tvl = index(sourceRows[1], row => llamaDay(row.date));
  const dex = index(sourceRows[2], row => llamaDay(row[0]));
  const columns = ['date', 'eth_price_usd', 'eth_return_1d', 'transaction_count', 'active_addresses',
    'ethereum_tvl_usd', 'ethereum_dex_volume_usd'];
  const text = await readFile(options['verify-csv'], 'utf8');
  // This feature-table schema contains only ISO dates and unquoted numbers.
  const [header, ...lines] = text.trimEnd().split(/\r?\n/);
  const count = (Date.parse(end) - Date.parse(start)) / dayMs + 1;
  if (header !== columns.join(',') || lines.length !== count) throw new Error('Unexpected CSV header or row count');
  let mismatches = 0;
  for (const [offset, line] of lines.entries()) {
    const timestamp = Date.parse(start) + offset * dayMs;
    const date = utcDay(timestamp);
    const row = network.get(date);
    const prev = network.get(utcDay(timestamp - dayMs));
    const cells = line.split(',');
    if (cells.length !== columns.length || cells[0] !== date) throw new Error(`Unexpected row for ${date}`);
    const expected = [row?.PriceUSD, Number(row?.PriceUSD) / Number(prev?.PriceUSD) - 1,
      row?.TxCnt, row?.AdrActCnt, tvl.get(date)?.tvl, dex.get(date)?.[1]];
    for (const [index, value] of expected.entries()) {
      const actual = cells[index + 1];
      const tolerance = index === 1 ? 1e-14 : 0;
      if (value == null || actual === '' || !Number.isFinite(Number(actual)) ||
          !(Math.abs(Number(actual) - Number(value)) <= tolerance)) {
        if (++mismatches <= 12) console.error(`${date} ${columns[index + 1]}: CSV=${actual}, source=${value}`);
      }
    }
  }
  console.log(`Checked ${count} dates and ${count * 6} numeric cells; ${mismatches} discrepancies.`);
  if (mismatches) process.exitCode = 1;
}

try {
  const manifest = options.offline
    ? JSON.parse(await readFile(join(options['raw-dir'], 'source_manifest.json'), 'utf8'))
    : await collect();
  if (options['verify-csv']) await verify(manifest);
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
