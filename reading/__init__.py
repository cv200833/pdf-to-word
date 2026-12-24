"""PDF 한 쪽을 읽어 글줄·표·그림으로 정리한다. page.py가 아래 차례로 부른다.

    glyphs      PDF에 적힌 글자를 저장된 줄 그대로 꺼낸다
    stamps      글자 대신 그림 조각으로 찍어 넣은 글자
    rawlines    글자 조각을 눈에 보이는 줄로 맞추고 띄어쓰기를 채운다
    scan        글자가 없는 쪽은 사진으로 찍어 읽는다(ocr)
    scan_colors 스캔한 표의 칸에 깔린 색
    graphics    그려진 선·색칠·도형
    tables      선과 색칠에서 표를 찾는다
    textlines   글자들을 글줄로 만들고 밑줄·형광펜을 글자 모양으로 바꾼다
    pictures    사진과 그래프

크롬으로 인쇄한 웹페이지는 page.py 대신 webpage.py가 읽는다. PDF에 든 웹페이지의 뼈대를 그대로 따른다.
"""
