"""Feature Atlas: explicit checkout, separate product intent and structural evidence."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from typing import Any, cast

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # trusted installed siblings; never the project root
if os.name == 'nt':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import winfs as os
    finally:
        sys.path.pop(0)

if os.name == 'nt':
    # Git for Windows and the Windows archive store the POSIX symlink as text.
    import importlib.util
    _spec = importlib.util.spec_from_file_location('living_map', HERE.parents[1]/'scripts/map.py')
    sys.modules['living_map'] = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(sys.modules['living_map'])
import bridge
import git_changes
import graph_backend as backend
import living_map
import release
import review
from atlas_cache import _directory  # pinned, component-wise, no-follow directory open


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON field')
        result[key] = value
    return result


def read_manifest(root_fd):
    """Use the same handle for the metadata check and the bounded read."""
    name = 'feature-atlas.json'
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=root_fd)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb') as stream:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > 4096:
            raise ValueError('project binding must be one regular file of at most 4096 bytes')
        data = stream.read(4097)
        after = os.fstat(fd)
        live = os.stat(name, dir_fd=root_fd, follow_symlinks=False)
        signature = lambda s: (s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        if len(data) != before.st_size or len(data) > 4096 or signature(before) != signature(after) or signature(after) != signature(live):
            raise ValueError('project binding changed during read; select the checkout again')
    obj = json.loads(data.decode('utf-8'), object_pairs_hook=unique_object)
    if not isinstance(obj, dict) or set(obj) != {'version', 'project', 'map'} or type(obj['version']) is not int or obj['version'] != 1:
        raise ValueError('invalid project binding schema')
    if not isinstance(obj['project'], str) or not re.fullmatch(living_map.ID, obj['project']) or not isinstance(obj['map'], str) or not obj['map'].strip():
        raise ValueError('invalid project binding values')
    return obj


def target(a, root, root_fd):
    project, map_path = a.project, a.map
    obj = read_manifest(root_fd)
    if obj is not None:
        if (project is not None and project != obj['project']) or (map_path is not None and map_path != obj['map']):
            raise ValueError('arguments disagree with the project binding')
        project, map_path = obj['project'], obj['map']
    if a.cmd in ('init','apply','sync','repair','apply-changes') and not (project and map_path):
        raise ValueError('map writes require explicit --project and --map, or a project-approved binding')
    if map_path is not None and not project:
        raise ValueError('supply the exact --project with a map')
    if project is None:
        project = root.name if re.fullmatch(living_map.ID, root.name) else 'project-'+hashlib.sha256(os.fsencode(root)).hexdigest()[:16]
    if not re.fullmatch(living_map.ID, project):
        raise ValueError('invalid project id')
    map_path = bridge.source_key('docs/feature-map.md' if map_path is None else map_path)
    if not map_path.lower().endswith('.md'):
        raise ValueError('map must be Markdown')
    return project, map_path


def summary(model):
    return {key:model[key] for key in ('project','revision','initialized','token','map_digest','checkout_id')} | {
        'counts':{'features':len(model['features']), 'anchors':len(model['anchors'])}}


def read_record():
    data = sys.stdin.buffer.read(16385)
    if len(data) > 16384:
        raise ValueError('record too large')
    row = json.loads(data.decode('utf-8'), object_pairs_hook=unique_object)
    if not isinstance(row, dict) or set(row) not in ({'id','title','links','status'}, {'id','title','links','status','source'}):
        raise ValueError('invalid record fields')
    if row['status'] not in ('planned','source') or (row['status']=='source' and 'source' not in row):
        raise ValueError('invalid status or missing source path')
    if 'source' in row:
        bridge.source_key(row['source'])
    return row


def options(a):
    for key,value in dict(format='json',analyzer=None,test_results=None,direction='both',analysis=None,semantic_image=None,semantic=False,explain=False,
                          staged=False,working_tree=False,coverage=None,truth=None,answers=None,audit=False,mode=None,input=None,include_lines=False,suggest=False,claims=None,strict=False,no_conflicts=False,source_only=False,ground=False,ui_language='en').items():
        if not hasattr(a,key):
            setattr(a,key,value)
    if a.format=='interactive' and a.cmd in ('trace','impact'):
        a.explain=True
    if a.cmd=='explain':
        a.explain=True
        a.cmd='trace' if a.feature else 'impact'
    a.comparison_mode=a.semantic or a.staged or a.working_tree
    if a.cmd=='impact':
        if sum(bool(x) for x in [a.file,a.diff,a.staged,a.working_tree])!=1:
            raise ValueError('impact requires exactly one of --file, --diff BASE..HEAD, --staged or --working-tree')
        if a.semantic and not (a.diff or a.staged or a.working_tree):
            raise ValueError('--semantic needs a revision comparison')
    elif a.comparison_mode or a.direction!='both':
        raise ValueError('revision and direction options require impact')
    if a.answers is not None:
        if a.cmd!='benchmark' or not a.answers or a.truth is not None or a.scope:
            raise ValueError('use benchmark --root ROOT --answers FILE alone')
    if a.cmd=='audit':
        if a.claims or a.strict or a.no_conflicts or a.source_only or a.dart_analyzer or not a.input:
            raise ValueError('audit requires --input FILE or - and uses --mode for policy')
        a.audit=True
        a.mode=a.mode or 'balanced'
        a.cmd='guard'
        a.claims=a.input
        a.strict=a.mode in ('strict','deep')
    elif a.mode or a.suggest or a.include_lines or (a.input is not None and a.cmd not in ('design','apply-changes')):
        raise ValueError('use audit for answer options')
    if a.cmd=='guard':
        if not a.claims or not a.scope or (a.strict and a.no_conflicts):
            raise ValueError('guard needs --claims and --scope. Strict mode requires conflict checks')
        if a.source_only:
            if any((a.analyzer,a.analysis,a.dart_analyzer,a.test_results,a.coverage,getattr(a,'bindings',None))):
                raise ValueError('--source-only cannot use analyzers, bindings or reports')
        elif not a.dart_analyzer and not a.analyzer:
            a.analyzer=['auto']
    elif a.claims is not None or a.strict or a.no_conflicts or a.source_only:
        raise ValueError('claim options require guard')
    if a.ground and (not a.scope or a.cmd not in ('impact','trace','design','health','guard')
                     or a.format!='json' or getattr(a,'snapshot',False)):
        raise ValueError('--ground requires a scoped JSON query')
    if a.truth and a.cmd!='benchmark':
        raise ValueError('--truth requires benchmark')
    if a.explain and (a.cmd not in ('impact','trace') or not a.scope):
        raise ValueError('explain requires scoped trace or impact')
    if a.coverage and (not a.scope or a.cmd not in ('trace','health','impact','design','guard')
                       or (a.cmd=='design' and a.stage!='verify') or getattr(a,'snapshot',False)):
        raise ValueError('--coverage requires a scoped trace, impact, health, guard or design verify')
    if a.comparison_mode and (a.test_results or a.coverage):
        raise ValueError('use a scoped health or trace to import current evidence separately')
    if a.format=='interactive' and (a.cmd not in ('impact','health','trace','design') or not a.scope
                                    or (a.cmd=='design' and a.stage not in ('verify','drift'))):
        raise ValueError('interactive requires scoped trace, impact, health or design drift/verify')
    if a.ui_language!='en' and a.format!='interactive' and a.cmd!='editor' and not (a.audit and a.suggest):
        raise ValueError('--ui-language requires editor, --format interactive or audit --suggest')
    if a.cmd=='apply-changes' and not a.input:
        raise ValueError('apply-changes requires --input FILE or - with a file exported by the editor')
    if a.semantic_image and a.analysis not in ('semantic','auto'):
        raise ValueError('--semantic-image requires --analysis semantic or auto')
    if a.analysis and (not a.scope or a.dart_analyzer):
        raise ValueError('--analysis requires --scope and cannot accompany --dart-analyzer')
    if a.analysis in ('semantic','auto') and a.analyzer and a.analyzer!=['auto']:
        raise ValueError('semantic providers require all selected analyzers')
    if (a.analysis or a.comparison_mode or a.explain or a.format=='interactive'
        or a.cmd in ('unresolved','suggest-bindings','benchmark')
        or (a.cmd=='editor' and a.scope and not a.dart_analyzer)) and not a.analyzer:
        a.analyzer=['auto']


def validate_options(a):
    diff = getattr(a, 'diff', None)
    bindings = getattr(a, 'bindings', None)
    label = getattr(a, 'symbol', None)
    line = getattr(a, 'line', None)
    tests = getattr(a, 'test_results', None)
    output_format = getattr(a, 'format', 'json')
    for present, allowed, name in ((a.scope, ('index','impact','search','trace','sync','health','repair','design','benchmark','unresolved','suggest-bindings','guard','editor','apply-changes'), '--scope'),
                                  (a.mermaid, ('trace','sync'), '--mermaid'), (a.feature is not None, ('trace','design','suggest-bindings'), '--feature'),
                                  (a.query is not None, ('search',), '--query'), (a.file is not None, ('impact',), '--file'),
                                  (diff is not None, ('impact',), '--diff'), (bindings is not None, ('trace','impact','health','design','suggest-bindings','guard','editor'), '--bindings'),
                                  (label is not None, ('impact',), '--symbol'), (line is not None, ('impact',), '--line'),
                                  (tests is not None, ('trace','impact','health','design','guard'), '--test-results'),
                                  (output_format == 'html', ('trace','impact','health','design'), '--format html')):
        if present and a.cmd not in allowed:
            raise ValueError(name+' does not apply to this command')
    if a.cmd == 'impact' and not (a.working_tree or a.staged) and (a.file is None) == (diff is None):
        raise ValueError('impact requires exactly one of --file or --diff BASE..HEAD')
    if label is not None and (a.file is None or diff is not None or not label or len(label) > 180):
        raise ValueError('--symbol requires --file and a bounded exact symbol label')
    if line is not None and (label is None or not 1 <= line <= 1_000_000_000):
        raise ValueError('--line requires --symbol and a valid source line')
    if bindings is not None and not a.scope:
        raise ValueError('--bindings requires an approved source scope')
    if tests is not None and not a.scope:
        raise ValueError('--test-results requires an approved source scope')
    if getattr(a, 'depth', None) is not None and a.cmd!='impact':
        raise ValueError('--depth is for impact only')
    if getattr(a, 'offset', 0) and not (diff or a.comparison_mode or a.cmd in ('health','unresolved','suggest-bindings')):
        raise ValueError('--offset requires a paged query or comparison')
    if getattr(a,'offset',0)<0:
        raise ValueError('--offset must be nonnegative')
    if getattr(a,'baseline',None) is not None or getattr(a,'snapshot',False):
        if (a.cmd!='health' or a.baseline == '' or (a.snapshot and (a.baseline or output_format!='json' or a.offset))):
            raise ValueError('use health with either --baseline or --snapshot (JSON only)')
    if getattr(a,'analyzer',None):
        if a.dart_analyzer or not a.scope:
            raise ValueError('--analyzer requires --scope and cannot be combined with --dart-analyzer')
    elif getattr(a,'dart_package',None) is not None and not a.dart_analyzer:
        raise ValueError('--dart-package requires --dart-analyzer')
    if getattr(a,'dart_analyzer',False) and not a.scope:
        raise ValueError('--dart-analyzer requires --scope')
    if a.cmd in ('init','apply','sync') or (a.cmd in ('repair','apply-changes') and (a.writer_approved or a.expect is not None)):
        if not a.writer_approved or not a.expect:
            raise ValueError('writer approval and --expect TOKEN from a fresh read of this map are required')
    elif a.writer_approved or a.expect is not None:
        raise ValueError('write options are not valid on read-only commands')
    if not 1 <= a.limit <= 100:
        raise ValueError('limit must be 1..100')
    if a.cmd in ('index','impact','health','repair','unresolved','suggest-bindings','benchmark') and not a.scope:
        raise ValueError('provide an approved --scope for this code query')
    if a.cmd == 'trace' and not a.feature:
        raise ValueError('trace requires --feature ID')
    if a.cmd == 'search':
        bridge.search_key(a.query)


def _repair(a, q, model, ledger, snapshot):
    raw = sys.stdin.buffer.read(16385)
    if len(raw)>16384:
        raise ValueError('repair input too large')
    moves = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
    if (not isinstance(moves,dict) or not moves
            or set(moves) != set(model.get('missing_sources',[]))):
        raise ValueError('supply a JSON object mapping each missing feature ID to its new file')
    preview = []
    for fid, value in sorted(moves.items()):
        if bridge.source_key(value)!=value or not q.files.get(value):
            raise ValueError('repair needs a canonical, indexed replacement path in the approved scope')
        preview.append({'feature':fid, 'from':q.sources[fid], 'to':value})
    if a.writer_approved:
        if model['token']!=a.expect:
            raise ValueError('stale map: read again')
        model = ledger('repair', expect=a.expect, record=moves, snapshot=snapshot)
    return model, {'changes':preview, 'written':a.writer_approved, 'acceptance_proven':False}


def read_changes(root_fd, name, project):
    import map_changes
    from test_evidence import json_data, read_sidecar
    if name == '-':
        raw = sys.stdin.buffer.read(map_changes.LIMIT+1)
        if len(raw) > map_changes.LIMIT:
            raise ValueError('changes file exceeds 512 KiB')
        value = json_data(raw)
    else:
        value = read_sidecar(root_fd, name, map_changes.LIMIT)
    return map_changes.parse(value, project)


def _apply_changes(a, q, changes, model, ledger, snapshot):
    """Preview by default. The same file is written only with a fresh token and approval."""
    import map_changes
    store = model['features']
    rows = map_changes.pending(changes, store, model['anchors'])
    claims = [row for row in rows if map_changes.claims_source(row, store)]
    if a.scope:
        for row in claims:
            if not q.files.get(bridge.source_key(row['source'])):
                raise ValueError('source file has no indexed nodes in the selected scope; map not changed: '+row['source'])
    result = {'changes':map_changes.describe(rows,store), 'written':False,
              'already_applied':len(changes['records'])-len(rows),
              'map_changed_since_export':changes['base']['map_digest']!=model['map_digest'],
              'needs_scope':[] if a.scope else sorted(row['id'] for row in claims),
              'layout':{'status':'proposed' if changes['layout'] else 'not_included'}, 'acceptance_proven':False}
    if not a.writer_approved:
        ledger('preview', record=changes)
        return model, result
    if model['token'] != a.expect:
        raise ValueError('stale map: read again')
    if result['needs_scope']:
        raise ValueError('these features name new source files. Repeat with an explicit --scope containing them: '
                         +', '.join(result['needs_scope']))
    model = ledger('edit', expect=a.expect, record=changes, snapshot=snapshot if rows else None)
    result['written'] = bool(rows)
    result['layout'] = model.pop('layout', result['layout'])
    return model, result


def _diff(q, changes, depth, limit, offset, direction='both', explain=False):
    entries, related, total = [], set(), len(changes['files'])
    for index,item in enumerate(changes['files']):
        visible = offset <= index < offset + limit
        impact = q.impact(item['path'], limit if visible else 1, include_related=True, depth=depth, direction=direction, explain=explain)
        related.update(impact.pop('_related_feature_ids'))
        if visible:
            entries.append({'change':item,'impact':impact})
    return {'selection':changes['selection'], 'base':changes['base'], 'head':changes['head'],
            'changed_file_count':total, 'excluded_changed_path_count':changes['excluded_count'],
            'omitted_file_count':total-len(entries), 'offset':offset, 'depth':depth,
            'next_offset':offset+limit if offset+limit<total else None,
            'related_feature_count':len(related), 'related_features':sorted(related)[:limit],
            'scope_limited':True,'uncommitted_changes_included':False,'entries':entries,
            'analysis':'possible impact from the current graph and product map',
            'acceptance_proven':False}, related


def cache_base():
    if os.name == 'nt':
        return Path(os.environ['LOCALAPPDATA']) / 'FeatureAtlas'
    return Path.home() / '.cache/feature-atlas/v1'


def run(a):
    if os.name == 'nt':
        for key in ('file', 'map', 'test_results', 'input', 'spec', 'baseline', 'answers', 'claims'):
            value = getattr(a, key, None)
            if isinstance(value, str):
                setattr(a, key, value.replace(chr(92), '/'))
        if a.scope:
            a.scope = [s.replace(chr(92), '/') for s in a.scope]
    options(a)
    if a.cmd=='benchmark' and not a.truth and not a.answers:
        if a.root or a.scope:
            raise ValueError('use --truth for a project-specific benchmark')
        import accuracy
        return accuracy.benchmark()
    if a.cmd == 'cleanup':
        from atlas_cache import cleanup
        return cleanup(cache_base())
    if a.cmd=='doctor':
        if any(getattr(a,key,None) for key in ('root','project','map','writer_approved','expect','scope','diff',
               'feature','file','query','bindings','mermaid','test_results','symbol','line','baseline','snapshot',
               'analyzer','dart_analyzer','dart_package','offset','depth')) or a.format!='json':
            raise ValueError('doctor inspects this installation only. Use health --root ... --scope ... for a project')
        return release.doctor()
    if not isinstance(a.root, (str, Path)) or not str(a.root).strip():
        raise ValueError('provide a nonempty project root directory')
    raw = Path(a.root).expanduser()
    root = raw.absolute(); home = Path.home().resolve()
    if '..' in raw.parts or root != root.resolve(strict=True) or root == home or root in home.parents or root == root.parent:
        raise ValueError('choose a specific nonsymlinked project root, not HOME or its ancestors')
    if a.answers:
        import answer_benchmark
        from test_evidence import read_sidecar
        with _directory(root) as fd:
            data=read_sidecar(fd,a.answers,4<<20)
            if isinstance(data,dict) and data.get('version')==2:
                import panel_score
                return panel_score.score(data)
            return answer_benchmark.score(data)
    validate_options(a)
    impact_file = bridge.source_key(a.file) if a.cmd == 'impact' and a.file is not None else None
    if impact_file and (root / impact_file).resolve() != root / impact_file:
        raise ValueError('linked impact file is not a project file')
    from ledger_access import operate
    engine, extract = backend.ENGINE_ID, backend.extract
    if getattr(a,'analyzer',None):
        import analyzers
        engine, extract = analyzers.select(a.analyzer, a.dart_package,flow=a.audit and a.mode!='basic')
    elif getattr(a,'dart_analyzer',False):
        import dart_backend
        if not dart_backend.available():
            raise ValueError('Dart analyzer unavailable. Build the local helper first.')
        engine, extract = ((dart_backend.ENGINE_ID,dart_backend.extract) if a.dart_package is None
                           else dart_backend.for_package(a.dart_package))
    if a.analysis:
        import semantic
        engine,extract=semantic.configure(a.analysis,a.semantic_image,engine,extract)
    with _directory(root) as root_fd:
        st = os.fstat(root_fd)
        if a.audit:
            import answer_audit
            a.audit_context=answer_audit.context(a,root,root_fd)
        project, map_path = target(a, root, root_fd)
        expected = hashlib.sha256(json.dumps([str(root),project,int(st.st_dev),int(st.st_ino)],ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()

        def ledger(cmd, **kw):
            if cmd in ('init','apply','repair','edit') and target(a,root,root_fd) != (project,map_path):
                raise ValueError('project binding changed; read and reconcile before writing')
            m = operate(root, project, map_path, cmd, **kw)
            if m.get('checkout_id') != expected:
                raise ValueError('checkout changed during the request; read the project again')
            return m

        if a.cmd == 'design':
            from design_cli import Context
            design = Context(a, root_fd, project, map_path)
        if a.cmd in ('read','check'):
            model = ledger('diagnose' if a.cmd=='read' else 'check')
            result = summary(model)
            if model.get('missing_sources'):
                result.update(missing_sources=model['missing_sources'],
                              warnings=['Source references are missing. Use health and preview repair before writing.'])
            return result
        if a.cmd in ('apply','init'):
            row = read_record() if a.cmd=='apply' else None
            return summary(ledger(a.cmd, expect=a.expect, record=row))
        if a.cmd == 'sync':
            m = ledger('check')
            if m['token'] != a.expect:
                raise ValueError('map or selected target changed; read and reconcile before retrying')
            row = read_record()
            if row['status']=='source' and not a.scope:
                raise ValueError('source sync requires an explicit scope containing the evidence file')
        elif a.cmd == 'trace':
            m = ledger('diagnose')
            if a.feature not in m['features'] and a.feature not in m['anchors']:
                raise ValueError('unknown feature ID; search the product map first')
        else:
            m = None
        changes = read_changes(root_fd,a.input,project) if a.cmd=='apply-changes' else None
        graph = None; meta = {'indexed':False}; warnings = []
        change_set = None
        related = set()
        depth = getattr(a,'depth',None) or 1
        offset = getattr(a,'offset',0)
        if a.comparison_mode:
            import revisions, symbol_bindings
            m=ledger('diagnose')
            bindings=symbol_bindings.load(root_fd,a.bindings) if a.bindings else None
            result,q,related,meta,warnings=revisions.compare(a,root,st,m,bindings,engine,extract,cache_base())
            result['test_plan']=review.test_plan(q,related,{},a.limit)
            document=dict(map=summary(m),graph=meta,result=result,warnings=warnings)
            if a.ground:
                import grounding
                document['grounding']=grounding.boundaries({},document)
            if a.format=='interactive':
                import explorer
                document['explorer']=explorer.model(q)
            return document
        extensions=backend.SUPPORTED
        if a.source_only:
            import atlas_cache
            extensions=atlas_cache.CODE_SUFFIXES
            engine='atlas-source-v1'
            with atlas_cache._approved_selection(root,a.scope,expected_root_stat=st) as (_,fd,_,scopes):
                inputs=atlas_cache._collect(fd,scopes,extensions)
                meta=dict(indexed=False,engine=engine,files=len(inputs),fingerprint=atlas_cache._fingerprint(inputs,engine))
                del inputs
        elif a.scope:
            from atlas_cache import get_index
            if getattr(a, 'diff', None) is not None:
                change_set = git_changes.changes(root, a.diff, a.scope, backend.SUPPORTED)
            graph, info = get_index(root,project,a.scope,cache_base(),engine,set(backend.SUPPORTED),extract,bound=True)
            meta = dict(info,indexed=True,engine=engine,nodes=len(graph['nodes']),edges=len(graph['edges']))
            if getattr(a,'analyzer',None):
                meta['analyzers'] = sorted({n.get('analyzer','graphify') for n in graph['nodes']})
            meta['call_confidence'] = dict(Counter(edge.get('confidence','UNKNOWN')
                                                   for edge in graph['edges'] if edge['relation']=='calls'))
            warnings = list(graph.get('warnings',[]))
            if 'semantic' in graph:
                meta['semantic']=graph['semantic']
            if a.cmd=='benchmark':
                import accuracy
                from test_evidence import read_sidecar
                return accuracy.score(graph,read_sidecar(root_fd,a.truth,1<<20))
            if change_set is not None:
                git_changes.verify_checkout(root, change_set['head'], a.scope, backend.SUPPORTED,
                                            engine=engine, fingerprint=meta['fingerprint'])
        if m is None or (a.scope and a.cmd != 'sync'):
            m = ledger('diagnose')
        bindings = None
        if getattr(a, 'bindings', None) is not None:
            import symbol_bindings
            bindings = symbol_bindings.load(root_fd, a.bindings)
        if m.get('missing_sources'):
            warnings.append('Missing source files for recorded features. See map.missing_sources and health.')
        invalid_bindings = {}
        if a.cmd in ('health','suggest-bindings','editor'):
            bindings, invalid_bindings = review.split_bindings(m, bindings)
            if invalid_bindings:
                warnings.append('Some explicit bindings disagree with the map. Review unmatched_bindings.')
        q = bridge.Query(m,graph,bindings)
        if a.cmd == 'repair':
            snapshot = dict(scopes=list(a.scope),engine_id=engine,extensions=sorted(backend.SUPPORTED),
                            fingerprint=meta['fingerprint'])
            m, result = _repair(a,q,m,ledger,snapshot)
            if result['written']:
                warnings = [w for w in warnings if not w.startswith('Missing source files')]
                warnings.append('Review any separate bindings for the moved files. Only the map was updated.')
        elif a.cmd == 'apply-changes':
            snapshot = dict(scopes=list(a.scope),engine_id=engine,extensions=sorted(backend.SUPPORTED),
                            fingerprint=meta['fingerprint']) if a.scope else None
            m, result = _apply_changes(a,q,changes,m,ledger,snapshot)
            if not result['written']:
                snapshot = None
            if result['needs_scope']:
                warnings.append('Saving needs --scope with the approved source files listed in needs_scope.')
            if result['layout']['status']=='failed':
                warnings.append('The map result stands, but box positions were not saved: '+result['layout']['reason'])
        elif a.cmd == 'sync':
            snapshot = None
            if row['status']=='source':
                if not q.files.get(bridge.source_key(row['source'])):
                    raise ValueError('source file has no indexed nodes in the selected scope; map not changed')
                snapshot = dict(scopes=list(a.scope),engine_id=engine,extensions=sorted(backend.SUPPORTED),fingerprint=meta['fingerprint'])
            m = ledger('apply',expect=a.expect,record=row,snapshot=snapshot)
        if a.cmd in ('sync','repair','apply-changes') and a.writer_approved:
            # Code and Markdown have no joint filesystem transaction. Never present stale code
            # if it changes just after a successful product write, or invite a blind retry.
            if snapshot is not None:
                from atlas_cache import current_fingerprint
                try:
                    fresh = (current_fingerprint(root, a.scope, engine, backend.SUPPORTED,
                                                 expected_root_stat=st) == snapshot['fingerprint'])
                except (OSError,ValueError,RuntimeError):
                    fresh = False
                if not fresh:
                    graph = None; meta = {'indexed':False,'reason':'scope_changed_after_write'}
                    warnings = ['Map write was verified; the checkout or source scope could not be verified afterward. Run trace again; do not repeat the write.']
            q = bridge.Query(m,graph)
        if a.cmd == 'repair':
            if result['written']:
                result['source_verified_after_write'] = meta.get('reason')!='scope_changed_after_write'
        elif a.cmd == 'apply-changes':
            if snapshot is not None:
                result['source_verified_after_write'] = meta.get('reason')!='scope_changed_after_write'
        elif a.cmd == 'editor':
            if not m['initialized']:
                raise ValueError('map not initialized; an authorized writer must run init first')
            result = {}
        elif a.cmd in ('trace','sync'):
            related = {a.feature} if a.cmd=='trace' else set()
            result = q.feature(row['id'] if a.cmd=='sync' else a.feature, a.limit)
            if a.feature in m.get('missing_sources',[]):
                result['evidence']['primary_missing'] = True
            if meta.get('reason')=='scope_changed_after_write':
                result['evidence']['binding']='scope_changed_after_write'
            if a.mermaid:
                result['mermaid'] = bridge.diagram(result)
        elif a.cmd=='impact':
            if change_set is None:
                result = q.impact(impact_file,a.limit,symbol_label=getattr(a,'symbol',None),
                                  symbol_line=getattr(a,'line',None), include_related=True, depth=depth, direction=a.direction, explain=a.explain)
                related = set(result.pop('_related_feature_ids'))
                if not result['in_index']:
                    warnings.append('The starting file is not indexed. Only map references are available. '
                                    'Check the path, selected scope and language support before ruling out impact.')
            else:
                result, related = _diff(q,change_set,depth,a.limit,offset,a.direction,a.explain)
                warnings.append('Committed diff paths use the current graph only. Deleted or renamed files may lack old edges.')
                if result['omitted_file_count']:
                    warnings.append('This page omits changed files. The test plan includes candidates from all pages.')
        elif a.cmd in ('unresolved','suggest-bindings'):
            import precision
            result=precision.diagnostics(q,a.cmd,a.limit,offset,a.feature)
            if invalid_bindings:
                result['unmatched_bindings']=invalid_bindings
        elif a.cmd in ('health','guard'):
            result = {}
            related = set(m['features'])
        elif a.cmd=='design':
            related = {design.feature}
            result = {}
        elif a.cmd=='search':
            result = q.search(a.query,a.limit)
        else:
            result = {'extensions':sorted(backend.SUPPORTED)}
        result_map = cast(dict[str, Any], result)
        document = {'map':summary(m),'graph':meta,'result':result_map,'warnings':warnings}
        if m.get('missing_sources'):
            document['map']['missing_sources'] = m['missing_sources']
        if a.format=='interactive':
            import explorer
            document['explorer']=explorer.model(q)
        if a.cmd=='editor':
            import editor, map_changes
            try:
                nodes = map_changes.read_layout(root_fd,project)
            except (OSError,ValueError) as exc:
                nodes = None
                warnings.append('Saved box positions were ignored: '+str(exc))
            document['editor']=editor.model(q,map_path,nodes)
        if a.cmd=='trace' and a.explain:
            import precision
            ids={nid for _,targets in q._targets.get(a.feature,()) for nid in targets}
            positions=sorted({i for nid in ids for i in q.incident.get(nid,())})
            result['explanations']=[precision.evidence(q,i) for i in positions[:a.limit]]
        selected = {}
        if getattr(a, 'test_results', None) is not None:
            import test_evidence
            report = test_evidence.load(root_fd, a.test_results, fingerprint=meta['fingerprint'],
                                        checkout_id=m['checkout_id'])
            if set(report['features']) - set(m['features']):
                raise ValueError('test report names a feature absent from this map')
            selected = {fid:report['features'].get(fid,[]) for fid in sorted(related) if fid in m['features']}
            counts = {status:sum(row['status']==status for rows in selected.values() for row in rows)
                      for status in ('passed','failed','skipped')}
            other_count = sum(len(rows) for fid,rows in report['features'].items() if fid not in related)
            document['test_evidence'] = {'provenance':'imported_report_unverified',
                                         'scope_fingerprint':report['scope_fingerprint'],
                                         'checkout_id':report['checkout_id'],
                                         'features':selected,'counts':counts,'other_feature_run_count':other_count,
                                         'report_is_partial_or_unverified':True, 'acceptance_proven':False}
            from atlas_cache import current_fingerprint
            if current_fingerprint(root,a.scope,engine,set(backend.SUPPORTED),
                                   expected_root_stat=st)!=meta['fingerprint']:
                raise ValueError('selected source changed while importing a test report')
            if change_set is not None:
                git_changes.verify_checkout(root, change_set['head'], a.scope, backend.SUPPORTED,
                                            engine=engine, fingerprint=meta['fingerprint'])
            warnings.append('Imported test results are unverified claims, not proof that Atlas ran the tests or accepted the feature.')
        elif change_set is not None:
            # Check again after the query; verification cannot make an actively
            # mutating worktree atomic, but must not knowingly return stale code.
            git_changes.verify_checkout(root, change_set['head'], a.scope, backend.SUPPORTED,
                                            engine=engine, fingerprint=meta['fingerprint'])
        if a.coverage:
            import coverage_import
            document['coverage']=coverage_import.load(a,root,root_fd,st,meta,q,related,selected)
            warnings.append('Imported coverage is unverified and covers target files, not feature acceptance.')
            if change_set is not None:
                git_changes.verify_checkout(root,change_set['head'],a.scope,backend.SUPPORTED,
                                            engine=engine,fingerprint=meta['fingerprint'])
        if a.ground or a.cmd=='guard':
            import grounding
            document['grounding']=grounding.boundaries(selected,document)
            if a.cmd=='guard':
                document['result']=grounding.check(a,root_fd,root,st,extensions,document,q,selected,sys.stdin.buffer)
                if ledger('diagnose')['map_digest']!=m['map_digest']:
                    raise ValueError('map changed during guard')
                return document
        if a.cmd=='design':
            return design.execute(root, st, q, meta, selected, document)
        if a.cmd=='health':
            hashes = review.file_hashes(root,a.scope,meta,backend.SUPPORTED,st)
            result, states = review.health(q,hashes,a.scope,selected,invalid_bindings,a.limit,offset)
            document['result'] = result
            if not m['initialized']:
                warnings.append('No initialized feature map was selected. Source indexing alone cannot measure coverage.')
            if a.snapshot or a.baseline:
                now = review.snapshot(m,meta,a.scope,map_path,a.bindings,states,a.test_results is not None)
                if a.snapshot:
                    return now
                result['comparison'] = review.compare(root_fd,a.baseline,now,a.limit)
                if result['comparison']['reports_differ_in_availability']:
                    warnings.append('Only one snapshot has test results. A missing run is not a fix.')
        if a.cmd in ('impact','trace','health') and graph is not None:
            document['result']['test_plan'] = review.test_plan(q, related, selected, a.limit)
            if a.coverage:
                for item in document['result']['test_plan']['recommendations']:
                    item['coverage']=document['coverage']['features'].get(item['feature'])
        return document


def main():
    p=argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
        epilog='Use feature-atlas design --help for optional specification, review, drift and verification stages. cleanup removes orphaned parser stages from the private cache. doctor checks the installation. For a project, select --root and repeat --scope for approved sources. '
               'health diagnoses links, proposes tests and compares snapshots. '
               'repair previews a JSON mapping of missing feature IDs to replacement files on stdin. '
               'editor prints an offline page for arranging and editing the map. apply-changes previews the file it exports. '
               'Writing requires both --writer-approved and --expect.')
    p.add_argument('cmd',choices=('read','check','init','apply','index','trace','impact','search','sync','doctor','cleanup','health','repair','benchmark','unresolved','suggest-bindings','explain','guard','audit','editor','apply-changes'))
    p.add_argument('--version',action='version',version='Feature Atlas '+release.VERSION)
    p.add_argument('--mode',choices=('basic','balanced','strict','deep'),help='Optional audit policy')
    p.add_argument('--suggest',action='store_true',help='Suggest directly verifiable statements from the selected audit packet')
    p.add_argument('--include-lines',action='store_true',help='Include bounded target source lines in a local audit packet')
    p.add_argument('--input',help='audit v1 or editor changes JSON, project-relative file or - for stdin')
    p.add_argument('--ground',action='store_true',help='Mark unknown runtime and evidence boundaries in scoped JSON')
    p.add_argument('--source-only',action='store_true',help='Check only source citations across eligible code extensions without parsing')
    p.add_argument('--claims',help='guard v1 propositions, scoped JSON file or - for stdin')
    p.add_argument('--no-conflicts',action='store_true',help='Skip peer conflicts in exploratory guard')
    p.add_argument('--strict',action='store_true',help='Require pins and exit 2 on unsupported claims')
    p.add_argument('--answers',help='Score paired Y/N/U model answers offline')
    p.add_argument('--truth',help='Explicit JSON array of labelled callers for benchmark')
    p.add_argument('--direction',choices=('both','callers','dependencies'),default='both')
    p.add_argument('--analysis',choices=('structural','semantic','auto'))
    p.add_argument('--semantic-image',help='Trusted local, immutable offline LSP image ID')
    p.add_argument('--semantic',action='store_true',help='Compare two scoped symbol graphs')
    p.add_argument('--working-tree',action='store_true',help='Compare HEAD with selected live files, including untracked sources')
    p.add_argument('--staged',action='store_true',help='Compare HEAD with index blobs')
    p.add_argument('--explain',action='store_true')
    p.add_argument('--coverage',help='Explicit scoped JSON report manifest')
    p.add_argument('--ui-language',choices=('en','ar'),default='en')
    p.add_argument('--depth',type=int,choices=range(1,6),help='impact graph radius, default 1')
    p.add_argument('--offset',type=int,default=0,help='first item in a health or diff page, zero-based')
    p.add_argument('--snapshot',action='store_true',help='health comparison snapshot on stdout')
    p.add_argument('--baseline',help='earlier health snapshot in a selected relative JSON file')
    import analyzers
    p.add_argument('--analyzer',action='append',choices=['auto', *analyzers.PLUGINS],
                   help='use all available analyzers (auto) or repeat for individual languages')
    p.add_argument('--dart-analyzer',action='store_true',help='resolve selected Dart sources with the optional local analyzer')
    p.add_argument('--dart-package',help='current Dart package name for imports into the selected lib/ directory')
    p.add_argument('--root',help='physical checkout root (required except for doctor and cleanup)')
    p.add_argument('--project',help='approved project ID')
    p.add_argument('--map',help='relative Markdown map path')
    p.add_argument('--expect',help='token from a fresh read of the same checkout and map'); p.add_argument('--writer-approved',action='store_true')
    p.add_argument('--scope',action='append',default=[],help='approved source file or directory; repeatable')
    p.add_argument('--feature'); p.add_argument('--file'); p.add_argument('--diff'); p.add_argument('--bindings',help='root-level v1 or v2 symbol binding JSON file')
    p.add_argument('--symbol'); p.add_argument('--line',type=int); p.add_argument('--test-results',help='relative JSON report, imported as unverified claims'); p.add_argument('--format',choices=('json','html','interactive'),default='json')
    p.add_argument('--query'); p.add_argument('--limit',type=int,default=12,help='1–100 displayed results, default 12. Related test runs remain visible.'); p.add_argument('--mermaid',action='store_true')
    if sys.argv[1:2] == ['design']:
        import design_cli
        a = design_cli.parse(sys.argv[2:])
        if a.stage == 'catalog':
            print(json.dumps(design_cli.catalog(), sort_keys=True))
            return
    else:
        a=p.parse_args()
    if a.cmd=='benchmark' and a.answers is not None:
        expected=p.parse_args(['benchmark','--root='+str(a.root),'--answers='+a.answers])
        if not a.root or vars(a)!=vars(expected):
            p.error('use benchmark --root ROOT --answers FILE alone')
    elif a.cmd=='benchmark' and not a.truth and sys.argv[1:]!=['benchmark']:
        p.error('use benchmark alone, or supply --truth, --root and --scope')
    if a.cmd == 'doctor' and sys.argv[1:] != ['doctor']:
        p.error('doctor inspects this installation only. Use health --root ... --scope ... for a project')
    if a.cmd == 'cleanup' and sys.argv[1:] != ['cleanup']:
        p.error('cleanup accepts no project paths or options')
    try:
        document=run(a)
        if a.cmd=='editor':
            import editor
            # The page proposes edits. It never receives a write token.
            print(editor.render(document,a.ui_language))
        elif a.format=='interactive':
            import explorer
            document.get('map',{}).pop('token',None)
            print(explorer.render(document,a.ui_language))
        elif a.format=='html':
            from report_view import render_html
            print(render_html(document))
        else:
            print(json.dumps(document,ensure_ascii=False,sort_keys=True))
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,ImportError,IndexError,AttributeError,subprocess.SubprocessError) as exc:
        p.exit(1,'feature-atlas: '+str(exc)+'\n')
    if a.cmd=='guard' and a.strict and document['result'].get('draft_checked',True) and not document['result']['all_supported']:
        p.exit(2)
    if (a.cmd=='doctor' and not document['ok']) or (a.cmd=='cleanup' and document['failed']):
        p.exit(1)

if __name__=='__main__': main()
