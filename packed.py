"""실행 파일의 크기를 줄이려고 큰 부품들을 촘촘하게 묶고, 프로그램이 켜질 때 푼다. 푼 것은 묶기 전과 한 바이트도 다르지 않다.

PyInstaller는 부품을 하나씩 가볍게 압축한다(zlib). xz로 비슷한 것끼리 묶으면 훨씬 작다. 묶는 것은 build.spec이,
푸는 것은 다른 부품을 부르기 전에 hooks/unpack.py가 한다.
"""
import lzma
import os
import tarfile
from concurrent.futures import ThreadPoolExecutor

_SUFFIX = ".parts.xz"
_ROOT = ("tcl86t.dll", "tk86t.dll", "unicodedata.pyd")  # 폴더 밖에 있는 것 가운데 묶는 것. 나머지는 푸는 데 필요하거나 작다
_CODE = (".dll", ".pyd")


def packable(name):
    """실행 파일 안에서의 자리가 name인 부품을 묶어도 되는가."""
    return "\\" in name or name in _ROOT


def _group(name):
    """함께 묶을 것들의 이름. 한꺼번에 풀리므로 크기가 비슷하게 나눈다."""
    if name.endswith(".onnx"):
        return "models"
    if not name.endswith(_CODE):
        return "data"
    top = name.split("\\")[0]
    return top if top in ("pymupdf", "onnxruntime") else "code"


def _filters(group):
    """기계어는 주소를 고르게 바꾸고, 모델은 네 바이트짜리 수로 보면 더 줄어든다."""
    best = {"id": lzma.FILTER_LZMA2, "preset": 9 | lzma.PRESET_EXTREME, "dict_size": 1 << 25}
    if group == "models":
        return [{**best, "lc": 0, "lp": 2, "pb": 2}]
    return [best] if group == "data" else [{"id": lzma.FILTER_X86}, best]


def pack(parts, folder):
    """parts는 {실행 파일 안에서의 자리: 지금 파일}. 묶어서 folder에 두고 만든 파일들을 돌려준다."""
    groups = {}
    for name in sorted(parts):
        groups.setdefault(_group(name), []).append(name)
    out = []
    for group, names in groups.items():
        out.append(os.path.join(folder, group + _SUFFIX))
        with lzma.open(out[-1], "wb", check=lzma.CHECK_CRC64, filters=_filters(group)) as f, tarfile.open(fileobj=f, mode="w|") as tar:
            for name in names:
                tar.add(parts[name], name.replace("\\", "/"), recursive=False)
    return out


def unpack(folder):
    """folder의 묶음을 그 자리에 풀고 묶음은 지운다. 묶음이 없으면(작업 프로세스는 이미 푼 것을 함께 쓴다) 아무것도 하지 않는다."""
    packs = [os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(_SUFFIX)]
    if packs:
        with ThreadPoolExecutor(len(packs)) as pool:
            list(pool.map(_unpack_one, packs))


def _unpack_one(pack):
    with lzma.open(pack) as f, tarfile.open(fileobj=f, mode="r|", bufsize=1 << 20) as tar:
        tar.extractall(os.path.dirname(pack), filter="data")
        while f.read(1 << 20):  # 끝까지 읽어야 망가지지 않았는지 확인된다
            pass
    os.remove(pack)
