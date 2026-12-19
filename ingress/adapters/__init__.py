"""V1 file adapters and read-only future adapter interface."""
from .base import InputAdapter, ReadOnlyIntegrationAdapter
from .csv_adapter import CSVAdapter
from .excel_adapter import ExcelAdapter

__all__ = ["InputAdapter", "ReadOnlyIntegrationAdapter", "CSVAdapter", "ExcelAdapter"]
