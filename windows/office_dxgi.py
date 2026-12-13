"""One primary-output DXGI duplication owned by the office capture thread.

Use the system D3D11/DXGI interfaces directly. There is no capture hook, helper
process, render loop or frame queue. All COM objects stay on the owning thread.
"""
import ctypes as C
from uuid import UUID

from PIL import Image


_PTR, _UINT, _HR = C.c_void_p, C.c_uint32, C.c_int32
_NOT_FOUND = 0x887A0002
_WAIT_TIMEOUT = 0x887A0027
_BGRA = 87  # DXGI_FORMAT_B8G8R8A8_UNORM
_IID_FACTORY = UUID('770aae78-f26f-4dba-a829-253c83d1b387').bytes_le
_IID_OUTPUT = UUID('00cddea8-939b-4b83-a340-a685226666cc').bytes_le
_IID_TEXTURE = UUID('6f15aaf2-d208-4e89-9ab4-489535d34f9c').bytes_le


class _Output(C.Structure):
    _fields_ = [('name', C.c_uint16 * 32), ('left', _HR), ('top', _HR),
                ('right', _HR), ('bottom', _HR), ('attached', _HR),
                ('rotation', _UINT), ('monitor', _PTR)]


class _Frame(C.Structure):
    _fields_ = [('present', C.c_int64), ('mouse', C.c_int64),
                ('frames', _UINT), ('coalesced', _HR), ('masked', _HR),
                ('x', _HR), ('y', _HR), ('visible', _HR),
                ('metadata', _UINT), ('shape', _UINT)]


class _Texture(C.Structure):
    _fields_ = [(name, _UINT) for name in (
        'width', 'height', 'levels', 'array', 'format', 'samples', 'quality',
        'usage', 'bind', 'cpu_access', 'misc')]


class _Mapped(C.Structure):
    _fields_ = [('data', _PTR), ('pitch', _UINT), ('depth', _UINT)]


class CaptureError(OSError):
    def __init__(self, operation, hr=0):
        self.operation = operation
        self.hr = hr & 0xffffffff
        super().__init__(f'{operation} 0x{self.hr:08x}')


def _check(hr, operation):
    if hr < 0:
        raise CaptureError(operation, hr)


def _call(obj, slot, result, signature, *args):
    # Slots include the three inherited IUnknown methods. Explicitly type
    # every pointer so a 64-bit device/interface address is never truncated.
    table = C.cast(obj, C.POINTER(C.POINTER(_PTR)))[0]
    fn = C.WINFUNCTYPE(result, _PTR, *signature)(table[slot])
    return fn(obj, *args)


def _release(obj):
    if obj:
        _call(obj, 2, _UINT, ())
        obj.value = None


def _query(obj, iid):
    result = _PTR()
    _check(_call(obj, 0, _HR, (_PTR, _PTR), iid, C.byref(result)), 'query')
    return result


def _enum(obj, slot, index):
    item = _PTR()
    hr = _call(obj, slot, _HR, (_UINT, _PTR), index, C.byref(item))
    if hr & 0xffffffff == _NOT_FOUND:
        return None
    _check(hr, 'enumerate')
    return item


def _primary(factory):
    # Adapter 0 need not own the primary screen on hybrid-GPU laptops.
    for i in range(64):
        adapter = _enum(factory, 12, i)  # IDXGIFactory1::EnumAdapters1
        if not adapter:
            break
        try:
            for j in range(64):
                output = _enum(adapter, 7, j)  # IDXGIAdapter::EnumOutputs
                if not output:
                    break
                try:
                    desc = _Output()
                    _check(_call(output, 7, _HR, (_PTR,), C.byref(desc)), 'output_desc')
                    if desc.attached and desc.left == desc.top == 0:
                        # Duplicated surfaces are unrotated. Leave portrait
                        # desktops to GDI rather than mismatching pointer axes.
                        if desc.rotation != 1:
                            raise CaptureError('rotation')
                        return adapter, _query(output, _IID_OUTPUT)
                finally:
                    _release(output)
        except BaseException:
            _release(adapter)
            raise
        _release(adapter)
    raise CaptureError('primary')


def _pixels(mapped, size):
    width, height = size
    if not mapped.data or not 4 * width <= mapped.pitch <= 65536:
        raise CaptureError('row_pitch')
    # The decoder copies the mapped rows into an independent RGB image
    # before Unmap. Never retain a view into driver-owned memory.
    rows = (C.c_ubyte * (mapped.pitch * height)).from_address(mapped.data)
    image = Image.frombytes('RGB', size, memoryview(rows).cast('B'), 'raw', 'BGRX', mapped.pitch, 1)
    # This independent image is never mutated. A cursor-only acquisition
    # returns the same object, allowing a zero-comparison frame.
    image._handy_frozen = True
    return image


class DesktopDuplication:
    def __init__(self):
        self.device, self.context, self.duplication, self.staging = (_PTR() for _ in range(4))
        self.size = self.previous = None
        self.masked = False
        # Restrict DLL search to System32, including in the packaged host.
        self.dxgi = C.WinDLL('dxgi.dll', winmode=0x800)
        self.d3d = C.WinDLL('d3d11.dll', winmode=0x800)
        factory = _PTR()
        adapter = output = None
        try:
            create = self.dxgi.CreateDXGIFactory1
            create.argtypes, create.restype = [_PTR, _PTR], _HR
            _check(create(_IID_FACTORY, C.byref(factory)), 'factory')
            adapter, output = _primary(factory)
            device = self.d3d.D3D11CreateDevice
            device.argtypes = [_PTR, _UINT, _PTR, _UINT, _PTR, _UINT, _UINT, _PTR, _PTR, _PTR]
            device.restype = _HR
            # D3D_DRIVER_TYPE_UNKNOWN for an explicit adapter, D3D11_SDK_VERSION=7.
            _check(device(adapter, 0, None, 0, None, 0, 7, C.byref(self.device), None,
                          C.byref(self.context)), 'device')
            _check(_call(output, 22, _HR, (_PTR, _PTR), self.device,
                         C.byref(self.duplication)), 'duplicate')
        except BaseException:
            self.close()
            raise
        finally:
            _release(output)
            _release(adapter)
            _release(factory)

    def _copy(self, texture):
        desc = _Texture()
        _call(texture, 10, None, (_PTR,), C.byref(desc))  # ID3D11Texture2D::GetDesc
        size = desc.width, desc.height
        if (desc.format != _BGRA or desc.samples != 1 or desc.levels != 1 or desc.array != 1 or
                not 1 <= desc.width <= 4096 or not 1 <= desc.height <= 4096 or
                desc.width * desc.height > 8847360):
            raise CaptureError('texture')
        if self.size != size:
            _release(self.staging)
            desc.usage, desc.cpu_access = 3, 0x20000  # STAGING, CPU_ACCESS_READ
            desc.bind = desc.misc = 0
            _check(_call(self.device, 5, _HR, (_PTR, _PTR, _PTR), C.byref(desc),
                         None, C.byref(self.staging)), 'staging')
            self.size = size
        _call(self.context, 47, None, (_PTR, _PTR), self.staging, texture)  # CopyResource
        mapped = _Mapped()
        _check(_call(self.context, 14, _HR, (_PTR, _UINT, _UINT, _UINT, _PTR),
                     self.staging, 0, 1, 0, C.byref(mapped)), 'map')  # D3D11_MAP_READ
        try:
            return _pixels(mapped, size)
        finally:
            _call(self.context, 15, None, (_PTR, _UINT), self.staging, 0)  # Unmap

    def read(self):
        info, resource = _Frame(), _PTR()
        # The server paces reads. A timeout after the first image is a
        # stationary desktop, not a reason to interleave GDI and DXGI.
        hr = _call(self.duplication, 8, _HR, (_UINT, _PTR, _PTR),
                   50 if self.previous is None else 0, C.byref(info), C.byref(resource))
        if hr & 0xffffffff == _WAIT_TIMEOUT:
            return self.previous
        _check(hr, 'acquire')
        try:
            # The cursor travels separately. A pointer-only update does not
            # require a GPU readback of the same desktop.
            if self.previous is None or info.present or bool(info.masked) != self.masked:
                texture = _query(resource, _IID_TEXTURE)
                try:
                    self.previous = self._copy(texture)
                    self.masked = bool(info.masked)
                finally:
                    _release(texture)
            return self.previous
        finally:
            _release(resource)
            _check(_call(self.duplication, 14, _HR, ()), 'release_frame')

    def close(self):
        self.previous = None
        for item in (self.staging, self.duplication, self.context, self.device):
            _release(item)
