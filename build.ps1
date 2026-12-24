# 프로그램을 다시 만들 때 쓴다. 새 가상 환경에서 먼저:
#   pip install pymupdf==2.3 numpy openpyxl pyinstaller onnxruntime
#   pip uninstall -y pymupdf4llm pymupdf_layout networkx     (쓰지 않는 큰 부품)
# 시험(tests)을 돌리려면 pytest와 python-docx도 필요하다. 무엇을 넣고 뺄지는 build.spec에 있다.
param([string]$Python = "python", [string]$Work = "$env:TEMP\pdf2word-build", [string]$Out = $PSScriptRoot)
& $Python -B -m PyInstaller --noconfirm --clean --distpath $Out --workpath $Work "$PSScriptRoot\build.spec"
