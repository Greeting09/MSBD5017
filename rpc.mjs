import { setTimeout as sleep } from 'node:timers/promises';
import { performance } from 'node:perf_hooks';

const address = '0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48';
const transfer = '0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef';
const quantity = number => '0x' + number.toString(16);
const asDate = timestamp => new Date(Number(timestamp) * 1000).toISOString();
const base = 'https://eth-mainnet.g.alchemy.com/v2/';

export async function runRpc(key, {followup = false, fixtureUrl} = {}) {
  let nextId = 0;
  const records = [];
  const checks = [];
  const redact = (value, secret) => value.replaceAll(secret, '[redacted]');
  async function send(secret, endpoint, test, method, params, attempt = 1) {
    const id = ++nextId;
    const start = performance.now();
    const event = {endpoint, test, method, id, params, attempt, sent_at_utc: new Date().toISOString()};
    try {
      const response = await fetch(fixtureUrl ?? base + secret, {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify({jsonrpc: '2.0', id, method, params}),
        signal: AbortSignal.timeout(10000),
        redirect: 'error',
      });
      event.http_status = response.status;
      event.retry_after = response.headers.get('retry-after');
      const body = redact(await response.text(), secret);
      if (method === 'eth_getLogs' && response.ok) {
        const parsed = JSON.parse(body);
        event.response = parsed;
      } else {
        try { event.response = JSON.parse(body); }
        catch { event.response = body.slice(0, 500); }
      }
    } catch (error) {
      event.transport_error = redact(String(error.cause?.code ?? error.name), secret);
    }
    event.latency_ms = Math.round(performance.now() - start);
    records.push(event);
    return event;
  }

  const is429 = event => event.http_status === 429 || event.response?.error?.code === 429;
  const ok = event => event.http_status === 200 && event.response?.id === event.id &&
    Object.hasOwn(event.response, 'result') && event.response.result !== null;
  const retryable = event => is429(event) || [500, 502, 503, 504].includes(event.http_status) ||
    Boolean(event.transport_error);
  function pauseMs(event, attempt) {
    const header = event.retry_after;
    const serverDelay = header == null ? 0 : Number.isFinite(Number(header))
      ? Number(header) * 1000 : Math.max(0, Date.parse(header) - Date.now()) || 0;
    return Math.max(serverDelay, Math.min(1000 * (2 ** (attempt - 1)), 8000) +
      Math.floor(Math.random() * 251));
  }
  async function withRetry(invoke, initial) {
    let event = initial ?? await invoke(1);
    for (let attempt = 1; attempt < 5 && retryable(event); attempt++) {
      event.retry_wait_ms = pauseMs(event, attempt);
      if (event.retry_wait_ms > 15000) break;
      await sleep(event.retry_wait_ms);
      event = await invoke(attempt + 1);
    }
    return event;
  }
  const lookup = (test, method, params = []) =>
    withRetry(attempt => send(key, 'user_mainnet', test, method, params, attempt));
  function summarize(event, details = {}) {
    const {endpoint, test, method, http_status, latency_ms, attempt, transport_error} = event;
    checks.push({endpoint, test, method, outcome: ok(event) ? 'pass' : 'fail',
      http_status, rpc_code: event.response?.error?.code, latency_ms, attempts: attempt,
      message: event.response?.error?.message ?? transport_error ??
        (ok(event) ? undefined : String(event.response).slice(0, 200)), ...details});
  }

  if (fixtureUrl) {
    const test = 'controlled_http_429_then_success';
    const event = await withRetry(attempt => send(key, 'local_http_fixture', test,
      'eth_blockNumber', [], attempt));
    summarize(event, {detail: 'HTTP sequence=' + records.map(item => item.http_status).join('|') +
      '; waits_ms=' + records.map(item => item.retry_wait_ms).filter(wait => wait != null).join('|')});
    return {checks, records};
  }

  if (!followup) {
  const identity = await lookup('chain_id', 'eth_chainId');
  summarize(identity, {detail: identity.response?.result});
  const tip = await lookup('latest_block_number', 'eth_blockNumber');
  summarize(tip, {detail: Number(tip.response?.result) || undefined});
  if (!ok(tip) || identity.response?.result !== '0x1') return {checks, records};
  const tipNumber = Number(tip.response.result);
  const latest = await lookup('latest_block_timestamp', 'eth_getBlockByNumber', [tip.response.result, false]);
  summarize(latest, {detail: latest.response?.result?.timestamp ? asDate(latest.response.result.timestamp) : ''});

  for (const [label, block] of [['genesis', 0], ['2017_sample', 4000000],
    ['2022_sample', 14000000], ['2024_sample', 19500000]]) {
    const event = await lookup(label, 'eth_getBlockByNumber', [quantity(block), false]);
    const result = event.response?.result;
    summarize(event, {from_block: block, to_block: block,
      detail: result ? asDate(result.timestamp) + ' UTC timestamp' : ''});
  }

  const stateBlock = 14000000;
  const balance = await lookup('2022_historical_state', 'eth_getBalance',
    ['0x0000000000000000000000000000000000000000', quantity(stateBlock)]);
  summarize(balance, {from_block: stateBlock, to_block: stateBlock, detail: balance.response?.result});

  for (const [label, start, widths] of [
    ['recent_usdc_transfer', tipNumber - 1100, [1, 5, 10, 11, 12, 25, 100, 1000]],
    ['2022_usdc_transfer', 14000000, [1, 10, 11, 12, 100]],
  ]) {
    for (const width of widths) {
      const end = start + width - 1;
      const event = await lookup(label + '_' + width, 'eth_getLogs',
        [{address, topics: [transfer], fromBlock: quantity(start), toBlock: quantity(end)}]);
      const count = event.response?.result?.length;
      summarize(event, {from_block: start, to_block: end, inclusive_blocks: width, result_count: count});
      await sleep(250);
    }
  }

  }

  async function burst(secret, endpoint, rps, seconds) {
    const test = 'burst_' + rps + '_rps_' + seconds + 's';
    const start = performance.now();
    const pending = [];
    let first429;
    for (let index = 0; index < rps * seconds; index++) {
      await sleep(Math.max(0, (index * 1000 / rps) - (performance.now() - start)));
      if (first429) break;
      pending.push(send(secret, endpoint, test, 'eth_blockNumber', []).then(event => {
        if (is429(event)) first429 ??= event;
        return event;
      }));
    }
    const events = await Promise.all(pending);
    const success = events.filter(ok).length;
    const throttled = events.filter(is429).length;
    const lastSent = Date.parse(events.at(-1).sent_at_utc) - Date.parse(events[0].sent_at_utc);
    const latencies = events.map(event => event.latency_ms).sort((a, b) => a - b);
    checks.push({endpoint, test, method: 'eth_blockNumber', outcome: throttled ? '429_observed'
      : success === events.length ? 'no_429' : 'other_errors', target_rps: rps, requests: events.length,
      successes: success, rate_limited: throttled, other_errors: events.length - success - throttled,
      send_span_s: lastSent / 1000, p95_latency_ms: latencies[Math.ceil(latencies.length * .95) - 1]});
    if (!first429) return false;
    const retried = await withRetry(attempt => send(secret, endpoint, test + '_backoff',
      'eth_blockNumber', [], attempt), first429);
    const retryEvents = records.filter(event => event.endpoint === endpoint && event.test === test + '_backoff');
    summarize({...retried, test: test + '_backoff'}, {
      detail: 'Original HTTP ' + first429.http_status + '; waits_ms=' +
        [first429, ...retryEvents].map(event => event.retry_wait_ms).filter(wait => wait != null).join('|'),
    });
    return true;
  }

  const stages = followup ? [[40, 10]] : [[2, 5], [8, 5], [20, 10]];
  for (const [rps, seconds] of stages) {
    const throttled = await burst(key, 'user_mainnet', rps, seconds);
    if (throttled) break;
    await sleep(5000);
  }
  if (!records.some(event => event.endpoint === 'user_mainnet' && is429(event))) {
    // Alchemy explicitly publishes this endpoint for throughput and retry testing.
    await burst('J038e3gaccJC6Ue0BrvmpjzxsdfGly9n', 'alchemy_public_throughput_test',
      followup ? 35 : 12, 10);
  }
  return {checks, records};
}
