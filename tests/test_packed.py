"""실행 파일의 부품을 촘촘하게 묶고 푸는 일."""
import os
import random

import pytest

import packed


@pytest.fixture
def parts(tmp_path):
    """부품 몇 개와, 실행 파일 안에서의 자리."""
    r, folder, out = random.Random(0), tmp_path / "부품", {}
    folder.mkdir()
    for i, name in enumerate(["pymupdf\\a.dll", "onnxruntime\\capi\\b.pyd", "numpy\\c.pyd", "ocr\\d.onnx", "layout\\e.bin", "빈 것.txt"]):
        path = folder / str(i)
        path.write_bytes(b"" if name.endswith("txt") else b"\xe8\x00\x10\x00\x00call" * 500 + r.randbytes(3000 + i))
        out[name] = str(path)
    return out


def test_풀면_묶기_전과_똑같은_파일들이_제자리에_생긴다(parts, tmp_path):
    folder = tmp_path / "실행"
    folder.mkdir()
    packs = packed.pack(parts, folder)
    assert sum(os.path.getsize(p) for p in packs) < 0.8 * sum(os.path.getsize(p) for p in parts.values())
    packed.unpack(folder)
    for name, path in parts.items():
        with open(path, "rb") as a, open(folder / name, "rb") as b:
            assert a.read() == b.read(), name


def test_푼_뒤에는_묶음을_지우고_작업_프로세스는_다시_풀지_않는다(parts, tmp_path):
    folder = tmp_path / "실행"
    folder.mkdir()
    packs = packed.pack(parts, folder)
    packed.unpack(folder)
    assert packs and not any(os.path.exists(p) for p in packs)
    (folder / "layout" / "e.bin").write_bytes(b"used")
    packed.unpack(folder)
    assert (folder / "layout" / "e.bin").read_bytes() == b"used"


def test_푸는_데_필요한_것은_묶지_않는다():
    for name in ("python312.dll", "VCRUNTIME140.dll", "_lzma.pyd", "base_library.zip"):
        assert not packed.packable(name), name
    for name in ("pymupdf\\mupdfcpp64.dll", "ocr\\recognize.onnx", "tcl86t.dll", "numpy.libs\\msvcp140-a4c2.dll"):
        assert packed.packable(name), name


def test_망가진_묶음은_모르고_지나가지_않는다(parts, tmp_path):
    folder = tmp_path / "실행"
    folder.mkdir()
    pack = packed.pack(parts, folder)[0]
    with open(pack, "r+b") as f:
        f.seek(os.path.getsize(pack) // 2)
        f.write(b"broken!!")
    with pytest.raises(Exception):
        packed.unpack(folder)
