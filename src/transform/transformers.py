# ============================================================
# src/transform/transformers.py - Transformaciones de negocio y KPIs
# ============================================================
#
# PROPÓSITO DE ESTE MÓDULO:
#   Aplicar las transformaciones de NEGOCIO sobre datos ya limpios
#   y validados. Aquí se codifica el conocimiento del dominio:
#   - Cómo convertir monedas a USD
#   - Cómo enriquecer ventas con el catálogo de productos
#   - Cómo calcular los KPIs (indicadores clave del negocio)
#
# ¿QUÉ ES UN KPI?
#   Key Performance Indicator = Indicador Clave de Rendimiento.
#   Son métricas que resumen el desempeño del negocio para ayudar
#   a la toma de decisiones. Ejemplos:
#   - "Lima vendió $1,800 USD esta semana" → visión de sucursal
#   - "El Cable USB-C es el producto más vendido" → gestión de inventario
#   - "El ticket promedio bajó un 10%" → alerta para marketing
#
# NOTA SOBRE EL DISEÑO:
#   Las transformaciones están en métodos separados por su responsabilidad.
#   Esto permite testear cada transformación de forma independiente y
#   reutilizar partes del pipeline sin ejecutar todo.
# ============================================================

# pandas: para todas las transformaciones sobre DataFrames
import pandas as pd

from src.utils.logger import get_logger
from src.utils.helpers import medir_tiempo

logger = get_logger()


class DataTransformer:
    """
    Clase responsable de las transformaciones de negocio del ETL.

    Opera sobre datos ya limpios y validados (salida de cleaners y validators).
    Cada método agrega valor al DataFrame: nuevas columnas calculadas,
    joins con tablas de referencia, o tablas resumen de KPIs.

    Ejemplo de uso:
        transformer = DataTransformer()
        df = transformer.convertir_a_usd(df, tasas_cambio)
        df = transformer.enriquecer_con_catalogo(df, df_catalogo)
        kpis = transformer.calcular_kpis(df)
    """

    @medir_tiempo
    def convertir_a_usd(self, df: pd.DataFrame, tasas_cambio: dict) -> pd.DataFrame:
        """
        Convierte todos los precios y montos a dólares estadounidenses (USD).

        ¿Por qué normalizar a USD?
        Las sucursales operan en monedas locales. Para comparar ventas
        entre Lima (PEN) y Bogotá (COP) necesitamos una moneda común.
        USD es el estándar en reportes financieros internacionales.

        Fórmula de conversión:
            precio_USD = precio_moneda_local ÷ tasa_de_cambio

        Ejemplo con PEN:
            precio_PEN = 150.00 soles
            tasa PEN   = 3.42   (1 USD = 3.42 soles, valor real de hoy)
            precio_USD = 150.00 ÷ 3.42 = 43.86 USD

        Genera dos columnas nuevas:
        - precio_usd: precio unitario convertido a USD
        - monto_total_usd: precio_usd × cantidad (total de esa venta)

        Parámetros:
            df (pd.DataFrame): DataFrame con columnas 'precio_unitario' y 'moneda'.
            tasas_cambio (dict): Diccionario {"PEN": 3.42, "COP": 3734.0, ...}
                                  donde cada valor es: 1 USD = N unidades de esa moneda.

        Devuelve:
            pd.DataFrame: DataFrame con columnas 'precio_usd' y 'monto_total_usd' agregadas.
        """
        logger.info("[DataTransformer] Convirtiendo montos a USD...")

        def _convertir_fila(fila: pd.Series) -> float:
            """
            Convierte el precio de una sola fila a USD.

            Función auxiliar interna (definida dentro del método que la usa).
            El guión bajo _ al inicio es convención para funciones "privadas" o auxiliares.

            Parámetros:
                fila (pd.Series): Una fila del DataFrame (accesible como fila["columna"]).

            Devuelve:
                float: El precio en USD, redondeado a 4 decimales.
            """
            moneda = fila["moneda"]
            precio = fila["precio_unitario"]

            # Obtener la tasa de cambio; si la moneda no está en el dict, asumir USD (tasa=1)
            tasa = tasas_cambio.get(moneda, 1.0)

            # Protección contra tasa cero (evitar ZeroDivisionError)
            if tasa == 0:
                logger.warning(
                    f"[DataTransformer] Tasa 0 para moneda '{moneda}'. "
                    f"Usando 1.0 para evitar división por cero."
                )
                tasa = 1.0

            return round(precio / tasa, 4)

        # df.apply(función, axis=1): aplica la función a cada FILA del DataFrame
        # axis=1 significa "recorrer por filas" (axis=0 sería por columnas)
        # Es más eficiente que un for loop porque pandas optimiza internamente
        df["precio_usd"] = df.apply(_convertir_fila, axis=1)

        # Operación vectorizada: multiplica columna a columna, elemento a elemento
        # Es la forma más eficiente en pandas (usa operaciones NumPy internamente)
        df["monto_total_usd"] = (df["precio_usd"] * df["cantidad"]).round(2)

        total_usd = df["monto_total_usd"].sum()
        logger.info(
            f"[DataTransformer] Conversión completada. "
            f"Total vendido: ${total_usd:,.2f} USD"
        )
        return df

    @medir_tiempo
    def enriquecer_con_catalogo(
        self,
        df_ventas: pd.DataFrame,
        df_catalogo: pd.DataFrame
    ) -> pd.DataFrame:
        """
        Agrega información de productos (nombre, categoría) al DataFrame de ventas.

        "Enriquecer" significa agregar información contextual que no estaba
        en la fuente original. Las ventas tienen el código del producto (P001)
        pero no su nombre ("Auriculares Bluetooth") ni categoría ("Electrónica").
        Esta información viene del catálogo de productos.

        Equivalente SQL:
            SELECT v.*, p.nombre, p.categoria
            FROM ventas v
            LEFT JOIN productos p ON v.id_producto = p.id_producto

        ¿Por qué LEFT JOIN y no INNER JOIN?
        LEFT JOIN mantiene TODAS las ventas, aunque el producto no esté en el catálogo.
        Con INNER JOIN perderíamos ventas de productos descatalogados o mal codificados,
        lo que generaría diferencias inexplicables en los totales financieros.
        Es mejor mostrar ventas con nombre="Desconocido" que perder datos.

        Parámetros:
            df_ventas (pd.DataFrame): Ventas con columna 'id_producto'.
            df_catalogo (pd.DataFrame): Catálogo con 'id_producto', 'nombre', 'categoria'.

        Devuelve:
            pd.DataFrame: Ventas con columnas 'nombre' y 'categoria' agregadas.
        """
        logger.info("[DataTransformer] Enriqueciendo ventas con catálogo de productos...")

        # Seleccionar solo las columnas del catálogo que necesitamos
        # Evita conflictos si el catálogo tiene columnas con nombres iguales a ventas
        columnas_catalogo = ["id_producto", "nombre", "categoria"]
        catalogo_reducido = df_catalogo[columnas_catalogo].copy()

        # pd.merge(): equivalente al JOIN de SQL
        # on="id_producto": columna clave en ambos DataFrames
        # how="left": LEFT JOIN → conserva todas las filas de df_ventas
        df_enriquecido = pd.merge(
            df_ventas,
            catalogo_reducido,
            on="id_producto",
            how="left"
        )

        # Verificar cuántas ventas no encontraron su producto en el catálogo
        sin_nombre = df_enriquecido["nombre"].isna().sum()
        if sin_nombre > 0:
            logger.warning(
                f"[DataTransformer] {sin_nombre} venta(s) con producto no en catálogo. "
                f"Se usará 'Desconocido'."
            )
            # Rellenar los nulos con valores por defecto legibles
            # fillna() reemplaza NaN con el valor proporcionado
            df_enriquecido["nombre"]     = df_enriquecido["nombre"].fillna("Desconocido")
            df_enriquecido["categoria"] = df_enriquecido["categoria"].fillna("Sin categoría")
        else:
            logger.info("[DataTransformer] Todos los productos encontrados en catálogo ✓")

        logger.info(
            f"[DataTransformer] Enriquecimiento completado: "
            f"{len(df_enriquecido)} filas con nombre y categoría"
        )
        return df_enriquecido

    @medir_tiempo
    def calcular_kpis(self, df: pd.DataFrame) -> dict:
        """
        Calcula los KPIs del negocio a partir del DataFrame de ventas procesadas.

        Los KPIs son tablas resumen que responden preguntas concretas del negocio:
        - ¿Cuánto vendió cada sucursal? → ventas_por_sucursal
        - ¿Qué productos se venden más? → productos_mas_vendidos
        - ¿Cuánto gasta en promedio un cliente? → ticket_promedio
        - ¿Qué categorías son más rentables? → ventas_por_categoria
        - ¿Cómo evolucionan las ventas día a día? → ventas_diarias

        Parámetros:
            df (pd.DataFrame): DataFrame final con ventas limpias, validadas y enriquecidas.

        Devuelve:
            dict[str, pd.DataFrame]: Un diccionario donde cada clave es el nombre del KPI
                                      y el valor es su DataFrame resultante.
                                      Ejemplo:
                                      {
                                        "ventas_por_sucursal": DataFrame,
                                        "productos_mas_vendidos": DataFrame,
                                        ...
                                      }
        """
        logger.info("[DataTransformer] Calculando KPIs de negocio...")
        kpis = {}

        # ── KPI 1: Ventas totales y número de transacciones por sucursal ──
        # groupby("sucursal"): agrupa todas las filas que tienen el mismo valor en "sucursal"
        # .agg(): aplica múltiples funciones de agregación a la vez
        #   "sum" calcula la suma de monto_total_usd por grupo
        #   "count" cuenta cuántas filas hay en cada grupo (= nº transacciones)
        # .round(2): redondear USD a 2 decimales
        kpis["ventas_por_sucursal"] = (
            df.groupby("sucursal", as_index=False)
            .agg(
                total_usd         = ("monto_total_usd", "sum"),
                num_transacciones = ("monto_total_usd", "count")
            )
            .round({"total_usd": 2})
            .sort_values("total_usd", ascending=False)
        )

        # ── KPI 2: Productos más vendidos por cantidad total ───────────────
        # Agrupa por código + nombre de producto, suma las cantidades
        # sort_values(ascending=False): el más vendido primero
        kpis["productos_mas_vendidos"] = (
            df.groupby(["id_producto", "nombre"], as_index=False)
            .agg(
                total_unidades = ("cantidad",        "sum"),
                total_usd      = ("monto_total_usd", "sum")
            )
            .round({"total_usd": 2})
            .sort_values("total_unidades", ascending=False)
        )

        # ── KPI 3: Ticket promedio por sucursal ───────────────────────────
        # "Ticket promedio" = cuánto gasta en promedio un cliente por compra
        # Es importante para entender el comportamiento de compra por región
        kpis["ticket_promedio"] = (
            df.groupby("sucursal", as_index=False)
            .agg(ticket_promedio_usd = ("monto_total_usd", "mean"))
            .round({"ticket_promedio_usd": 2})
            .sort_values("ticket_promedio_usd", ascending=False)
        )

        # ── KPI 4: Ventas por categoría de producto ───────────────────────
        # Ayuda a identificar qué categorías generan más ingresos
        kpis["ventas_por_categoria"] = (
            df.groupby("categoria", as_index=False)
            .agg(
                total_usd      = ("monto_total_usd", "sum"),
                num_ventas     = ("monto_total_usd", "count")
            )
            .round({"total_usd": 2})
            .sort_values("total_usd", ascending=False)
        )

        # ── KPI 5: Evolución de ventas por día ────────────────────────────
        # .dt.date extrae solo la fecha (sin hora) de una columna datetime
        # Necesario porque .groupby() sobre datetime agrupa por timestamp exacto
        # (no agrupa "2024-01-15 10:00" con "2024-01-15 15:30" como el mismo día)
        df_copia = df.copy()  # Trabajamos en copia para no modificar el df original
        df_copia["fecha_dia"] = df_copia["fecha"].dt.date

        kpis["ventas_diarias"] = (
            df_copia.groupby("fecha_dia", as_index=False)
            .agg(total_dia_usd = ("monto_total_usd", "sum"))
            .round({"total_dia_usd": 2})
            .sort_values("fecha_dia")
        )

        # Registrar resumen de cada KPI calculado
        for nombre_kpi, df_kpi in kpis.items():
            logger.info(
                f"[DataTransformer]   KPI '{nombre_kpi}': "
                f"{len(df_kpi)} grupos | "
                f"columnas: {list(df_kpi.columns)}"
            )

        return kpis
