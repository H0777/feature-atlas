"""Small Windows adapter for Atlas's component-relative file operations.

Directories are held without delete sharing until their descendants close.
Keep a single physical local drive and reject reparse points, stream names,
reserved devices and ambiguous trailing characters, including on explicit input.
"""
from contextlib import contextmanager, ExitStack
import ctypes as c
from ctypes import wintypes as w
import msvcrt
import os
from pathlib import Path
import re
import stat as types

O_DIRECTORY = 0x10000000
O_NOFOLLOW = 0x20000000
O_NONBLOCK = 0
P = c.c_void_p
kernel = c.WinDLL('kernel32', use_last_error=True)
security = c.WinDLL('advapi32', use_last_error=True)
kernel.CreateFileW.restype = P


def __getattr__(key):
    return getattr(os, key)


def _check(value):
    if not value:
        raise c.WinError(c.get_last_error())


def path_of(fd):
    text = c.create_unicode_buffer(32768)
    length = kernel.GetFinalPathNameByHandleW(P(msvcrt.get_osfhandle(fd)), text, len(text), 0)
    if not 0 < length < len(text) or not text.value.startswith('\\\\?\\'):
        raise ValueError('cannot resolve pinned directory')
    return Path(text.value[4:])


def component(name):
    if (not isinstance(name, str) or not name or name.endswith((' ', '.'))
            or not name.isprintable() or re.search(r'[\\/:*?"<>|]', name)
            or re.fullmatch(r'CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]',
                            name.split('.')[0].rstrip().upper())):
        raise ValueError('invalid Windows path component')
    return name


def extended(path):
    # Only for canonical local paths obtained from pinned handles. Never
    # apply the Win32 normalization bypass to raw user input.
    if not re.fullmatch(r'[A-Za-z]:\\', path.anchor) or '..' in path.parts:
        raise ValueError('expected an absolute local path')
    return Path('\\\\?\\' + str(path))


def _path(parent, name):
    return extended(path_of(parent)) / component(name)


def stat(name, *, dir_fd=None, follow_symlinks=True):
    if dir_fd is None:
        return os.stat(name, follow_symlinks=follow_symlinks)
    st = _path(dir_fd, name).lstat()
    if st.st_file_attributes & 0x400:
        raise ValueError('Windows reparse points are not supported')
    # Windows path stat can report birth time where fstat reports change time.
    # Use a second, independently opened handle for comparable timestamps.
    flags = O_DIRECTORY if types.S_ISDIR(st.st_mode) else os.O_RDONLY
    fd = open(name, flags, dir_fd=dir_fd)
    try:
        result = os.fstat(fd)
        if not os.path.samestat(st, result):
            raise ValueError('Windows entry changed during open')
        return result
    finally:
        os.close(fd)


class Attributes(c.Structure):
    _fields_ = [('length',w.DWORD), ('descriptor',P), ('inherit',w.BOOL)]


@contextmanager
def _private():
    descriptor = P()
    # Protected DACL, same principals as CPython mkdir(mode=0o700).
    _check(security.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        'D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;OW)', 1, c.byref(descriptor), None))
    try:
        yield c.byref(Attributes(c.sizeof(Attributes), descriptor, False))
    finally:
        kernel.LocalFree(descriptor)


def open(name, flags, mode=0o600, *, dir_fd=None):
    path = _path(dir_fd, name) if dir_fd is not None else Path(name).absolute()
    directory = bool(flags & O_DIRECTORY)
    creating = bool(flags & os.O_CREAT)
    if creating and not flags & os.O_EXCL:
        raise ValueError('only exclusive creation is supported')
    access = 0x80 if directory else 0x80000000
    if flags & (os.O_WRONLY | os.O_RDWR):
        access |= 0x40000000
    with ExitStack() as stack:
        attrs = stack.enter_context(_private()) if creating else None
        handle = kernel.CreateFileW(str(path), w.DWORD(access), 3 if directory else 7,
                                    attrs, 1 if creating else 3, 0x02200000, None)
    if handle == P(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        info = (w.DWORD * 2)()
        _check(kernel.GetFileInformationByHandleEx(P(handle), 9, info, c.sizeof(info)))
        if info[0] & 0x400 or bool(info[0] & 0x10) != directory:
            raise ValueError('Windows redirected path or unexpected file type')
        fd = msvcrt.open_osfhandle(handle, os.O_BINARY | os.O_NOINHERIT |
                                   (flags & (os.O_RDWR | os.O_WRONLY)))
    except BaseException:
        kernel.CloseHandle(P(handle))
        raise
    return fd


@contextmanager
def directory(path, create=False, exclude=None):
    path = Path(path).absolute()
    if (not re.fullmatch(r'[A-Za-z]:\\', path.anchor)
            or kernel.GetDriveTypeW(path.anchor) != 3 or '..' in path.parts):
        raise ValueError('use a physical local Windows directory')
    with ExitStack() as stack:
        fd = open(path.anchor, O_DIRECTORY)
        stack.callback(os.close, fd)
        for part in path.parts[1:]:
            if exclude is not None and os.path.samestat(exclude, os.fstat(fd)):
                raise ValueError('cache must not be inside the project')
            try:
                fd = open(part, O_DIRECTORY, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                fd = open(part, O_DIRECTORY, dir_fd=fd)
            stack.callback(os.close, fd)
        if exclude is not None and os.path.samestat(exclude, os.fstat(fd)):
            raise ValueError('cache must not be the project root')
        yield fd


def mkdir(name, mode, *, dir_fd):
    os.mkdir(_path(dir_fd, name), mode)


def scandir(fd):
    return os.scandir(extended(path_of(fd)))


def unlink(name, *, dir_fd):
    os.unlink(_path(dir_fd, name))


def replace(src, dst, *, src_dir_fd, dst_dir_fd):
    os.replace(_path(src_dir_fd, src), _path(dst_dir_fd, dst))


def publish(src, dst, parent):
    # Unlike POSIX rename, MoveFile without REPLACE_EXISTING rejects collisions.
    os.rename(_path(parent, src), _path(parent, dst))


def lock(fd):
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except PermissionError as exc:
        raise BlockingIOError('busy Windows cache lock') from exc


def private(fd):
    """Check the owner and every allow ACE on private Atlas files and directories."""
    descriptor, acl, owner = P(), P(), P()
    path = str(path_of(fd))
    status = security.GetNamedSecurityInfoW(path, 1, 5, c.byref(owner), None, c.byref(acl),
                                            None, c.byref(descriptor))
    if status:
        raise c.WinError(status)

    def sid_text(sid):
        value = w.LPWSTR()
        _check(security.ConvertSidToStringSidW(sid, c.byref(value)))
        try:
            return value.value
        finally:
            kernel.LocalFree(value)

    try:
        token, size = P(), w.DWORD()
        _check(security.OpenProcessToken(P(-1), 8, c.byref(token)))
        try:
            buf = c.create_string_buffer(512)
            _check(security.GetTokenInformation(token, 1, buf, len(buf), c.byref(size)))
            user = sid_text(P.from_buffer(buf))
        finally:
            kernel.CloseHandle(token)
        if not acl or sid_text(owner) not in (user, 'S-1-5-32-544'):
            return False
        count = w.WORD.from_address(acl.value + 4).value
        for i in range(count):
            ace = P()
            _check(security.GetAce(acl, i, c.byref(ace)))
            if c.c_ubyte.from_address(ace.value).value != 0:
                return False
            if sid_text(P(ace.value+8)) not in (user, 'S-1-5-18', 'S-1-5-32-544', 'S-1-3-4'):
                return False
        return bool(count)
    finally:
        kernel.LocalFree(descriptor)
