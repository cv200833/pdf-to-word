"""읽은 글줄을 문서로 정리한다. converter.py가 아래 차례로 부른다.

    order          사람이 읽는 순서로 늘어놓고 단의 끝을 정한다(표의 칸은 reading이 부른다)
    running_heads  쪽마다 되풀이되는 머리글·바닥글과 쪽 번호를 뺀다
    long_tables    쪽을 넘어 이어진 표를 잇는다
    paragraphs     줄을 문단으로 잇는다(mark_snug 말고는 writing이 부른다)
    symbols        문단 앞의 목록 기호를 뺀다(writing과 reading의 pictures가 부른다)
    webflow        크롬으로 인쇄한 웹페이지는 위의 것들 대신 뼈대의 차례로 늘어놓는다
    spacing        줄이 바뀐 자리를 띄어 쓸지 판단하는 모델(spacing.bin)
"""
