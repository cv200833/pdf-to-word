"""일부러 멈추거나 죽는 변환 함수. 작업 프로세스에서 불러 쓴다."""
import os
import time

from converter import ConvertError, Result


def convert(src, dst, progress=lambda: None):
    name = os.path.basename(src)
    if "crash" in name:
        os._exit(3)
    if "hang" in name:
        time.sleep(60)
    if "slow" in name:  # 오래 걸리지만 계속 진행 중인 파일
        for _ in range(8):
            time.sleep(0.4)
            progress()
    if "bad" in name:
        raise ConvertError("손상된 파일")
    if "bug" in name:
        raise ValueError("뜻밖의 오류")
    with open(dst, "w") as f:
        f.write("ok")
    return Result(pages=2, ocr_pages=1 if "scan" in name else 0, chars=0 if "empty" in name else 100)
