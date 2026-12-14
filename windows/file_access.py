"""Host-side volume discovery and directory guards for file operations."""
from contextlib import ExitStack, contextmanager
import ctypes
import os
from pathlib import Path
import stat
import string


class TransferError(Exception):
    """A fixed, client-safe failure reason."""


def device_roots(api=None):
    """Discover local drive letters only after the host grants device access."""
    if api is None:
        if os.name != 'nt':
            return {}
        api = ctypes.windll.kernel32
    drives = {}
    mask = api.GetLogicalDrives()
    target = ctypes.create_unicode_buffer(32768)
    for index, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << index):
            continue
        name = letter + ':'
        # Exclude SUBST aliases, UNC redirects and unavailable drive types.
        if not api.QueryDosDeviceW(name, target, len(target)) or not target.value.startswith('\\Device\\'):
            continue
        kind = api.GetDriveTypeW(name + '\\')
        if kind in (2, 3, 5, 6):  # Removable, fixed, CD/DVD, RAM disk.
            drives[letter] = (Path(name + '\\'), kind != 5)
    return drives


def reparse(info):
    return bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def directory(info, private=None):
    return (stat.S_ISDIR(info.st_mode) and not reparse(info)
            and (private is None or not os.path.samestat(info, private)))


def _open_handle(path, access, sharing, flags, creation=3):
    # Python 3.10's _winapi.CreateFile uses the ANSI API. Always use the wide
    # entry point for Chinese names, emoji and other non-ASCII components.
    create = ctypes.WinDLL('kernel32', use_last_error=True).CreateFileW
    create.restype = ctypes.c_void_p
    handle = create(str(path), access, sharing, None, creation, flags, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def guarded_open(path, flags):
    """An opener for rb and xb. Never follow the final path through a reparse point."""
    if os.name != 'nt':
        return os.open(path, flags | os.O_NOFOLLOW, 0o600)
    import _winapi
    import msvcrt
    creating = bool(flags & os.O_CREAT)
    # CREATE_NEW + exclusive access protects the incomplete payload. OPEN_EXISTING
    # permits other readers only; a concurrent writer cannot change a download.
    handle = _open_handle(path, _winapi.GENERIC_WRITE if creating else _winapi.GENERIC_READ,
                          0 if creating else 1, 0x00200000, 1 if creating else 3)
    try:
        return msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_WRONLY if creating else os.O_RDONLY))
    except BaseException:
        _winapi.CloseHandle(handle)
        raise


def _hold(stack, path, private, name=None):
    if os.name == 'nt':
        import _winapi
        # Open the directory itself, even for junctions. Deny rename/delete
        # for the lifetime of this operation, including while waiting for data.
        read_attributes = 0x80
        share_read_write = 3
        backup_semantics = 0x02000000
        open_reparse_point = 0x00200000
        handle = _open_handle(path, read_attributes, share_read_write,
                              backup_semantics | open_reparse_point)
        stack.callback(_winapi.CloseHandle, handle)
    if not directory(path.lstat(), private):
        raise TransferError('folder_unavailable')
    # Reject alternate spellings (including Windows short names).
    if name is not None and path.resolve(strict=True).name != name:
        raise TransferError('folder_unavailable')


@contextmanager
def guarded_folder(root, components, private):
    """Take one validated component at a time, never a path from the peer."""
    with ExitStack() as stack:
        folder = root
        if os.name == 'nt' and root.is_absolute() and not str(root).startswith('\\\\'):
            # Only prepend to the server's trusted, local absolute path.
            folder = Path('\\\\?\\' + str(root))
        _hold(stack, folder, private)
        for name in components:
            folder = folder / name
            _hold(stack, folder, private, name)
        yield folder
