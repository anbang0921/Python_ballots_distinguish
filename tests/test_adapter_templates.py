"""用原始串接範本測試工廠與 API；色塊及固定回覆不代表辨識準確率。"""

import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import types
import unittest
import uuid
from unittest.mock import patch

from PIL import Image

from ballot_ui import Analysis, Expected, GeneratedBallot, create_app


ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "examples" / "adapter_templates"
TRASH = shutil.which("trash")


def load_template(filename, module_name):
    """直接執行交付範本的原文，避免測試另一份手寫 adapter。"""
    path = TEMPLATES / filename
    module = types.ModuleType(module_name)
    module.__file__ = str(path)
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), module.__dict__)
    return module


class AdapterTemplateTests(unittest.TestCase):
    def setUp(self):
        suffix = uuid.uuid4().hex
        self.generator_name = f"_adapter_test_generator_{suffix}"
        self.analyzer_name = f"_adapter_test_analyzer_{suffix}"
        self.generator = load_template("generator_adapter.py.template", self.generator_name)
        self.analyzer = load_template("analyzer_adapter.py.template", self.analyzer_name)
        modules = patch.dict(sys.modules, {
            self.generator_name: self.generator, self.analyzer_name: self.analyzer,
        })
        environment = patch.dict(os.environ, {
            "BALLOT_GENERATOR": f"{self.generator_name}:create_generator",
            "BALLOT_ANALYZER": f"{self.analyzer_name}:create_analyzer",
        })
        modules.start()
        environment.start()
        self.addCleanup(modules.stop)
        self.addCleanup(environment.stop)

    def connect(self, generate_one, analyze_one):
        self.generator._connect_generator = lambda config: generate_one
        self.analyzer._connect_analyzer = lambda config: analyze_one
        return self.start_client()

    def start_client(self):
        # 故意不傳 generator/analyzer 參數，確認環境變數的工廠路徑可用。
        app = create_app()
        app.testing = True
        app.logger.disabled = True
        return app.test_client()

    def generate(self, client):
        response = client.post("/api/generate", json={})
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def analyze(self, client, ballot):
        response = client.post(f"/api/ballots/{ballot['id']}/analyze")
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def test_unfilled_templates_stop_startup(self):
        with self.assertRaisesRegex(NotImplementedError, "_connect_generator"):
            create_app()
        self.generator._connect_generator = lambda config: lambda: Image.new("RGB", (4, 3), "white")
        with self.assertRaisesRegex(NotImplementedError, "_connect_analyzer"):
            create_app()

    def test_connectors_must_return_callables(self):
        self.generator._connect_generator = lambda config: None
        self.analyzer._connect_analyzer = lambda config: lambda image: Analysis("invalid")
        with self.assertRaisesRegex(TypeError, "_connect_generator"):
            create_app()
        self.generator._connect_generator = lambda config: lambda: Image.new("RGB", (4, 3), "white")
        self.analyzer._connect_analyzer = lambda config: None
        with self.assertRaisesRegex(TypeError, "_connect_analyzer"):
            create_app()

    def test_both_factories_map_dicts_and_keep_zero_confidence(self):
        source = Image.new("RGBA", (5, 4), (20, 80, 130, 255))
        received = []

        def analyze_one(image):
            received.append((image.mode, image.size, image.getpixel((0, 0))))
            image.paste("black", (0, 0, 5, 4))
            return {"classification": "valid", "candidate": 0, "confidence": 0.0,
                    "reason": "測試固定回覆", "rule_reference": "辨識介面測試依據"}

        client = self.connect(lambda: {
            "image": source, "filename": "組員回傳.png",
            "expected": {"classification": "valid", "candidate": 2, "rule_reference": "生成標註測試依據"},
        }, analyze_one)
        config = client.get("/api/config").get_json()
        self.assertTrue(config["modules"]["generator"]["ready"])
        self.assertTrue(config["modules"]["analyzer"]["ready"])
        self.assertEqual(config["modules"]["generator"]["name"], self.generator.GeneratorAdapter.name)
        self.assertEqual(config["modules"]["analyzer"]["name"], self.analyzer.AnalyzerAdapter.name)
        ballot = self.generate(client)
        original_preview = client.get(ballot["image_url"]).data
        reviewed = client.post(f"/api/ballots/{ballot['id']}/review", json={
            "classification": "valid", "candidate": 1, "note": "測試複檢資料",
        }).get_json()
        result = self.analyze(client, ballot)
        self.assertEqual(result["filename"], "組員回傳.png")
        self.assertEqual(result["analysis"]["candidate"], 0)
        self.assertEqual(result["analysis"]["confidence"], 0.0)
        self.assertEqual(result["analysis"]["engine"], self.analyzer.AnalyzerAdapter.name)
        self.assertEqual(result["analysis"]["rule_reference"], "辨識介面測試依據")
        self.assertEqual(result["expected"]["candidate"], 2)
        self.assertEqual(result["expected"]["rule_reference"], "生成標註測試依據")
        self.assertEqual(result["review"], reviewed["review"])
        self.assertEqual(received, [("RGB", (5, 4), (20, 80, 130))])
        self.assertEqual(client.get(ballot["image_url"]).data, original_preview)
        self.assertEqual(source.getpixel((0, 0)), (20, 80, 130, 255))

    def test_pil_only_generation_has_no_invented_label(self):
        source = Image.new("RGB", (7, 3), "red")
        client = self.connect(lambda: source, lambda image: {
            "classification": "uncertain", "reason": "測試固定回覆",
        })
        ballot = self.generate(client)
        self.assertEqual(ballot["filename"], "generated-ballot.png")
        self.assertIsNone(ballot["expected"])
        source.paste("blue", (0, 0, 7, 3))
        with Image.open(io.BytesIO(client.get(ballot["image_url"]).data)) as preview:
            self.assertEqual(preview.getpixel((0, 0)), (255, 0, 0))
        result = self.analyze(client, ballot)
        self.assertEqual(result["analysis"]["classification"], "uncertain")
        self.assertIsNone(result["analysis"]["confidence"])

    def test_existing_result_dataclasses_pass_through_templates(self):
        expected = Expected("invalid", rule_reference="標註介面測試依據")
        analysis = Analysis("invalid", confidence=0, reason="測試固定回覆",
                            engine="測試模組名稱", rule_reference="辨識介面測試依據")
        source = Image.new("RGB", (4, 6), "green")
        client = self.connect(lambda: GeneratedBallot(source, expected, "typed-result.png"), lambda image: analysis)
        ballot = self.generate(client)
        result = self.analyze(client, ballot)
        self.assertEqual(result["filename"], "typed-result.png")
        self.assertEqual(result["expected"], {
            "classification": "invalid", "candidate": None, "rule_reference": expected.rule_reference,
        })
        self.assertEqual(result["analysis"], {
            "classification": "invalid", "candidate": None, "confidence": 0,
            "reason": analysis.reason, "engine": analysis.engine, "rule_reference": analysis.rule_reference,
        })

    @unittest.skipUnless(TRASH, "路徑測試需要 trash 指令，以便將測試檔移入垃圾桶。")
    def test_string_and_pathlike_images_are_loaded_from_real_files(self):
        directory = ROOT / "output" / f"adapter-template-tests-{uuid.uuid4().hex}"
        directory.mkdir(parents=True)

        def recycle_fixture():
            # 不用 TemporaryDirectory 自動刪除；只將本測試建立的資料夾移入垃圾桶。
            subprocess.run([TRASH, str(directory)], check=True, capture_output=True, text=True, timeout=15)

        self.addCleanup(recycle_fixture)
        path = directory / "測試色塊.png"
        Image.new("RGB", (6, 2), (30, 60, 90)).save(path, "PNG")
        original_file = path.read_bytes()
        raw_values = [str(path), path, {"image": path, "filename": "mapped-name.png"}]
        for raw in raw_values:
            with self.subTest(output_type=type(raw).__name__):
                client = self.connect(lambda raw=raw: raw, lambda image: {"classification": "invalid"})
                ballot = self.generate(client)
                self.assertEqual(ballot["filename"], "mapped-name.png" if isinstance(raw, dict) else path.name)
                self.assertEqual((ballot["width"], ballot["height"]), (6, 2))
                self.assertIsNone(ballot["expected"])
                self.assertEqual(self.analyze(client, ballot)["analysis"]["classification"], "invalid")
                with Image.open(io.BytesIO(client.get(ballot["image_url"]).data)) as preview:
                    self.assertEqual(preview.getpixel((0, 0)), (30, 60, 90))
        self.assertEqual(path.read_bytes(), original_file)

    def test_factory_configs_stay_independent_through_real_templates(self):
        received = {}

        def connect_generator(config):
            received["generator"] = config
            config["candidates"][0] = "生成器自己的設定"
            return lambda: Image.new("RGB", (3, 2), "white")

        def connect_analyzer(config):
            received["analyzer"] = config
            return lambda image: {"classification": "invalid"}

        self.generator._connect_generator = connect_generator
        self.analyzer._connect_analyzer = connect_analyzer
        client = self.start_client()
        candidates = client.get("/api/config").get_json()["candidates"]
        self.assertNotEqual(received["generator"]["candidates"], candidates)
        self.assertEqual(received["analyzer"]["candidates"], candidates)
        received["analyzer"]["candidates"][1] = "辨識器自己的設定"
        self.assertEqual(client.get("/api/config").get_json()["candidates"], candidates)
        self.analyze(client, self.generate(client))


if __name__ == "__main__":
    unittest.main()
