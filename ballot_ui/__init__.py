"""Flask 應用程式及選票服務；資料只留在本次 Python 程序記憶體。"""

import csv
import copy
import importlib
import io
import json
import math
import os
import re
import threading
import uuid
import warnings
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.exceptions import BadRequest, HTTPException, RequestEntityTooLarge

from .backend import (
    Analysis, Analyzer, EngineUnavailable, Expected, GeneratedBallot,
    Generator, GeneratorUnavailable,
)


VERSION = "2.1.0"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 20_000_000
MAX_RECORDS = 100
MAX_SESSION_BYTES = 128 * 1024 * 1024
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}
CLASSIFICATIONS = {"valid", "invalid", "uncertain"}


class ApiError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _valid_text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _selection(classification, candidate):
    if not isinstance(classification, str) or classification not in CLASSIFICATIONS:
        raise ValueError("classification 必須為 valid、invalid 或 uncertain。")
    if classification == "valid":
        if type(candidate) is not int or candidate not in range(3):
            raise ValueError("有效票必須指定候選人索引 0、1 或 2。")
    elif candidate is not None:
        raise ValueError("無效票與待人工複檢的 candidate 必須為 None。")


def _expected(value):
    if value is None:
        return None
    if not isinstance(value, Expected):
        raise ValueError("generate() 的 expected 必須是 Expected 或 None。")
    if not isinstance(value.classification, str) or value.classification not in {"valid", "invalid"}:
        raise ValueError("預期標籤僅接受 valid 或 invalid；未確定時請回傳 None。")
    _selection(value.classification, value.candidate)
    if not _valid_text(value.rule_reference, 300):
        raise ValueError("rule_reference 必須是 300 字以內的文字。")
    return {"classification": value.classification, "candidate": value.candidate,
            "rule_reference": value.rule_reference}


def _analysis(value, engine_name):
    if not isinstance(value, Analysis):
        raise ValueError("analyze() 必須回傳 Analysis。")
    _selection(value.classification, value.candidate)
    confidence = value.confidence
    if confidence is not None and (
        type(confidence) not in (float, int)
        or not math.isfinite(confidence)
        or not 0 <= confidence <= 1
    ):
        raise ValueError("confidence 必須為 0 到 1 的數字或 None。")
    if not _valid_text(value.reason, 4000):
        raise ValueError("reason 必須是 4000 字以內的文字。")
    if not _valid_text(value.engine, 200):
        raise ValueError("engine 必須是 200 字以內的文字。")
    if not _valid_text(value.rule_reference, 300):
        raise ValueError("rule_reference 必須是 300 字以內的文字。")
    return {"classification": value.classification, "candidate": value.candidate,
            "confidence": value.confidence, "reason": value.reason,
            "engine": value.engine or engine_name, "rule_reference": value.rule_reference}


def _png(image):
    if not isinstance(image, Image.Image):
        raise ValueError("generate() 的 image 必須是 PIL.Image.Image。")
    if image.width < 1 or image.height < 1 or image.width * image.height > MAX_PIXELS:
        raise ApiError("image_too_large", "圖片最多可有 2,000 萬像素，請先縮小圖片。")
    # 把透明區域補白、移除 metadata，統一供瀏覽器與辨識模組讀取。
    oriented = ImageOps.exif_transpose(image)
    if oriented.mode in ("RGBA", "LA") or "transparency" in oriented.info:
        rgba = oriented.convert("RGBA")
        normalized = Image.new("RGB", rgba.size, "white")
        normalized.paste(rgba, mask=rgba.getchannel("A"))
    else:
        normalized = oriented.convert("RGB")
    normalized.info.clear()
    output = io.BytesIO()
    normalized.save(output, format="PNG")
    return output.getvalue(), normalized.width, normalized.height


def _decode_upload(data):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in ALLOWED_FORMATS:
                    raise ApiError("unsupported_image", "請選擇 PNG、JPEG 或 WebP 圖片。")
                if getattr(image, "n_frames", 1) != 1:
                    raise ApiError("animated_image", "請使用單張靜態圖片，不接受動畫或多頁圖片。")
                if image.width * image.height > MAX_PIXELS:
                    raise ApiError("image_too_large", "圖片最多可有 2,000 萬像素，請先縮小圖片。")
                image.verify()
            # verify() 之後需重新開啟，load() 才能確認像素資料完整。
            with Image.open(io.BytesIO(data)) as image:
                image.load()
                return _png(image)
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise ApiError("image_too_large", "圖片最多可有 2,000 萬像素，請先縮小圖片。") from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise ApiError("invalid_image", "無法讀取這張圖片，請確認檔案完整且為 PNG、JPEG 或 WebP。") from None


def _filename(name):
    # 僅作顯示，不以使用者提供的檔名讀寫磁碟。
    if not isinstance(name, str):
        raise ValueError("檔名必須是文字。")
    name = re.split(r"[/\\]", name)[-1]
    name = "".join(c for c in name if c >= " " and c != "\x7f").strip()
    if not _valid_text(name, len(name)):
        raise ValueError("檔名含有無法讀取的字元。")
    return name[:180] or "uploaded-image"


def _safe_csv(value):
    # 避免檔名、複檢備註被試算表當成公式執行。
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    if isinstance(value, str) and value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def _csv_bytes(ballots, include_archive_path=False):
    output = io.StringIO(newline="")
    columns = ["id", "filename", "source", "created_at", "expected_classification", "expected_candidate", "expected_rule_reference",
               "analysis_classification", "analysis_candidate", "analysis_confidence", "analysis_reason",
               "analysis_engine", "analysis_rule_reference", "review_classification", "review_candidate",
               "review_note", "review_rule_reference", "reviewed_at"]
    if include_archive_path:
        columns.append("archive_image_path")
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for ballot in ballots:
        row = {field: ballot[field] for field in ("id", "filename", "source", "created_at")}
        if include_archive_path:
            row["archive_image_path"] = ballot["archive_image_path"]
        for prefix in ("expected", "analysis", "review"):
            for field, content in (ballot[prefix] or {}).items():
                key = "reviewed_at" if field == "reviewed_at" else f"{prefix}_{field}"
                if key in columns:
                    row[key] = content
        writer.writerow({key: _safe_csv(value) for key, value in row.items()})
    return output.getvalue().encode("utf-8-sig")


def _same_origin(origin, host_url):
    try:
        supplied, local = urlsplit(origin), urlsplit(host_url)
        return (
            supplied.scheme in {"http", "https"}
            and supplied.scheme == local.scheme
            and supplied.hostname == local.hostname
            and (supplied.port or (443 if supplied.scheme == "https" else 80))
            == (local.port or (443 if local.scheme == "https" else 80))
            and not (supplied.username or supplied.password or supplied.path or supplied.query or supplied.fragment)
        )
    except ValueError:
        return False


def _load_module(variable, config):
    spec = os.environ.get(variable, "")
    if not spec:
        return None
    module_name, separator, factory_name = spec.partition(":")
    if not separator or not module_name or not factory_name:
        raise RuntimeError(f"{variable} 格式必須是 module:factory。")
    factory = getattr(importlib.import_module(module_name), factory_name)
    module = factory(copy.deepcopy(config))
    if module is None:
        raise TypeError(f"{variable} 的 factory 必須回傳模組物件。")
    return module


def _module_info(module, label):
    if module is None:
        return {"name": label, "ready": False, "message": f"尚未連接{label}。"}
    ready = getattr(module, "ready", True)
    if type(ready) is not bool:
        raise TypeError(f"{label}的 ready 必須為 bool。")
    name = getattr(module, "name", type(module).__name__)
    message = getattr(module, "message", f"{label}已連接。" if ready else f"{label}尚未就緒。")
    if not _valid_text(name, 200) or not _valid_text(message, 1000):
        raise TypeError(f"{label}的 name 或 message 格式不正確。")
    return {
        "name": name,
        "ready": ready,
        "message": message,
    }


def create_app(generator: Generator | None = None, analyzer: Analyzer | None = None, config_path=None):
    root = Path(__file__).resolve().parent.parent
    config_path = Path(config_path) if config_path is not None else root / "config.json"
    project_config = json.loads(config_path.read_text(encoding="utf-8"))
    candidates = project_config.get("candidates")
    if (not isinstance(candidates, list) or len(candidates) != 3
            or any(not _valid_text(c, 100) or not c.strip() for c in candidates)):
        raise ValueError("config.json 的 candidates 必須包含三個非空名稱（每個最多 100 字）。")
    generator = generator if generator is not None else _load_module("BALLOT_GENERATOR", project_config)
    analyzer = analyzer if analyzer is not None else _load_module("BALLOT_ANALYZER", project_config)
    for module, method, label in ((generator, "generate", "生成模組"), (analyzer, "analyze", "辨識模組")):
        if module is not None and not callable(getattr(module, method, None)):
            raise TypeError(f"{label}必須提供 {method}()。")
        _module_info(module, label)

    app = Flask(__name__, template_folder=str(root / "templates"), static_folder=str(root / "static"))
    app.json.ensure_ascii = False
    # multipart 附加欄位有額外容量；圖片本身仍精確限制 10 MiB。
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES + 1024 * 1024
    app.config["MAX_FORM_MEMORY_SIZE"] = 512 * 1024
    app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1", "[::1]"]
    records, images = {}, {}
    pending_operations = 0
    store_lock = threading.RLock()
    generator_lock = threading.Lock()
    analyzer_lock = generator_lock if generator is analyzer else threading.Lock()

    def runtime_module_info(module, label):
        try:
            return _module_info(module, label)
        except Exception:
            app.logger.exception("%s狀態讀取失敗", label)
            return {"name": label, "ready": False, "message": f"{label}狀態異常，請檢查模組。"}

    def modules_info():
        return {"generator": runtime_module_info(generator, "生成模組"),
                "analyzer": runtime_module_info(analyzer, "辨識模組")}

    def record_copy(record):
        # JSON roundtrip 避免把可變字典交出、或在匯出途中被另一請求改寫。
        return json.loads(json.dumps(record, ensure_ascii=False))

    def get_record(ballot_id):
        if ballot_id not in records:
            raise ApiError("not_found", "找不到這筆選票，可能已移除或服務已重新啟動。", 404)
        return records[ballot_id]

    def add_record(data, width, height, filename, source, expected=None):
        with store_lock:
            if len(records) >= MAX_RECORDS:
                raise ApiError("session_full", "本次最多保留 100 張，請先下載完整備份，再移除不需要的紀錄。", 409)
            if sum(len(value) for value in images.values()) + len(data) > MAX_SESSION_BYTES:
                raise ApiError("session_full", "本次圖片已達記憶體上限，請先下載完整備份，再移除不需要的紀錄。", 409)
            ballot_id = uuid.uuid4().hex
            record = {
                "id": ballot_id, "filename": filename, "source": source,
                "image_url": f"/api/ballots/{ballot_id}/image", "width": width,
                "height": height, "created_at": _now(), "expected": expected,
                "analysis": None, "review": None,
            }
            records[ballot_id], images[ballot_id] = record, data
            return record_copy(record)

    def json_body():
        if not request.is_json:
            raise ApiError("invalid_request", "請以 JSON 傳送操作內容。")
        try:
            body = request.get_json()
        except (BadRequest, RecursionError):
            raise ApiError("invalid_request", "JSON 格式不正確。") from None
        if not isinstance(body, dict):
            raise ApiError("invalid_request", "操作內容必須是 JSON 物件。")
        return body

    @app.before_request
    def local_request_guard():
        # localhost 服務不接受外站送來的修改請求。
        if request.method in {"POST", "DELETE"}:
            origin = request.headers.get("Origin")
            if request.headers.get("Sec-Fetch-Site") == "cross-site" or (
                origin is not None and not _same_origin(origin, request.host_url)
            ):
                raise ApiError("origin_not_allowed", "請從本機介面操作。", 403)

    @app.before_request
    def track_mutation():
        nonlocal pending_operations
        if (request.method in {"POST", "DELETE"} and request.url_rule is not None
                and request.path.startswith("/api/")):
            with store_lock:
                pending_operations += 1
                request.environ["ballot_ui.pending_operation"] = True

    @app.teardown_request
    def finish_mutation(_error):
        nonlocal pending_operations
        with store_lock:
            # teardown 可能在保留的測試 context 再次執行，每次請求只減一次。
            if request.environ.pop("ballot_ui.pending_operation", False):
                pending_operations -= 1

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(ApiError)
    def handle_api_error(error):
        return jsonify(error={"code": error.code, "message": error.message}), error.status

    @app.errorhandler(RequestEntityTooLarge)
    def handle_upload_limit(error):
        return handle_api_error(ApiError("file_too_large", "每張圖片最多 10 MB，請先縮小檔案。", 413))

    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        return handle_api_error(ApiError("http_error", "請確認操作網址與請求格式。", error.code or 500))

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/presentation/<path:filename>")
    def presentation(filename):
        return send_from_directory(root / "presentation", filename)

    @app.get("/api/config")
    def api_config():
        return jsonify(candidates=candidates, modules=modules_info(),
                       limits={"max_upload_mb": 10, "max_pixels": MAX_PIXELS, "max_records": MAX_RECORDS},
                       version=VERSION)

    @app.get("/api/ballots")
    def list_ballots():
        with store_lock:
            return jsonify(ballots=[record_copy(value) for value in reversed(records.values())],
                           pending_operations=pending_operations)

    @app.post("/api/generate")
    def generate():
        if json_body():
            raise ApiError("invalid_request", "生成操作不接受額外參數，請傳送空 JSON 物件。")
        try:
            with generator_lock:
                if not runtime_module_info(generator, "生成模組")["ready"]:
                    raise ApiError("generator_unavailable", "尚未連接可用的生成模組，請先上傳圖片。", 503)
                result = generator.generate()
                if not isinstance(result, GeneratedBallot):
                    raise ValueError("generate() 必須回傳 GeneratedBallot。")
                expected = _expected(result.expected)
                if not isinstance(result.filename, str) or not result.filename.strip():
                    raise ValueError("filename 必須是非空文字。")
                filename = _filename(result.filename)
                # 在下一次生成前完成複製，組員可安全重用內部的 PIL 圖片。
                data, width, height = _png(result.image)
                record = add_record(data, width, height, filename, "generated", expected)
        except GeneratorUnavailable:
            raise ApiError("generator_unavailable", "生成模組目前無法使用，請先上傳圖片。", 503) from None
        except ApiError:
            raise
        except Exception:
            app.logger.exception("選票產生器失敗")
            raise ApiError("backend_error", "生成模組未能提供有效圖片，請檢查模組。", 502) from None
        return jsonify(record), 201

    @app.post("/api/upload")
    def upload():
        uploaded = request.files.get("image")
        if uploaded is None or not uploaded.filename:
            raise ApiError("missing_file", "請先選擇一張圖片。")
        data = uploaded.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ApiError("file_too_large", "每張圖片最多 10 MB，請先縮小檔案。", 413)
        if not data:
            raise ApiError("empty_file", "這個檔案是空的，請重新選擇圖片。")
        try:
            filename = _filename(uploaded.filename)
        except ValueError:
            raise ApiError("invalid_filename", "檔名含有無法讀取的字元，請重新命名後再上傳。") from None
        png, width, height = _decode_upload(data)
        return jsonify(add_record(png, width, height, filename, "uploaded")), 201

    @app.delete("/api/ballots/<ballot_id>")
    def delete_ballot(ballot_id):
        with store_lock:
            get_record(ballot_id)
            # 只釋放本次工作階段的記憶體，不讀寫使用者的原始檔案。
            del records[ballot_id]
            del images[ballot_id]
        return jsonify(id=ballot_id, deleted=True)

    @app.get("/api/ballots/<ballot_id>/image")
    def ballot_image(ballot_id):
        with store_lock:
            get_record(ballot_id)
            data = images[ballot_id]
        return send_file(io.BytesIO(data), mimetype="image/png", download_name=f"ballot-{ballot_id}.png")

    @app.post("/api/ballots/<ballot_id>/analyze")
    def analyze(ballot_id):
        with store_lock:
            get_record(ballot_id)
            data = images[ballot_id]
        try:
            with analyzer_lock:
                analyzer_info = runtime_module_info(analyzer, "辨識模組")
                if not analyzer_info["ready"]:
                    raise ApiError("engine_unavailable", "尚未連接可用的辨識模組。", 503)
                with store_lock:
                    get_record(ballot_id)
                with Image.open(io.BytesIO(data)) as image:
                    result = analyzer.analyze(image.convert("RGB"))
                analysis = _analysis(result, analyzer_info["name"])
                # 驗證與提交也在模組鎖內，較早的結果不能延後覆寫新結果。
                with store_lock:
                    record = get_record(ballot_id)
                    record["analysis"] = analysis
                    saved = record_copy(record)
        except EngineUnavailable:
            raise ApiError("engine_unavailable", "辨識模組目前無法使用，原有結果已保留。", 503) from None
        except ApiError:
            raise
        except Exception:
            app.logger.exception("辨識模組失敗或回傳格式不符")
            raise ApiError("backend_error", "辨識模組回應異常，原有結果已保留。", 502) from None
        return jsonify(saved)

    @app.post("/api/ballots/<ballot_id>/review")
    def review(ballot_id):
        body = json_body()
        classification, candidate = body.get("classification"), body.get("candidate")
        note = body.get("note", "")
        rule_reference = body.get("rule_reference", "")
        if not isinstance(classification, str) or classification not in CLASSIFICATIONS:
            raise ApiError("invalid_classification", "請選擇有效票、無效票或待人工複檢。")
        if classification != "valid":
            candidate = None
        try:
            _selection(classification, candidate)
        except ValueError as error:
            raise ApiError("invalid_candidate", str(error)) from None
        if not _valid_text(note, 500):
            raise ApiError("invalid_note", "複檢備註須為有效文字，最多 500 字。")
        if not _valid_text(rule_reference, 300):
            raise ApiError("invalid_rule_reference", "判定依據須為有效文字，最多 300 字。")
        with store_lock:
            record = get_record(ballot_id)
            record["review"] = {"classification": classification, "candidate": candidate,
                                "note": note.strip(), "rule_reference": rule_reference.strip(), "reviewed_at": _now()}
            return jsonify(record_copy(record))

    @app.get("/api/export")
    def export():
        export_format = request.args.get("format", "json")
        if export_format not in {"json", "csv", "zip"}:
            raise ApiError("invalid_format", "匯出格式僅支援 JSON、CSV 或 ZIP。")
        with store_lock:
            ballots = [record_copy(value) for value in reversed(records.values())]
            archive_images = {ballot["id"]: images[ballot["id"]] for ballot in ballots} if export_format == "zip" else {}
        if export_format == "zip":
            for ballot in ballots:
                ballot["archive_image_path"] = f"images/{ballot['id']}.png"
        payload = {"schema_version": "2.0", "exported_at": _now(), "candidates": candidates,
                   "modules": modules_info(), "ballots": ballots}
        if export_format == "json":
            data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            mime = "application/json"
        elif export_format == "csv":
            data = _csv_bytes(ballots)
            mime = "text/csv"
        else:
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("records.json", json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
                archive.writestr("records.csv", _csv_bytes(ballots, include_archive_path=True))
                for ballot in ballots:
                    archive.writestr(ballot["archive_image_path"], archive_images[ballot["id"]], compress_type=zipfile.ZIP_STORED)
            data, mime = output.getvalue(), "application/zip"
        return send_file(io.BytesIO(data), mimetype=mime, as_attachment=True,
                         download_name=f"ballot-records.{export_format}")

    return app


__all__ = ["create_app", "Analysis", "Expected", "GeneratedBallot", "GeneratorUnavailable", "EngineUnavailable", "Generator", "Analyzer"]
