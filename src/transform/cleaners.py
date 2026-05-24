# ============================================================
# src/transform/cleaners.py - Limpieza de datos
# ============================================================
#
# PROPÓSITO DE ESTE MÓDULO:
#   Contener todas las operaciones de LIMPIEZA de datos:
#   - Eliminar filas con valores críticos faltantes (nulos)
#   - Eliminar duplicados
#   - Unificar múltiples fuentes en un solo DataFrame
#
# DIFERENCIA ENTRE cleaners.py, validators.py Y transformers.py:
#   cleaners.py    → QUITA datos malos (nulos, duplicados, mal formato)
#   validators.py  → VERIFICA que los datos son correctos (tipos, rangos)
#   transformers.py → MODIFICA datos buenos (convertir moneda, calcular KPIs)
#
# Esta separación sigue el PRINCIPIO DE RESPONSABILIDAD ÚNICA:
# cada módulo tiene un propósito claro y no mezcla responsabilidades.
# Si hay un bug en la limpieza, sabemos exactamente dónde buscar.
# ============================================================

# pandas: para todas las operaciones sobre DataFrames
import pandas as pd

# List: anotación de tipo para indicar que un parámetro es una lista
from typing import List

from config.settings import Settings
from src.utils.logger import get_logger
from src.utils.helpers import medir_tiempo

logger = get_logger()


class DataCleaner:
    """
    Clase responsable de limpiar y unificar los DataFrames del ETL.

    Cada método recibe un DataFrame "sucio" y devuelve uno "más limpio".
    Los métodos están diseñados para encadenarse en secuencia:

        cleaner = DataCleaner()
        df = cleaner.unificar([df_lima, df_bogota])
        df = cleaner.eliminar_nulos_criticos(df)
        df = cleaner.eliminar_duplicados(df)

    Atributos:
        columnas_criticas (list): Columnas que no pueden tener nulos.
        columna_id (str): Columna que identifica unívocamente cada venta.
    """

    def __init__(
        self,
        columnas_criticas: list = None,
        columna_id: str = None
    ):
        """
        Inicializa el limpiador con la configuración de reglas de limpieza.

        Parámetros:
            columnas_criticas (list): Columnas que no pueden tener valores nulos.
                                      Si son nulas, la fila se descarta.
            columna_id (str): Columna usada para detectar duplicados.
        """
        self.columnas_criticas = columnas_criticas or Settings.COLUMNAS_CRITICAS
        self.columna_id = columna_id or Settings.COLUMNA_ID_VENTA

        logger.debug(
            f"[DataCleaner] Inicializado → "
            f"columnas_criticas={self.columnas_criticas}, "
            f"columna_id={self.columna_id}"
        )

    @medir_tiempo
    def unificar(self, dataframes: List[pd.DataFrame]) -> pd.DataFrame:
        """
        Apila verticalmente una lista de DataFrames en uno solo (UNION ALL en SQL).

        ¿Por qué recibir una lista en lugar de dos parámetros fijos?
        Flexibilidad: si mañana hay 10 sucursales, la llamada sigue igual:
            df = cleaner.unificar([df1, df2, ..., df10])

        El apilado vertical (concat) funciona siempre que los DataFrames
        tengan las mismas columnas (mismo esquema). Si las columnas difieren,
        pandas rellena con NaN las columnas faltantes en cada fuente.

        Parámetros:
            dataframes (List[pd.DataFrame]): Lista de DataFrames a unificar.
                                             Todos deben tener las mismas columnas.

        Devuelve:
            pd.DataFrame: DataFrame único con todas las filas de todas las fuentes.

        Lanza:
            ValueError: Si la lista está vacía.
        """
        if not dataframes:
            raise ValueError("[DataCleaner] No se proporcionaron DataFrames para unificar.")

        total_filas = sum(len(df) for df in dataframes)
        logger.info(
            f"[DataCleaner] Unificando {len(dataframes)} fuentes "
            f"({total_filas} filas en total)"
        )

        # pd.concat() apila DataFrames verticalmente
        # ignore_index=True: reinicia el índice 0,1,2,... en el DataFrame unificado
        # Sin esto, los índices se repiten (Lima: 0-9, Bogotá: 0-8 → conflicto)
        df_unificado = pd.concat(dataframes, ignore_index=True)

        logger.info(
            f"[DataCleaner] Unificación completada: "
            f"{len(df_unificado)} filas, {len(df_unificado.columns)} columnas"
        )
        return df_unificado

    @medir_tiempo
    def eliminar_nulos_criticos(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Elimina filas donde las columnas críticas tienen valores nulos.

        ¿Qué es un "valor crítico"?
        Una columna es crítica cuando su ausencia hace que la fila sea
        inútil para el análisis. Sin precio ni cantidad no podemos calcular
        el monto de la venta, por lo que no tiene sentido conservar esa fila.

        Otras columnas (como 'nombre_cliente') pueden ser opcionales:
        si faltan, podemos usar "Desconocido" en lugar de descartar la fila.

        Proceso:
        1. Primero normaliza strings vacíos ("") a NaN real de pandas
        2. Luego elimina filas con NaN en las columnas críticas

        Parámetros:
            df (pd.DataFrame): DataFrame con posibles nulos.

        Devuelve:
            pd.DataFrame: DataFrame sin filas con nulos en columnas críticas.
        """
        filas_antes = len(df)
        logger.info(f"[DataCleaner] Limpiando nulos críticos en: {self.columnas_criticas}")

        # Paso 1: Convertir strings vacíos a NaN
        # Necesario porque leímos con dtype=str: la celda vacía llegó como ""
        # y pd.dropna() no detecta "" como nulo, solo detecta NaN/None
        # pd.NA es el valor nulo "nativo" de pandas (más moderno que np.nan)
        df = df.replace("", pd.NA)

        # Paso 2: Eliminar filas con NaN en columnas críticas
        # subset: solo verifica estas columnas (no descarta por nulos en otras)
        # how="any": si CUALQUIERA de las columnas críticas es nula, descarta la fila
        #   Alternativa how="all": solo descarta si TODAS son nulas (menos estricto)
        df = df.dropna(subset=self.columnas_criticas, how="any")

        filas_eliminadas = filas_antes - len(df)
        if filas_eliminadas > 0:
            logger.warning(
                f"[DataCleaner] {filas_eliminadas} fila(s) descartadas por nulos críticos"
            )
        else:
            logger.info("[DataCleaner] Sin nulos críticos encontrados ✓")

        logger.info(f"[DataCleaner] Filas restantes: {len(df)}")
        # reset_index(drop=True): reiniciar índice después de eliminar filas
        # drop=True: no agregar el índice viejo como columna
        return df.reset_index(drop=True)

    @medir_tiempo
    def eliminar_duplicados(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Detecta y elimina filas duplicadas basándose en la columna de ID de venta.

        ¿Por qué pueden existir duplicados en los datos fuente?
        - El sistema de la sucursal exportó el mismo rango de fechas dos veces
        - Un error de red causó que la misma venta se registrara dos veces
        - El archivo fue procesado parcialmente y se reprocesó desde el inicio

        Estrategia: conservar la PRIMERA ocurrencia y descartar las demás.
        Alternativamente se podría conservar la ÚLTIMA si los datos más
        recientes son los más confiables (depende del negocio).

        Parámetros:
            df (pd.DataFrame): DataFrame que puede tener filas duplicadas.

        Devuelve:
            pd.DataFrame: DataFrame con una sola fila por ID de venta.
        """
        filas_antes = len(df)
        logger.info(f"[DataCleaner] Eliminando duplicados por columna: '{self.columna_id}'")

        # drop_duplicates() elimina filas con valores repetidos en la columna indicada
        # subset=[self.columna_id]: solo compara el ID (no toda la fila)
        # keep="first": de los duplicados, mantiene el primero que aparece
        df = df.drop_duplicates(subset=[self.columna_id], keep="first")

        duplicados_eliminados = filas_antes - len(df)
        if duplicados_eliminados > 0:
            logger.warning(
                f"[DataCleaner] {duplicados_eliminados} duplicado(s) eliminado(s)"
            )
        else:
            logger.info("[DataCleaner] Sin duplicados encontrados ✓")

        logger.info(f"[DataCleaner] Filas únicas: {len(df)}")
        return df.reset_index(drop=True)

    def limpiar_pipeline(self, dataframes: List[pd.DataFrame]) -> pd.DataFrame:
        """
        Ejecuta el pipeline completo de limpieza en un solo método.

        Método de conveniencia que encadena: unificar → nulos → duplicados.
        Útil cuando queremos hacer la limpieza completa sin llamar cada
        método individualmente.

        Parámetros:
            dataframes (List[pd.DataFrame]): Lista de DataFrames crudos.

        Devuelve:
            pd.DataFrame: DataFrame unificado, sin nulos críticos ni duplicados.
        """
        logger.info("[DataCleaner] Iniciando pipeline de limpieza...")
        df = self.unificar(dataframes)
        df = self.eliminar_nulos_criticos(df)
        df = self.eliminar_duplicados(df)
        logger.info(f"[DataCleaner] Pipeline de limpieza completado: {len(df)} filas limpias")
        return df
