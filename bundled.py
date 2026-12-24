"""프로그램에 함께 넣은 자료 파일(글자 인식 모델, 띄어쓰기 점수표)을 찾는다."""
import os
import sys


def path(name):
    """실행 파일 하나로 묶으면 자료는 임시 폴더(_MEIPASS)에 풀리고, 아니면 이 파일이 있는 폴더 아래에 있다."""
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), *name.split("/"))
