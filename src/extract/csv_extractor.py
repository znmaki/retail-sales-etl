# ============================================================
# src/extract/csv_extractor.py - Extractor de archivos CSV
# ============================================================
#
# PROPÓSITO DE ESTE MÓDULO:
#   Encapsular toda la lógica para leer archivos CSV del
#   sistema de archivos local y convertirlos en DataFrames.
#
# ¿POR QUÉ UNA CLASE Y NO FUNCIONES SUELTAS?
#   La clase CSVExtractor puede almacenar configuración (ruta base,
#   encoding, etc.) y ofrecer múltiples métodos relacionados.
#   También facilita el testing: se puede instanciar con rutas
#   de prueba sin modificar el código de producción.
#
# RESPONSABILIDAD ÚNICA (Principio SOLID - Single Responsibility):
#   Este módulo SOLO sabe leer CSVs. No limpia, no transforma.
#   Si necesitas leer Excel, usarías un ExcelExtractor separado.
# ============================================================

# pandas: para leer archivos CSV como DataFrames
# Es la forma más robusta de leer CSVs en Python: maneja encoding,
# separadores, tipos de datos, y valores nulos automáticamente
import pandas as pd

# Path: para manipular rutas de forma segura en cualquier SO
from pathlib import Path

# Importamos el logger y helpers del proyecto
from src.utils.logger import get_logger
from src.utils.helpers import medir_tiempo

logger = get_logger()


class CSVExtractor:
    """
    Clase responsable de leer archivos CSV y convertirlos en DataFrames.

    Encapsula la lógica de lectura para que el resto del proyecto
    no tenga que preocuparse por detalles como encoding, separadores
    o manejo de errores de lectura.

    Atributos:
        encoding (str): Codificación de caracteres de los archivos.
                        Default "utf-8" para soportar tildes y ñ.

    Ejemplo de uso:
        extractor = CSVExtractor()
        df_lima   = extractor.extraer("data/raw/ventas_lima.csv",   "Lima")
        df_bogota = extractor.extraer("data/raw/ventas_bogota.csv", "Bogotá")
    """

    def __init__(self, encoding: str = "utf-8"):
        """
        Inicializa el extractor con la configuración de lectura.

        Parámetros:
            encoding (str): Codificación de los archivos CSV.
                            "utf-8" soporta caracteres latinoamericanos.
                            Alternativa: "latin-1" para archivos más viejos.
        """
        # Guardamos el encoding como atributo de instancia para usarlo en extraer()
        self.encoding = encoding
        logger.debug(f"[CSVExtractor] Inicializado con encoding={encoding}")

    @medir_tiempo
    def extraer(self, ruta: Path, nombre_fuente: str = "") -> pd.DataFrame:
        """
        Lee un archivo CSV y lo devuelve como DataFrame de pandas.

        La lectura se hace con dtype=str (todo como texto) para evitar
        que pandas interprete valores incorrectamente. La conversión
        de tipos se hace en la fase Transform, no aquí.

        ¿Por qué dtype=str?
        Ejemplo del problema: si una columna tiene "P001", "P002"...
        pandas podría interpretarlos como números si no tiene contexto.
        Con dtype=str leemos todo como texto y decidimos los tipos nosotros.

        Parámetros:
            ruta (Path): Ruta absoluta o relativa al archivo CSV.
            nombre_fuente (str): Nombre descriptivo para los logs.

        Devuelve:
            pd.DataFrame: Contenido del CSV. Todas las columnas son str.

        Lanza:
            FileNotFoundError: Si el archivo no existe.
            ValueError: Si el archivo está vacío o tiene formato inválido.
            Exception: Para cualquier otro error de lectura.
        """
        ruta = Path(ruta)  # Asegurar que sea Path aunque recibamos un str
        nombre = nombre_fuente or ruta.name  # Usar nombre del archivo si no hay descripción

        logger.info(f"[CSVExtractor] Leyendo: {nombre} ({ruta})")

        # Verificar que el archivo existe ANTES de intentar abrirlo
        # Así el mensaje de error es claro ("no encontrado") en lugar de
        # el error críptico que lanzaría pandas internamente
        if not ruta.exists():
            logger.error(f"[CSVExtractor] Archivo no encontrado: {ruta}")
            raise FileNotFoundError(f"Archivo CSV no encontrado: {ruta}")

        try:
            df = pd.read_csv(
                ruta,
                encoding=self.encoding,
                # dtype=str: leer TODAS las columnas como texto
                # Razón: evitar conversiones automáticas incorrectas
                # La transformación de tipos es responsabilidad de Transform
                dtype=str,
                # keep_default_na=True: pandas convierte celdas vacías a NaN
                # Esto es el comportamiento que queremos (nulos explícitos)
                keep_default_na=True,
            )

            # Validar que el archivo no esté vacío
            if df.empty:
                raise ValueError(f"El archivo CSV está vacío: {ruta}")

            # Limpiar espacios en los nombres de columna
            # Previene errores como df["precio_unitario "] (con espacio al final)
            df.columns = df.columns.str.strip()

            logger.info(
                f"[CSVExtractor] {nombre}: {len(df)} filas × {len(df.columns)} columnas"
            )
            logger.debug(f"[CSVExtractor] Columnas: {list(df.columns)}")

            return df

        except pd.errors.EmptyDataError:
            # Error específico de pandas cuando el CSV no tiene datos ni cabecera
            raise ValueError(f"Archivo CSV vacío o sin encabezados: {ruta}")

        except UnicodeDecodeError as e:
            # El encoding no coincide con los caracteres del archivo
            # Sugerimos probar con latin-1 que es más permisivo
            logger.error(
                f"[CSVExtractor] Error de encoding en {ruta}. "
                f"Prueba con encoding='latin-1'. Detalle: {e}"
            )
            raise

        except Exception as e:
            logger.error(f"[CSVExtractor] Error inesperado al leer {ruta}: {e}")
            raise

    def extraer_multiples(self, fuentes: list[tuple]) -> list[pd.DataFrame]:
        """
        Lee múltiples archivos CSV y devuelve una lista de DataFrames.

        ¿Por qué este método además de extraer()?
        En un ETL real pueden existir docenas de archivos de sucursales.
        Este método itera sobre todos y detalla en el log cuáles fallaron
        sin detener el proceso por un solo archivo defectuoso.

        Parámetros:
            fuentes (list[tuple]): Lista de tuplas (ruta, nombre_fuente).
                                   Ejemplo: [("data/lima.csv", "Lima"),
                                             ("data/bogota.csv", "Bogotá")]

        Devuelve:
            list[pd.DataFrame]: Lista con los DataFrames de los archivos
                                que se pudieron leer. Los que fallaron
                                se omiten (con warning en el log).
        """
        dataframes = []
        errores = []

        for ruta, nombre in fuentes:
            try:
                df = self.extraer(ruta, nombre)
                dataframes.append(df)
            except Exception as e:
                logger.warning(f"[CSVExtractor] Omitiendo {nombre}: {e}")
                errores.append(nombre)

        if errores:
            logger.warning(
                f"[CSVExtractor] {len(errores)} archivo(s) con error: {errores}"
            )

        logger.info(
            f"[CSVExtractor] {len(dataframes)}/{len(fuentes)} archivos leídos exitosamente"
        )
        return dataframes
