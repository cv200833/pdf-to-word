# build.ps1이 부른다. 실행 파일에 무엇을 어떻게 넣을지 정한다.
import os
import sys

sys.path.insert(0, SPECPATH)
import packed
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
                                                  VarStruct, VSVersionInfo)

# 함께 넣는 자료. 실행 파일 안에서도 같은 폴더 이름 아래에 있어야 bundled.py가 찾는다
DATA = ["layout/spacing.bin", "ocr/detect.onnx", "ocr/recognize.onnx", "ocr/casual.onnx", "screen/app.ico"]
# 부품들이 데려오지만 이 프로그램은 쓰지 않는 것
SKIP = ["pymupdf4llm", "pymupdf.layout", "cv2", "PIL", "pytest", "lxml", "docx", "networkx", "ssl", "_ssl", "_hashlib", "sqlite3",
        "unittest", "pydoc", "numpy.f2py", "numpy.testing", "numpy.random", "numpy.fft", "setuptools", "onnxruntime.quantization",
        "onnxruntime.tools", "onnxruntime.transformers", "onnxruntime.datasets", "onnx", "google.protobuf", "flatbuffers", "sympy",
        "psutil", "yaml", "tabulate"]
# onnxruntime.dll은 다른 언어로 만든 프로그램이 쓰는 것이다. 파이썬은 똑같은 내용이 든 onnxruntime_pybind11_state.pyd를 쓴다
SKIP_FILES = {"onnxruntime\\capi\\onnxruntime.dll"}

a = Analysis([os.path.join(SPECPATH, "app.py")], pathex=[SPECPATH], hookspath=[os.path.join(SPECPATH, "hooks")],
             datas=[(os.path.join(SPECPATH, d), os.path.dirname(d)) for d in DATA], excludes=SKIP, hiddenimports=["packed"],
             runtime_hooks=[os.path.join(SPECPATH, "hooks", "unpack.py")])
files = [f for f in a.binaries + a.datas if os.path.normpath(f[0]) not in SKIP_FILES]
inside = {os.path.normpath(name): path for name, path, _ in files if packed.packable(os.path.normpath(name))}
packs = [(os.path.basename(p), p, "DATA") for p in packed.pack(inside, workpath)]
rest = [f for f in files if os.path.normpath(f[0]) not in inside]

NAME = "PDF를 워드로"
# 파일의 속성 창과 작업 관리자에 보이는 이름
about = VSVersionInfo(ffi=FixedFileInfo(filevers=(1, 0, 0, 0), prodvers=(1, 0, 0, 0)), kids=[
    StringFileInfo([StringTable("041204B0", [StringStruct("FileDescription", NAME), StringStruct("ProductName", NAME),
                                             StringStruct("FileVersion", "1.0"), StringStruct("ProductVersion", "1.0")])]),
    VarFileInfo([VarStruct("Translation", [0x0412, 1200])])])
exe = EXE(PYZ(a.pure), a.scripts, rest, packs, name=NAME, icon=os.path.join(SPECPATH, "screen", "app.ico"), version=about,
          console=False, upx=False)
