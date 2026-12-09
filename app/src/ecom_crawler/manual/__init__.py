"""Generic manual collector (experimental line, SPEC-127).

Independent from the product rule path: manual-v0 documents carry
user-defined fields and are dispatched by schema version at load/run time.
"""

from ecom_crawler.manual.schema import (
    SCHEMA_KIND,
    SCHEMA_VERSION,
    ManualDocument,
    ManualSchemaError,
    SchemaIssue,
    empty_document,
    load_document,
    validate_document,
)

__all__ = [
    "SCHEMA_KIND",
    "SCHEMA_VERSION",
    "ManualDocument",
    "ManualSchemaError",
    "SchemaIssue",
    "empty_document",
    "load_document",
    "validate_document",
]
