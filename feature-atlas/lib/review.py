"""Project health, test selection, and bounded comparisons of explicit local snapshots."""
from collections import defaultdict, Counter
from pathlib import PurePosixPath
import hashlib
import json
import re

from atlas_cache import _approved_selection, _collect, _fingerprint, _normalize_scopes
from test_evidence import read_sidecar
import bridge
import living_map

MAX_SNAPSHOT = 4 << 20
TEST_PATH = re.compile(r'(^|/)(__tests__|tests?|specs?|integration_test)/|(^|/)test_[^/]+$|[_.](?:tests?|spec)\.[^/]+$', re.I)
BAD_TARGET = {'symbol_not_found_in_scope', 'ambiguous_symbol', 'line_changed', 'no_symbols_in_scope',
              'missing_source', 'stale_primary', 'missing_target'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def file_hashes(root, scopes, meta, supported, st):
    with _approved_selection(root, scopes, expected_root_stat=st) as (_, fd, _, selected):
        files = _collect(fd, selected, supported)
    if _fingerprint(files, meta['engine']) != meta['fingerprint']:
        raise ValueError('source changed during health inspection')
    return {name:hashlib.sha256(data).hexdigest() for name,data in files.items()}


def _tests_by_file(query):
    """Only suggest indexed test files with a structural connection to a target."""
    tests = defaultdict(set)
    for src, dst, _, _ in query.edges:
        a,b = query.nodes[src]['file'], query.nodes[dst]['file']
        if a != b and TEST_PATH.search(a):
            tests[b].add(a)
    return tests


def test_plan(query, related, report, limit):
    indexed = _tests_by_file(query)
    tasks = []
    for fid in sorted(related):
        row = query.records.get(fid)
        runs = report.get(fid, [])
        if not row or (row['status'] != 'source' and not runs):
            continue
        targets = {v['file'] for v in query.binding_diagnostics(fid)}
        candidates = sorted({p for f in targets for p in indexed[f]})
        failed = any(r['status']=='failed' for r in runs)
        reason = ('rerun_failed' if failed else 'review_skipped' if any(r['status']=='skipped' for r in runs)
                  else 'rerun_reported' if runs else 'inspect_linked_tests' if candidates else 'design_regression_test')
        severity = {'failed':0, 'skipped':1, 'passed':2}
        ranked = sorted(runs, key=lambda r:(severity[r['status']],r['test'],r['file']))
        # Labels may repeat in different files. Keep the worst run for each
        # file and label pair, including on the first page of a limited report.
        cases = {}
        for run in ranked:
            cases.setdefault((run['file'],run['test']), run)
        names = list(dict.fromkeys(r['test'] for r in ranked))
        tasks.append(dict(feature=fid, status=row['status'], action=reason, reported_tests=names[:limit],
                          reported_cases=list(cases.values())[:limit],
                          reported_test_count=len(cases), linked_test_files=candidates[:limit],
                          linked_test_file_count=len(candidates)))
    order = ['rerun_failed','review_skipped','design_regression_test','inspect_linked_tests','rerun_reported']
    tasks.sort(key=lambda t:(order.index(t['action']),t['feature']))
    return {'executed':False,'recommendation_count':len(tasks),'recommendations':tasks[:limit],
            'counts':dict(Counter(t['action'] for t in tasks))}


def split_bindings(model, bindings):
    """Keep malformed or obsolete feature references visible to a diagnostic read."""
    good, invalid = {}, {}
    for fid, value in (bindings or {}).items():
        row = model['features'].get(fid)
        if not row or row['status'] != 'source':
            invalid[fid] = 'unknown_or_planned_feature'
        elif isinstance(value,dict) and bridge.source_key(value['file']) != bridge.source_key(row['source']):
            invalid[fid] = 'stale_primary'
        else:
            good[fid] = value
    return good, invalid


def _candidates(path, paths):
    old = PurePosixPath(path)
    # Even a single plausible replacement needs explicit writer confirmation.
    scored = [(0 if p.name == old.name else 1, str(p)) for p in paths
              if p.suffix == old.suffix and (p.name == old.name or p.parent == old.parent)]
    return [p for _,p in sorted(scored)[:5]]


def health(q, hashes, scopes, report, invalid, limit, offset):
    missing = set(q.map.get('missing_sources', []))
    selected = _normalize_scopes(scopes)
    paths = sorted(PurePosixPath(p) for p in hashes)
    suggestions = {}
    totals = Counter()
    states, details = {}, []
    for fid,row in sorted(q.records.items()):
        issues = set()
        runs = report.get(fid, [])
        targets = q.binding_diagnostics(fid) if row.get('source') and row['status']=='source' else []
        if row['status']=='planned':
            totals['planned'] += 1
        else:
            totals['source'] += 1
            if not runs:
                issues.add('no_imported_results')
        if any(r['status']=='failed' for r in runs):
            issues.add('reported_failure')
        if any(r['status']=='skipped' for r in runs):
            issues.add('reported_skip')
        if fid in invalid:
            issues.add(invalid[fid])
        if fid in missing:
            issues.add('missing_source')
        for item in targets:
            name = item['file']
            if fid in missing and name == q.sources.get(fid):
                item['status'] = 'missing_source'
            elif name not in hashes:
                inside = any(p=='.' or name==p or name.startswith(p+'/') for p in selected)
                item['status'] = 'unindexed_target' if inside else 'outside_scope'
            if item['status'] not in ('recorded_file','recorded_symbol'):
                issues.add(item['status'])
        if fid in missing and q.sources[fid] not in suggestions:
            suggestions[q.sources[fid]] = _candidates(q.sources[fid],paths)
        totals.update(issues)
        details.append({'feature':fid,'title':row['title'],'status':row['status'],'issues':sorted(issues),'targets':targets,
                        **({'recorded_path':q.sources[fid], 'review_candidates':suggestions[q.sources[fid]]}
                            if fid in missing else {})})
        states[fid] = {'record':digest(row),'source':digest([(t,hashes.get(t['file'])) for t in targets]),
                       'issues':sorted(issues), 'tests':digest(sorted(digest(r) for r in runs))}
    priority = BAD_TARGET | {'reported_failure','unindexed_target'}
    details.sort(key=lambda d:(not bool(set(d['issues']) & priority),not d['issues'],d['feature']))
    return {'kind':'health','counts':{'features':len(details), **totals},
            'unmatched_bindings':invalid,'features':details[offset:offset+limit],
            'offset':offset, 'next_offset':offset+limit if offset+limit<len(details) else None,
            'acceptance_proven':False}, states


def snapshot(model, meta, scopes, map_path, bindings, states, report_supplied):
    identity = digest([model['checkout_id'],map_path,_normalize_scopes(scopes),meta['engine'],bindings])
    value = dict(schema='atlas-health-v1', identity=identity, revision=model['revision'],
                 fingerprint=meta['fingerprint'], report_supplied=report_supplied, features=states)
    if len(json.dumps(value).encode())>MAX_SNAPSHOT:
        raise ValueError('health snapshot too large')
    return value


def compare(fd, path, now, limit):
    old = read_sidecar(fd, path, MAX_SNAPSHOT)
    if (not isinstance(old,dict) or set(old)!=set(now) or old['schema']!=now['schema']
        or old['identity']!=now['identity'] or type(old['revision']) is not int or old['revision']<0
        or type(old['report_supplied']) is not bool or not isinstance(old['features'],dict)
        or not isinstance(old['fingerprint'],str) or not re.fullmatch('[a-f0-9]{64}',old['fingerprint'])):
        raise ValueError('baseline must match checkout, map, engine, scopes and bindings selection')
    before, after = old['features'], now['features']
    for fid,obj in before.items():
        if (not re.fullmatch(living_map.ID,fid) or not isinstance(obj,dict)
            or set(obj)!={'record','source','tests','issues'}
            or not all(isinstance(obj[k],str) and re.fullmatch('[a-f0-9]{64}',obj[k]) for k in ('record','source','tests'))
            or not isinstance(obj['issues'],list) or not all(isinstance(x,str) and re.fullmatch('[a-z_]{1,60}',x) for x in obj['issues'])):
            raise ValueError('invalid feature in health baseline')
    common = sorted(before.keys() & after.keys())
    groups = {'added':sorted(after.keys()-before.keys()),'removed':sorted(before.keys()-after.keys())}
    for field in ('record','source','issues','tests'):
        groups[field+'_changed'] = [k for k in common if before[k][field]!=after[k][field]]
    groups['new_failures'] = [k for k in sorted(after) if 'reported_failure' in after[k]['issues']
                              and 'reported_failure' not in before.get(k,{}).get('issues',())]
    return {'previous_revision':old['revision'],'current_revision':now['revision'],
            'selected_code_changed':old['fingerprint']!=now['fingerprint'],
            'both_reports_supplied':old['report_supplied'] and now['report_supplied'],
            'reports_differ_in_availability':old['report_supplied'] != now['report_supplied'],
            'baseline_verified':False, 'counts':{k:len(v) for k,v in groups.items()},
            **{k:v[:limit] for k,v in groups.items()}}
