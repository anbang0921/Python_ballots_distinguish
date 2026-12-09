"""本機啟動入口：python app.py。"""

import os

from ballot_ui import create_app


if __name__ == "__main__":
    app = create_app()
    port = int(os.environ.get("BALLOT_PORT", "18770"))
    # 課堂展示工具只開放本機；重啟後清空本次操作紀錄。
    app.run(host="127.0.0.1", port=port, debug=False)
