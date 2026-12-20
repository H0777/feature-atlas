"""Two independent evidence layers joined by exact relative source path only."""
from collections import defaultdict, deque
from pathlib import PurePosixPath
import re
import unicodedata


def source_key(value):
    """Local POSIX join key. Preserve the ledger's verbatim path in its history."""
    if not isinstance(value,str) or not value.strip() or len(value)>512 or any(
        ch in '\\:`<>"' or unicodedata.category(ch).startswith('C') for ch in value
    ):
        raise ValueError('expected a nonempty relative source file path')
    path=PurePosixPath(value)
    if path.is_absolute() or not path.parts or any(
        p.startswith('.') or p.lower() in ('secrets','uploads','credentials') or
        p.lower().endswith(('.db','.sqlite','.sqlite3','.pem','.key')) for p in path.parts
    ):
        raise ValueError('invalid or protected source file path')
    return path.as_posix()


def search_key(text):
    if not isinstance(text,str) or not 1<=len(text.strip())<=160:
        raise ValueError('search requires 1..160 characters')
    return text.strip().casefold()


def symbol(node):
    return {k:node[k] for k in ('id','label','file','line','kind') if k in node}


class Query:
    def __init__(self, ledger, graph=None, bindings=None):
        stamp=ledger.get('checkout_id')
        if not isinstance(stamp,str) or not re.fullmatch(r'[0-9a-f]{64}',stamp):
            raise ValueError('unidentified ledger checkout; read the selected map again')
        self.indexed=graph is not None
        if self.indexed:
            if not isinstance(graph,dict) or graph.get('checkout_id')!=stamp:
                raise ValueError('graph and ledger checkout identities differ; reindex the selected checkout')
        else:
            graph={'nodes':[],'edges':[]}
        self.map=ledger
        self.records=ledger['features']
        self.sources={k:source_key(r['source']) for k,r in self.records.items() if 'source' in r}
        self.bindings=bindings or {}
        self.nodes={}; self.files=defaultdict(list); self.incident=defaultdict(list)
        for n in graph['nodes']:
            nid=n['id']
            if nid in self.nodes: raise ValueError('ambiguous upstream node ID')
            self.nodes[nid]=symbol(n); self.files[n['file']].append(nid)
        self.edges=[]
        for e in graph['edges']:
            a,b=e['source'],e['target']
            if a not in self.nodes or b not in self.nodes: raise ValueError('unresolved graph endpoint')
            i=len(self.edges); self.edges.append((a,b,e['relation'],e.get('confidence','UNKNOWN')))
            self.incident[a].append(i)
            if b!=a: self.incident[b].append(i)
        for ids in self.files.values(): ids.sort()

        self._label_index = defaultdict(list)
        for nid, n in self.nodes.items():
            self._label_index[n['file'], n['label'], n.get('kind')].append(nid)
        self._targets = defaultdict(list)
        self._files_to_features = defaultdict(set)
        self._symbols_to_features = defaultdict(set)
        self._file_only = defaultdict(set)
        self._warnings = defaultdict(list)
        self._collect_targets()
        import precision
        precision.initialize(self,graph)

        # Parallel edges between a pair of files need only one witness for
        # reachability. Prefer a call over an import when both are available.
        self._file_edges = defaultdict(dict)
        for i, (a, b, rel, _) in enumerate(self.edges):
            left, right = self.nodes[a]['file'], self.nodes[b]['file']
            if left == right:
                continue
            if right not in self._file_edges[left] or rel == 'calls':
                self._file_edges[left][right] = self._file_edges[right][left] = i

    def _collect_targets(self):
        """Resolve explicit targets once per query, including multi-file diffs."""
        for fid in self.bindings:
            if fid not in self.sources or self.records[fid]['status'] != 'source':
                raise ValueError('symbol binding feature requires a source product record')
        for fid, path in self.sources.items():
            if self.records[fid]['status'] != 'source':
                continue
            primary = {'feature': fid, 'file': path}
            given = self.bindings.get(fid, [primary])
            multiple = isinstance(given, list)
            specs = given if multiple else [given]
            targets = []
            for spec in specs:
                if (not isinstance(spec, dict) or spec.get('feature') != fid
                        or not (set(spec) == {'feature','file','label','kind','line'}
                                or multiple and set(spec) == {'feature','file'})):
                    raise ValueError('symbol binding feature or file disagrees with the product record')
                file = source_key(spec['file'])
                if not multiple and path != file:
                    raise ValueError('symbol binding feature or file disagrees with the product record')
                targets.append({**spec, 'file': file})
            # The map's primary source remains a file-level reference unless
            # the owner has narrowed that same file to specific symbols.
            if not any(spec['file'] == path for spec in targets):
                targets.insert(0, primary)
            for spec in sorted(targets, key=lambda item: item['file'] != path):
                file = spec['file']
                diagnostic, ids = self.resolve_target(spec)
                self._targets[fid].append((diagnostic, ids))
                self._files_to_features[file].add(fid)
                if 'label' not in spec:
                    self._file_only[file].add(fid)
                elif ids:
                    self._symbols_to_features[ids[0]].add(fid)
                if self.indexed and not ids:
                    self._warnings[file].append(diagnostic)

    def resolve_target(self, spec):
        def outcome(status, ids=(), **details):
            return {**spec, 'status': status, **details}, ids

        if not self.indexed:
            return outcome('graph_not_requested')
        file = spec['file']
        if 'label' not in spec:
            ids = self.files.get(file, ())
            return outcome('recorded_file' if ids else 'no_symbols_in_scope', ids)
        candidates = self._label_index.get((file, spec['label'], spec['kind']), ())
        exact = [nid for nid in candidates if self.nodes[nid].get('line') == spec['line']]
        if len(exact) == 1:
            return outcome('recorded_symbol', exact)
        if len(candidates) > 1:
            return outcome('ambiguous_symbol')
        if candidates:
            line = self.nodes[candidates[0]].get('line')
            if isinstance(line, int) and line > 0:
                # A matching label and kind are a repair suggestion only.
                return outcome('line_changed', suggested_line=line)
        return outcome('symbol_not_found_in_scope')

    def binding_diagnostics(self, fid):
        """Describe every primary and secondary source target without guessing."""
        return [dict(row) for row, _ in self._targets.get(fid, ())]

    def _relations(self, ids, limit):
        positions=sorted({i for nid in ids for i in self.incident[nid]})
        results=[]
        for i in positions[:limit]:
            a,b,rel,confidence=self.edges[i]
            results.append({'source':self.nodes[a],'target':self.nodes[b],'relation':rel,'confidence':confidence})
        return results,len(positions)

    def feature(self, fid, limit=12):
        if not 1<=limit<=100: raise ValueError('limit must be 1..100')
        row=self.records.get(fid)
        if row is None and fid in self.map['anchors']: row={'id':fid,'title':self.map['anchors'][fid],'status':'baseline','links':[]}
        if row is None: raise ValueError('unknown feature ID; search the product map first')
        incoming=sorted(self.map['incoming'].get(fid,())); product={**row,'links':row['links'][:limit],'link_count':len(row['links']),'incoming':incoming[:limit],'incoming_count':len(incoming)}
        path = self.sources.get(fid)
        targets = self._targets.get(fid, ())
        ids = list(dict.fromkeys(nid for _, matched in targets for nid in matched))
        warnings = [row for row, matched in targets if self.indexed and not matched]
        if not path:
            state = 'no_recorded_file'
        elif row['status'] == 'planned':
            state = 'planned_reference_only'
        elif not self.indexed:
            state = 'graph_not_requested'
        elif len(targets) > 1:
            state = ('multiple_targets' if not warnings else
                     'partial_targets' if ids else 'no_symbols_in_scope')
        elif 'label' in targets[0][0]:
            state = 'recorded_symbol' if ids else 'symbol_not_found_in_scope'
        else:
            state = 'recorded_file' if ids else 'no_symbols_in_scope'
        rel, n = self._relations(ids, limit)
        evidence = {'binding': state, 'file': path, 'symbol_count': len(ids),
                    'symbols': [self.nodes[i] for i in ids[:limit]]}
        if fid in self.bindings:
            evidence['targets'] = self.binding_diagnostics(fid)[:limit]
            evidence['target_count'] = len(targets)
            if len(targets) == 1 and 'label' in targets[0][0]:
                evidence['requested_symbol'] = {key: targets[0][0][key] for key in ('label','kind','line')}
        return {'product': product, 'evidence': evidence, 'code_relations': rel,
                'code_relation_count': n, 'acceptance_proven': False,
                'binding_warnings': warnings[:limit], 'binding_warning_count': len(warnings)}

    def _walk(self, start, depth, symbols):
        """Breadth-first, bidirectional structural proximity. Never cross a
        file container to connect unrelated symbols in exact-symbol mode.
        Each selected vertex is visited at most once, even in cycles.
        """
        def neighbors(key):
            if not symbols:
                yield from self._file_edges.get(key, {}).items()
            elif self.nodes[key].get('kind') != 'file':
                for i in self.incident.get(key, ()):
                    a, b, _, _ = self.edges[i]
                    yield (b if a == key else a), i

        distance = {start: 0}
        parent = {}
        queue = deque([start])
        while queue:
            key = queue.popleft()
            if distance[key] >= depth:
                continue
            for other, i in neighbors(key):
                if other not in distance:
                    distance[other] = distance[key] + 1
                    parent[other] = (key, i)
                    queue.append(other)
        return distance, parent

    def _witness(self, fid, key, parents, symbols):
        """Return one shortest structural path, preserving original edge orientation."""
        steps, relations, directions, confidence = [key], [], [], []
        while key in parents:
            previous, i = parents[key]
            a, _, rel, certainty = self.edges[i]
            source = a if symbols else self.nodes[a]['file']
            directions.append('outgoing' if source == previous else 'incoming')
            relations.append(rel)
            confidence.append(certainty)
            steps.append(previous)
            key = previous
        steps.reverse()
        result = {'feature': fid, 'hops': len(relations),
                  'files': [self.nodes[k]['file'] for k in steps] if symbols else steps,
                  'relations': relations[::-1], 'directions': directions[::-1],
                  'confidence': confidence[::-1]}
        if symbols:
            result['symbols'] = [self.nodes[k] for k in steps]
        return result

    def impact(self, path, limit=12, *, symbol_label=None, symbol_line=None, include_related=False, depth=1, direction='both', explain=False):
        if not 1 <= limit <= 100:
            raise ValueError('limit must be 1..100')
        if type(depth) is not int or not 1 <= depth <= 5:
            raise ValueError('depth must be 1..5')
        path = source_key(path)
        symbols = symbol_label is not None
        if symbols:
            if not self.indexed or not isinstance(symbol_label, str) or not symbol_label:
                raise ValueError('symbol impact requires an indexed exact symbol')
            named = [nid for nid in self.files.get(path, ())
                     if self.nodes[nid]['label'] == symbol_label and self.nodes[nid].get('kind') != 'file']
            ids = [nid for nid in named if symbol_line is None or self.nodes[nid].get('line') == symbol_line]
            if len(ids) != 1:
                if len(named) == 1 and type(self.nodes[named[0]].get('line')) is int:
                    candidate = self.nodes[named[0]]['line']
                    raise ValueError(f'symbol line differs. Review the current candidate at line {candidate}')
                raise ValueError('symbol impact requires one exact, unambiguous symbol')
        else:
            if symbol_line is not None:
                raise ValueError('symbol line requires a symbol label')
            ids = self.files.get(path, ())

        start = ids[0] if symbols else path
        if direction not in ('both','callers','dependencies'):
            raise ValueError('unknown impact direction')
        if explain or direction!='both':
            import precision
            distance, parents, quality, predecessors = precision.walk(self,start,depth,symbols,direction)
        else:
            distance, parents = self._walk(start, depth, symbols)
            quality = {}
        by_target = self._symbols_to_features if symbols else self._files_to_features
        nearest = {}
        for key in distance:
            for fid in by_target.get(key, ()):
                old = nearest.setdefault(fid,key)
                if explain and distance[key]==distance[old] and quality[key]>quality[old]:
                    nearest[fid]=key
        ordered = sorted(nearest, key=lambda fid: (distance[nearest[fid]], -quality.get(nearest[fid],0), fid))
        direct = [fid for fid in ordered if distance[nearest[fid]] == 0]
        one = [fid for fid in ordered if distance[nearest[fid]] == 1]
        multi = [fid for fid in ordered if distance[nearest[fid]] >= 2]
        incoming = sorted({f for k in nearest for f in self.map['incoming'].get(k, ())} - nearest.keys())
        planned = sorted(fid for fid, p in self.sources.items() if p == path and self.records[fid]['status'] == 'planned')
        files = {self.nodes[k]['file'] for k in distance} if symbols else set(distance)
        warnings = [row for file in sorted(files) for row in self._warnings.get(file, ())]
        stale = sorted({row['feature'] for row in warnings if 'label' in row})
        rel, n = self._relations(ids, limit)
        counts = {'direct': len(direct), 'planned_file_references': len(planned),
                  'one_hop': len(one), 'multi_hop': len(multi), 'product_incoming': len(incoming),
                  'stale_binding': len(stale), 'binding_warnings': len(warnings), 'impact_paths': len(ordered)}
        result = {
            'file': path, 'in_index': bool(ids), 'depth': depth, 'direct_features': direct[:limit],
            'planned_file_references': planned[:limit], 'one_hop_features': one[:limit],
            'multi_hop_features': multi[:limit], 'product_dependents': incoming[:limit],
            'impact_paths': [self._witness(fid, nearest[fid], parents, symbols) for fid in ordered[:limit]],
            'binding_warnings': warnings[:limit], 'stale_binding_features': stale[:limit],
            'counts': counts, 'code_relations': rel, 'code_relation_count': n, 'acceptance_proven': False,
        }
        if explain or direction!='both':
            result['direction'] = direction
        if explain:
            for witness in result['impact_paths']:
                precision.explain_path(self,witness,nearest[witness['feature']],parents,predecessors)
        related = set(nearest).union(planned, incoming, stale)
        if symbols:
            # A known binding one hop away does not establish which symbol
            # implements the same feature in the file being inspected.
            unbound_file = sorted(self._file_only.get(path, set()) - set(direct))
            neighbors = {fid for file in files - {path} for fid in self._file_only.get(file, ())}
            unbound_neighbor = sorted(neighbors.difference(direct, one, unbound_file))
            result['symbol'] = self.nodes[ids[0]]
            result['unbound_file_features'] = unbound_file[:limit]
            result['unbound_neighbor_features'] = unbound_neighbor[:limit]
            counts.update(unbound_file=len(unbound_file), unbound_neighbor=len(unbound_neighbor))
            related.update(unbound_file, unbound_neighbor)
        if include_related:
            # Keep failures for every candidate, including unresolved symbols
            # and records hidden by the requested display limit.
            result['_related_feature_ids'] = sorted(related)
        return result

    def search(self, text, limit=12):
        needle=search_key(text)
        if not 1<=limit<=100: raise ValueError('limit must be 1..100')
        features=[{k:r[k] for k in ('id','title','status')} for _,r in sorted(self.records.items()) if any(needle in str(v).casefold() for v in (r['title'],r['id']))]
        code=[self.nodes[k] for k in sorted(self.nodes) if any(needle in str(v).casefold() for v in (self.nodes[k]['label'],self.nodes[k]['file']))]
        anchors=[{'id':i,'title':t,'status':'baseline'} for i,t in sorted(self.map['anchors'].items()) if needle in i.casefold() or needle in t.casefold()]
        return {'product':features[:limit],'anchors':anchors[:limit],'code':code[:limit],'matches':{'product':len(features),'anchors':len(anchors),'code':len(code)}}


def diagram(trace):
    from living_map import mermaid_text
    lines=['flowchart LR']; names={}
    def node(key,label):
        if key not in names:
            names[key]='n'+str(len(names)); lines.append(f'  {names[key]}["{mermaid_text(str(label)[:200])}"]')
        return names[key]
    def edge(a,b,kind,dotted=False):
        # relation labels are data, never Mermaid directives
        lines.append('  '+a+(' -.->|' if dotted else ' -->|')+mermaid_text(kind[:90])+'| '+b)
    p=trace['product']; prod=node(('product',p['id']),p['title']+' / '+p['status'])
    for peer in p['links']: edge(prod,node(('product',peer),peer),'product link')
    for peer in p['incoming']: edge(node(('product',peer),peer),prod,'product link')
    f=trace['evidence']['file']
    if f:
        evidence = trace['evidence']
        paths = dict.fromkeys([f] + [t['file'] for t in evidence.get('targets', [])]
                              + [s['file'] for s in evidence['symbols']])
        for path in paths:
            label = ('planned reference' if p['status'] == 'planned' else
                     'recorded file' if path == f else 'binding file')
            edge(prod, node(('file', path), path), label, True)
        for s in evidence['symbols']:
            edge(node(('file', s['file']), s['file']), node(('code', s['id']), s['label']), 'indexed symbol', True)
    for e in trace['code_relations']:
        a,b=e['source'],e['target']; edge(node(('code',a['id']),a['label']),node(('code',b['id']),b['label']),e['relation']+' / '+str(e['confidence']))
    return '\n'.join(lines)
