"""Bounded UI Automation metadata probe for virtual editors.

Run only on an explicit output request. Never ask for Name, Value, text
ranges, selected text, titles or other content. No UIA event subscriptions.
"""
import ctypes as c
import threading
from uuid import UUID


_PTR, _HR, _INT = c.c_void_p, c.c_int32, c.c_int32
_CLSID = UUID('ff48dba4-60ef-4201-aa87-54103eef594e').bytes_le
_IID = UUID('30cbe57d-d9d0-452a-ab13-7ac5ac4825ee').bytes_le
_BUSY = threading.Lock()
_OTHER = ('other', ())


def automation_kind(pid, get):
    password = get(30019)  # IsPassword
    if password is True:
        return 'password'
    if (get(30002) == pid and get(30010) is True
            and password is False and get(30003) in (50004, 50030)
            and get(30046) is False and get(30008) is True):
        # Edit or Document must explicitly report Value.IsReadOnly == false.
        return 'uia'
    return 'other'


def automation_target(pid, get, runtime):
    kind = automation_kind(pid, get)
    if kind != 'uia':
        return kind, ()
    identity = runtime()
    if not identity:
        return _OTHER
    # Getting the runtime ID can cross a process boundary. Check the same
    # element again, ending with HasKeyboardFocus, before trusting that ID.
    current = automation_kind(pid, get)
    if current != 'uia':
        return ('password' if current == 'password' else 'changed'), ()
    return 'uia', identity


class _Variant(c.Structure):
    _fields_ = [('vt', c.c_uint16), ('reserved', c.c_uint16*3), ('data', c.c_uint64*2)]


def _success(hr):
    if hr < 0:
        raise OSError('UI Automation unavailable')


def _call(obj, slot, signature, *args):
    # IUnknown is included in each vtable. The interfaces remain on this MTA.
    table = c.cast(obj, c.POINTER(c.POINTER(_PTR)))[0]
    fn = c.WINFUNCTYPE(_HR, _PTR, *signature)(table[slot])
    return fn(obj, *args)


def _runtime_id(lib, element):
    # The runtime ID distinguishes two controls hosted by the same browser window.
    array = _PTR()
    _success(_call(element, 4, (_PTR,), c.byref(array)))  # GetRuntimeId
    if not array:
        return ()
    try:
        if lib.SafeArrayGetDim(array) != 1 or lib.SafeArrayGetElemsize(array) != 4:
            return ()
        lo, hi = _INT(), _INT()
        _success(lib.SafeArrayGetLBound(array, 1, c.byref(lo)))
        _success(lib.SafeArrayGetUBound(array, 1, c.byref(hi)))
        if not 1 <= hi.value-lo.value+1 <= 64:
            return ()
        values = []
        for index in range(lo.value, hi.value+1):
            value = _INT()
            _success(lib.SafeArrayGetElement(array, c.byref(_INT(index)), c.byref(value)))
            values.append(value.value)
        return tuple(values)
    finally:
        lib.SafeArrayDestroy(array)


def _probe(pid):
    ole = c.WinDLL('ole32')
    lib = c.WinDLL('oleaut32')
    ole.CoInitializeEx.argtypes = [_PTR, c.c_uint32]
    ole.CoCreateInstance.argtypes = [_PTR, _PTR, c.c_uint32, _PTR, _PTR]
    ole.CoUninitialize.argtypes = []
    ole.CoUninitialize.restype = None
    lib.VariantClear.argtypes = [_PTR]
    lib.SafeArrayGetDim.argtypes = lib.SafeArrayGetElemsize.argtypes = [_PTR]
    lib.SafeArrayGetLBound.argtypes = lib.SafeArrayGetUBound.argtypes = [_PTR, c.c_uint32, _PTR]
    lib.SafeArrayGetElement.argtypes = [_PTR, _PTR, _PTR]
    lib.SafeArrayDestroy.argtypes = [_PTR]
    automation, element = _PTR(), _PTR()
    _success(ole.CoInitializeEx(None, 0))
    try:
        _success(ole.CoCreateInstance(_CLSID, None, 1, _IID, c.byref(automation)))
        if not automation:
            return _OTHER
        _success(_call(automation, 8, (_PTR,), c.byref(element)))  # GetFocusedElement
        if not element:
            return _OTHER

        def get(prop):
            value = _Variant()
            try:
                # GetCurrentPropertyValueEx(ignoreDefaultValue=TRUE). A missing
                # property is not equivalent to a false password or read-only bit.
                _success(_call(element, 11, (_INT, _INT, _PTR), prop, 1, c.byref(value)))
                if value.vt == 3:  # VT_I4
                    return int(value.data[0] & 0xffffffff)
                if value.vt == 11:  # VT_BOOL
                    return bool(value.data[0] & 0xffff)
                return None
            finally:
                lib.VariantClear(c.byref(value))

        return automation_target(pid, get, lambda: _runtime_id(lib, element))
    finally:
        for obj in (element, automation):
            if obj:
                _call(obj, 2, ())
        ole.CoUninitialize()


def focused_element(pid):
    # Isolate a stalled provider from the input owner. At most one pending
    # metadata-only probe. Late answers can never trigger a clipboard or key action.
    if not _BUSY.acquire(blocking=False):
        return _OTHER
    result = []

    def query():
        try:
            result.append(_probe(pid))
        except (OSError, AttributeError, ValueError, c.ArgumentError):
            pass
        finally:
            _BUSY.release()

    thread = threading.Thread(target=query, name='Handy-edit-focus', daemon=True)
    try:
        thread.start()
    except RuntimeError:
        _BUSY.release()
        return _OTHER
    thread.join(.25)
    return result[0] if result and not thread.is_alive() else _OTHER
