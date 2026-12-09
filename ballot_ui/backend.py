"""介面與組員模組的交界。候選人索引固定為 0、1、2。"""

from dataclasses import dataclass
from typing import Literal, Protocol

from PIL import Image


Classification = Literal["valid", "invalid", "uncertain"]
ExpectedClassification = Literal["valid", "invalid"]


@dataclass(frozen=True)
class Expected:
    """生成模組提供的已知標籤；沒有標籤時使用 None。"""

    classification: ExpectedClassification
    candidate: int | None = None
    rule_reference: str = ""


@dataclass(frozen=True)
class Analysis:
    """uncertain 表示待人工複檢，不是法定票種。"""

    classification: Classification
    candidate: int | None = None
    confidence: float | None = None
    reason: str = ""
    engine: str = ""
    rule_reference: str = ""


@dataclass(frozen=True)
class GeneratedBallot:
    image: Image.Image
    expected: Expected | None = None
    filename: str = "generated-ballot.png"


class GeneratorUnavailable(Exception):
    """生成模組目前無法使用。"""


class EngineUnavailable(Exception):
    """辨識模組無法使用時，介面保留原有判讀狀態。"""


class Generator(Protocol):
    """同步生成一張圖片；介面會在下一次呼叫前保存圖片與標註。"""

    name: str
    ready: bool
    message: str

    def generate(self) -> GeneratedBallot: ...


class Analyzer(Protocol):
    """接收 RGB 圖片並同步回傳結果；介面依序驗證與保存結果。"""

    name: str
    ready: bool
    message: str

    def analyze(self, image: Image.Image) -> Analysis: ...
