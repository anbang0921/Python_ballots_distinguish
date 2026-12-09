#!/bin/zsh
set -e
cd -- "${0:A:h}"
if [[ ! -x .venv/bin/python ]] || ! .venv/bin/python -c 'import flask, PIL' >/dev/null 2>&1; then
  print '請先在此資料夾完成首次安裝：'
  print 'python3 -m venv .venv'
  print '.venv/bin/python -m pip install -r requirements.txt'
  read '?按 Enter 結束。'
  exit 1
fi
.venv/bin/python launch.py || {
  print '\n啟動失敗。若另一個視窗已啟動介面，請使用該視窗顯示的網址。'
  read '?按 Enter 結束。'
}
