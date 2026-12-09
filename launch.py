"""雙擊啟動檔使用的入口：先綁定本機連接埠，成功後才開瀏覽器。"""
import os
import threading
import webbrowser

from werkzeug.serving import make_server

from ballot_ui import create_app


def main():
    port = int(os.environ.get("BALLOT_PORT", "18770"))
    app = create_app()
    # make_server 若無法綁定連接埠會停止，不會開啟不相關的網站。
    server = make_server("127.0.0.1", port, app, threaded=True)
    url = f"http://127.0.0.1:{port}"
    print(f"\n選票辨識工作台：{url}")
    print("請保留這個視窗。結束前先匯出紀錄，再按 Ctrl+C 關閉。\n", flush=True)
    timer = threading.Timer(0.5, lambda: webbrowser.open(url))
    timer.daemon = True
    timer.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n本機服務已關閉。")
    finally:
        timer.cancel()
        server.server_close()


if __name__ == "__main__":
    main()
