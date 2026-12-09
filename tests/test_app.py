"""測試模組交界；替身只回傳預設資料，不實作選票判定。"""

import csv
import io
import json
import os
import sys
import threading
import types
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from unittest.mock import patch

from PIL import Image

from ballot_ui import (
    Analysis, EngineUnavailable, Expected, GeneratedBallot,
    GeneratorUnavailable, create_app,
)
from ballot_ui import _filename
import ballot_ui


class StubGenerator:
    """僅用於測試輸入輸出，圖片是 30 × 20 的白色方塊。"""

    name = "test-generator"
    ready = True
    message = "test only"

    def __init__(self):
        self.expected = None
        self.filename = "generated-ballot.png"
        self.failure = None

    def generate(self):
        if self.failure:
            raise self.failure
        return GeneratedBallot(Image.new("RGB", (30, 20), "white"), self.expected, self.filename)


class StubAnalyzer:
    """僅測資料傳遞，classification 由各測試直接指定。"""

    name = "test-analyzer"
    ready = True
    message = "test only"

    def __init__(self):
        self.result = Analysis("valid", candidate=0, confidence=0.0, reason="測試資料")
        self.seen_image = None
        self.failure = None

    def analyze(self, image):
        if self.failure:
            raise self.failure
        self.seen_image = image.copy()
        return self.result


class BallotApiTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {"BALLOT_GENERATOR": "", "BALLOT_ANALYZER": ""})
        environment.start()
        self.addCleanup(environment.stop)
        self.client = self.make_client()

    def make_client(self, generator=None, analyzer=None):
        app = create_app(generator=generator, analyzer=analyzer)
        app.testing = True
        app.logger.disabled = True
        return app.test_client()

    def generate(self, client):
        response = client.post("/api/generate", json={})
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def upload(self, data=None, filename="選票.png", client=None):
        if data is None:
            stream = io.BytesIO()
            Image.new("RGB", (30, 20), "white").save(stream, "PNG")
            data = stream.getvalue()
        response = (client or self.client).post("/api/upload", data={"image": (io.BytesIO(data), filename)})
        # 大型 multipart 的 WSGI 輸入流由測試 client 建立，需由測試方關閉。
        self.addCleanup(response.request.environ["wsgi.input"].close)
        return response

    def connected(self):
        generator, analyzer = StubGenerator(), StubAnalyzer()
        return generator, analyzer, self.make_client(generator, analyzer)

    def test_modules_connect_independently(self):
        for has_generator, has_analyzer in ((False, False), (True, False), (False, True), (True, True)):
            with self.subTest(generator=has_generator, analyzer=has_analyzer):
                client = self.make_client(StubGenerator() if has_generator else None,
                                          StubAnalyzer() if has_analyzer else None)
                config = client.get("/api/config").get_json()
                self.assertNotIn("engine", config)
                self.assertEqual(config["modules"]["generator"]["ready"], has_generator)
                self.assertEqual(config["modules"]["analyzer"]["ready"], has_analyzer)
                response = client.post("/api/generate", json={})
                self.assertEqual(response.status_code, 201 if has_generator else 503)
                if not has_generator:
                    self.assertEqual(response.get_json()["error"]["code"], "generator_unavailable")
                    self.assertEqual(client.get("/api/ballots").get_json()["ballots"], [])
                ballot = self.upload(client=client).get_json()
                response = client.post(f"/api/ballots/{ballot['id']}/analyze")
                self.assertEqual(response.status_code, 200 if has_analyzer else 503)
                if not has_analyzer:
                    self.assertEqual(response.get_json()["error"]["code"], "engine_unavailable")
                    self.assertIsNone(client.get("/api/ballots").get_json()["ballots"][0]["analysis"])

    def test_config_uses_project_candidates_and_limits(self):
        config = self.client.get("/api/config").get_json()
        self.assertEqual(config["candidates"], ["1號 候選人A", "2號 候選人B", "3號 候選人C"])
        self.assertEqual(config["limits"]["max_upload_mb"], 10)
        self.assertEqual(config["version"], "2.1.0")

    def test_generated_record_preserves_module_label_filename_and_reference(self):
        generator = StubGenerator()
        client = self.make_client(generator=generator)
        for expected in (None, Expected("valid", 2, "測試用依據 A"), Expected("invalid", rule_reference="測試用依據 B")):
            with self.subTest(expected=expected):
                generator.expected = expected
                generator.filename = "../組員提供.png"
                ballot = self.generate(client)
                self.assertEqual(ballot["filename"], "組員提供.png")
                self.assertIsNone(ballot["analysis"])
                self.assertIsNone(ballot["review"])
                if expected is None:
                    self.assertIsNone(ballot["expected"])
                else:
                    self.assertEqual(ballot["expected"]["classification"], expected.classification)
                    self.assertEqual(ballot["expected"]["candidate"], expected.candidate)
                    self.assertEqual(ballot["expected"]["rule_reference"], expected.rule_reference)
                response = client.get(ballot["image_url"])
                self.assertEqual(response.mimetype, "image/png")
                with Image.open(io.BytesIO(response.data)) as image:
                    self.assertEqual(image.size, (30, 20))

    def test_invalid_expected_labels_are_rejected_without_creating_records(self):
        generator = StubGenerator()
        client = self.make_client(generator=generator)
        for expected in (Expected("uncertain"), Expected("valid"), Expected("valid", True),
                         Expected("invalid", 0), Expected("invalid", rule_reference="x" * 301)):
            with self.subTest(expected=expected):
                generator.expected = expected
                self.assertEqual(client.post("/api/generate", json={}).status_code, 502)
        self.assertEqual(client.get("/api/ballots").get_json()["ballots"], [])

    def test_environment_factories_receive_config_and_can_be_used_separately(self):
        module = types.ModuleType("ballot_test_factories")
        received = []
        module.generator = lambda config: (received.append(config), StubGenerator())[1]
        module.analyzer = lambda config: (received.append(config), StubAnalyzer())[1]
        with patch.dict(sys.modules, {module.__name__: module}):
            for variable, attribute in (("BALLOT_GENERATOR", "generator"), ("BALLOT_ANALYZER", "analyzer")):
                with patch.dict(os.environ, {variable: f"{module.__name__}:{attribute}"}):
                    config = self.make_client().get("/api/config").get_json()
                    self.assertTrue(config["modules"][attribute]["ready"])
        self.assertEqual(len(received), 2)
        self.assertEqual(received[0]["candidates"], received[1]["candidates"])

    def test_invalid_modules_fail_startup_without_fallback(self):
        for variable in ("BALLOT_GENERATOR", "BALLOT_ANALYZER"):
            with patch.dict(os.environ, {variable: "no_such_ballot_module:build"}):
                with self.assertRaises(ModuleNotFoundError):
                    create_app()
            with patch.dict(os.environ, {variable: "missing_factory"}):
                with self.assertRaisesRegex(RuntimeError, "module:factory"):
                    create_app()
        with self.assertRaises(TypeError):
            create_app(generator=object())
        with self.assertRaises(TypeError):
            create_app(analyzer=object())
        generator = StubGenerator()
        generator.ready = "yes"
        with self.assertRaises(TypeError):
            create_app(generator=generator)

    def test_generate_accepts_only_empty_json(self):
        client = self.make_client(generator=StubGenerator())
        for body in ({"scenario": "valid"}, {"candidate": 0}, []):
            with self.subTest(body=body):
                self.assertEqual(client.post("/api/generate", json=body).status_code, 400)
        self.assertEqual(client.post("/api/generate", data="{bad", content_type="application/json").status_code, 400)
        self.assertEqual(client.post("/api/generate", data="{}").status_code, 400)

    def test_upload_is_decoded_and_has_no_expected_label(self):
        response = self.upload(filename="../../外部選票.png")
        self.assertEqual(response.status_code, 201)
        ballot = response.get_json()
        self.assertEqual(ballot["filename"], "外部選票.png")
        self.assertEqual((ballot["width"], ballot["height"]), (30, 20))
        self.assertEqual(ballot["source"], "uploaded")
        self.assertIsNone(ballot["expected"])
        self.assertIsNone(ballot["analysis"])
        self.assertEqual(_filename("C:\\fakepath\\外部選票.png"), "外部選票.png")

    def test_exif_orientation_and_transparency_are_normalized(self):
        image = Image.new("RGB", (20, 30), "white")
        exif = image.getexif()
        exif[274] = 6
        data = io.BytesIO()
        image.save(data, "JPEG", exif=exif)
        ballot = self.upload(data.getvalue(), "rotated.jpg").get_json()
        self.assertEqual((ballot["width"], ballot["height"]), (30, 20))
        image = Image.new("RGBA", (3, 3), (0, 0, 0, 0))
        data = io.BytesIO()
        image.save(data, "PNG")
        ballot = self.upload(data.getvalue(), "transparent.png").get_json()
        response = self.client.get(ballot["image_url"])
        with Image.open(io.BytesIO(response.data)) as normalized:
            self.assertEqual(normalized.getpixel((0, 0)), (255, 255, 255))
            self.assertNotIn("exif", normalized.info)

    def test_invalid_empty_and_unsupported_files_are_rejected(self):
        self.assertEqual(self.client.post("/api/upload").status_code, 400)
        for data in (b"", b"<script>fake image</script>"):
            self.assertEqual(self.upload(data).status_code, 400)
        data = io.BytesIO()
        Image.new("RGB", (2, 2)).save(data, "GIF")
        response = self.upload(data.getvalue(), "renamed.png")
        self.assertEqual(response.get_json()["error"]["code"], "unsupported_image")
        self.assertEqual(self.client.get("/api/ballots").get_json()["ballots"], [])

    def test_upload_and_pixel_limits_reject_without_storing(self):
        response = self.upload(b"x" * (10 * 1024 * 1024 + 1))
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.get_json()["error"]["code"], "file_too_large")
        with patch("ballot_ui.MAX_PIXELS", 100):
            response = self.upload()
        self.assertEqual(response.get_json()["error"]["code"], "image_too_large")
        self.assertEqual(self.client.get("/api/ballots").get_json()["ballots"], [])

    def test_analyzer_receives_image_and_preserves_zero_confidence_and_reference(self):
        analyzer = StubAnalyzer()
        analyzer.result = Analysis("valid", candidate=0, confidence=0.0, rule_reference="測試用依據")
        client = self.make_client(analyzer=analyzer)
        ballot = self.upload(client=client).get_json()
        result = client.post(f"/api/ballots/{ballot['id']}/analyze").get_json()["analysis"]
        self.assertEqual(result["candidate"], 0)
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(result["engine"], "test-analyzer")
        self.assertEqual(result["rule_reference"], "測試用依據")
        self.assertEqual(analyzer.seen_image.size, (30, 20))
        self.assertEqual(analyzer.seen_image.mode, "RGB")

    def test_analysis_accepts_uncertain_as_review_state(self):
        analyzer = StubAnalyzer()
        analyzer.result = Analysis("uncertain", reason="測試用待複檢狀態")
        client = self.make_client(analyzer=analyzer)
        ballot = self.upload(client=client).get_json()
        response = client.post(f"/api/ballots/{ballot['id']}/analyze")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["analysis"]["classification"], "uncertain")
        self.assertIsNone(response.get_json()["analysis"]["candidate"])

    def test_bad_analysis_preserves_previous_result(self):
        _, analyzer, client = self.connected()
        ballot = self.upload(client=client).get_json()
        url = f"/api/ballots/{ballot['id']}/analyze"
        original = client.post(url).get_json()["analysis"]
        results = [Analysis("valid"), Analysis("valid", candidate=True), Analysis("invalid", candidate=1),
                   Analysis("uncertain", confidence=float("nan")), Analysis("valid", candidate=0, confidence=1.1),
                   Analysis("valid", candidate=0, confidence=True), Analysis("other"),
                   Analysis("invalid", rule_reference="x" * 301), Analysis("invalid", rule_reference=None),
                   {"classification": "valid", "candidate": 0}]
        for result in results:
            analyzer.result = result
            with self.subTest(result=result):
                self.assertEqual(client.post(url).status_code, 502)
                self.assertEqual(client.get("/api/ballots").get_json()["ballots"][0]["analysis"], original)

    def test_unavailable_or_unready_modules_preserve_records(self):
        generator, analyzer, client = self.connected()
        ballot = self.generate(client)
        original = client.post(f"/api/ballots/{ballot['id']}/analyze").get_json()
        for unavailable in (True, False):
            generator.failure = GeneratorUnavailable() if unavailable else None
            analyzer.failure = EngineUnavailable() if unavailable else None
            generator.ready = analyzer.ready = unavailable
            response = client.post("/api/generate", json={})
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.get_json()["error"]["code"], "generator_unavailable")
            response = client.post(f"/api/ballots/{ballot['id']}/analyze")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.get_json()["error"]["code"], "engine_unavailable")
            self.assertEqual(client.get("/api/ballots").get_json()["ballots"], [original])

    def test_review_preserves_system_result_and_expected_label(self):
        generator, analyzer, client = self.connected()
        generator.expected = Expected("valid", 1, "原標註依據")
        ballot = self.generate(client)
        original = client.post(f"/api/ballots/{ballot['id']}/analyze").get_json()
        reviewed = client.post(f"/api/ballots/{ballot['id']}/review", json={
            "classification": "invalid", "candidate": 2, "note": "測試複檢紀錄", "rule_reference": "複檢依據",
        }).get_json()
        self.assertEqual(reviewed["analysis"], original["analysis"])
        self.assertEqual(reviewed["expected"], original["expected"])
        self.assertEqual(reviewed["review"]["classification"], "invalid")
        self.assertIsNone(reviewed["review"]["candidate"])
        self.assertEqual(reviewed["review"]["rule_reference"], "複檢依據")
        analyzer.result = Analysis("uncertain", reason="測試用待複檢狀態")
        rerun = client.post(f"/api/ballots/{ballot['id']}/analyze").get_json()
        self.assertEqual(rerun["review"], reviewed["review"])

    def test_review_works_without_modules_and_reference_is_optional(self):
        ballot = self.upload().get_json()
        response = self.client.post(f"/api/ballots/{ballot['id']}/review",
                                    json={"classification": "valid", "candidate": 2})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.get_json()["analysis"])
        self.assertEqual(response.get_json()["review"]["candidate"], 2)
        self.assertEqual(response.get_json()["review"]["rule_reference"], "")

    def test_invalid_reviews_do_not_mutate_record(self):
        ballot = self.upload().get_json()
        url = f"/api/ballots/{ballot['id']}/review"
        bodies = [{"classification": "valid"}, {"classification": "valid", "candidate": 3},
                  {"classification": "valid", "candidate": False}, {"classification": "other"},
                  {"classification": []}, {"classification": "invalid", "note": "x" * 501},
                  {"classification": "invalid", "note": None},
                  {"classification": "invalid", "rule_reference": "x" * 301},
                  {"classification": "invalid", "rule_reference": None}]
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.client.post(url, json=body).status_code, 400)
        self.assertIsNone(self.client.get("/api/ballots").get_json()["ballots"][0]["review"])

    def test_history_and_json_export_preserve_order_and_fields(self):
        first = self.upload().get_json()
        second = self.upload().get_json()
        history = self.client.get("/api/ballots").get_json()["ballots"]
        self.assertEqual([b["id"] for b in history], [second["id"], first["id"]])
        response = self.client.get("/api/export?format=json")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        exported = json.loads(response.data)
        self.assertEqual(exported["ballots"], history)
        self.assertEqual(exported["schema_version"], "2.0")
        self.assertEqual(exported["modules"], self.client.get("/api/config").get_json()["modules"])
        self.assertNotIn("engine", exported)
        self.assertEqual(self.client.get("/api/export?format=xml").status_code, 400)

    def test_csv_and_json_keep_references_and_block_csv_formulas(self):
        generator, analyzer, client = self.connected()
        generator.expected = Expected("valid", 0, "標註依據")
        generator.filename = "=formula.png"
        analyzer.result = Analysis("valid", 0, 0.0, rule_reference="辨識依據")
        ballot = self.generate(client)
        client.post(f"/api/ballots/{ballot['id']}/analyze")
        client.post(f"/api/ballots/{ballot['id']}/review", json={
            "classification": "valid", "candidate": 0, "note": "@測試公式", "rule_reference": "=複檢依據",
        })
        response = client.get("/api/export?format=csv")
        row = list(csv.DictReader(io.StringIO(response.data.decode("utf-8-sig"))))[0]
        self.assertEqual(row["filename"], "'=formula.png")
        self.assertEqual(row["review_note"], "'@測試公式")
        self.assertEqual(row["analysis_confidence"], "0.0")
        self.assertEqual(row["analysis_candidate"], "0")
        self.assertEqual(row["expected_rule_reference"], "標註依據")
        self.assertEqual(row["analysis_rule_reference"], "辨識依據")
        self.assertEqual(row["review_rule_reference"], "'=複檢依據")
        record = json.loads(client.get("/api/export?format=json").data)["ballots"][0]
        self.assertEqual(record["expected"]["rule_reference"], "標註依據")
        self.assertEqual(record["analysis"]["rule_reference"], "辨識依據")
        self.assertEqual(record["review"]["rule_reference"], "=複檢依據")

    def test_session_count_and_memory_limits_preserve_existing_records(self):
        with patch("ballot_ui.MAX_RECORDS", 1):
            first = self.upload().get_json()
            self.assertEqual(self.upload().status_code, 409)
        self.assertEqual(self.client.get("/api/ballots").get_json()["ballots"][0]["id"], first["id"])
        with patch("ballot_ui.MAX_SESSION_BYTES", 1):
            self.assertEqual(self.upload().status_code, 409)

    def test_app_instances_do_not_share_records(self):
        self.upload()
        fresh = self.make_client()
        self.assertEqual(fresh.get("/api/ballots").get_json()["ballots"], [])
        self.assertEqual(len(self.client.get("/api/ballots").get_json()["ballots"]), 1)

    def test_missing_record_returns_json_error(self):
        for path in ("/image", "/analyze", "/review"):
            url = "/api/ballots/missing" + path
            response = self.client.get(url) if path == "/image" else self.client.post(url, json={"classification": "invalid"})
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.get_json()["error"]["code"], "not_found")

    def test_cross_site_mutation_is_rejected(self):
        client = self.make_client(generator=StubGenerator())
        response = client.post("/api/generate", json={}, headers={"Origin": "https://example.com"})
        self.assertEqual(response.status_code, 403)
        response = client.post("/api/generate", json={}, headers={"Origin": "http://localhost"})
        self.assertEqual(response.status_code, 201)

    def test_untrusted_host_and_presentation_path_traversal_are_rejected(self):
        response = self.client.get("/api/config", headers={"Host": "outside.example"})
        self.assertEqual(response.status_code, 400)
        response = self.client.get("/presentation/../config.json")
        self.assertEqual(response.status_code, 404)

    def test_malformed_origins_are_json_errors_and_delete_is_protected(self):
        ballot = self.upload().get_json()
        for origin in ("http://[", "https://localhost", "http://localhost:81", "http://user@localhost",
                       "http://localhost/path", "null", ""):
            with self.subTest(origin=origin):
                response = self.client.delete(f"/api/ballots/{ballot['id']}", headers={"Origin": origin})
                self.assertEqual(response.status_code, 403)
                self.assertEqual(response.get_json()["error"]["code"], "origin_not_allowed")
        response = self.client.delete(f"/api/ballots/{ballot['id']}", headers={"Origin": "http://localhost:80"})
        self.assertEqual(response.status_code, 200)

    def test_invalid_unicode_review_cannot_poison_history_or_exports(self):
        ballot = self.upload().get_json()
        url = f"/api/ballots/{ballot['id']}/review"
        original = self.client.post(url, json={"classification": "valid", "candidate": 0, "note": "原有紀錄"}).get_json()
        for field, code in (("note", "invalid_note"), ("rule_reference", "invalid_rule_reference")):
            body = json.dumps({"classification": "invalid", field: "\ud800"}, ensure_ascii=True)
            response = self.client.post(url, data=body, content_type="application/json")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.get_json()["error"]["code"], code)
        self.assertEqual(self.client.get("/api/ballots").get_json()["ballots"], [original])
        for format in ("json", "csv", "zip"):
            self.assertEqual(self.client.get(f"/api/export?format={format}").status_code, 200)

    def test_excessively_nested_json_is_rejected(self):
        body = '{"note":' + '[' * 1200 + '0' + ']' * 1200 + '}'
        response = self.client.post("/api/generate", data=body, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "invalid_request")

    def test_module_unicode_errors_are_rejected_before_storing(self):
        generator, analyzer, client = self.connected()
        generator.expected = Expected("invalid", rule_reference="\ud800")
        self.assertEqual(client.post("/api/generate", json={}).status_code, 502)
        generator.expected = None
        generator.filename = "\ud800.png"
        self.assertEqual(client.post("/api/generate", json={}).status_code, 502)
        self.assertEqual(client.get("/api/ballots").get_json()["ballots"], [])
        ballot = self.upload(client=client).get_json()
        analyzer.result = Analysis("invalid", reason="\ud800")
        self.assertEqual(client.post(f"/api/ballots/{ballot['id']}/analyze").status_code, 502)
        self.assertEqual(client.get("/api/ballots").get_json()["ballots"], [ballot])

    def test_dataclass_subclasses_cannot_leak_extra_fields_into_records(self):
        @dataclass(frozen=True)
        class ExtendedExpected(Expected):
            debug: object = None

        @dataclass(frozen=True)
        class ExtendedAnalysis(Analysis):
            debug: object = None

        generator, analyzer, client = self.connected()
        generator.expected = ExtendedExpected("invalid", debug=object())
        analyzer.result = ExtendedAnalysis("invalid", debug=object())
        ballot = self.generate(client)
        result = client.post(f"/api/ballots/{ballot['id']}/analyze").get_json()
        self.assertNotIn("debug", result["expected"])
        self.assertNotIn("debug", result["analysis"])
        self.assertEqual(client.get("/api/export?format=json").status_code, 200)

    def test_runtime_module_metadata_failure_does_not_block_upload_or_export(self):
        generator, analyzer, client = self.connected()
        generator.message = "\ud800"
        analyzer.ready = "invalid"
        config = client.get("/api/config").get_json()
        self.assertFalse(config["modules"]["generator"]["ready"])
        self.assertFalse(config["modules"]["analyzer"]["ready"])
        ballot = self.upload(client=client).get_json()
        self.assertEqual(client.post("/api/generate", json={}).status_code, 503)
        self.assertEqual(client.post(f"/api/ballots/{ballot['id']}/analyze").status_code, 503)
        self.assertEqual(client.get("/api/export?format=zip").status_code, 200)

    def test_factories_cannot_mutate_each_others_config(self):
        module = types.ModuleType("ballot_mutating_factory")
        received = []

        def generator(config):
            config["candidates"][0] = "modified by generator"
            return StubGenerator()

        def analyzer(config):
            received.append(config["candidates"][0])
            return StubAnalyzer()

        module.generator, module.analyzer = generator, analyzer
        with patch.dict(sys.modules, {module.__name__: module}), patch.dict(os.environ, {
            "BALLOT_GENERATOR": module.__name__ + ":generator", "BALLOT_ANALYZER": module.__name__ + ":analyzer",
        }):
            config = self.make_client().get("/api/config").get_json()
        self.assertEqual(config["candidates"][0], "1號 候選人A")
        self.assertEqual(received, ["1號 候選人A"])

    def test_parallel_analysis_commits_in_module_call_order(self):
        first_validating, release, second_called = threading.Event(), threading.Event(), threading.Event()

        class SequentialAnalyzer(StubAnalyzer):
            calls = 0

            def analyze(self, image):
                self.calls += 1
                if self.calls == 2:
                    second_called.set()
                return Analysis("invalid", reason=f"call-{self.calls}")

        client = self.make_client(analyzer=SequentialAnalyzer())
        app = client.application
        ballot = self.upload(client=client).get_json()
        original = ballot_ui._analysis

        def delayed_validation(value, name):
            if value.reason == "call-1":
                first_validating.set()
                if not release.wait(3):
                    raise RuntimeError("test timed out")
            return original(value, name)

        def analyze():
            return app.test_client().post(f"/api/ballots/{ballot['id']}/analyze")

        with patch("ballot_ui._analysis", side_effect=delayed_validation), ThreadPoolExecutor(max_workers=2) as pool:
            try:
                first = pool.submit(analyze)
                self.assertTrue(first_validating.wait(3))
                second = pool.submit(analyze)
                second_called.wait(0.1)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=3).status_code, 200)
            self.assertEqual(second.result(timeout=3).status_code, 200)
        stored = client.get("/api/ballots").get_json()["ballots"][0]
        self.assertEqual(stored["analysis"]["reason"], "call-2")

    def test_parallel_generation_snapshots_reused_pil_images(self):
        first_normalizing, release, second_called = threading.Event(), threading.Event(), threading.Event()

        class ReusingGenerator(StubGenerator):
            def __init__(self):
                super().__init__()
                self.image = Image.new("RGB", (3, 3))
                self.calls = 0

            def generate(self):
                self.calls += 1
                self.image.paste("red" if self.calls == 1 else "blue", (0, 0, 3, 3))
                if self.calls == 2:
                    second_called.set()
                return GeneratedBallot(self.image, filename=f"call-{self.calls}.png")

        client = self.make_client(generator=ReusingGenerator())
        app, original = client.application, ballot_ui._png

        def delayed_normalization(image):
            if not first_normalizing.is_set():
                first_normalizing.set()
                if not release.wait(3):
                    raise RuntimeError("test timed out")
            return original(image)

        with patch("ballot_ui._png", side_effect=delayed_normalization), ThreadPoolExecutor(max_workers=2) as pool:
            try:
                first = pool.submit(lambda: app.test_client().post("/api/generate", json={}))
                self.assertTrue(first_normalizing.wait(3))
                second = pool.submit(lambda: app.test_client().post("/api/generate", json={}))
                second_called.wait(0.1)
            finally:
                release.set()
            first_record = first.result(timeout=3).get_json()
            second_record = second.result(timeout=3).get_json()
        for record, expected in ((first_record, (255, 0, 0)), (second_record, (0, 0, 255))):
            with Image.open(io.BytesIO(client.get(record["image_url"]).data)) as image:
                self.assertEqual(image.getpixel((0, 0)), expected)

    def test_review_and_export_remain_available_during_analysis(self):
        entered, release = threading.Event(), threading.Event()

        class WaitingAnalyzer(StubAnalyzer):
            def analyze(self, image):
                entered.set()
                if not release.wait(3):
                    raise RuntimeError("test timed out")
                return Analysis("invalid", reason="test result")

        client = self.make_client(analyzer=WaitingAnalyzer())
        app = client.application
        ballot = self.upload(client=client).get_json()
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                future = pool.submit(lambda: app.test_client().post(f"/api/ballots/{ballot['id']}/analyze"))
                self.assertTrue(entered.wait(3))
                reviewed = client.post(f"/api/ballots/{ballot['id']}/review", json={"classification": "valid", "candidate": 1}).get_json()
                exported = json.loads(client.get("/api/export?format=json").data)["ballots"][0]
                self.assertEqual(exported["review"], reviewed["review"])
                self.assertIsNone(exported["analysis"])
            finally:
                release.set()
            response = future.result(timeout=3)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["review"], reviewed["review"])

    def test_delete_during_analysis_returns_not_found_without_resurrection(self):
        entered, release = threading.Event(), threading.Event()

        class WaitingAnalyzer(StubAnalyzer):
            def analyze(self, image):
                entered.set()
                if not release.wait(3):
                    raise RuntimeError("test timed out")
                return Analysis("invalid")

        client = self.make_client(analyzer=WaitingAnalyzer())
        app = client.application
        ballot = self.upload(client=client).get_json()
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                future = pool.submit(lambda: app.test_client().post(f"/api/ballots/{ballot['id']}/analyze"))
                self.assertTrue(entered.wait(3))
                response = client.delete(f"/api/ballots/{ballot['id']}")
                self.assertEqual(response.get_json(), {"id": ballot["id"], "deleted": True})
                self.assertEqual(client.get(ballot["image_url"]).status_code, 404)
            finally:
                release.set()
            response = future.result(timeout=3)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.get_json()["error"]["code"], "not_found")
        self.assertEqual(client.get("/api/ballots").get_json()["ballots"], [])

    def test_delete_releases_session_capacity(self):
        with patch("ballot_ui.MAX_RECORDS", 1):
            first = self.upload().get_json()
            self.assertEqual(self.upload().status_code, 409)
            self.assertEqual(self.client.delete(f"/api/ballots/{first['id']}").status_code, 200)
            self.assertEqual(self.upload().status_code, 201)
        self.assertEqual(self.client.delete(f"/api/ballots/{first['id']}").status_code, 404)

    def test_concurrent_uploads_do_not_exceed_session_limit(self):
        app = self.client.application
        barrier = threading.Barrier(2)

        def upload():
            barrier.wait(timeout=3)
            return self.upload(client=app.test_client()).status_code

        with patch("ballot_ui.MAX_RECORDS", 1), ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.submit(upload), pool.submit(upload)
            self.assertEqual(sorted([first.result(timeout=3), second.result(timeout=3)]), [201, 409])
        self.assertEqual(len(self.client.get("/api/ballots").get_json()["ballots"]), 1)

    def test_zip_contains_records_and_safe_image_paths(self):
        ballot = self.upload(filename="../../=選票.png").get_json()
        self.client.post(f"/api/ballots/{ballot['id']}/review", json={"classification": "invalid", "note": "匯出測試"})
        expected_image = self.client.get(ballot["image_url"]).data
        response = self.client.get("/api/export?format=zip")
        self.assertEqual(response.mimetype, "application/zip")
        self.assertIn("ballot-records.zip", response.headers["Content-Disposition"])
        image_path = f"images/{ballot['id']}.png"
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(set(archive.namelist()), {"records.json", "records.csv", image_path})
            record = json.loads(archive.read("records.json"))["ballots"][0]
            row = list(csv.DictReader(io.StringIO(archive.read("records.csv").decode("utf-8-sig"))))[0]
            self.assertEqual(record["archive_image_path"], image_path)
            self.assertEqual(row["archive_image_path"], image_path)
            self.assertEqual(row["filename"], "'=選票.png")
            self.assertEqual(archive.read(image_path), expected_image)
            self.assertEqual(record["review"]["note"], "匯出測試")
        plain_record = json.loads(self.client.get("/api/export?format=json").data)["ballots"][0]
        self.assertNotIn("archive_image_path", plain_record)
        plain_csv = self.client.get("/api/export?format=csv").data.decode("utf-8-sig")
        self.assertNotIn("archive_image_path", next(csv.reader(io.StringIO(plain_csv))))

    def test_zip_snapshot_survives_concurrent_delete(self):
        ballot = self.upload().get_json()
        image_data = self.client.get(ballot["image_url"]).data
        started, release = threading.Event(), threading.Event()
        original = ballot_ui._csv_bytes

        def delayed_csv(*args, **kwargs):
            started.set()
            if not release.wait(3):
                raise RuntimeError("test timed out")
            return original(*args, **kwargs)

        app = self.client.application
        with patch("ballot_ui._csv_bytes", side_effect=delayed_csv), ThreadPoolExecutor(max_workers=1) as pool:
            try:
                future = pool.submit(lambda: app.test_client().get("/api/export?format=zip"))
                self.assertTrue(started.wait(3))
                self.assertEqual(self.client.delete(f"/api/ballots/{ballot['id']}").status_code, 200)
            finally:
                release.set()
            response = future.result(timeout=3)
        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            record = json.loads(archive.read("records.json"))["ballots"][0]
            self.assertEqual(archive.read(record["archive_image_path"]), image_data)
        self.assertEqual(self.client.get("/api/ballots").get_json()["ballots"], [])

    def test_pending_snapshot_covers_generation_until_record_is_committed(self):
        entered, release = threading.Event(), threading.Event()

        class WaitingGenerator(StubGenerator):
            def generate(self):
                entered.set()
                if not release.wait(3):
                    raise RuntimeError("test timed out")
                return super().generate()

        client = self.make_client(generator=WaitingGenerator())
        app = client.application
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                future = pool.submit(lambda: app.test_client().post("/api/generate", json={}))
                self.assertTrue(entered.wait(3))
                snapshot = client.get("/api/ballots").get_json()
                self.assertEqual(snapshot, {"ballots": [], "pending_operations": 1})
            finally:
                release.set()
            response = future.result(timeout=3)
        self.assertEqual(response.status_code, 201)
        snapshot = client.get("/api/ballots").get_json()
        self.assertEqual(snapshot["pending_operations"], 0)
        self.assertEqual(snapshot["ballots"], [response.get_json()])

    def test_pending_snapshot_counts_queued_analysis(self):
        entered, release, second_registered = threading.Event(), threading.Event(), threading.Event()

        class WaitingAnalyzer(StubAnalyzer):
            def analyze(self, image):
                entered.set()
                if not release.wait(3):
                    raise RuntimeError("test timed out")
                return Analysis("invalid")

        client = self.make_client(analyzer=WaitingAnalyzer())
        app = client.application
        from flask import request

        @app.before_request
        def observe_second_request():
            if request.headers.get("X-Test-Second"):
                second_registered.set()

        ballot = self.upload(client=client).get_json()
        with ThreadPoolExecutor(max_workers=2) as pool:
            try:
                first = pool.submit(lambda: app.test_client().post(f"/api/ballots/{ballot['id']}/analyze"))
                self.assertTrue(entered.wait(3))
                second = pool.submit(lambda: app.test_client().post(
                    f"/api/ballots/{ballot['id']}/analyze", headers={"X-Test-Second": "1"},
                ))
                self.assertTrue(second_registered.wait(3))
                snapshot = client.get("/api/ballots").get_json()
                self.assertEqual(snapshot["pending_operations"], 2)
                self.assertIsNone(snapshot["ballots"][0]["analysis"])
            finally:
                release.set()
            self.assertEqual(first.result(timeout=3).status_code, 200)
            self.assertEqual(second.result(timeout=3).status_code, 200)
        snapshot = client.get("/api/ballots").get_json()
        self.assertEqual(snapshot["pending_operations"], 0)
        self.assertEqual(snapshot["ballots"][0]["analysis"]["classification"], "invalid")

    def test_pending_tracking_also_covers_upload_review_and_delete(self):
        from flask import request

        for operation in ("upload", "review", "delete"):
            with self.subTest(operation=operation):
                entered, release = threading.Event(), threading.Event()
                client = self.make_client()
                app = client.application

                @app.before_request
                def pause_test_write():
                    if request.headers.get("X-Test-Pause"):
                        entered.set()
                        if not release.wait(3):
                            raise RuntimeError("test timed out")

                ballot = self.upload(client=client).get_json()

                def mutate():
                    writer = app.test_client()
                    headers = {"X-Test-Pause": "1"}
                    if operation == "upload":
                        data = io.BytesIO()
                        Image.new("RGB", (3, 2), "white").save(data, "PNG")
                        return writer.post("/api/upload", headers=headers,
                                           data={"image": (io.BytesIO(data.getvalue()), "test.png")})
                    if operation == "review":
                        return writer.post(f"/api/ballots/{ballot['id']}/review", headers=headers,
                                           json={"classification": "invalid"})
                    return writer.delete(f"/api/ballots/{ballot['id']}", headers=headers)

                with ThreadPoolExecutor(max_workers=1) as pool:
                    try:
                        future = pool.submit(mutate)
                        self.assertTrue(entered.wait(3))
                        self.assertEqual(client.get("/api/ballots").get_json()["pending_operations"], 1)
                    finally:
                        release.set()
                    self.assertIn(future.result(timeout=3).status_code, (200, 201))
                self.assertEqual(client.get("/api/ballots").get_json()["pending_operations"], 0)

    def test_pending_errors_and_repeated_teardown_do_not_leave_counts(self):
        with self.client as client:
            for options in ({"json": {}}, {"data": "bad", "content_type": "application/json"},
                            {"json": {}, "headers": {"Origin": "http://["}}):
                self.assertIn(client.post("/api/generate", **options).status_code, (400, 403, 503))
                self.assertEqual(client.get("/api/ballots").get_json()["pending_operations"], 0)
        self.assertEqual(self.client.get("/api/ballots").get_json()["pending_operations"], 0)

        def raise_unhandled():
            raise RuntimeError("test unhandled failure")

        app = self.client.application
        with patch.dict(app.view_functions, {"generate": raise_unhandled}):
            with self.assertRaisesRegex(RuntimeError, "test unhandled failure"):
                self.client.post("/api/generate", json={})
        self.assertEqual(self.client.get("/api/ballots").get_json()["pending_operations"], 0)


if __name__ == "__main__":
    unittest.main()
