"""안전망이 촘촘한지 시험한다. 프로그램을 베껴 한 곳씩 일부러 망가뜨리고 check.py fast가 알아채는지 본다.

    python mutate.py 횟수 [씨앗]     먼저 check.py record를 해 둔다. 한 번에 fast 한 번만큼 걸린다

숫자를 조금 바꾸거나, <를 <=로 바꾸거나, and를 or로 바꾼다. 못 잡은 것이 나오면 그곳을 지나가는 PDF를 make_odd.py에 더한다.
"""
import ast
import os
import random
import shutil
import subprocess
import sys

import check
import workspace

COPY = os.path.join(workspace.WORK, "mutant")
LOOSER = {ast.Lt: " <= ", ast.Gt: " >= ", ast.LtE: " < ", ast.GtE: " > "}


def spots(source):
    """망가뜨릴 수 있는 곳들: (줄 번호, 시작, 끝, 바꿔 넣을 글). 시작과 끝은 그 줄에서 몇 번째 바이트인가이다."""
    lines, out = source.split("\n"), []
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float) and n.lineno == n.end_lineno:
            other = round(n.value * 1.25, 4) if isinstance(n.value, float) else n.value + 1
            out.append((n.lineno, n.col_offset, n.end_col_offset, repr(other)))
        elif isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in LOOSER:
            a, b = n.left, n.comparators[0]
            if a.end_lineno == b.lineno:
                out.append((b.lineno, a.end_col_offset, b.col_offset, LOOSER[type(n.ops[0])]))
        elif isinstance(n, ast.BoolOp):
            a, b = n.values[:2]
            between = lines[b.lineno - 1].encode()[a.end_col_offset:b.col_offset]
            if a.end_lineno == b.lineno and between in (b" and ", b" or "):
                out.append((b.lineno, a.end_col_offset, b.col_offset, " or " if between == b" and " else " and "))
    return out


def main(times, seed):
    r, missed = random.Random(seed), []
    shutil.rmtree(COPY, ignore_errors=True)
    needless = shutil.ignore_patterns("tests", "*.pt", "처음 모델.onnx", "__pycache__", ".git")
    shutil.copytree(workspace.PROGRAM, COPY, ignore=needless)
    tool = os.path.join(COPY, os.path.basename(workspace.TOOLS), "check.py")
    files = [os.path.relpath(f, workspace.PROGRAM) for f in check.program_files()]
    sources = {f: open(os.path.join(workspace.PROGRAM, f), encoding="utf-8").read() for f in files}
    every = [(f, *spot) for f, source in sources.items() for spot in spots(source)]
    for i in range(times):
        file, number, a, b, new = r.choice(every)
        lines = sources[file].split("\n")
        old = lines[number - 1].encode()
        lines[number - 1] = (old[:a] + new.encode() + old[b:]).decode()
        _write(file, "\n".join(lines))
        caught = subprocess.run([sys.executable, tool, "fast"], capture_output=True).returncode != 0
        _write(file, sources[file])
        what = f"{file}:{number} {old[a:b].decode()} → {new} | {old.decode().strip()[:100]}"
        print(f"{i + 1}/{times} {'잡음' if caught else '못 잡음'} {what}", flush=True)
        if not caught:
            missed.append(what)
    print(f"{times}개 중 {times - len(missed)}개를 잡았다. 못 잡은 것:", *missed, sep="\n    ")
    shutil.rmtree(COPY)


def _write(file, text):
    with open(os.path.join(COPY, file), "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(int(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 0)
