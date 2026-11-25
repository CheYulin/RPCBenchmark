"""Collect verified observations by environment without combining batch ranks."""
import html
import json
from pathlib import Path

from .compare import snapshot
from .engine import write
from .identity import digest, sha


def collect(runs):
    trends = {}
    batches = []
    seen = set()
    for run in runs:
        run = Path(run).resolve()
        dataset_file, manifest_file = run / 'dataset.json', run / 'manifest.json'
        board = snapshot(run, json.loads(dataset_file.read_text()), json.loads(manifest_file.read_text()))
        run_id = board['run_id']
        if run_id and run_id in seen:
            raise ValueError(f'Duplicate archived run_id: {run_id}')
        if run_id:
            seen.add(run_id)
        batches.append({
            'directory': str(run), 'run_id': run_id, 'batch_id': board['batch_id'],
            'dataset_sha256': sha(dataset_file), 'manifest_sha256': sha(manifest_file),
            'policy_sha256': board['policy_sha256'], 'exclusions': board['exclusions'],
            'generated_utc': board['generated_utc'],
        })
        for cohort in board['cohorts']:
            key = {name: value for name, value in cohort['key'].items() if name != 'batch_id'}
            key['policy_sha256'] = board['policy_sha256']
            for candidate in cohort['candidates']:
                series_key = {**key, 'implementation': candidate['label']}
                trend = trends.setdefault(digest(series_key), {
                    'key': series_key, 'input_id': cohort['input_id'], 'observations': [],
                })
                trend['observations'].append({
                    'run_id': run_id, 'batch_id': board['batch_id'], 'candidate_id': candidate['id'],
                    'cohort_id': cohort['cohort_id'], 'build': candidate['build'],
                    'started_utc': min(record['started_utc'] for record in candidate['runs']),
                    'raw': candidate['runs'], 'metrics': candidate['metrics'],
                })
    for trend in trends.values():
        trend['observations'].sort(key=lambda row: (row['started_utc'], row['run_id'], row['candidate_id']))
    return {
        'schema_version': 1, 'scope': 'batch observations; cross-batch drift qualification unavailable',
        'batches': sorted(batches, key=lambda x: (x['generated_utc'] or '', x['directory'])),
        'trends': [value for _, value in sorted(trends.items())],
    }


def history(runs, out):
    evidence = collect(runs)
    out.mkdir(parents=True, exist_ok=False)
    write(out / 'history.json', evidence)
    headings = ['系列', '输入', '实现 / 策略', 'UTC', '版本 / 二进制', 'P99 µs', 'P999 µs', 'Echo/s', 'CPU 核', '批次']
    rows = []
    for index, series in enumerate(evidence['trends'], 1):
        key = series['key']
        for obs in series['observations']:
            build = obs['build']

            def metric(name):
                stats = obs['metrics'][name]['stats']
                return f"{stats['median']:.3f}" if stats else '—'

            values = [index, series['input_id'], key['implementation'], obs['started_utc'],
                      f"{build.get('revision', '—')} / {build['binary_sha256']}", metric('p99_us'),
                      metric('p999_us'), metric('rps'), metric('cores'), obs['batch_id']]
            rows.append('<tr>' + ''.join(f'<td>{html.escape(str(value))}</td>' for value in values) + '</tr>')
    columns = ''.join(f'<th>{title}</th>' for title in headings)
    excluded = [str(batch['directory']) + ' · ' + ', '.join(item['reason'] for item in batch['exclusions'])
                for batch in evidence['batches'] if batch['exclusions']]
    exclusions = ''.join(f'<li>{html.escape(item)}</li>' for item in excluded)
    page = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>Benchmark 版本记录</title><style>body{font:14px/1.6 sans-serif;margin:24px;color:#25333d}'
            '.scroll{overflow:auto}table{border-collapse:collapse}td,th{padding:8px;text-align:left;'
            'border-bottom:1px solid #ccc}input{font:inherit;min-width:240px}</style>'
            '<h1>Benchmark 版本记录</h1><p>每个系列固定环境、输入和测量口径。跨批次数据用于追踪变化。'
            '正式跨日期排名需要基线复测和漂移验收。</p><p><a href="history.json">完整时间、构建和运行证据</a></p>'
            f'<ul>{exclusions}</ul><label>筛选 <input id="filter" type="search" placeholder="输入、实现、日期或版本"></label>'
            f'<div class="scroll"><table><thead><tr>{columns}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            '<script>document.getElementById("filter").addEventListener("input",event=>{'
            'const query=event.target.value.trim().toLowerCase();'
            'for(const row of document.querySelectorAll("tbody tr"))row.hidden=!row.textContent.toLowerCase().includes(query);'
            '});</script></html>')
    (out / 'index.html').write_text(page)
    return out / 'index.html'
