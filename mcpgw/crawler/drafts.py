import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolDraft:
    """Bir IDL metodundan/endpoint'inden çıkarılmış ham araç tanımı (henüz açıklama zenginleştirilmemiş)."""

    name: str
    source_doc: str  # IDL yorumu / OpenAPI summary+description
    input_schema: dict[str, Any]
    binding: dict[str, Any]
    mutating: bool = False
    output_hint: dict[str, Any] = field(default_factory=dict)  # LLM'e bağlam: cevap şeması (özet)

    @property
    def source_hash(self) -> str:
        """IDL tarafında anlamlı bir değişiklik olup olmadığını anlamak için."""
        blob = json.dumps([self.source_doc, self.input_schema, self.binding, self.output_hint], sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:16]


def snake(name: str) -> str:
    s = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", name)
    s = re.sub(r"[^a-zA-Z0-9]+", "_", s)
    return s.strip("_").lower()


MUTATING_VERBS = ("create", "update", "delete", "cancel", "add", "remove", "set", "post", "put", "patch")


def looks_mutating(name: str) -> bool:
    return snake(name).split("_")[0] in MUTATING_VERBS
