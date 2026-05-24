# ============================================================
# src/extract/db_extractor.py - Extractor de datos desde bases de datos
# ============================================================
#
# PROPÓSITO DE ESTE MÓDULO:
#   Leer datos desde bases de datos relacionales (SQLite, PostgreSQL,
#   MySQL, etc.) usando SQLAlchemy como capa de abstracción.
#
# ¿POR QUÉ SQLALCHEMY Y NO sqlite3 DIRECTAMENTE?
#   sqlite3 es el módulo estándar de Python para SQLite, pero está
#   atado a SQLite. SQLAlchemy es un ORM (Object-Relational Mapper)
#   que funciona con SQLite, PostgreSQL, MySQL, SQL Server y más.
#   Si el día de mañana el ERP de la empresa migra a PostgreSQL,
#   solo cambiamos la cadena de conexión en settings.py.
#   El código de este extractor no cambia nada.
#
# ORM vs SQL CRUDO:
#   En este módulo usamos "SQL crudo" (raw SQL) con text() en lugar
#   del ORM de SQLAlchemy. Razón: para ETLs, las consultas SQL son
#   más claras y directas que el ORM. El ORM brilla más en aplicaciones
#   web donde se construyen consultas dinámicamente.
# ============================================================

# pandas: para convertir el resultado de una consulta SQL a DataFrame
# pd.read_sql() es la función clave que conecta SQL con pandas
import pandas as pd

# sqlalchemy: para crear el "engine" (motor de conexión) a la base de datos
# create_engine: función que crea la conexión según la cadena de conexión
# text: envuelve strings SQL para que SQLAlchemy los trate de forma segura
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

# Path: para validar que el archivo .db existe antes de conectar
from pathlib import Path

from config.settings import Settings
from src.utils.logger import get_logger
from src.utils.helpers import medir_tiempo

logger = get_logger()


class DBExtractor:
    """
    Clase responsable de extraer datos desde bases de datos relacionales.

    Usa SQLAlchemy como capa de abstracción para que el código sea
    independiente del tipo de base de datos (SQLite, PostgreSQL, etc.).

    Atributos:
        connection_string (str): Cadena de conexión de SQLAlchemy.
                                  Formato SQLite: "sqlite:///ruta/al/archivo.db"
                                  Formato PostgreSQL: "postgresql://user:pass@host/db"
        engine: Motor de conexión creado por SQLAlchemy (se crea al conectar).

    Ejemplo de uso:
        extractor = DBExtractor("sqlite:///data/raw/catalogo.db")
        df = extractor.extraer_tabla("productos")
    """

    def __init__(self, connection_string: str = None):
        """
        Inicializa el extractor con la cadena de conexión.

        Parámetros:
            connection_string (str): Cadena de conexión SQLAlchemy.
                                     Si es None, usa la del catálogo en Settings.
        """
        self.connection_string = connection_string or Settings.get_connection_string_catalogo()
        # El engine se crea bajo demanda en _obtener_engine()
        # No lo creamos aquí para no hacer la conexión hasta que sea necesaria
        # (Patrón Lazy Initialization: inicializar solo cuando se necesite)
        self._engine = None
        logger.debug(f"[DBExtractor] Inicializado → {self.connection_string}")

    def _obtener_engine(self):
        """
        Crea y devuelve el engine de SQLAlchemy (solo una vez).

        Método "privado" (prefijo _) porque es un detalle de implementación
        que no debería llamarse desde fuera de la clase.

        Patrón Singleton aplicado al engine: si ya existe, lo reutilizamos.
        Crear un nuevo engine en cada consulta sería muy costoso porque
        abre y cierra la conexión a la base de datos cada vez.

        Devuelve:
            Engine: Motor de conexión SQLAlchemy listo para usar.
        """
        if self._engine is None:
            logger.debug(f"[DBExtractor] Creando engine de conexión...")

            # Para SQLite verificamos que el archivo exista
            # Para otros motores (PostgreSQL), la verificación la hace el servidor
            if self.connection_string.startswith("sqlite:///"):
                # Extraer la ruta del archivo de la cadena de conexión
                ruta_db = self.connection_string.replace("sqlite:///", "")
                if not Path(ruta_db).exists():
                    raise FileNotFoundError(
                        f"Base de datos SQLite no encontrada: {ruta_db}\n"
                        f"Ejecuta preparar_datos.py primero."
                    )

            # create_engine() crea el motor pero NO abre la conexión todavía
            # La conexión se abre cuando se ejecuta la primera consulta
            self._engine = create_engine(self.connection_string)

        return self._engine

    @medir_tiempo
    def extraer_tabla(self, nombre_tabla: str) -> pd.DataFrame:
        """
        Lee una tabla completa de la base de datos y la devuelve como DataFrame.

        Equivale a: SELECT * FROM nombre_tabla

        Parámetros:
            nombre_tabla (str): Nombre exacto de la tabla en la base de datos.

        Devuelve:
            pd.DataFrame: Contenido completo de la tabla.

        Lanza:
            FileNotFoundError: Si el archivo .db no existe.
            SQLAlchemyError: Si la tabla no existe o hay error de consulta.
        """
        logger.info(f"[DBExtractor] Leyendo tabla: '{nombre_tabla}'")

        try:
            engine = self._obtener_engine()

            # pd.read_sql() ejecuta la consulta y devuelve un DataFrame directamente
            # Es más conveniente que: engine.execute() + pd.DataFrame(resultado)
            # text() es necesario en SQLAlchemy 2.0+ para queries como strings
            df = pd.read_sql(
                sql=text(f"SELECT * FROM {nombre_tabla}"),
                con=engine
            )

            logger.info(
                f"[DBExtractor] '{nombre_tabla}': "
                f"{len(df)} filas × {len(df.columns)} columnas"
            )
            return df

        except SQLAlchemyError as e:
            logger.error(f"[DBExtractor] Error al leer tabla '{nombre_tabla}': {e}")
            raise

        except Exception as e:
            logger.error(f"[DBExtractor] Error inesperado: {e}")
            raise

    @medir_tiempo
    def extraer_con_query(self, query: str) -> pd.DataFrame:
        """
        Ejecuta una consulta SQL personalizada y devuelve el resultado como DataFrame.

        Útil cuando necesitamos solo algunas columnas, aplicar filtros,
        o hacer joins dentro de la base de datos antes de traer los datos.

        Ejemplo:
            df = extractor.extraer_con_query(
                "SELECT id_producto, nombre FROM productos WHERE categoria = 'Electrónica'"
            )

        Parámetros:
            query (str): Consulta SQL a ejecutar.

        Devuelve:
            pd.DataFrame: Resultado de la consulta.
        """
        logger.info(f"[DBExtractor] Ejecutando query personalizado...")
        logger.debug(f"[DBExtractor] SQL: {query[:100]}...")  # Solo primeros 100 chars

        try:
            engine = self._obtener_engine()
            df = pd.read_sql(sql=text(query), con=engine)
            logger.info(f"[DBExtractor] Query devolvió {len(df)} filas")
            return df

        except SQLAlchemyError as e:
            logger.error(f"[DBExtractor] Error en query: {e}")
            raise
