"""產票、校正和辨識都使用同一份票面座標，格線包含兩端點。"""
import json
from pathlib import Path

CONFIG = json.loads(Path(__file__).with_name("config.json").read_text(encoding="utf-8"))
BALLOT = CONFIG["ballot"]
WIDTH, HEIGHT = BALLOT["width"], BALLOT["height"]
COLUMNS = BALLOT["candidate_columns"]
STAMP_RADIUS = BALLOT["stamp_radius"]
