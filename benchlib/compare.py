"""Versioned, deterministic leaderboard for verified benchmark evidence."""
import math
from pathlib import Path
from statistics import median

from .identity import artifact, digest, sha
from .results import VALIDATION_VERSION, is_number

POLICY_VERSION = 'leaderboard-v1'
# Positive directions maximize a metric.
DIRECTIONS = {'p99_us': -1, 'p999_us': -1, 'rps': 1, 'cores': -1,
              'cpu_us_per_request': -1, 'pss_mib': -1, 'rss_mib': -1, 'cores_at_p99_slo': -1}
PARETO_METRICS = ('p99_us', 'p999_us', 'rps', 'cores', 'cpu_us_per_request', 'rss_mib')


def verified_run(out, dataset, manifest):
    """Revalidate archived evidence before reporting any ranks."""
    if dataset.get('status') != 'complete' or manifest.get('status') != 'complete':
        return 'run_incomplete'
    if dataset.get('schema_version') != 2 or manifest.get('validation_version') != VALIDATION_VERSION:
        return 'comparison_contract_unavailable'
    if not (dataset.get('run_id') and dataset['run_id'] == manifest.get('run_id')):
        return 'run_identity_mismatch'
    if not manifest.get('jobs') or any(job.get('status') != 'complete' or job.get('exit_code') != 0
                                      or job.get('cases') != job.get('expected_cases') for job in manifest['jobs']):
        return 'job_validation_incomplete'
    if len(dataset['records']) != sum(job['cases'] for job in manifest['jobs']):
        return 'record_count_mismatch'
    if (digest(manifest.get('acceptance')) != manifest.get('acceptance_sha256')
            or digest(manifest.get('environment')) != manifest.get('environment_sha256')):
        return 'manifest_identity_mismatch'

    jobs = {job['id']: job for job in manifest['jobs']}
    artifacts = (
        ('dataset.json', manifest.get('dataset_sha256')),
        ('config.resolved.json', manifest.get('config_sha256')),
        ('plan.json', manifest.get('plan_sha256')),
        *((row['raw_file'], row.get('raw_sha256')) for row in dataset['records']),
    )
    for name, expected in artifacts:
        try:
            if not expected or sha(artifact(out, name)) != expected:
                return f'evidence_hash_mismatch: {Path(name).name}'
        except (OSError, ValueError):
            return f'evidence_unavailable: {Path(name).name}'
    for row in dataset['records']:
        case = row.get('case') or {}
        evidence = row.get('evidence') or {}
        job = jobs.get(row['experiment'], {})
        build = job.get('binaries', {}).get(case.get('binary'))
        if not (build and build.get('binary_sha256') and evidence.get('build') == build
                and evidence.get('environment_sha256') == manifest['environment_sha256']
                and evidence.get('config_sha256') == manifest['config_sha256']
                and evidence.get('runner_sha256') == job.get('runner_sha256')
                and evidence.get('validation_version') == VALIDATION_VERSION
                and evidence.get('run_id') == manifest['run_id'] and evidence.get('batch_id') == manifest['batch_id']
                and evidence.get('started_utc') and row['errors'] == 0):
            return 'record_provenance_mismatch'
    return None


def build_cohorts(records):
    cohorts = {}
    exclusions = []
    for row in records:
        case = row['case']
        evidence = row['evidence']
        key = {
            'batch_id': evidence['batch_id'],
            'comparison_set': evidence['comparison_set'],
            'environment_sha256': evidence['environment_sha256'],
            'runner_sha256': evidence['runner_sha256'],
            'input_sha256': case['input_sha256'],
            'common': case['common'],
        }
        cohort_id = digest(key)
        cohort = cohorts.setdefault(cohort_id, {
            'cohort_id': cohort_id, 'key': key, 'input_id': case['input_id'], 'candidates': {},
            'baseline_labels': set(),
        })
        if evidence.get('baseline'):
            cohort['baseline_labels'].add(evidence['baseline'])
        build = evidence['build']
        label = f"{case['implementation']}/{case['variant']}"
        candidate_id = label + '@' + build['binary_sha256']
        candidate = cohort['candidates'].setdefault(candidate_id, {
            'id': candidate_id, 'label': label, 'build': build, 'rows': [], 'rejected': False,
        })
        if candidate['build'] != build or row['repeat'] in {old['repeat'] for old in candidate['rows']}:
            candidate['rejected'] = True
            exclusions.append({'cohort_id': cohort_id, 'candidate': candidate_id,
                               'result_id': row['result_id'], 'reason': 'duplicate_or_conflicting_candidate_round'})
        candidate['rows'].append(row)
    return cohorts, exclusions


def values_for(row, metric, policy):
    values = row['metrics']
    key = 'cores' if metric == 'cores_at_p99_slo' else metric
    value = values.get(key)
    if not is_number(value) or value < 0:
        return None, 'metric_unavailable'
    if metric in ('p99_us', 'p999_us', 'cores_at_p99_slo'):
        samples = policy['min_p999_samples' if metric == 'p999_us' else 'min_p99_samples']
        if row['success'] < samples:
            return None, 'tail_samples_insufficient'
    if metric == 'cores_at_p99_slo':
        if not is_number(values.get('p99_us')) or values['p99_us'] > policy['p99_slo_us']:
            return None, 'p99_slo_exceeded'
    if metric == 'rps' and row['success'] == 0:
        return None, 'idle_no_requests'
    return value, None


def rank(cohort, policy):
    candidates = {}
    for key, raw_candidate in sorted(cohort['candidates'].items()):
        rows = sorted(raw_candidate['rows'], key=lambda row: row['repeat'])
        candidate = {k: raw_candidate[k] for k in ('id', 'label', 'build')}
        candidate['runs'] = [{
            'result_id': row['result_id'], 'repeat': row['repeat'], 'raw_file': row['raw_file'],
            'raw_sha256': row['raw_sha256'], 'samples': row['success'],
            'started_utc': row['evidence']['started_utc'], 'finished_utc': row['evidence']['finished_utc'],
            'time_scope': row['evidence']['time_scope'], 'checkout_sha': row['evidence']['checkout_sha'],
            'experiment': row['experiment'],
        } for row in rows]
        candidate['metrics'] = {}
        for metric in DIRECTIONS:
            reasons = set()
            if raw_candidate['rejected']:
                reasons.add('duplicate_or_conflicting_candidate_round')
            if len(rows) < policy['min_repeats']:
                reasons.add('repeats_insufficient')
            values = []
            for row in rows:
                value, reason = values_for(row, metric, policy)
                if reason:
                    reasons.add(reason)
                else:
                    values.append(value)
            stats = {'min': min(values), 'max': max(values), 'median': median(values), 'runs': values} if values else None
            candidate['metrics'][metric] = {'stats': stats, 'reasons': sorted(reasons), 'rank': None}
        candidates[key] = candidate

    # Cohort ranks require a common round set. An unpaired candidate's measurements
    # remain visible, but cannot outrank candidates with different exposure.
    valid_round_sets = {
        tuple(run['repeat'] for run in candidate['runs']) for key, candidate in candidates.items()
        if not cohort['candidates'][key]['rejected'] and len(candidate['runs']) >= policy['min_repeats']
    }
    if len(valid_round_sets) > 1:
        for candidate in candidates.values():
            for result in candidate['metrics'].values():
                result['reasons'].append('round_sets_differ')

    for metric, direction in DIRECTIONS.items():
        entries = sorted(
            (candidate for candidate in candidates.values() if not candidate['metrics'][metric]['reasons']),
            key=lambda candidate: (-direction * candidate['metrics'][metric]['stats']['median'], candidate['id']),
        )
        reference = None
        top = entries[0]['metrics'][metric]['stats'] if entries else None
        for position, candidate in enumerate(entries, 1):
            result = candidate['metrics'][metric]
            score = result['stats']['median']
            if reference is None or not math.isclose(score, reference, rel_tol=policy['tie_fraction']):
                reference, position_rank = score, position
            result['rank'] = position_rank
            result['overlaps_best_range'] = (result['stats']['min'] <= top['max']
                                             and top['min'] <= result['stats']['max'])

    eligible = [candidate for candidate in candidates.values()
                if all(candidate['metrics'][metric]['rank'] is not None for metric in PARETO_METRICS)]

    def vector(candidate):
        return [candidate['metrics'][m]['stats']['median'] * DIRECTIONS[m] for m in PARETO_METRICS]

    def dominates(a, b):
        return all(x >= y for x, y in zip(a, b)) and any(x > y for x, y in zip(a, b))

    pareto = [candidate['id'] for candidate in eligible if not any(
        dominates(vector(other), vector(candidate)) for other in eligible if other is not candidate
    )]
    labels = cohort['baseline_labels']
    baseline_matches = [key for key, candidate in candidates.items() if key in labels or candidate['label'] in labels]
    baseline = baseline_matches[0] if len(labels) == len(baseline_matches) == 1 else None
    return {
        'cohort_id': cohort['cohort_id'], 'key': cohort['key'], 'input_id': cohort['input_id'],
        'candidates': list(candidates.values()), 'baseline': baseline,
        'baseline_reason': None if baseline else ('missing_or_ambiguous_baseline' if labels else 'baseline_not_declared'),
        'pareto': pareto, 'pareto_metrics': PARETO_METRICS,
        'paired_order': len({run['experiment'] for c in candidates.values() for run in c['runs']}) <= 1,
    }


def summarize_matrix(cohorts, metric, policy):
    """Aggregate only a full input/parameter matrix using equal weights."""
    all_candidates = {c['id'] for cohort in cohorts for c in cohort['candidates']}
    output = []
    for key in sorted(all_candidates):
        ratios = []
        outcomes = {'wins': 0, 'ties': 0, 'losses': 0, 'overlapping': 0}
        for cohort in cohorts:
            candidates = {candidate['id']: candidate for candidate in cohort['candidates']}
            candidate = candidates.get(key)
            baseline = candidates.get(cohort['baseline'])
            if not (candidate and baseline):
                continue
            result, control = candidate['metrics'][metric], baseline['metrics'][metric]
            if result['rank'] is None or control['rank'] is None:
                continue
            observed, base = result['stats']['median'], control['stats']['median']
            if observed <= 0 or base <= 0:
                continue
            factor = (observed / base) ** DIRECTIONS[metric]
            ratios.append(factor)
            if math.isclose(factor, 1.0, rel_tol=policy['tie_fraction']):
                outcomes['ties'] += 1
            elif result['stats']['min'] <= control['stats']['max'] and control['stats']['min'] <= result['stats']['max']:
                outcomes['overlapping'] += 1
            elif factor > 1:
                outcomes['wins'] += 1
            else:
                outcomes['losses'] += 1
        output.append({
            'candidate_id': key, 'valid_cases': len(ratios), 'planned_cases': len(cohorts), **outcomes,
            'geometric_mean_factor': math.exp(sum(map(math.log, ratios)) / len(ratios))
            if ratios and len(ratios) == len(cohorts) else None,
        })
    return output


def snapshot(out, dataset, manifest):
    state = verified_run(out, dataset, manifest)
    policy = {'version': POLICY_VERSION, **manifest.get('acceptance', {})}
    base = {
        'schema_version': 1, 'policy': policy, 'policy_sha256': digest(policy),
        'generated_utc': manifest.get('finished_utc'), 'run_id': manifest.get('run_id'),
        'batch_id': manifest.get('batch_id'), 'cohorts': [], 'exclusions': [], 'matrices': [],
    }
    if state:
        base['exclusions'].append({'reason': state})
        return base
    cohorts, exclusions = build_cohorts(dataset['records'])
    ranked = [rank(value, policy) for _, value in sorted(cohorts.items())]
    groups = {}
    for cohort in ranked:
        groups.setdefault(cohort['key']['comparison_set'], []).append(cohort)
    base.update(
        cohorts=ranked, exclusions=exclusions,
        matrices=[{
            'comparison_set': name, 'cohorts': [group['cohort_id'] for group in groups[name]],
            'weighting': 'equal; exp(mean(log(direction-adjusted metric/base))); higher is better',
            'metrics': {metric: summarize_matrix(groups[name], metric, policy) for metric in DIRECTIONS},
        } for name in sorted(groups)],
    )
    return base
