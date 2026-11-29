from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .gtid import difference, format_set, parse


Code = Annotated[str, Field(min_length=1, max_length=45, pattern=r"^[A-Z0-9][A-Z0-9._-]*$")]
GTIDText = Annotated[str, Field(max_length=12_000)]


class StrictRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AppliedManifest(StrictRecord):
    node: Code
    executed: GTIDText

    @field_validator("executed")
    @classmethod
    def canonical_executed(cls, value: str) -> str:
        return format_set(parse(value))


class LogManifest(AppliedManifest):
    purged: GTIDText

    @field_validator("purged")
    @classmethod
    def canonical_purged(cls, value: str) -> str:
        return format_set(parse(value))

    @model_validator(mode="after")
    def purged_must_have_been_executed(self):
        if difference(parse(self.purged), parse(self.executed)):
            raise ValueError("purged GTIDs must be a subset of executed GTIDs")
        return self


class Payload(StrictRecord):
    handoff: Code
    source: LogManifest
    replica: AppliedManifest
    donors: list[LogManifest] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def require_distinct_nodes(self):
        nodes = [self.source.node, self.replica.node, *(donor.node for donor in self.donors)]
        if len(nodes) != len(set(nodes)):
            raise ValueError("source, replica and donor node names must be distinct")
        return self
