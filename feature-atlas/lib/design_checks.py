"""Read-only joins between design claims, selected structural evidence and imported test claims."""
from collections import Counter
import re
import bridge
import living_map
from atlas_cache import _normalize_scopes
from design_spec import exact, need
from review import digest, test_plan
from design_review import status


def identity(ctx):
    doc = ctx.doc
    return dict(project=doc['project'], feature=doc['feature'], revision=doc['revision'],
                design_digest=digest([doc['content'], doc['nonce']]), checkout_id=ctx.q.map['checkout_id'],
                map_path=ctx.map_path, engine=ctx.meta['engine'], scopes=_normalize_scopes(ctx.args.scope),
                binding_digest=digest(ctx.q.bindings.get(doc['feature'])))


def target_states(ctx):
    states, resolved = {}, {}
    content = ctx.doc['content']
    for name, target in content['targets'].items():
        result, ids = ctx.q.resolve_target(target)
        if target['file'] not in ctx.hashes:
            result['status'] = 'unselected_or_absent'
            ids = ()
        states[name] = result
        resolved[name] = set(ids)
    relations = {}
    for name, expected in content['relations'].items():
        sources, destinations = resolved[expected['source']], resolved[expected['target']]
        witnesses = []
        confidence_counts = Counter()
        for src, dst, relation, confidence in ctx.q.edges:
            if src in sources and dst in destinations and relation == expected['relation']:
                confidence_counts[confidence] += 1
                if len(witnesses) < 3:
                    witnesses.append(dict(source=ctx.q.nodes[src], target=ctx.q.nodes[dst], confidence=confidence))
        count = sum(confidence_counts.values())
        state = ('unresolved_target' if not sources or not destinations else
                 'not_observed' if not count else 'observed')
        relations[name] = dict(**expected, status=state, witnesses=witnesses, count=count,
                               confidence_counts=dict(confidence_counts))
    return states, relations


def _snapshot_paths(ctx, product):
    """Reconstruct the selected paths for the record at the time of either snapshot."""
    paths = {target['file'] for target in ctx.doc['content']['targets'].values()}
    bindings = ctx.q.bindings.get(ctx.doc['feature'], [])
    if isinstance(bindings, dict):
        bindings = [bindings]
    paths.update(bridge.source_key(row['file']) for row in bindings)
    if product is not None and product['status'] == 'source':
        paths.add(bridge.source_key(product['source']))
    return paths


def snapshot(ctx):
    fid = ctx.doc['feature']
    paths = _snapshot_paths(ctx, ctx.q.records.get(fid))
    return dict(version=1, identity=identity(ctx), product=ctx.q.records.get(fid),
                file_hashes={p:ctx.hashes.get(p) for p in sorted(paths)},
                scope_fingerprint=ctx.meta['fingerprint'])


def compare(ctx, observations):
    current = snapshot(ctx)
    old = ctx.baseline
    if old is None:
        return
    exact(old, current.keys())
    prior = old['identity']
    exact(prior, current['identity'].keys())
    # Initial v1 snapshots used the original spelling of scopes, such as ./src/.
    need(type(old['version']) is int and old['version']==1 and type(prior['revision']) is int
         and (prior | {'scopes': _normalize_scopes(prior['scopes'])}) == current['identity'],
         'baseline must match this design revision, checkout, map, scopes, bindings and engine')
    product = old['product']
    if product is not None:
        need(isinstance(product, dict) and set(product) in (
            {'id', 'title', 'links', 'status'}, {'id', 'title', 'links', 'status', 'source'})
            and product['id'] == ctx.doc['feature'] and living_map.clean_title(product['title'])
            and product['status'] in ('planned', 'source')
            and (product['status'] != 'source' or 'source' in product)
            and isinstance(product['links'], list) and product['links']
            and all(isinstance(link, str) and link for link in product['links'])
            and product['links'] == sorted(set(product['links'])), 'invalid baseline product')
        if 'source' in product:
            bridge.source_key(product['source'])
    need(isinstance(old['file_hashes'], dict) and
         old['file_hashes'].keys() == _snapshot_paths(ctx, product) and
         all(value is None or isinstance(value,str) and re.fullmatch('[a-f0-9]{64}',value)
             for value in old['file_hashes'].values()) and
         isinstance(old['scope_fingerprint'],str) and re.fullmatch('[a-f0-9]{64}',old['scope_fingerprint']),
         'invalid baseline hashes')
    if old['product'] != current['product']:
        observations.append(dict(kind='map_record_changed', reference='/feature', action='compare_product_decision'))
    if old['scope_fingerprint'] == current['scope_fingerprint'] and any(
            old['file_hashes'][p] != current['file_hashes'][p]
            for p in current['file_hashes'].keys() & old['file_hashes'].keys()):
        raise ValueError('inconsistent baseline hashes')
    for file, value in current['file_hashes'].items():
        if old['file_hashes'].get(file) != value:
            observations.append(dict(kind='target_bytes_changed', file=file, action='inspect_change',
                                     previous_hash=old['file_hashes'].get(file), current_hash=value))


def check_targets(ctx, result):
    for k, target in result['targets'].items():
        if target['status'] not in ('recorded_file','recorded_symbol'):
            result['findings'].append(dict(kind=target['status'], reference='/targets/' + k,
                                           evidence=target, action='verify_scope_and_definition'))
    for k, edge in result['relations'].items():
        if edge['status'] != 'observed':
            result['findings'].append(dict(kind='relation_' + edge['status'], reference='/relations/' + k,
                                           evidence=edge, action='inspect_call_or_analysis_limits'))


def check_map(ctx, result):
    fid = ctx.doc['feature']
    row = ctx.q.records.get(fid)
    def flag(kind, **detail):
        result['findings'].append(dict(kind=kind, reference='/feature', action='review_map', **detail))
    if not row:
        flag('unmapped_feature')
    elif row['status'] != 'source':
        flag('planned_feature')
    else:
        if fid in ctx.q.map.get('missing_sources', []):
            flag('recorded_source_missing', file=row['source'])
        targets = ctx.doc['content']['targets']
        if targets and ctx.q.sources[fid] not in {t['file'] for t in targets.values()}:
            flag('different_primary_source', file=row['source'])
        for target in ctx.q.binding_diagnostics(fid):
            if target['status'] not in ('recorded_file','recorded_symbol'):
                flag('unresolved_map_binding', evidence=target)


def check_changes(ctx, result):
    compare(ctx, result['findings'])


# Implement one check(ctx, result) and register it here. Never resolve functions from a project.
CHECKS = {'structure':check_targets, 'map':check_map, 'changes':check_changes}


def drift(ctx):
    targets, relations = target_states(ctx)
    selected = ctx.args.check or list(CHECKS)
    need(ctx.baseline is None or 'changes' in selected, 'baseline requires the changes check')
    result = dict(targets=targets, relations=relations, findings=[], checks=selected,
                  baseline_supplied=ctx.baseline is not None, baseline_verified=False, behavior_verified=False)
    for key in dict.fromkeys(selected):
        CHECKS[key](ctx, result)
    result['state'] = ('inspect' if result['findings'] else 'insufficient_evidence' if
                       'structure' not in selected or not targets or not ctx.hashes else 'no_structural_difference_observed')
    return result


def test_matrix(ctx):
    fid = ctx.doc['feature']
    runs = ctx.selected.get(fid, [])
    matched = set()
    matrix = {}
    for name, criterion in ctx.doc['content']['criteria'].items():
        cells = []
        for test in criterion['tests']:
            hits = [r['status'] for i,r in enumerate(runs)
                    if (r['file'],r['test']) == (test['file'],test['test'])]
            matched.add((test['file'],test['test']))
            state = next((s for s in ('failed','skipped','passed') if s in hits), 'unreported')
            cells.append(dict(**test, status=state, runs=len(hits)))
        matrix[name] = dict(expect=criterion['expect'], tests=cells,
                            requirements=criterion['requirements'], targets=criterion['targets'],
                            status=next((s for s in ('failed','unreported','skipped','passed')
                                         if any(t['status']==s for t in cells)), 'no_tests'))
    return matrix, [r for r in runs if (r['file'],r['test']) not in matched]


def verify(ctx):
    review = status(ctx.doc)
    differences = drift(ctx)
    matrix, extra = test_matrix(ctx)
    fid = ctx.doc['feature']
    tests = ctx.selected.get(fid, [])
    concerns = []
    if 'map' not in differences['checks']:
        concerns.append('map_check_disabled')
    if not review['design_approval_recorded']:
        concerns.append('design_approval_missing')
    if differences['state'] != 'no_structural_difference_observed':
        concerns.append('inspect_structural_evidence')
    # An observed graph edge may only be a name-based inference. Consider all
    # matching edges, including those beyond the displayed witness limit.
    if any(edge['count'] and not edge['confidence_counts'].get('EXTRACTED')
           for edge in differences['relations'].values()):
        concerns.append('inspect_inferred_relations')
    if not matrix or any(not c['targets'] for c in matrix.values()):
        concerns.append('criteria_without_targets')
    if not matrix or any(c['status'] != 'passed' for c in matrix.values()):
        concerns.append('missing_or_nonpassing_test_claims')
    if any(r['status']=='failed' for r in tests):
        concerns.append('reported_failure')
    if any(r['status']=='skipped' for r in tests):
        concerns.append('reported_skip')
    return dict(review=review, drift=differences, criteria=matrix, unmatched_runs=extra,
                tests_executed=False, acceptance_proven=False, concerns=concerns,
                disposition='needs_attention' if concerns else 'human_verification_required',
                test_plan=test_plan(ctx.q, {fid}, ctx.selected, ctx.args.limit))
