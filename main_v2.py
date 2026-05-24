# ============================================================
# main_v2.py - ETL de Ventas Retail (FASE 2: Versión Modular)
# ============================================================
#
# DIFERENCIA CON main.py (Fase 1):
#   - Fase 1: toda la lógica en un solo script (~400 líneas)
#   - Fase 2: lógica distribuida en módulos especializados
#             este archivo es solo el ORQUESTADOR (director)
#
# RESPONSABILIDAD DE ESTE ARCHIVO:
#   Coordinar el flujo del ETL importando y usando las clases
#   de cada capa. NO contiene lógica de negocio: solo llama a
#   los módulos en el orden correcto y maneja los errores globales.
#
# PATRÓN DE DISEÑO: Layered Architecture (Arquitectura por Capas)
#   ┌─────────────────────────────────────┐
#   │  main_v2.py  (Orquestador)          │
#   ├─────────────┬───────────────────────┤
#   │  EXTRACT    │ csv_extractor.py      │
#   │             │ api_extractor.py      │
#   │             │ db_extractor.py       │
#   ├─────────────┼───────────────────────┤
#   │  TRANSFORM  │ cleaners.py           │
#   │             │ validators.py         │
#   │             │ transformers.py       │
#   ├─────────────┼───────────────────────┤
#   │  LOAD       │ db_loader.py          │
#   ├─────────────┴───────────────────────┤
#   │  UTILS      │ logger.py             │
#   │             │ helpers.py            │
#   ├─────────────┴───────────────────────┤
#   │  CONFIG     │ settings.py           │
#   └─────────────────────────────────────┘
#
# PARA EJECUTAR:
#   venv\Scripts\python.exe main_v2.py             ← ejecución normal
#   venv\Scripts\python.exe main_v2.py --dry-run   ← simulación sin escribir nada
# ============================================================

# datetime: para registrar el tiempo de inicio y calcular la duración total
from datetime import datetime

# sys: para sys.exit() en caso de error crítico no recuperable
import sys

# argparse: módulo estándar para parsear argumentos desde la línea de comandos
# Permite pasar flags como --dry-run sin tener que editar el código
# Es la forma idiomática en Python (alternativa: sys.argv, pero más verboso)
import argparse

# ── Importaciones de los módulos del proyecto ────────────────────────────────
# Cada import trae la clase responsable de su capa del ETL.
# Al leer estos imports queda claro qué hace cada módulo sin entrar al código.

# Configuración centralizada: rutas, URLs, parámetros globales
from config.settings import Settings

# Capa UTILS: logger y herramientas de uso transversal
from src.utils.logger  import configurar_logger, get_logger
from src.utils.helpers import verificar_archivos_entrada, imprimir_separador

# Capa EXTRACT: cada extractor sabe cómo leer su tipo de fuente
from src.extract.csv_extractor import CSVExtractor
from src.extract.api_extractor import APIExtractor
from src.extract.db_extractor  import DBExtractor

# Capa TRANSFORM: tres responsabilidades separadas
from src.transform.cleaners     import DataCleaner      # quita basura
from src.transform.validators   import DataValidator    # verifica correctitud
from src.transform.transformers import DataTransformer  # aplica lógica de negocio

# Capa LOAD: persiste los resultados
from src.load.db_loader import DBLoader


def ejecutar_etl(dry_run: bool = False) -> bool:
    """
    Función principal que orquesta el pipeline ETL completo.

    Coordina las tres fases (Extract → Transform → Load) usando
    las clases de cada módulo. Cada fase está en su propio bloque
    try/except para identificar exactamente dónde falla el pipeline.

    Parámetros:
        dry_run (bool): Si es True, ejecuta Extract y Transform completos
                        pero la fase Load NO escribe nada en disco ni BD.
                        Muestra en el log exactamente qué se escribiría.
                        Default False = ejecución real.

    Devuelve:
        bool: True si el ETL completó exitosamente.
              False si hubo algún error crítico.
    """
    # ── Inicialización ────────────────────────────────────────────────────
    tiempo_inicio = datetime.now()

    # Configurar el logger PRIMERO: cualquier mensaje después de esta línea
    # queda registrado tanto en consola como en logs/etl.log
    configurar_logger("etl")
    logger = get_logger()

    logger.info("=" * 60)
    modo_txt = "DRY-RUN (simulación)" if dry_run else "EJECUCIÓN REAL"
    logger.info(f"ETL DE VENTAS RETAIL - FASE 2  [{modo_txt}]")
    logger.info("=" * 60)
    logger.info(f"Directorio base: {Settings.RUTA_BASE}")

    # ── Pre-verificación: comprobar que los archivos de entrada existen ───
    # Verificar ANTES de empezar evita procesar parcialmente y fallar a la mitad
    imprimir_separador("PRE-VERIFICACIÓN")
    archivos_ok = verificar_archivos_entrada(
        Settings.RUTA_CSV_LIMA,
        Settings.RUTA_CSV_BOGOTA,
        Settings.RUTA_DB_CATALOGO,
    )
    if not archivos_ok:
        logger.critical(
            "Faltan archivos de entrada. "
            "Ejecuta preparar_datos.py primero y vuelve a intentarlo."
        )
        return False

    logger.info("Archivos de entrada verificados ✓")

    # ══════════════════════════════════════════════════════════════════════
    # FASE 1: EXTRACT
    # ══════════════════════════════════════════════════════════════════════
    imprimir_separador("FASE 1: EXTRACT")

    try:
        # ── 1a. Extraer archivos CSV de ventas ────────────────────────────
        # CSVExtractor encapsula: manejo de encoding, errores de lectura,
        # validación de archivo vacío, y logging detallado
        csv_extractor = CSVExtractor(encoding="utf-8")

        # extraer_multiples() lee varios CSVs de una vez y omite los que fallan
        # recibe una lista de tuplas (ruta, nombre_descriptivo)
        dataframes_ventas = csv_extractor.extraer_multiples([
            (Settings.RUTA_CSV_LIMA,   "Lima"),
            (Settings.RUTA_CSV_BOGOTA, "Bogotá"),
        ])

        if not dataframes_ventas:
            logger.critical("[EXTRACT] No se pudo leer ningún CSV de ventas. Abortando.")
            return False

        # ── 1b. Extraer tipos de cambio desde la API ──────────────────────
        # APIExtractor maneja: timeout, errores HTTP, fallback a tasas de respaldo
        api_extractor = APIExtractor()
        tasas_cambio  = api_extractor.obtener_tipos_de_cambio()

        # ── 1c. Extraer catálogo de productos desde SQLite ─────────────────
        # DBExtractor maneja: creación del engine, errores de SQL, lazy connection
        db_extractor = DBExtractor(Settings.get_connection_string_catalogo())
        df_catalogo  = db_extractor.extraer_tabla("productos")

        logger.info("─── FASE 1 completada exitosamente ───────────────────")

    except Exception as e:
        logger.critical(f"[EXTRACT] Error irrecuperable: {e}")
        return False

    # ══════════════════════════════════════════════════════════════════════
    # FASE 2: TRANSFORM
    # ══════════════════════════════════════════════════════════════════════
    imprimir_separador("FASE 2: TRANSFORM")

    try:
        # ── 2a. LIMPIEZA: unificar, eliminar nulos y duplicados ────────────
        # DataCleaner agrupa las tres operaciones de "limpieza estructural"
        cleaner = DataCleaner(
            columnas_criticas=Settings.COLUMNAS_CRITICAS,
            columna_id=Settings.COLUMNA_ID_VENTA
        )
        # limpiar_pipeline() es el método conveniente que encadena:
        # unificar() → eliminar_nulos_criticos() → eliminar_duplicados()
        df = cleaner.limpiar_pipeline(dataframes_ventas)

        # ── 2b. VALIDACIÓN: verificar tipos y rangos ───────────────────────
        # DataValidator convierte tipos y descarta filas con datos inválidos
        validator = DataValidator()

        # Construimos el conjunto de monedas válidas desde las tasas obtenidas
        # (no hardcodeamos {"PEN", "COP"} porque en el futuro puede haber más)
        monedas_validas = set(tasas_cambio.keys())

        # validar_pipeline() encadena:
        # parsear_fechas() → convertir_numericos() → validar_monedas()
        df = validator.validar_pipeline(df, monedas_validas)

        # ── 2c. TRANSFORMACIÓN: conversión, enriquecimiento y KPIs ────────
        # DataTransformer aplica la lógica de negocio sobre datos ya limpios
        transformer = DataTransformer()

        # Paso 1: Convertir todos los precios y montos a USD
        df = transformer.convertir_a_usd(df, tasas_cambio)

        # Paso 2: Agregar nombre y categoría del producto desde el catálogo
        df = transformer.enriquecer_con_catalogo(df, df_catalogo)

        # Paso 3: Calcular KPIs (devuelve un dict de DataFrames)
        kpis = transformer.calcular_kpis(df)

        logger.info("─── FASE 2 completada exitosamente ───────────────────")

    except Exception as e:
        logger.critical(f"[TRANSFORM] Error irrecuperable: {e}")
        return False

    # ══════════════════════════════════════════════════════════════════════
    # FASE 3: LOAD
    # ══════════════════════════════════════════════════════════════════════
    imprimir_separador("FASE 3: LOAD")

    try:
        # DBLoader recibe dry_run: en True simula la carga, en False la ejecuta real
        # Así el código de Load es IDÉNTICO en ambos modos; solo cambia el comportamiento interno
        loader = DBLoader(Settings.get_connection_string_salida(), dry_run=dry_run)

        # Cargar ventas procesadas a la tabla principal
        loader.cargar_ventas(df)

        # Cargar cada KPI como tabla separada (para BI)
        loader.cargar_kpis(kpis)

        # Exportar CSV para uso en Excel / herramientas externas
        loader.exportar_csv(df)

        logger.info("─── FASE 3 completada exitosamente ───────────────────")

    except Exception as e:
        logger.critical(f"[LOAD] Error irrecuperable: {e}")
        return False

    # ── Resumen final ──────────────────────────────────────────────────────
    loader.registrar_resumen(df, kpis, tiempo_inicio)
    return True


# ============================================================
# PUNTO DE ENTRADA
# ============================================================
# Si el ETL falla, sys.exit(1) devuelve código de error al sistema operativo.
# Útil cuando este script es llamado desde un scheduler (como Windows Task Scheduler)
# que puede alertar automáticamente si el proceso termina con código ≠ 0.

if __name__ == "__main__":

    # argparse: parsea los argumentos que el usuario escribe en la terminal
    # ArgumentParser crea el objeto que define qué argumentos acepta el script
    parser = argparse.ArgumentParser(
        description="ETL de Ventas Retail — procesa CSVs de sucursales y carga en SQLite.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  Ejecución normal (escribe en BD y CSV):
    venv\\Scripts\\python.exe main_v2.py

  Simulación (muestra qué haría, sin escribir nada):
    venv\\Scripts\\python.exe main_v2.py --dry-run
        """
    )

    # add_argument() define un argumento aceptado por el script
    # "--dry-run": flag opcional (empieza con --)
    # action="store_true": si el flag está presente → dry_run=True; si no → False
    #   Es más limpio que action="store" + type=bool que requiere "--dry-run true"
    # help: texto que aparece al correr "python main_v2.py --help"
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        dest="dry_run",           # nombre de la variable en args.dry_run
        help="Simula el ETL completo sin escribir nada en disco ni base de datos."
    )

    # parse_args() lee sys.argv (los argumentos reales de la terminal) y
    # devuelve un objeto Namespace con los valores de cada argumento
    args = parser.parse_args()

    # Ejecutar el ETL pasando el flag dry_run que el usuario eligió
    exito = ejecutar_etl(dry_run=args.dry_run)
    sys.exit(0 if exito else 1)
