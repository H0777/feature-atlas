"""Portable living Markdown feature map, v1. Python 3.9+. Run from project root."""
import argparse
from contextlib import contextmanager
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import unicodedata

START='<!-- living-feature-map:v1 BEGIN -->'
END='<!-- living-feature-map:v1 END -->'
ID=r'[A-Za-z][A-Za-z0-9_.-]{0,79}'

def need(condition,message):
    if not condition: raise ValueError(message)

def scoped(value):
    need(isinstance(value,str) and value and '\\' not in value and ':' not in value,'expected relative project path')
    need(len(value)<=512 and all(not unicodedata.category(c).startswith('C') and c not in '`<>"' for c in value),'invalid path characters')
    p=Path(value)
    need(not p.anchor and p.parts and all(not c.startswith('.') and c.lower() not in ('uploads','secrets','credentials') and not c.lower().endswith(('.db','.sqlite','.sqlite3','.pem','.key')) for c in p.parts),'invalid or protected path')
    if os.name=='nt':
        # Reject aliases, reserved DOS names and Win32 trailing-dot/space folding.
        # A Windows rooted path can have an anchor even without a drive letter.
        for part in p.parts:
            device=part.split('.',1)[0].rstrip(' ').upper()
            need(not part.endswith((' ','.')) and not any(c in part for c in '*?|')
                 and not re.fullmatch(r'(?:CON|PRN|AUX|NUL|CONIN[$]|CONOUT[$]|(?:COM|LPT)[1-9¹²³])',device),
                 'invalid Windows path component')
    root=Path.cwd()
    if os.name=='nt':
        # Windows TEMP may use a DOS short name for an ancestor (RUNNER~1).
        # Normalize only the trusted working directory, never user-supplied parts.
        root=root.resolve(strict=True)
        current=root
        for part in p.parts:
            current/=part
            try:info=current.lstat()
            except FileNotFoundError:break
            need(not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT,'reparse points are not supported')
    absolute=root/p
    need(absolute.resolve()==absolute,'symlinks are not supported')
    return absolute

def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, 'duplicate JSON field')
        result[key] = value
    return result

def signature(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)

def same_entry(path, expected):
    try:
        current = path.lstat()
    except FileNotFoundError:
        return False
    return signature(current) == signature(expected)

def read_version(path):
    try:
        named = path.lstat()
    except FileNotFoundError:
        return None, None
    need(stat.S_ISREG(named.st_mode) and named.st_nlink == 1 and named.st_size < 16*1024*1024,
         'map must be a bounded regular file with a single link')
    flags = os.O_RDONLY | getattr(os,'O_NOFOLLOW',0) | getattr(os,'O_NONBLOCK',0) | getattr(os,'O_BINARY',0)
    with os.fdopen(os.open(path,flags),'rb') as stream:
        opened = os.fstat(stream.fileno())
        # Windows may report creation time via lstat and metadata change
        # time via fstat in st_ctime_ns. Compare each clock to its own source.
        if os.name == 'nt':
            matches = (signature(named)[:-1] == signature(opened)[:-1]
                       and getattr(named, 'st_birthtime_ns', None) == getattr(opened, 'st_birthtime_ns', None))
        else:
            matches = signature(named) == signature(opened)
        need(matches, 'map changed before reading')
        data = stream.read(named.st_size + 1)
        need(len(data) == named.st_size and signature(opened) == signature(os.fstat(stream.fileno()))
             and same_entry(path,named), 'map changed during read')
    return data, named

def raw(path):
    return read_version(path)[0]

def digest(b):return hashlib.sha256(b).hexdigest() if b is not None else 'missing'

def split(text):
    need(not re.search(r'^(?:<<<<<<< |=======\s*$|>>>>>>> )', text, re.M),'unresolved merge conflict; reconcile first')
    if START not in text and END not in text:return text,None,''
    need(text.count(START)==text.count(END)==1 and text.index(START)<text.index(END),'invalid managed block')
    pre,rest=text.split(START);middle,post=rest.split(END)
    return pre,START+middle+END,post

def baseline(text):
    hits={}
    for block in re.findall(r'^```mermaid[^\S\n]*\n(.*?)^```',text,re.M|re.S):
        for k,v in re.findall(r'^\s*([A-Za-z][\w.-]*)\["([^"\n]+)"\](?:::\:\w+)?\s*;?\s*$',block,re.M):
            hits.setdefault('@'+k,[]).append(v)
    return {k:re.sub(r'<br\s*/?>',' / ',v[0]) for k,v in hits.items() if len(v)==1 and k!='@project'}

def clean_title(s):
    return isinstance(s,str) and 1<=len(s)<=160 and s==s.strip() and all(not unicodedata.category(c).startswith('C') for c in s) and not any(x in s for x in ('<','>','`'))

def validate(row,store,anchors,live=True):
    need(isinstance(row,dict) and set(row) in ({'id','title','links','status'},{'id','title','links','status','source'}),'invalid fields: provide id, title, links, status and optional source')
    k=row['id']; need(isinstance(k,str) and re.fullmatch(ID,k),'invalid feature id');need(clean_title(row['title']),'invalid title')
    ls=row['links'];need(isinstance(ls,list) and ls and all(isinstance(x,str) for x in ls) and len(ls)==len(set(ls)),'expected unique non-empty links')
    for x in ls: need(x!=k and (x in anchors or x in store),'unknown or self target: '+x)
    need(row['status'] in ('planned','source'),'invalid status');need(row['status']!='source' or 'source' in row,'source status requires evidence path')
    if 'source' in row:
        path=scoped(row['source']);need(not live or path.is_file(),'missing evidence file: '+row['source'])
    return dict(row,links=sorted(ls))

def replay(doc,anchors, *, missing=None):
    need(isinstance(doc,dict) and set(doc)=={'schema','project','history'} and type(doc['schema']) is int and doc['schema']==1 and isinstance(doc['history'],list),'unknown map schema')
    store={}; bound={}
    for index,event in enumerate(doc['history'],1):
        need(isinstance(event,dict) and set(event)=={'rev','utc','record','anchors'} and type(event['rev']) is int and event['rev']==index and isinstance(event['utc'],str),'invalid history')
        row=event['record'];snap=event['anchors'];need(isinstance(snap,dict) and isinstance(row,dict) and isinstance(row.get('links'),list),'invalid history record')
        need(set(snap)=={x for x in row['links'] if isinstance(x,str) and x.startswith('@')} and all(isinstance(v,str) for v in snap.values()),'anchor snapshot mismatch')
        normalized=validate(row,store,snap,False);need(normalized==row,'noncanonical link order')
        store[row['id']]=row;bound[row['id']]=snap
    for k,row in store.items():
        # Diagnostics may collect absent source paths. Every other check,
        # including historical records, path protection and anchors, stays strict.
        validate(row,store,anchors,live=missing is None)
        if missing is not None and 'source' in row:
            path=scoped(row['source'])
            try:
                mode=path.stat().st_mode
            except FileNotFoundError:
                missing.append(k)
            else:
                need(stat.S_ISREG(mode),'evidence path is not a regular file')
        need(all(anchors.get(a)==label for a,label in bound[k].items()),'referenced anchor changed for '+k+'; review baseline identity')
    return store

def mermaid_text(text):
    # Mermaid entity encoding for syntax-bearing characters inside quoted labels.
    return ''.join(c if (c.isalnum() or c in ' ._-/·،') else '#'+str(ord(c))+';' for c in text)

def block(doc,store,anchors):
    links=sorted((u,v) for u,row in store.items() for v in row['links']);ids=sorted(set(store)|{v for _,v in links});names={k:'n'+str(i) for i,k in enumerate(ids)}
    lines=[START,'','### Feature links · '+doc['project'],'']
    if ids:
        lines+=['```mermaid','flowchart LR']
        for k in ids:
            title=anchors[k] if k.startswith('@') else store[k]['title'];state='' if k.startswith('@') else ' / '+store[k]['status']
            lines.append(f'  {names[k]}["{mermaid_text(k+" · "+title+state)}"]')
        lines += [f'  {names[u]} --> {names[v]}' for u,v in links]+['```','']
    else:lines+=['No feature changes recorded yet.','']
    lines+=['<details><summary>Feature history · JSON</summary>','','```json',json.dumps(doc,ensure_ascii=False,sort_keys=True,indent=2),'```','','</details>','',END]
    return '\n'.join(lines)

def inspect(b,project, *, missing=None):
    text=b.decode('utf-8') if b is not None else ''; pre,old,post=split(text); anchors=baseline((pre+post).replace('\r\n','\n'));anchors['@project']=project
    doc={'schema':1,'project':project,'history':[]};store={}
    if old is not None:
        old=old.replace('\r\n','\n');hit=re.search(r'\n```json\n(.*?)\n```\n',old,re.S);need(hit,'missing feature history');doc=json.loads(hit[1],object_pairs_hook=unique_fields);need(isinstance(doc,dict) and doc.get('project')==project,'project mismatch');store=replay(doc,anchors,missing=missing);need(old==block(doc,store,anchors),'generated map drift; reconcile instead of overwriting')
    return pre,old,post,anchors,doc,store

@contextmanager
def guard(path):
    lock = path.with_name(path.name+'.living-map.lock')
    fd = os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    owner = os.fstat(fd)
    def verify():
        need(same_entry(lock,owner),'writer lock changed')
    try:
        data = str(os.getpid()).encode('ascii')
        need(os.write(fd,data) == len(data),'incomplete lock')
        os.fsync(fd)
        named = lock.lstat()
        need(os.path.samestat(named, owner) and named.st_nlink == 1, 'writer lock changed')
        owner = named
        verify()
        yield verify
        verify()
    finally:
        # Keep the old inode pinned during comparison. Windows requires a
        # closed handle before unlink and updates the write time at close.
        try:
            owned = same_entry(lock,owner)
        finally:
            os.close(fd)
        if owned:
            try:
                current = lock.lstat()
                if os.path.samestat(current,owner) and current.st_nlink == 1:
                    lock.unlink()
            except FileNotFoundError:
                pass

def publish(path, before, original, data, verify_lock):
    fd, name = tempfile.mkstemp(dir=path.parent,prefix='.living-map-')
    tmp = Path(name)
    staged = os.fstat(fd)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        need(os.path.samestat(tmp.lstat(),staged),'staging file replaced')
        if original is not None:
            os.chmod(tmp,stat.S_IMODE(original.st_mode))
        payload, ready = read_version(tmp)
        need(payload == data and os.path.samestat(ready,staged),'staging readback failed')
        current, version = read_version(path)
        need(current == before and (original is None or signature(version)==signature(original)),
             'map changed during write')
        verify_lock()
        need(same_entry(tmp,ready),'staging file changed')
        if original is not None:
            need(same_entry(path,original),'map changed before publication')
            os.replace(tmp,path)
        elif os.name == 'nt':
            os.rename(tmp,path)  # Windows rename never replaces an existing file.
        else:
            os.link(tmp,path,follow_symlinks=False)
    finally:
        try:
            if os.path.samestat(tmp.lstat(),staged):
                tmp.unlink()
        except FileNotFoundError:
            pass
    need(raw(path)==data,'readback failed')

def run(args):
    need(re.fullmatch(ID,args.project),'invalid project id');path=scoped(args.map);need(path.suffix.lower()=='.md','map must be Markdown');write=args.cmd in ('init','apply');need(not write or args.expect,'read first; --expect required')
    from contextlib import nullcontext
    with guard(path) if write else nullcontext() as verify_lock:
        before,original=read_version(path);v=digest(before);need(not write or args.expect==v,'stale map: read again');pre,old,post,a,doc,store=inspect(before,args.project)
        if args.cmd in ('check','apply'):need(old is not None,'map not initialized')
        change=args.cmd=='init' and old is None
        if args.cmd=='apply':
            payload=sys.stdin.buffer.read(16385);need(len(payload)<=16384,'record too large');row=validate(json.loads(payload.decode('utf-8'),object_pairs_hook=unique_fields),store,a);k=row['id'];change=store.get(k)!=row
            if change:
                event={'rev':len(doc['history'])+1,'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'record':row,'anchors':{x:a[x] for x in row['links'] if x.startswith('@')}};doc['history'].append(event);store=replay(doc,a)
        if change:
            newline='\r\n' if before and b'\r\n' in before else '\n'
            if old is None:
                if before is None:pre='# Feature map · '+args.project
                pre+=newline*2;post=newline
            data=(pre+block(doc,store,a).replace('\n',newline)+post).encode('utf-8');need(len(data)<16*1024*1024,'map size limit');inspect(data,args.project)
            publish(path,before,original,data,verify_lock)
            v=digest(data)
        incoming={}
        for k,row in store.items():
            for x in row['links']:incoming.setdefault(x,[]).append(k)
        return {'project':args.project,'initialized':old is not None or change,'token':v,'revision':len(doc['history']),'features':store,'incoming':incoming,'anchors':a}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('cmd',choices=['read','init','apply','check']);p.add_argument('--map',required=True);p.add_argument('--project',required=True);p.add_argument('--expect');args=p.parse_args()
    try:sys.stdout.buffer.write((json.dumps(run(args),ensure_ascii=False,sort_keys=True)+'\n').encode('utf-8'))
    except (ValueError,OSError,KeyError,TypeError,RecursionError) as e:p.exit(1,'map: '+str(e)+'\n')
