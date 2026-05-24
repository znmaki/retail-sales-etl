# ============================================================
# src/transform/validators.py - Validación y corrección de tipos
# ============================================================
#
# PROPÓSITO DE ESTE MÓDULO:
#   Verificar que los datos tienen el formato y tipo correcto
#   DESPUÉS de limpiarlos y ANTES de transformarlos.
#
# ¿POR QUÉ VALIDAR POR SEPARADO DE LIMPIAR?
#   cleaners.py elimina datos inservibles (nulos, duplicados).
#   validators.py verifica que los datos que quedan son correctos:
#   - Las fechas tienen formato de fecha real
#   - Los números son realmente números positivos
#   - Las monedas son códigos de 3 letras conocidos (PEN, COP, USD...)
#
#   Separar estas responsabilidades permite:
#   1. Agregar validaciones nuevas sin tocar la lógica de limpieza
#   2. Reutilizar validaciones en otros proyectos
#   3. Generar reportes de calidad de datos independientes
#
# RESULTADO DE LA VALIDACIÓN:
#   - Filas con datos inválidos → se descartan (con warning en log)
#   - Se registra qué tipo de error tenía cada fila descartada
# ============================================================

# pandas: para todas las operaciones de validación sobre columnas
import pandas as pd

# numpy: para verificar tipos numéricos (np.isfinite, etc.)
# Viene como dependencia de pandas, no necesita instalarse por separado
import numpy as np

from src.utils.logger import get_logger
from src.utils.helpers import medir_tiempo

logger = get_logger()


class DataValidator:
    """
    Clase responsable de validar y convertir tipos de datos en el DataFrame.

    A diferencia de DataCleaner que elimina filas inservibles, DataValidator
    verifica que las filas restantes tienen datos correctos y convierte
    los tipos de texto (str) a los tipos nativos de Python/pandas.

    Los métodos siguen el mismo patrón:
    - Reciben un DataFrame
    - Intentan la conversión/validación
    - Descartan filas inválidas (con log de cuántas y por qué)
    - Devuelven el DataFrame con el tipo correcto

    Ejemplo de uso:
        validator = DataValidator()
        df = validator.parsear_fechas(df)
        df = validator.convertir_numericos(df)
        df = validator.validar_monedas(df, tasas_conocidas)
    """

    @medir_tiempo
    def parsear_fechas(self, df: pd.DataFrame, columna: str = "fecha") -> pd.DataFrame:
        """
        Convierte la columna de fechas de texto (str) a tipo datetime de pandas.

        ¿Por qué necesitamos datetime y no podemos usar strings?
        Con strings podemos comparar "2024-01-15" > "2024-01-10" (funciona
        por orden lexicográfico), pero NO podemos:
        - Extraer el mes: df["fecha"].dt.month
        - Calcular diferencia en días: (fecha2 - fecha1).days
        - Ordenar cronológicamente correctamente: "2024-02-01" vs "2024-1-15"
        - Agrupar por semana o trimestre

        Manejo de múltiples formatos:
        Nuestros datos mezclan "YYYY-MM-DD" (Lima) y "DD-MM-YYYY" (Bogotá).
        format="mixed" hace que pandas pruebe varios formatos automáticamente.

        Parámetros:
            df (pd.DataFrame): DataFrame con la columna de fechas como str.
            columna (str): Nombre de la columna de fechas. Default "fecha".

        Devuelve:
            pd.DataFrame: DataFrame con la columna convertida a datetime64.
                          Las filas con fechas inválidas son descartadas.
        """
        logger.info(f"[DataValidator] Parseando fechas en columna '{columna}'...")

        filas_antes = len(df)

        # pd.to_datetime(): convierte strings a objetos datetime
        # errors="coerce": si no puede convertir, pone NaT en lugar de lanzar excepción
        #   NaT = "Not a Time", equivalente de NaN para fechas
        # format="mixed": intenta múltiples formatos de fecha automáticamente
        #   Necesario porque tenemos "2024-01-15" (ISO) y "19-01-2024" (europeo)
        #   Alternativa: dayfirst=True para priorizar DD/MM/YYYY
        df[columna] = pd.to_datetime(df[columna], errors="coerce", format="mixed")

        # Contar cuántas fechas no se pudieron parsear (quedaron como NaT)
        fechas_invalidas = df[columna].isna().sum()

        if fechas_invalidas > 0:
            logger.warning(
                f"[DataValidator] {fechas_invalidas} fecha(s) con formato inválido → descartadas"
            )
            # Mostrar ejemplos de las fechas que fallaron (si hay debug habilitado)
            # Buscamos en el DataFrame ANTES del dropna para ver los valores originales
            filas_invalidas = df[df[columna].isna()]
            logger.debug(
                f"[DataValidator] Ejemplos de fechas inválidas: "
                f"{df[columna].head().tolist()}"
            )

        # Eliminar filas con fechas inválidas (NaT)
        df = df.dropna(subset=[columna])

        filas_descartadas = filas_antes - len(df)
        if filas_descartadas == 0:
            logger.info(f"[DataValidator] Todas las fechas son válidas ✓")
        else:
            logger.info(
                f"[DataValidator] {filas_descartadas} fila(s) descartadas por fecha inválida"
            )

        # Mostrar el rango de fechas encontrado (útil para detectar datos de períodos inesperados)
        logger.info(
            f"[DataValidator] Rango de fechas: "
            f"{df[columna].min().date()} → {df[columna].max().date()}"
        )

        return df.reset_index(drop=True)

    @medir_tiempo
    def convertir_numericos(
        self,
        df: pd.DataFrame,
        col_cantidad: str = "cantidad",
        col_precio: str = "precio_unitario"
    ) -> pd.DataFrame:
        """
        Convierte las columnas numéricas de texto a tipos numéricos nativos.

        ¿Por qué convertir desde texto?
        Leímos todos los datos como str (dtype=str en pd.read_csv).
        El string "150.00" no es el número 150.00; no podemos sumarlos,
        multiplicarlos ni compararlos numéricamente.

        Validaciones adicionales:
        - Cantidad: debe ser entero positivo (no tiene sentido vender -2 unidades)
        - Precio: debe ser float no negativo (aunque precio=0 podría ser válido)

        Parámetros:
            df (pd.DataFrame): DataFrame con columnas numéricas como str.
            col_cantidad (str): Nombre de la columna de cantidad.
            col_precio (str): Nombre de la columna de precio unitario.

        Devuelve:
            pd.DataFrame: DataFrame con columnas convertidas a int y float.
        """
        logger.info(f"[DataValidator] Convirtiendo columnas numéricas...")

        filas_antes = len(df)

        # pd.to_numeric(): convierte strings a números
        # errors="coerce": valores no convertibles (ej: "abc") → NaN en lugar de excepción
        # Esto es más robusto que int("abc") que lanzaría ValueError
        df[col_precio]   = pd.to_numeric(df[col_precio],   errors="coerce")
        df[col_cantidad] = pd.to_numeric(df[col_cantidad], errors="coerce")

        # Eliminar filas donde la conversión falló (quedaron NaN)
        df = df.dropna(subset=[col_precio, col_cantidad])

        # Validación de rango: precios y cantidades deben ser positivos
        # Filas con precio <= 0 o cantidad <= 0 son probablemente errores del sistema
        filas_precio_invalido = (df[col_precio] <= 0).sum()
        filas_cantidad_invalida = (df[col_cantidad] <= 0).sum()

        if filas_precio_invalido > 0:
            logger.warning(
                f"[DataValidator] {filas_precio_invalido} fila(s) con precio ≤ 0 → descartadas"
            )
            df = df[df[col_precio] > 0]

        if filas_cantidad_invalida > 0:
            logger.warning(
                f"[DataValidator] {filas_cantidad_invalida} fila(s) con cantidad ≤ 0 → descartadas"
            )
            df = df[df[col_cantidad] > 0]

        # Convertir cantidad a entero DESPUÉS de validar (no puede tener NaN al hacer .astype(int))
        # Razón para int: no tiene sentido vender 2.5 unidades de un producto físico
        df[col_cantidad] = df[col_cantidad].astype(int)

        filas_descartadas = filas_antes - len(df)
        if filas_descartadas == 0:
            logger.info("[DataValidator] Todos los valores numéricos son válidos ✓")
        else:
            logger.warning(
                f"[DataValidator] {filas_descartadas} fila(s) descartadas por valores numéricos inválidos"
            )

        logger.info(
            f"[DataValidator] Rango de precios: "
            f"{df[col_precio].min():.2f} – {df[col_precio].max():.2f}"
        )

        return df.reset_index(drop=True)

    @medir_tiempo
    def validar_monedas(
        self,
        df: pd.DataFrame,
        monedas_validas: set,
        columna: str = "moneda"
    ) -> pd.DataFrame:
        """
        Verifica que todos los códigos de moneda son conocidos y válidos.

        ¿Por qué validar monedas?
        Si una fila tiene un código de moneda desconocido (ej: "SOL" en lugar
        de "PEN"), no podemos convertirla a USD correctamente. Es mejor
        descartar la fila y registrar el problema que calcular un valor incorrecto
        silenciosamente (el error silencioso es el más peligroso en un ETL).

        Parámetros:
            df (pd.DataFrame): DataFrame con columna de código de moneda.
            monedas_validas (set): Conjunto de códigos aceptados. Ej: {"PEN", "COP", "USD"}
            columna (str): Nombre de la columna de moneda. Default "moneda".

        Devuelve:
            pd.DataFrame: DataFrame solo con filas de monedas conocidas.
        """
        logger.info(
            f"[DataValidator] Validando monedas. "
            f"Válidas: {monedas_validas}"
        )

        filas_antes = len(df)

        # .isin(monedas_validas) devuelve una Serie de True/False por fila
        # True si la moneda de esa fila está en el conjunto de válidas
        # Usamos ~ (NOT) para obtener las filas INVÁLIDAS y reportarlas
        mascara_invalidas = ~df[columna].isin(monedas_validas)
        filas_invalidas = mascara_invalidas.sum()

        if filas_invalidas > 0:
            monedas_encontradas = df.loc[mascara_invalidas, columna].unique()
            logger.warning(
                f"[DataValidator] {filas_invalidas} fila(s) con moneda desconocida: "
                f"{monedas_encontradas} → descartadas"
            )
            # Mantener solo las filas con monedas válidas (negamos la máscara de inválidas)
            df = df[~mascara_invalidas]
        else:
            logger.info("[DataValidator] Todos los códigos de moneda son válidos ✓")

        return df.reset_index(drop=True)

    def validar_pipeline(
        self,
        df: pd.DataFrame,
        monedas_validas: set = None
    ) -> pd.DataFrame:
        """
        Ejecuta el pipeline completo de validación en un solo método.

        Encadena: parsear_fechas → convertir_numericos → validar_monedas

        Parámetros:
            df (pd.DataFrame): DataFrame limpio a validar.
            monedas_validas (set): Monedas aceptadas. Default {"PEN", "COP", "USD"}.

        Devuelve:
            pd.DataFrame: DataFrame con tipos correctos y datos validados.
        """
        if monedas_validas is None:
            monedas_validas = {"PEN", "COP", "USD"}

        logger.info("[DataValidator] Iniciando pipeline de validación...")
        df = self.parsear_fechas(df)
        df = self.convertir_numericos(df)
        df = self.validar_monedas(df, monedas_validas)
        logger.info(
            f"[DataValidator] Pipeline de validación completado: {len(df)} filas válidas"
        )
        return df
