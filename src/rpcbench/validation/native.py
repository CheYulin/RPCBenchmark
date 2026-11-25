"""Native Echo/pipeline result contracts. Rejections remain active under python -O."""
import json

def parse_output(stdout):
    records = [json.loads(line) for line in stdout.splitlines() if line.startswith('{')]
    config = next((row for row in records if row.get('record') == 'pipeline'))
    return (config, records[-1])

def validate_stats(result, concurrency, payload):
    if not (result['payload'] == payload and result['concurrency'] == concurrency):
        raise AssertionError("Invalid benchmark result: result['payload'] == payload and result['concurrency'] == concurrency")
    if not result['active_lanes'] == concurrency:
        raise AssertionError("Invalid benchmark result: result['active_lanes'] == concurrency")
    if not result['attempts'] == result['success'] + result['rpc_errors'] + result['mismatches']:
        raise AssertionError("Invalid benchmark result: result['attempts'] == result['success'] + result['rpc_errors'] + result['mismatches']")
    if not result['errors'] == result['rpc_errors'] + result['mismatches'] == 0:
        raise AssertionError("Invalid benchmark result: result['errors'] == result['rpc_errors'] + result['mismatches'] == 0")
    if not result['samples'] == result['success'] == sum((n for _, n in result['histogram'])):
        raise AssertionError("Invalid benchmark result: result['samples'] == result['success'] == sum((n for _, n in result['histogram']))")
    if not (result['success'] > 0 and result['elapsed_s'] >= 1):
        raise AssertionError("Invalid benchmark result: result['success'] > 0 and result['elapsed_s'] >= 1")
    if not 0 < result['p50_us'] <= result['p95_us'] <= result['p99_us'] <= result['p999_us']:
        raise AssertionError("Invalid benchmark result: 0 < result['p50_us'] <= result['p95_us'] <= result['p99_us'] <= result['p999_us']")

def validate(config, result, depth, concurrency, payload):
    if not config['pipeline'] == depth:
        raise AssertionError("Invalid benchmark result: config['pipeline'] == depth")
    if not config['connections'] == concurrency // depth:
        raise AssertionError("Invalid benchmark result: config['connections'] == concurrency // depth")
    if not len(config['peak_native']) == concurrency // depth:
        raise AssertionError("Invalid benchmark result: len(config['peak_native']) == concurrency // depth")
    if not all((0 < peak <= depth for peak in config['peak_native'])):
        raise AssertionError("Invalid benchmark result: all((0 < peak <= depth for peak in config['peak_native']))")
    if depth > 1:
        if not max(config['peak_native']) > 1:
            raise AssertionError("Invalid benchmark result: max(config['peak_native']) > 1")
    validate_stats(result, concurrency, payload)

def counters(process):
    line = next((line for line in process.stderr.splitlines() if line.startswith('WARMUP_COUNTERS ')))
    return json.loads(line.removeprefix('WARMUP_COUNTERS '))
