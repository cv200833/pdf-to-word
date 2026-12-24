"""코드를 옮기고 나누기만 했을 때 숫자·글·연산자가 빠지거나 바뀌지 않았는지 두 프로그램 폴더를 견준다.

    python constants.py 옛폴더 새폴더

기준값 하나를 잘못 옮기면 결과가 아주 조금만 달라져 안전망도 놓칠 수 있다. 세어 보면 바로 드러난다.
"""
import ast
import glob
import os
import sys
from collections import Counter

SKIP = ("/tests/", "/hooks/", "/정확도 시험 도구/")
COMMON = {"0", "1", "2", "3", "''", "' '"}  # 어디에나 있어 수가 달라져도 알려 주는 것이 없다


def count(folder):
    """({값이나 연산자: 나온 수}, {값이나 연산자: [나온 곳]}). 설명 글(docstring)은 세지 않는다."""
    where = {}
    for path in sorted(glob.glob(folder + "/**/*.py", recursive=True)):
        if any(s in path.replace("\\", "/") for s in SKIP):
            continue
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        owners = [n for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body]
        docs = {id(n.body[0].value) for n in owners if isinstance(n.body[0], ast.Expr)}
        for n in ast.walk(tree):
            for name in _names(n) if id(n) not in docs else ():
                where.setdefault(name, []).append(f"{os.path.relpath(path, folder)}:{n.lineno}")
    return Counter({name: len(at) for name, at in where.items()}), where


def _names(n):
    if isinstance(n, ast.Constant):
        return [repr(n.value)] if n.value is not None and not isinstance(n.value, bool) else []
    if isinstance(n, ast.Compare):
        return ["연산 " + type(op).__name__ for op in n.ops]
    if isinstance(n, (ast.BoolOp, ast.BinOp, ast.UnaryOp, ast.AugAssign)):
        return ["연산 " + type(n.op).__name__]
    return []


def main(old, new):
    (a, where_a), (b, where_b) = count(old), count(new)
    for title, left, where in (("없어지거나 줄어든 것", a - b, where_a), ("새로 생기거나 늘어난 것", b - a, where_b)):
        left = {name: n for name, n in left.items() if name not in COMMON}
        print("==", title, len(left))
        for name, n in sorted(left.items(), key=lambda i: where[i[0]][0]):
            print(f"   {name[:90]} ×{n}  {', '.join(where[name][:4])}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
