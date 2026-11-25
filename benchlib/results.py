"""Normalize runner output and verify the complete planned case matrix."""
import json
import math
from pathlib import Path

from .identity import digest, sha

# RPC preset contract. Tests check it against the legacy runner table.
RPC_PRESETS = {
    '64B-c1': (64, 1, 4, 0),
    '64B-c8': (64, 8, 4, 0),
    '64B-c32': (64, 32, 4, 0),
    '64B-c128': (64, 128, 4, 0),
    '4KiB-c1': (4096, 1, 4, 0),
    '4KiB-c32': (4096, 32, 4, 0),
    '4KiB-c128': (4096, 128, 4, 0),
    '64KiB-c32': (65536, 32, 4, 0),
    '64B-c32-spin25': (64, 32, 4, 25),
    '64B-c32-8workers': (64, 32, 8, 0),
}

VALIDATION_VERSION = 'runner-matrix-v2'
HISTOGRAM = 'us1_then_log64_v2'
METRICS = ('rps', 'p50_us', 'p99_us', 'p999_us', 'max_us', 'samples')


def is_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def reject(path, condition, reason):
    if not condition:
        raise RuntimeError(f'{path}: {reason}')


def case_identity(job, row, path):
    runner = job['runner']
    params = job['parameters']
    payload, concurrency = row.get('payload'), row.get('concurrency')
    is_ipc = runner.startswith('ipc-')
    repeat = row.get('repeat' if is_ipc else 'round')
    first_repeat = 0 if is_ipc else 1
    reject(path, type(repeat) is int and first_repeat <= repeat < first_repeat + params['repeats'],
           'repeat outside planned range')
    reject(path, type(payload) is int and type(concurrency) is int and payload > 0 and concurrency > 0,
           'invalid payload/concurrency')
    profile, handler_us, depth = 'full', 0, None
    host = job['host']
    if is_ipc:
        profile, engine = row.get('profile'), row.get('engine')
        reject(path, payload in params['payloads'] and concurrency in params['concurrencies'],
               'unplanned IPC payload/concurrency')
        family = row.get('family')
        reject(path, family in ('boost', 'iox'), 'unplanned IPC family')
        if runner == 'ipc-adaptive':
            variant = row.get('variant')
            reject(path, variant in params['variants'] and profile in params['profiles'] and engine == family + '-poll',
                   'unplanned adaptive case')
            workers = 1
            binary = f'ipc-{family}-adaptive'
        else:
            variant = row.get('mode')
            reject(path, variant in ('poll', 'block') and engine == f'{family}-{variant}'
                   and engine in params['engines'] and profile == params['profile'], 'unplanned blocking case')
            workers = params['workers']
            binary = f'ipc-{family}-blocking'
        reject(path, row.get('configured_workers') == workers and row.get('effective_workers') == min(workers, concurrency)
               and row.get('workers') == workers, 'unplanned IPC worker budget')
        reject(path, row.get('target_rate') == (params['rate'] if profile == 'paced' else None)
               and row.get('notify_delay_us') == 0, 'unplanned IPC rate or injected notification delay')
        implementation = family
    elif runner == 'rpc-matrix':
        engine, case = row.get('engine'), row.get('case')
        reject(path, engine in params['engines'] and case in params['cases'], 'unplanned RPC case')
        expected_payload, expected_concurrency, workers, handler_us = RPC_PRESETS[case]
        reject(path, (payload, concurrency, row.get('workers'), row.get('handler_us'))
               == (expected_payload, expected_concurrency, workers, handler_us), 'RPC preset differs from plan')
        reject(path, row.get('connections_observed') == concurrency, 'RPC connection count differs from plan')
        implementation, variant, binary = engine, 'native', f'rpc_{engine}'
    else:
        workers = 4
        depth, caller = row.get('pipeline'), row.get('caller')
        reject(path, payload in params['payloads'] and concurrency in params['concurrencies']
               and depth in params['depths'] and caller in params['callers']
               and (caller != 'sync' or depth == 1), 'unplanned pipeline case')
        reject(path, row.get('workers') == workers and row.get('connections_observed') == concurrency // depth,
               'pipeline workers or connection count differs from plan')
        implementation, variant, binary = 'coro', f'{caller}-depth{depth}', Path(job['files'][1]).name

    cpus = {}
    for role in ('server', 'client'):
        name = f'{role}_cpus'
        expected = host[name] if is_ipc else host[name][:workers]
        observed = row.get(name)
        if isinstance(observed, str):
            observed = [int(cpu) for cpu in observed.split(',')]
        reject(path, isinstance(observed, list) and sorted(observed) == sorted(expected),
               f'{name} differs from plan')
        cpus[name] = sorted(expected)

    workload = f'{runner}-echo-input-v1'
    input_spec = {'generator': workload, 'payload': payload, 'concurrency': concurrency, 'profile': profile}
    common = {
        'runner': runner,
        'workload': workload,
        'validation_version': VALIDATION_VERSION,
        'histogram_schema': row.get('histogram_schema'),
        'cpu_window': job['cpu_window'],
        'memory_window': 'post-warmup-point-v1',
        'latency_window': 'send-to-verified-reply-v1',
        'profile': profile,
        'payload': payload,
        'concurrency': concurrency,
        'workers': workers,
        'handler_us': handler_us,
        'pacing_requests_s': params['rate'] if profile == 'paced' else None,
        'warmup_s': params.get('warmup', 1),
        'measurement_s': params['seconds'],
        'timeout_ms': params.get('timeout_ms', 1000),
        'monitor_cpu': None if is_ipc else host['monitor_cpu'],
        **cpus,
    }
    key = (payload, concurrency, profile, implementation, variant, depth, handler_us, workers, repeat)
    case = {'implementation': implementation, 'variant': variant, 'binary': binary,
            'input_id': f'{workload}/{profile}/p{payload}/c{concurrency}',
            'input_sha256': digest(input_spec), 'common': common}
    return key, repeat, case


def validate_result(job, row, path):
    attempts, success, errors, samples = (row.get(key) for key in ('attempts', 'success', 'errors', 'samples'))
    reject(path, all(type(value) is int for value in (attempts, success, errors, samples))
           and attempts == success == samples >= 0 and errors == 0, 'invalid success/error/sample counts')
    if not job.get('host'):  # Historical caller of the internal normalization API.
        reject(path, sum(count for _, count in row.get('histogram', [])) == success,
               'histogram count mismatch')
        return
    reject(path, all(row.get(key) == 0 and type(row[key]) is int for key in ('rpc_errors', 'mismatches')),
           'RPC or response mismatch')
    idle = row.get('profile') == 'idle'
    reject(path, (success == 0 if idle else success > 0)
           and row.get('active_lanes') == (0 if idle else row.get('concurrency')), 'idle/active lane contract mismatch')
    histogram = row.get('histogram')
    reject(path, isinstance(histogram, list) and all(
        isinstance(bucket, list) and len(bucket) == 2 and all(type(value) is int for value in bucket)
        and bucket[0] > 0 and bucket[1] > 0 for bucket in histogram), 'invalid histogram buckets')
    reject(path, all(a[0] < b[0] for a, b in zip(histogram, histogram[1:]))
           and sum(bucket[1] for bucket in histogram) == success and row.get('histogram_schema') == HISTOGRAM,
           'histogram schema/order/count mismatch')
    values = [row.get(name) for name in ('p50_us', 'p95_us', 'p99_us', 'p999_us', 'max_us')]
    reject(path, all(is_number(value) and value >= 0 for value in values), 'missing/invalid latency')
    p50, p95, p99, p999, maximum = values
    if idle:
        reject(path, values == [0] * len(values), 'idle case reported latency')
    else:
        reject(path, 0 < p50 <= p95 <= p99 <= p999 <= math.ceil(maximum), 'invalid quantile order or bound')
        for fraction, value in zip((0.50, 0.95, 0.99, 0.999), values):
            rank = math.ceil(fraction * success)
            for upper_bound, count in histogram:
                rank -= count
                if rank <= 0:
                    reject(path, value == min(upper_bound, max(1, math.ceil(maximum))),
                           f'quantile {fraction} disagrees with histogram')
                    break
    elapsed, rps = row.get('elapsed_s'), row.get('rps')
    reject(path, is_number(elapsed) and elapsed >= job['parameters']['seconds'] - 0.001
           and is_number(rps) and rps >= 0 and math.isclose(rps * elapsed, success, rel_tol=0.002, abs_tol=0.01),
           'invalid throughput or measurement window')
    if job['runner'] == 'ipc-adaptive' and row['profile'] == 'paced':
        reject(path, row.get('schedule', {}).get('samples', 0) >= success, 'incomplete paced schedule samples')


def normalized_metrics(row, path):
    metrics = {name: row.get(name) for name in METRICS}
    window = row.get('cpu_window_s')
    cpu = row.get('cpu_us')
    if cpu is None and all(k in row for k in ('server_usage_usec', 'client_usage_usec')):
        cpu = {role: row[f'{role}_usage_usec'] for role in ('server', 'client')}
    if cpu is not None:
        reject(path, isinstance(cpu, dict) and set(cpu) == {'server', 'client'}
               and all(is_number(v) and v >= 0 for v in cpu.values()), 'invalid endpoint CPU counters')
    if window is not None:
        reject(path, is_number(window) and window > 0, 'invalid CPU sample window')
    metrics['cores'] = sum(cpu.values()) / window / 1e6 if cpu and window is not None else None
    metrics['cpu_us_per_request'] = sum(cpu.values()) / row['success'] if cpu and window and row['success'] else None
    roles = row.get('resources', {})
    pss = [roles.get(role, {}).get('pss_kib') for role in ('client', 'server')]
    rss = [roles.get(role, {}).get('rss_kib', row.get(f'{role}_rss_kib')) for role in ('client', 'server')]
    metrics['pss_mib'] = sum(pss) / 1024 if all(is_number(value) and value >= 0 for value in pss) else None
    metrics['rss_mib'] = sum(rss) / 1024 if all(is_number(value) and value >= 0 for value in rss) else None
    schedule = row.get('schedule', {})
    for key in ('samples', 'late_p99_us', 'late_p999_us', 'scheduled_p99_us', 'scheduled_p999_us'):
        if key in schedule:
            value = schedule[key]
            reject(path, is_number(value) and value >= 0, f'invalid schedule metric {key}')
            metrics['scheduled_samples' if key == 'samples' else key] = (
                value if key == 'samples' or schedule.get('samples') else None)
    return metrics


def records(job, out):
    raw = Path(job['raw_dir'])
    kind = job['runner']
    pattern = {'ipc-adaptive': '*/*-c*-*.json', 'ipc-blocking': '*-c*-*.json'}.get(kind, '*/result.json')
    paths = sorted(raw.glob(pattern))
    if len(paths) != job['expected_cases']:
        raise RuntimeError(f"{job['id']}: expected {job['expected_cases']} records, found {len(paths)}")
    result, seen = [], set()
    for path in paths:
        row = json.loads(path.read_text())
        validate_result(job, row, path)
        dims = {key: row[key] for key in (
            'engine', 'framework', 'variant', 'family', 'profile', 'payload', 'concurrency', 'workers',
            'effective_workers', 'handler_us', 'caller', 'pipeline', 'pipeline_depth', 'depth',
            'logical_concurrency', 'physical_connections', 'mode', 'backoff', 'spin_us',
            'sleep_ns', 'requested_timer_slack_ns',
        ) if key in row}
        dims.setdefault('profile', job['parameters'].get('profile', 'full'))
        dims.update(histogram_schema=row.get('histogram_schema', 'unlabeled_legacy'), cpu_window=job['cpu_window'])
        repeat, case = row.get('repeat', row.get('round')), None
        if 'host' in job:
            key, repeat, case = case_identity(job, row, path)
            reject(path, key not in seen, 'duplicate planned case')
            seen.add(key)
        result.append({
            'experiment': job['id'], 'runner': kind, 'dimensions': dims,
            'metrics': normalized_metrics(row, path), 'raw_file': str(path.relative_to(out)),
            'raw_sha256': sha(path), 'repeat': repeat, 'success': row['success'], 'errors': row['errors'],
            'observed_started_utc': row.get('start_utc'), 'case': case,
        })
    return result
