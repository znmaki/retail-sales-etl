# src/extract/__init__.py
# Expone las clases del paquete extract para importaciones más cortas.
# En lugar de: from src.extract.csv_extractor import CSVExtractor
# Se puede usar: from src.extract import CSVExtractor
from src.extract.csv_extractor import CSVExtractor
from src.extract.api_extractor import APIExtractor
from src.extract.db_extractor  import DBExtractor
