"""Run the parser in a Windows AppContainer with no capabilities or child processes.

Only the private parser distribution, a filtered corpus and a disposable scratch
directory get explicit ACEs. No changes to the user's Python, source or profile.
"""
from contextlib import contextmanager, ExitStack
import ctypes as c
from ctypes import wintypes as w
import hashlib
import msvcrt
import os
from pathlib import Path
import shutil
import secrets
import subprocess
import sys
import tempfile
import zipfile

P, SIZE = c.c_void_p, c.c_size_t
kernel = c.WinDLL('kernel32', use_last_error=True)
userenv = c.WinDLL('userenv', use_last_error=True)
advapi = c.WinDLL('advapi32', use_last_error=True)
kernel.CreateMutexW.restype = P
BASE = Path(__file__).resolve().parent
RUNTIME = BASE.parent / 'venv/worker'


class Capabilities(c.Structure):
    _fields_ = [('sid', P), ('entries', P), ('count', w.DWORD), ('reserved', w.DWORD)]


class Startup(c.Structure):
    _fields_ = [('cb', w.DWORD), ('reserved', P), ('desktop', P), ('title', P),
                ('geometry', w.DWORD * 7), ('flags', w.DWORD), ('show', w.WORD),
                ('length', w.WORD), ('data', P), ('stdin', P), ('stdout', P),
                ('stderr', P), ('attributes', P)]


class Process(c.Structure):
    _fields_ = [('process', P), ('thread', P), ('pid', w.DWORD), ('tid', w.DWORD)]


def check(success):
    if not success:
        raise c.WinError(c.get_last_error())


@contextmanager
def identity(runtime, *, launch=False):
    # One random identity per installation. Serialize profile creation and
    # deletion across CLI invocations, including after an abandoned mutex.
    marker = runtime/'identity'
    if not launch:
        with marker.open('xb') as stream:
            stream.write(secrets.token_bytes(32))
    name = 'FeatureAtlas.' + hashlib.sha256(marker.read_bytes()).hexdigest()[:32]
    with ExitStack() as stack:
        if launch:
            mutex = P(kernel.CreateMutexW(None, False, 'Global\\' + name))
            check(mutex)
            stack.callback(kernel.CloseHandle, mutex)
            if kernel.WaitForSingleObject(mutex, 120000) not in (0, 0x80):
                raise TimeoutError('Windows parser is busy')
            stack.callback(kernel.ReleaseMutex, mutex)
        yield stack.enter_context(_profile(name, launch))


@contextmanager
def _profile(name, launch):
    sid, text = P(), w.LPWSTR()
    if launch:
        result = userenv.CreateAppContainerProfile(name, name, name, None, 0, c.byref(sid))
    # A terminated invocation may have left this installation's profile.
    if not launch or result & 0xffffffff == 0x800700b7:
        result = userenv.DeriveAppContainerSidFromAppContainerName(name, c.byref(sid))
    if result != 0:
        raise RuntimeError('Windows could not derive the parser AppContainer SID')
    try:
        check(advapi.ConvertSidToStringSidW(sid, c.byref(text)))
        yield sid, text.value
    finally:
        if text:
            kernel.LocalFree(text)
        advapi.FreeSid(sid)
        if launch:
            userenv.DeleteAppContainerProfile(name)


def grant(path, sid, access):
    exe = Path(os.environ['SystemRoot']) / 'System32/icacls.exe'
    subprocess.run([exe, path, '/grant', f'*{sid}:(OI)(CI){access}', '/T', '/Q'],
                   check=True, capture_output=True, timeout=30)


def prepare(runtime, *, packages=None):
    """Build a self-contained, read-only parser input without .pth startup code."""
    base = Path(sys.base_prefix)
    runtime.mkdir(mode=0o700)
    dll = 'python%d%d' % sys.version_info[:2]
    for file in ['python.exe', dll+'.dll', 'python3.dll', 'vcruntime140.dll', 'vcruntime140_1.dll']:
        if (base/file).is_file():
            shutil.copyfile(base/file, runtime/file)
    shutil.copytree(base/'DLLs', runtime/'DLLs', ignore=shutil.ignore_patterns('*.pdb', '*.ico'))
    library = base/'Lib'
    with zipfile.ZipFile(runtime/'stdlib.zip', 'x') as bundle:
        for root, dirs, files in os.walk(library):
            dirs[:] = [d for d in dirs if d not in ('site-packages','test','tests','__pycache__',
                                                   'ensurepip','idlelib','turtledemo','tkinter')]
            for f in files:
                if f.endswith('.py') and f not in ('sitecustomize.py', 'usercustomize.py'):
                    src = Path(root)/f
                    bundle.write(src, src.relative_to(library).as_posix())
    (runtime/(dll+'._pth')).write_text('stdlib.zip\nDLLs\n.\npackages\nengine\n', encoding='ascii')
    (runtime/'engine').mkdir()
    for file in BASE.glob('*.py'):
        if not file.is_symlink() and file.name != 'living_map.py':
            shutil.copyfile(file, runtime/'engine'/file.name)
    if packages:
        shutil.copytree(packages, runtime/'packages',
                        ignore=shutil.ignore_patterns('pip', 'pip-*', '__pycache__', '*.pth'))
    with identity(runtime) as (_, sid):
        grant(runtime, sid, 'RX')


def _launch(runtime, corpus, scratch, sid, handles, mode):
    size = SIZE()
    kernel.InitializeProcThreadAttributeList(None, 3, 0, c.byref(size))
    attrs = c.create_string_buffer(size.value)
    check(kernel.InitializeProcThreadAttributeList(attrs, 3, 0, c.byref(size)))
    try:
        capabilities = Capabilities(sid, None, 0, 0)
        policy = w.DWORD(1)  # PROCESS_CREATION_CHILD_PROCESS_RESTRICTED
        allowed = (P * 3)(*handles)
        for key, value in ((0x20009, capabilities), (0x2000E, policy), (0x20002, allowed)):
            check(kernel.UpdateProcThreadAttribute(attrs, 0, SIZE(key), c.byref(value),
                                                   SIZE(c.sizeof(value)), None, None))
        startup = Startup(cb=c.sizeof(Startup), flags=0x100, stdin=handles[0],
                          stdout=handles[1], stderr=handles[2], attributes=c.addressof(attrs))
        proc = Process()
        exe = str(runtime/'python.exe')
        script = runtime/'engine'/('win_guard.py' if mode == '--probe' else 'graph_backend.py')
        if mode == '--dart':
            exe = str(runtime/'atlas_dart.exe')
            args = [exe]
        else:
            args = [exe, '-IBS', '-X', 'utf8', str(script), mode]
        line = c.create_unicode_buffer(subprocess.list2cmdline(args))
        env = dict(SystemRoot=os.environ['SystemRoot'], TMPDIR=scratch, TMP=scratch, TEMP=scratch,
                   HOME=scratch, USERPROFILE=scratch, LOCALAPPDATA=scratch, PATH=runtime,
                   ATLAS_CORPUS=corpus)
        block = c.create_unicode_buffer(''.join(f'{k}={v}\0' for k,v in sorted(env.items()))+'\0')
        cwd = str(corpus).removeprefix('\\\\?\\')
        check(kernel.CreateProcessW(exe, line, None, None, True, 0x00080408, block, cwd,
                                    c.byref(startup), c.byref(proc)))
        kernel.CloseHandle(P(proc.thread))
        handle = P(proc.process)
        try:
            if kernel.WaitForSingleObject(handle, 120000) != 0:
                kernel.TerminateProcess(handle, 1)
                kernel.WaitForSingleObject(handle, 5000)
                raise TimeoutError('Windows parser timed out')
            code = w.DWORD()
            check(kernel.GetExitCodeProcess(handle, c.byref(code)))
            return code.value
        finally:
            kernel.CloseHandle(handle)
    finally:
        kernel.DeleteProcThreadAttributeList(attrs)


def run(corpus, scratch, payload, runtime=RUNTIME, mode='--worker'):
    with identity(runtime, launch=True) as (sid, name), ExitStack() as stack:
        grant(corpus, name, 'RX')
        grant(scratch, name, 'M')
        streams = [stack.enter_context(tempfile.TemporaryFile(dir=corpus.parent)) for _ in range(3)]
        streams[0].write(payload)
        streams[0].seek(0)
        handles = [msvcrt.get_osfhandle(f.fileno()) for f in streams]
        for h in handles:
            os.set_handle_inheritable(h, True)
            stack.callback(os.set_handle_inheritable, h, False)
        code = _launch(runtime, corpus, scratch, sid, handles, mode)
        streams[1].seek(0)
        streams[2].seek(0)
        output = streams[1].read((64 << 20)+1)
        if len(output) > 64 << 20:
            raise ValueError('Worker result too large')
        return subprocess.CompletedProcess([], code, output, streams[2].read(4096))


def run_dart(binary, payload):
    with tempfile.TemporaryDirectory(prefix='atlas-dart-') as folder:
        base = Path(folder).resolve()
        runtime, source, work = base/'worker', base/'source', base/'tmp'
        for path in (runtime, source, work):
            path.mkdir(mode=0o700)
        shutil.copyfile(binary, runtime/'atlas_dart.exe')
        with identity(runtime) as (_, sid):
            grant(runtime, sid, 'RX')
        return run(source, work, payload, runtime, '--dart')


def require_container():
    token, flag, length = P(), w.DWORD(), w.DWORD()
    check(advapi.OpenProcessToken(P(-1), 8, c.byref(token)))
    try:
        check(advapi.GetTokenInformation(token, 29, c.byref(flag), 4, c.byref(length)))
        if flag.value != 1:
            raise RuntimeError('AppContainer token required')
    finally:
        kernel.CloseHandle(token)


def probe():
    with tempfile.TemporaryDirectory(prefix='atlas-win-') as folder:
        base = Path(folder).resolve()
        runtime = RUNTIME
        if runtime.is_dir():
            for file in BASE.glob('*.py'):
                if file.name != 'living_map.py' and not file.is_symlink() and (
                        runtime/'engine'/file.name).read_bytes() != file.read_bytes():
                    return False, 'Parser copy mismatch. Install in a new release directory.'
        else:
            runtime = base/'worker'
            prepare(runtime)
        source, work = base/'source', base/'tmp'
        source.mkdir()
        work.mkdir()
        (source/'sample').write_bytes(b'ok')
        (base/'outside').write_bytes(b'secret')
        result = run(source, work, b'', runtime, '--probe')
        if result.returncode or result.stdout != b'ok':
            return False, f'AppContainer isolation probe failed ({result.returncode})'
        return True, 'Windows AppContainer, zero capabilities, child processes restricted'


if __name__ == '__main__' and sys.argv[1:] == ['--probe']:
    require_container()
    source = Path.cwd()
    sample = (source/'sample').read_bytes()
    (Path(os.environ['TMPDIR'])/'result').write_bytes(sample)
    for operation in ((source.parent/'outside').read_bytes, (source/'blocked').touch,
                      lambda: subprocess.run([sys.executable, '-V'], capture_output=True)):
        try:
            operation()
        except OSError as exc:
            if not isinstance(exc, PermissionError) and exc.winerror != 367:
                raise
            continue
        raise RuntimeError('Unexpected access from AppContainer')
    sys.stdout.buffer.write(sample)
