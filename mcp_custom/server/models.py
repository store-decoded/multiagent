# catalog_models.py
"""Typed, validated representation of catalog.yaml."""
from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class JoinDef(BaseModel):
    table: str
    alias: str
    type: str = "LEFT JOIN"
    on: str


class RelationshipDef(BaseModel):
    alias: str
    joins: dict[str, JoinDef] = Field(default_factory=dict)

class GoldenQuery(BaseModel):
    base: str
    description: str
    use_joins: list[str] = Field(default_factory=list)
    select: dict[str, str]                       # output_name -> sql_expr
    filterable: list[str] = Field(default_factory=list)
    order_by: str = ""
    date_column: str = ""
    group_by: list[str] = Field(default_factory=list)   # ← ADD: grouped metrics
    aggregate: bool = False       

class ColumnDef(BaseModel):
    name: str
    type: str = ""
    description: str = ""


class TableDef(BaseModel):
    name: str
    description: str = ""
    keywords: list[str] = Field(default_factory=list)
    columns: list[ColumnDef] = Field(default_factory=list)


class Catalog(BaseModel):
    schema_name: str = Field("public", alias="schema")
    relationships: dict[str, RelationshipDef] = Field(default_factory=dict)
    golden_queries: dict[str, GoldenQuery] = Field(default_factory=dict)
    tables: list[TableDef] = Field(default_factory=list)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "Catalog":
        with open(path, encoding="utf-8") as f:
            return cls.model_validate(yaml.safe_load(f) or {})

    def table(self, name: str) -> TableDef | None:
        return next((t for t in self.tables if t.name == name), None)