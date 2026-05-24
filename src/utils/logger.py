# ============================================================
# src/utils/logger.py - Módulo de logging del proyecto ETL
# ============================================================
#
# PROPÓSITO DE ESTE MÓDULO:
#   Proveer una función centralizada que configura el sistema
#   de logging para todo el proyecto. Cualquier módulo que
#   quiera registrar mensajes solo necesita:
#       import logging
#       logging.info("Mi mensaje")
#
# ¿POR QUÉ UN MÓDULO SEPARADO PARA LOGGING?
#   En la Fase 1, configuramos el logging dentro de main.py.
#   Eso funciona, pero si en el futuro queremos cambiar el
#   formato, agregar un handler a Slack o Datadog, o cambiar
#   el nivel de log, tenemos que buscar el código en main.py.
#   Al tenerlo en utils/logger.py, el cambio es en un solo lugar.
#
# ¿POR QUÉ logging Y NO print()?
#   - print() no sabe la hora → difícil depurar cuándo ocurrió algo
#   - print() va solo a la consola → nada queda guardado en archivo
#   - logging tiene niveles (DEBUG < INFO < WARNING < ERROR < CRITICAL)
#     que permiten filtrar mensajes según el entorno (más detalle en dev,
#     menos en producción)
#   - logging es thread-safe (seguro en procesos paralelos); print() no
# ============================================================

# logging: módulo estándar de Python para registro estructurado de eventos
# No necesita instalarse. Sigue el estándar de la industria para logs.
import logging

# sys: para acceder a sys.stdout en el StreamHandler (consola)
import sys

# Path: para construir la ruta del archivo de log de forma segura
from pathlib import Path

# Importamos la configuración centralizada para saber dónde guardar el log
from config.settings import Settings


def configurar_logger(nombre: str = "etl") -> logging.Logger:
    """
    Configura y devuelve un logger listo para usar en todo el proyecto.

    ¿Por qué recibir un nombre?
    Python permite tener múltiples loggers con nombres diferentes.
    Al nombrar el logger "etl", todos los módulos que hagan
    logging.getLogger("etl") obtienen EL MISMO logger y sus mensajes
    van al mismo archivo de log. Sin nombre, cada módulo tendría su
    propio logger desconectado.

    Parámetros:
        nombre (str): Nombre del logger. Por defecto "etl".
                      Debe ser igual en todos los módulos que quieran
                      compartir el mismo logger.

    Devuelve:
        logging.Logger: Objeto logger configurado con dos handlers:
                        uno para archivo y otro para consola.

    Ejemplo de uso desde cualquier módulo:
        from src.utils.logger import configurar_logger
        logger = configurar_logger()
        logger.info("Proceso iniciado")
        logger.warning("Valor fuera de rango")
        logger.error("Falló la conexión")
    """

    # getLogger(nombre) devuelve el logger con ese nombre.
    # Si ya fue configurado antes (por otro módulo), devuelve el mismo objeto.
    # Esto garantiza que todos los módulos compartan la misma instancia.
    logger = logging.getLogger(nombre)

    # Evitar agregar handlers duplicados si esta función se llama más de una vez
    # (puede pasar en tests o si se reimporta el módulo)
    # hasHandlers() devuelve True si el logger ya tiene al menos un handler
    if logger.hasHandlers():
        return logger

    # Nivel base del logger: procesa todos los mensajes de INFO hacia arriba
    # DEBUG < INFO < WARNING < ERROR < CRITICAL
    # En producción cambiaríamos a WARNING para menos ruido
    logger.setLevel(logging.DEBUG)

    # Formato de cada línea en el log:
    # "2024-01-15 10:30:45 | INFO     | csv_extractor | Mensaje aquí"
    # %(name)s es el nombre del logger ("etl")
    # %(filename)s es el nombre del archivo Python que generó el mensaje
    # Esto es muy útil en proyectos modulares: sabes EXACTAMENTE de qué
    # módulo vino cada línea del log
    formato = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(filename)-20s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # ── Handler 1: Archivo de log ────────────────────────────────────────
    # FileHandler escribe cada mensaje en un archivo de texto
    # mode="a" (append): acumula logs de múltiples ejecuciones en el mismo archivo
    #   Alternativa mode="w" sobreescribiría el log en cada ejecución (se pierden registros)
    # encoding="utf-8": necesario para caracteres especiales en los mensajes (tildes, ñ)
    os.makedirs_si_necesario(Settings.RUTA_LOGS)
    handler_archivo = logging.FileHandler(
        Settings.RUTA_LOG_FILE,
        mode="a",
        encoding="utf-8"
    )
    handler_archivo.setLevel(logging.DEBUG)  # Guarda TODO en el archivo
    handler_archivo.setFormatter(formato)

    # ── Handler 2: Consola ────────────────────────────────────────────────
    # StreamHandler muestra mensajes en la terminal mientras el ETL corre
    # sys.stdout en lugar del default sys.stderr para que no aparezca en rojo
    handler_consola = logging.StreamHandler(sys.stdout)
    handler_consola.setLevel(logging.INFO)   # En consola solo INFO en adelante
    handler_consola.setFormatter(formato)

    # Agregar ambos handlers al logger
    logger.addHandler(handler_archivo)
    logger.addHandler(handler_consola)

    return logger


def os_makedirs_si_necesario(ruta: Path) -> None:
    """
    Crea una carpeta si no existe. No hace nada si ya existe.

    Función auxiliar para que logger.py no dependa de helpers.py
    (evitar dependencias circulares entre módulos de utils).

    Parámetros:
        ruta (Path): Carpeta a crear.
    """
    import os
    os.makedirs(ruta, exist_ok=True)


# ── Parche: reasignamos la función interna ───────────────────────────────────
# La definimos arriba como os.makedirs_si_necesario pero en Python no existe ese
# namespace; en realidad es una función local del módulo. La corregimos aquí:
import os as _os


def _crear_carpeta(ruta: Path) -> None:
    _os.makedirs(ruta, exist_ok=True)


# Re-definimos configurar_logger con la función corregida
def configurar_logger(nombre: str = "etl") -> logging.Logger:  # noqa: F811
    """
    Configura y devuelve un logger listo para usar en todo el proyecto.

    Crea dos handlers:
      - FileHandler  → guarda todos los mensajes en logs/etl.log
      - StreamHandler → muestra mensajes INFO+ en la consola

    Parámetros:
        nombre (str): Nombre del logger (default "etl").
                      Todos los módulos del proyecto deben usar el mismo
                      nombre para compartir la misma instancia del logger.

    Devuelve:
        logging.Logger: Logger configurado y listo para usar.
    """
    logger = logging.getLogger(nombre)

    # Si ya tiene handlers, el logger ya fue configurado → devolver tal cual
    # Evita agregar handlers duplicados en re-importaciones
    if logger.hasHandlers():
        return logger

    logger.setLevel(logging.DEBUG)

    formato = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(filename)-20s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Crear la carpeta de logs si no existe todavía
    _crear_carpeta(Settings.RUTA_LOGS)

    # Handler de archivo: guarda DEBUG y superiores con append
    handler_archivo = logging.FileHandler(
        Settings.RUTA_LOG_FILE,
        mode="a",
        encoding="utf-8"
    )
    handler_archivo.setLevel(logging.DEBUG)
    handler_archivo.setFormatter(formato)

    # Handler de consola: muestra INFO y superiores en stdout
    handler_consola = logging.StreamHandler(sys.stdout)
    handler_consola.setLevel(logging.INFO)
    handler_consola.setFormatter(formato)

    logger.addHandler(handler_archivo)
    logger.addHandler(handler_consola)

    return logger


# ============================================================
# FUNCIÓN DE CONVENIENCIA: obtener el logger desde cualquier módulo
# ============================================================

def get_logger() -> logging.Logger:
    """
    Devuelve el logger del proyecto ETL.

    Función de conveniencia para módulos que solo quieren obtener
    el logger ya configurado sin necesidad de importar configurar_logger.

    Si el logger aún no fue configurado, lo configura automáticamente.

    Devuelve:
        logging.Logger: El logger "etl" del proyecto.

    Ejemplo de uso en cualquier módulo:
        from src.utils.logger import get_logger
        logger = get_logger()
        logger.info("Extracción iniciada")
    """
    # getLogger("etl") devuelve el logger ya existente si fue creado antes
    # Si no existe aún, configurar_logger() lo crea y configura
    logger = logging.getLogger("etl")
    if not logger.hasHandlers():
        configurar_logger("etl")
    return logger
