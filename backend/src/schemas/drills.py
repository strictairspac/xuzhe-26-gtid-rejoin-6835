from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.domain.acceptance import CopyKind
from src.domain.gtid import format_set, parse
from src.domain.inputs import Code


class DrillCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    drill_no: Code
    instance: Code
    label: str = Field(min_length=1, max_length=100)


class CopySubmit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: CopyKind
    content: str = Field(min_length=1, max_length=12_000)
    instance: Code | None = None

    @field_validator("content")
    @classmethod
    def canonical_gtid(cls, value: str) -> str:
        # 同一集合的不同写法（大小写、区间顺序、重叠相邻）规范化后一致，不误报冲突
        return format_set(parse(value))
