"""Linux sandbox for a fresh, single-threaded, no-site parser process.

Landlock controls file contents and directory traversal via open. Like other
Landlock users we cannot hide path existence from stat. Only trusted code runs
before lockdown and the launcher passes no inherited descriptors beyond stdio.
"""
from __future__ import annotations

import ctypes as C
import errno
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile


# Native 64-bit x86 and arm64 share these syscall numbers and Landlock layout.
_CREATE_RULESET, _ADD_RULE, _RESTRICT_SELF = 444, 445, 446
_PR_SET_NO_NEW_PRIVS = 38
_READ_FILE, _READ_DIR = 1 << 2, 1 << 3
_WRITE_FILE, _TRUNCATE = 1 << 1, 1 << 14
_REMOVE_DIR, _REMOVE_FILE = 1 << 4, 1 << 5
_MAKE_DIR, _MAKE_REG = 1 << 7, 1 << 8
_READ = _READ_FILE | _READ_DIR
_WORK = _READ | _WRITE_FILE | _TRUNCATE | _REMOVE_DIR | _REMOVE_FILE | _MAKE_DIR | _MAKE_REG


class _PathRule(C.Structure):
    _fields_ = [("allowed_access", C.c_uint64), ("parent_fd", C.c_int32)]


def _landlock(work: Path, root: Path) -> None:
    libc = C.CDLL(None, use_errno=True)
    call = libc.syscall
    call.restype = C.c_long
    abi = call(_CREATE_RULESET, None, 0, 1)  # LANDLOCK_CREATE_RULESET_VERSION
    if abi < 3:
        raise RuntimeError("Landlock ABI 3 or later must be enabled")
    # ABI 3 includes TRUNCATE. Also mediate device ioctls when available.
    handled = C.c_uint64((1 << (16 if abi >= 5 else 15)) - 1)
    rules = call(_CREATE_RULESET, C.byref(handled), C.sizeof(handled), 0)
    if rules < 0:
        raise RuntimeError("Landlock ruleset creation failed")

    def grant(path, access):
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        try:
            rule = _PathRule(access, fd)
            if call(_ADD_RULE, rules, 1, C.byref(rule), 0):
                raise RuntimeError("Landlock path rule rejected")
        finally:
            os.close(fd)

    try:
        grant(root, _READ)
        grant(work, _WORK)
        grant(os.devnull, _READ_FILE | _WRITE_FILE | _TRUNCATE)
        # Limit runtime reads to the interpreter and the parser packages.
        for directory in {sysconfig.get_path(key) for key in
                          ("stdlib", "platstdlib", "purelib", "platlib")}:
            if Path(directory).is_dir():
                grant(directory, _READ)
        if libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) or call(_RESTRICT_SELF, rules, 0):
            raise RuntimeError("Landlock could not be enforced")
    finally:
        os.close(rules)


# Default deny, including socket creation, process creation and execution,
# io_uring and file metadata changes that Landlock does not mediate.
_ALLOWED = """
    read write readv writev pread64 pwrite64 lseek close fcntl dup dup2 dup3
    open openat newfstatat fstat stat lstat statx getdents64 readlink readlinkat
    access faccessat faccessat2 getcwd mkdir mkdirat unlink unlinkat rmdir
    rename renameat renameat2 ftruncate fsync fdatasync
    mmap mprotect munmap mremap madvise brk futex sched_yield sched_getaffinity
    clock_gettime clock_getres clock_nanosleep nanosleep gettimeofday time
    rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack getrandom uname
    getpid getppid gettid getuid geteuid getgid getegid getrusage exit exit_group
""".split()


def _seccomp(lib) -> None:
    lib.seccomp_init.argtypes = (C.c_uint32,)
    lib.seccomp_init.restype = C.c_void_p
    lib.seccomp_release.argtypes = (C.c_void_p,)
    lib.seccomp_release.restype = None
    lib.seccomp_load.argtypes = (C.c_void_p,)
    lib.seccomp_syscall_resolve_name.argtypes = (C.c_char_p,)
    add = lib.seccomp_rule_add_array
    add.argtypes = (C.c_void_p, C.c_uint32, C.c_int, C.c_uint, C.c_void_p)
    ctx = lib.seccomp_init(0x00050000 | errno.EPERM)  # SCMP_ACT_ERRNO
    if not ctx:
        raise RuntimeError("seccomp initialization failed")
    try:
        for name in _ALLOWED:
            number = lib.seccomp_syscall_resolve_name(name.encode("ascii"))
            # Some legacy x86 calls have no arm64 equivalent. Unrecognized
            # numbers are always denied by the default filter.
            if number >= 0 and add(ctx, 0x7fff0000, number, 0, None):  # SCMP_ACT_ALLOW
                raise RuntimeError("seccomp rule rejected")
        if lib.seccomp_load(ctx):
            raise RuntimeError("seccomp could not be enforced")
    finally:
        lib.seccomp_release(ctx)


def confine(work: Path, root: Path) -> None:
    """Apply both layers, or raise before any source is parsed."""
    if (sys.platform != "linux" or os.uname().machine not in ("x86_64", "aarch64")
            or C.sizeof(C.c_void_p) != 8):
        raise RuntimeError("Linux x86_64 or arm64 required")
    # Load native runtime dependencies before removing access to system
    # libraries. Graphify imports http.client and every parser links pthread.
    __import__("ssl")
    C.CDLL("libpthread.so.0")
    lib = C.CDLL("libseccomp.so.2")
    _landlock(work, root)
    _seccomp(lib)


def probe() -> tuple[bool, str]:
    """Check the actual policy in a disposable child, never in the caller."""
    if sys.platform != "linux":
        return False, "Linux x86_64 or arm64 required"
    try:
        with tempfile.TemporaryDirectory(prefix="atlas-guard-") as base:
            sample = Path(base) / "source"
            sample.mkdir()
            (Path(base) / "tmp").mkdir()
            (sample / "sample").write_bytes(b"ok")
            (Path(base) / "outside").write_bytes(b"")
            result = subprocess.run(
                [sys.executable, "-IBS", str(Path(__file__).resolve()), "--probe"],
                cwd=base, env={"HOME": base, "TMPDIR": base, "PATH": ""},
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=10, umask=0o077,
            )
    except (OSError, subprocess.TimeoutExpired):
        return False, "Linux sandbox probe failed to start or timed out"
    if result.returncode:
        return False, ("Linux sandbox unavailable. Require x86_64 or arm64, "
                       "enabled Landlock ABI >= 3 and libseccomp.so.2")
    return True, "Linux Landlock and seccomp active in the probe worker"


if __name__ == "__main__" and sys.argv[1:] == ["--probe"]:
    import socket

    base = Path.cwd()
    root, work = base / "source", base / "tmp"
    confine(work, root)
    (work / "result").write_bytes((root / "sample").read_bytes())
    for operation in ((base / "outside").read_bytes, (root / "forbidden").touch, socket.socket):
        try:
            operation()
        except PermissionError:
            continue
        sys.exit(1)
