# ============================================================
# src/load/db_loader.py - Carga de datos a la base de datos
# ============================================================
#
# PROPÓSITO DE ESTE MÓDULO:
#   Persistir los datos procesados (ventas limpias y KPIs) en la
#   base de datos de destino, y generar el CSV de salida para
#   revisión manual o consumo por otras herramientas.
#
# ¿POR QUÉ UNA CLASE PARA CARGAR?
#   La clase DBLoader encapsula el engine de la base de datos.
#   Así no hay que pasar el engine como parámetro en cada método.
#   También permite reutilizar la conexión abierta para múltiples
#   inserciones sin abrir/cerrar la conexión repetidamente.
#
# ESTRATEGIA DE CARGA: REPLACE (reemplazar tabla completa)
#   En este ETL usamos "replace" porque cada ejecución es una
#   carga completa: borramos y recreamos las tablas con los datos frescos.
#   Alternativa "append": agrega filas sin borrar (útil en cargas incrementales
#   donde solo procesamos los datos nuevos del día).
#
# MODO DRY-RUN:
#   Cuando dry_run=True, NINGÚN método escribe nada en disco ni en BD.
#   En su lugar muestra exactamente qué escribiría (tabla, filas, columnas).
#   Útil para validar el pipeline antes de ejecutarlo en producción.
# ============================================================

# pandas: para df.to_sql() que inserta DataFrames en la base de datos
import pandas as pd

# Path: para manejar la ruta del CSV de salida
from pathlib import Path

# SQLAlchemy: para crear el motor de conexión y manejar errores de BD
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.exc import SQLAlchemyError

from config.settings import Settings
from src.utils.logger import get_logger
from src.utils.helpers import medir_tiempo, crear_carpetas_necesarias

logger = get_logger()


class DBLoader:
    """
    Clase responsable de cargar datos procesados a la base de datos de destino.

    Maneja tanto la carga a SQLite (tablas de datos y KPIs) como la exportación
    a CSV para uso en herramientas externas (Excel, Power BI, etc.).

    Atributos:
        connection_string (str): Cadena de conexión SQLAlchemy para la DB de destino.
        engine: Motor de conexión (se crea al instanciar).

    Ejemplo de uso:
        loader = DBLoader()
        loader.cargar_ventas(df_ventas)
        loader.cargar_kpis(kpis)
        loader.exportar_csv(df_ventas)
        loader.registrar_resumen(df_ventas, kpis, tiempo_inicio)
    """

    def __init__(self, connection_string: str = None, dry_run: bool = False):
        """
        Inicializa el loader y crea la conexión a la base de datos de destino.

        Parámetros:
            connection_string (str): Cadena de conexión SQLAlchemy.
                                     Si es None, usa Settings.get_connection_string_salida().
            dry_run (bool): Si es True, NINGÚN método escribe nada en disco ni BD.
                            Solo muestra en el log qué escribiría (simulación).
                            Default False = modo normal con escritura real.
        """
        self.connection_string = connection_string or Settings.get_connection_string_salida()

        # dry_run se guarda como atributo para que todos los métodos lo consulten
        # con "if self.dry_run:" antes de ejecutar cualquier escritura
        self.dry_run = dry_run

        if self.dry_run:
            # En modo dry-run no creamos carpetas ni conectamos a la BD
            # porque no vamos a escribir nada. El engine queda como None.
            self.engine = None
            logger.info("[DBLoader] *** MODO DRY-RUN ACTIVADO — no se escribirá nada ***")
        else:
            # Asegurar que la carpeta de salida existe antes de crear la BD
            # SQLite crea el archivo .db automáticamente, pero no crea carpetas
            crear_carpetas_necesarias(Settings.RUTA_OUTPUT)

            # Crear el engine al inicializar (a diferencia de DBExtractor que lo hace lazy)
            # Razón: el Loader hace múltiples inserciones seguidas; es más eficiente
            # tener el engine listo desde el inicio
            self.engine = create_engine(self.connection_string)
            logger.debug(f"[DBLoader] Conectado a: {self.connection_string}")

    @medir_tiempo
    def cargar_ventas(self, df: pd.DataFrame) -> int:
        """
        Inserta el DataFrame de ventas procesadas en la tabla 'ventas_limpias'.

        En modo dry_run=True no escribe nada; solo muestra una vista previa
        con las primeras 5 filas y el esquema de columnas que se insertarían.

        Parámetros:
            df (pd.DataFrame): DataFrame con ventas procesadas.

        Devuelve:
            int: Número de filas que se insertarían (dry-run) o que se insertaron (normal).
        """
        nombre_tabla = "ventas_limpias"

        if self.dry_run:
            # ── MODO DRY-RUN: mostrar qué se insertaría sin tocar nada ────
            logger.info(f"[DBLoader][DRY-RUN] SIMULARÍA insertar {len(df)} filas en '{nombre_tabla}'")
            logger.info(f"[DBLoader][DRY-RUN] Columnas: {list(df.columns)}")
            logger.info(f"[DBLoader][DRY-RUN] Tipos de datos:\n{df.dtypes.to_string()}")
            logger.info(f"[DBLoader][DRY-RUN] Primeras 3 filas:\n{df.head(3).to_string(index=False)}")
            logger.info(f"[DBLoader][DRY-RUN] Destino: {self.connection_string} → tabla '{nombre_tabla}'")
            return len(df)

        # ── MODO NORMAL: escritura real ───────────────────────────────────
        logger.info(f"[DBLoader] Cargando {len(df)} filas en tabla '{nombre_tabla}'...")
        try:
            # df.to_sql(): inserta el DataFrame como tabla SQL
            # if_exists="replace": borra la tabla si existe y la recrea
            #   Esto garantiza que la tabla siempre tiene los datos más recientes
            # index=False: no incluir el índice de pandas como columna en SQL
            #   El índice 0,1,2... no tiene significado de negocio
            filas = df.to_sql(
                name=nombre_tabla,
                con=self.engine,
                if_exists="replace",
                index=False
            )
            logger.info(f"[DBLoader] ✓ {filas} filas insertadas en '{nombre_tabla}'")
            return filas

        except SQLAlchemyError as e:
            logger.error(f"[DBLoader] Error al cargar '{nombre_tabla}': {e}")
            raise

    @medir_tiempo
    def cargar_kpis(self, kpis: dict) -> None:
        """
        Guarda cada tabla de KPIs como tabla independiente en la base de datos.

        ¿Por qué tablas separadas por KPI y no una sola tabla?
        Cada KPI tiene un esquema diferente (columnas distintas). Juntarlos
        en una tabla requeriría columnas nulas o un diseño EAV (Entity-Attribute-Value)
        que complica las consultas. Tablas separadas es más simple y performante.

        Las tablas generadas se nombran "kpi_" + nombre del KPI:
        - kpi_ventas_por_sucursal
        - kpi_productos_mas_vendidos
        - kpi_ticket_promedio
        - kpi_ventas_por_categoria
        - kpi_ventas_diarias

        Parámetros:
            kpis (dict): Diccionario {"nombre_kpi": DataFrame, ...}

        Devuelve:
            None
        """
        if self.dry_run:
            # ── MODO DRY-RUN: mostrar cada KPI que se insertaría ──────────
            logger.info(f"[DBLoader][DRY-RUN] SIMULARÍA cargar {len(kpis)} tablas de KPIs:")
            for nombre_kpi, df_kpi in kpis.items():
                nombre_tabla = f"kpi_{nombre_kpi}"
                logger.info(
                    f"[DBLoader][DRY-RUN]   → '{nombre_tabla}': "
                    f"{len(df_kpi)} filas | columnas: {list(df_kpi.columns)}"
                )
                # Mostrar el contenido completo de cada KPI (son tablas pequeñas)
                logger.info(f"\n{df_kpi.to_string(index=False)}\n")
            return

        # ── MODO NORMAL: escritura real ───────────────────────────────────
        logger.info(f"[DBLoader] Cargando {len(kpis)} tablas de KPIs...")

        errores = []
        for nombre_kpi, df_kpi in kpis.items():
            nombre_tabla = f"kpi_{nombre_kpi}"
            try:
                df_kpi.to_sql(
                    name=nombre_tabla,
                    con=self.engine,
                    if_exists="replace",
                    index=False
                )
                logger.info(
                    f"[DBLoader] ✓ '{nombre_tabla}': {len(df_kpi)} filas"
                )
            except SQLAlchemyError as e:
                logger.error(f"[DBLoader] Error al cargar KPI '{nombre_tabla}': {e}")
                errores.append(nombre_kpi)

        if errores:
            logger.warning(f"[DBLoader] {len(errores)} KPI(s) no pudieron cargarse: {errores}")
        else:
            logger.info(f"[DBLoader] Todos los KPIs cargados exitosamente ✓")

    @medir_tiempo
    def exportar_csv(self, df: pd.DataFrame, ruta: Path = None) -> None:
        """
        Exporta el DataFrame de ventas procesadas a un archivo CSV.

        ¿Para qué exportar a CSV si ya guardamos en SQLite?
        - Los analistas que no saben SQL pueden abrir el CSV en Excel
        - Otras herramientas de BI (Tableau, Power BI) pueden leer CSV directamente
        - Sirve como respaldo legible por humanos de los datos procesados

        Parámetros:
            df (pd.DataFrame): DataFrame a exportar.
            ruta (Path): Ruta de destino. Si es None, usa Settings.RUTA_CSV_SALIDA.

        Devuelve:
            None
        """
        ruta_salida = ruta or Settings.RUTA_CSV_SALIDA

        if self.dry_run:
            # ── MODO DRY-RUN: mostrar dónde se escribiría el CSV ─────────
            logger.info(f"[DBLoader][DRY-RUN] SIMULARÍA exportar CSV a: {ruta_salida}")
            logger.info(f"[DBLoader][DRY-RUN] {len(df)} filas × {len(df.columns)} columnas")
            logger.info(f"[DBLoader][DRY-RUN] encoding: utf-8-sig (compatible con Excel)")
            return

        # ── MODO NORMAL: escritura real ───────────────────────────────────
        logger.info(f"[DBLoader] Exportando CSV de ventas a: {ruta_salida}")
        try:
            # index=False: no incluir el índice de pandas en el CSV
            # encoding="utf-8-sig": UTF-8 con BOM (Byte Order Mark)
            #   "utf-8-sig" es necesario para que Excel abra correctamente el CSV
            #   con caracteres especiales (tildes, ñ) en Windows
            #   La variante "utf-8" a veces muestra caracteres extraños en Excel
            df.to_csv(ruta_salida, index=False, encoding="utf-8-sig")
            logger.info(f"[DBLoader] ✓ CSV exportado: {len(df)} filas → {ruta_salida}")

        except Exception as e:
            logger.error(f"[DBLoader] Error al exportar CSV: {e}")
            raise

    def listar_tablas(self) -> list:
        """
        Devuelve la lista de tablas que existen en la base de datos de destino.

        En modo dry-run devuelve una lista descriptiva (no consulta la BD real
        porque el engine no fue creado y la BD de destino no fue modificada).

        Devuelve:
            list[str]: Nombres de las tablas en la base de datos.
        """
        if self.dry_run:
            # En dry-run no existe engine ni BD de destino, devolvemos lo que SE CREARÍA
            return ["[DRY-RUN] ventas_limpias", "[DRY-RUN] kpi_*  (5 tablas de KPIs)"]

        # inspect() de SQLAlchemy provee metadatos sobre la base de datos
        # get_table_names() lista todas las tablas existentes
        inspector = inspect(self.engine)
        tablas = inspector.get_table_names()
        logger.debug(f"[DBLoader] Tablas en BD: {tablas}")
        return tablas

    def registrar_resumen(
        self,
        df: pd.DataFrame,
        kpis: dict,
        tiempo_inicio
    ) -> None:
        """
        Genera y registra en el log un resumen ejecutivo del proceso ETL.

        Este resumen permite a quien revise el log saber rápidamente:
        - Si el ETL fue exitoso
        - Cuántos datos procesó
        - Cuánto tiempo tomó
        - Los resultados de negocio más importantes

        Parámetros:
            df (pd.DataFrame): DataFrame final de ventas procesadas.
            kpis (dict): Diccionario de KPIs calculados.
            tiempo_inicio (datetime): Momento en que inició el ETL.

        Devuelve:
            None
        """
        from datetime import datetime

        tiempo_fin = datetime.now()
        duracion   = (tiempo_fin - tiempo_inicio).total_seconds()

        modo = "DRY-RUN (SIMULACIÓN — nada fue escrito)" if self.dry_run else "EJECUCIÓN REAL"

        logger.info("")
        logger.info("=" * 60)
        logger.info(f"RESUMEN DEL PROCESO ETL - FASE 2  [{modo}]")
        logger.info("=" * 60)
        logger.info(f"  Hora inicio:          {tiempo_inicio.strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"  Hora fin:             {tiempo_fin.strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"  Duración:             {duracion:.2f} segundos")
        logger.info(f"  Filas procesadas:     {len(df)}")
        logger.info(f"  Sucursales:           {df['sucursal'].nunique()}")
        logger.info(f"  Productos únicos:     {df['id_producto'].nunique()}")
        logger.info(
            f"  Rango de fechas:      "
            f"{df['fecha'].min().date()} → {df['fecha'].max().date()}"
        )
        logger.info(f"  Total vendido (USD):  ${df['monto_total_usd'].sum():,.2f}")
        logger.info(f"  Tablas en BD:         {self.listar_tablas()}")
        logger.info("")

        if "ventas_por_sucursal" in kpis:
            logger.info("  VENTAS POR SUCURSAL:")
            for _, fila in kpis["ventas_por_sucursal"].iterrows():
                logger.info(
                    f"    {str(fila['sucursal']):15s} "
                    f"→ ${fila['total_usd']:>10,.2f} USD  "
                    f"({int(fila['num_transacciones'])} ventas)"
                )

        if "productos_mas_vendidos" in kpis:
            top = kpis["productos_mas_vendidos"].iloc[0]
            logger.info(
                f"\n  PRODUCTO MÁS VENDIDO: {top['nombre']} "
                f"({int(top['total_unidades'])} unidades)"
            )

        if "ticket_promedio" in kpis:
            logger.info("\n  TICKET PROMEDIO POR SUCURSAL:")
            for _, fila in kpis["ticket_promedio"].iterrows():
                logger.info(
                    f"    {str(fila['sucursal']):15s} "
                    f"→ ${fila['ticket_promedio_usd']:>8,.2f} USD"
                )

        logger.info("")
        logger.info("=" * 60)
        if self.dry_run:
            logger.info("ETL FASE 2 — DRY-RUN COMPLETADO (sin cambios en disco)")
        else:
            logger.info("ETL FASE 2 COMPLETADO EXITOSAMENTE")
        logger.info("=" * 60)
