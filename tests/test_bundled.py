"""실행 파일에 함께 넣는 자료."""
import ast
import pathlib
import re

import bundled

ROOT = pathlib.Path(bundled.__file__).parent


def test_자료_파일을_모두_찾는_자리_그대로_실행_파일에_넣는다():
    spec = (ROOT / "build.spec").read_text(encoding="utf-8")
    listed = ast.literal_eval(re.search(r"^DATA = (\[.*?\])", spec, re.M | re.S)[1])
    files = [p for p in ROOT.glob("*/*") if p.suffix in (".bin", ".onnx", ".ico")]
    assert files and sorted(listed) == sorted(f"{p.parent.name}/{p.name}" for p in files)
    assert "for d in DATA]" in spec
