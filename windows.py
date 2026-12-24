"""윈도우에만 있는 기능을 부르는 곳."""
import ctypes
import hashlib
import os

_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel.CreateMutexW.restype = ctypes.c_void_p
_kernel.CloseHandle.argtypes = [ctypes.c_void_p]


def long_path(p):
    """260자가 넘는 경로도 열 수 있는 형태로 바꾼다."""
    p = os.path.abspath(p)
    if p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p


def keep_awake(on):
    """변환하는 동안 PC가 절전으로 들어가지 않게 한다. 부른 스레드가 살아 있는 동안만 듣는다."""
    _kernel.SetThreadExecutionState(ctypes.c_uint(0x80000001 if on else 0x80000000))


def step_aside():
    """다른 작업이 느려지지 않게 이 프로세스의 우선순위를 낮춘다."""
    _kernel.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)


def claim(folder):
    """이 창만 folder에 결과를 쓰게 한다. 다른 창이 이미 쓰고 있으면 None."""
    name = os.path.normcase(os.path.abspath(folder))
    ctypes.set_last_error(0)
    handle = _kernel.CreateMutexW(None, False, "pdf2word-" + hashlib.sha256(name.encode()).hexdigest())
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        release(handle)
        return None
    return handle


def release(handle):
    _kernel.CloseHandle(handle)


class _Memory(ctypes.Structure):
    """윈도우의 MEMORYSTATUSEX."""
    _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(name, ctypes.c_ulonglong) for name in (
        "total", "free", "total_page", "free_page", "total_virtual", "free_virtual", "free_extended")]


def free_memory():
    """지금 남은 메모리(바이트)."""
    m = _Memory(size=ctypes.sizeof(_Memory))
    _kernel.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.free


def sharp_text():
    """고해상도 화면에서 글자가 흐려지지 않게 한다. 창을 만들기 전에 불러야 한다."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
