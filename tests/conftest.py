import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

from helpers import Pdf  # noqa: E402 (프로그램 폴더를 먼저 알려 주어야 한다)


@pytest.fixture
def pdf(tmp_path):
    """pdf()나 pdf("이름.pdf")로 시험용 PDF를 만들기 시작한다."""
    return lambda name="a.pdf": Pdf(tmp_path / name)
