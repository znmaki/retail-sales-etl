# ============================================================
# main.py - ETL de Ventas Retail (FASE 1: Script Único)
# ============================================================
#
# PROPÓSITO DE ESTE ARCHIVO:
#   Implementar un pipeline ETL completo en un solo script para
#   entender la lógica de principio a fin antes de modularizarlo.
#
# ¿QUÉ ES UN ETL?
#   ETL = Extract, Transform, Load (Extraer, Transformar, Cargar)
#   Es un patrón para mover datos de fuentes heterogéneas a un
#   destino consolidado y limpio listo para análisis.
#
#   EXTRACT  → Leer los datos desde sus fuentes originales
#   TRANSFORM → Limpiar, unificar, validar y calcular métricas
#   LOAD      → Guardar el resultado en la base de datos final
#
# FLUJO DE ESTE SCRIPT:
#   1. [EXTRACT]    Leer CSV de ventas Lima (Soles PEN)
#   2. [EXTRACT]    Leer CSV de ventas Bogotá (Pesos COP)
#   3. [EXTRACT]    Consultar API de tipo de cambio USD
#   4. [EXTRACT]    Leer catálogo de productos desde SQLite
#   5. [TRANSFORM]  Unificar los dos CSV en un solo DataFrame
#   6. [TRANSFORM]  Limpiar nulos y duplicados
#   7. [TRANSFORM]  Parsear y validar fechas
#   8. [TRANSFORM]  Convertir todos los montos a USD
#   9. [TRANSFORM]  Enriquecer con datos del catálogo
#  10. [TRANSFORM]  Calcular KPIs (ventas por sucursal, ticket promedio, etc.)
#  11. [LOAD]       Guardar datos limpios en SQLite
#  12. [LOAD]       Guardar tabla resumen de KPIs en SQLite
#  13. [LOAD]       Registrar log con estadísticas del proceso
#
# PARA EJECUTAR:
#   venv\Scripts\python.exe main.py
# ============================================================


# ===========================================================
# SECCIÓN DE IMPORTS (Importación de librerías)
# ===========================================================

# os: módulo estándar de Python para trabajar con rutas y archivos
# Lo usamos para construir rutas que funcionen en cualquier sistema operativo
# (Windows usa \, Linux/Mac usan /) sin preocuparnos por el separador
import os

# logging: módulo estándar para registrar mensajes con distintos niveles
# (DEBUG, INFO, WARNING, ERROR, CRITICAL)
# Lo preferimos sobre print() porque:
#   - Guarda automáticamente en archivo y consola al mismo tiempo
#   - Agrega fecha/hora automáticamente a cada mensaje
#   - Permite filtrar por nivel de severidad
#   - En producción se puede apagar sin tocar el código
import logging

# datetime: para trabajar con fechas y horas
# Lo usamos para registrar cuándo empezó y terminó el ETL
from datetime import datetime

# pandas: LA librería central de este ETL
# Trabaja con datos en forma de "DataFrame" (tabla de filas y columnas)
# Es el estándar de la industria para procesamiento de datos en Python
# Razón por la que usamos pandas y no CSV nativo:
#   - Lee múltiples formatos (CSV, Excel, JSON, SQL) con la misma API
#   - Operaciones vectorizadas: transforma miles de filas en una línea
#   - Manejo integrado de valores nulos (NaN)
#   - Merge/join entre tablas como en SQL
import pandas as pd

# requests: para hacer llamadas HTTP a APIs externas
# En este ETL lo usamos para obtener el tipo de cambio en tiempo real
# Es más simple que urllib (librería estándar) porque:
#   - response.json() convierte la respuesta automáticamente a diccionario
#   - Manejo de errores HTTP más claro
import requests

# sqlite3: módulo estándar para crear/conectar bases de datos SQLite
# Lo usamos SOLO para crear la conexión; las operaciones las hace pandas/sqlalchemy
import sqlite3

# sqlalchemy: crea un "motor" de base de datos que pandas entiende
# pandas necesita este motor para leer y escribir en SQL con df.to_sql()
# Razón para usar sqlalchemy sobre sqlite3 directamente:
#   - Si el día de mañana cambiamos a PostgreSQL, solo cambiamos la cadena de conexión
#   - pandas.to_sql() y pandas.read_sql() requieren una conexión sqlalchemy
from sqlalchemy import create_engine, text

# dotenv: carga el archivo .env y convierte sus líneas en variables de entorno
# Así config como la URL de la API no está hardcodeada en el código
from dotenv import load_dotenv


# ===========================================================
# CONFIGURACIÓN INICIAL
# ===========================================================

# Determinar la carpeta raíz del proyecto
# __file__ es la ruta completa de este script (main.py)
# os.path.dirname() obtiene la carpeta que lo contiene
# os.path.abspath() convierte la ruta relativa a absoluta
RUTA_BASE = os.path.dirname(os.path.abspath(__file__))

# Cargar las variables del archivo .env como variables de entorno
# Después de esta línea, os.getenv("API_TIPO_CAMBIO") funciona
# Si el .env no existe, no falla (solo no carga nada)
load_dotenv(os.path.join(RUTA_BASE, ".env"))

# Leer las variables de configuración del .env
# os.getenv("NOMBRE", "valor_por_defecto") devuelve el valor o el default si no existe
API_URL          = os.getenv("API_TIPO_CAMBIO", "https://api.exchangerate-api.com/v4/latest/USD")
DB_SALIDA_REL    = os.getenv("DB_SALIDA",       "data/output/ventas_etl.db")
LOG_FILE_REL     = os.getenv("LOG_FILE",        "logs/etl.log")

# Convertir rutas relativas a absolutas uniendo con la carpeta base
DB_SALIDA  = os.path.join(RUTA_BASE, DB_SALIDA_REL.replace("/", os.sep))
LOG_FILE   = os.path.join(RUTA_BASE, LOG_FILE_REL.replace("/", os.sep))

# Rutas a los archivos de datos de entrada (generados por preparar_datos.py)
RUTA_CSV_LIMA   = os.path.join(RUTA_BASE, "data", "raw", "ventas_lima.csv")
RUTA_CSV_BOGOTA = os.path.join(RUTA_BASE, "data", "raw", "ventas_bogota.csv")
RUTA_DB_CATALOGO = os.path.join(RUTA_BASE, "data", "raw", "catalogo.db")


# ===========================================================
# CONFIGURACIÓN DEL SISTEMA DE LOGGING
# ===========================================================
# El logging registra en DOS lugares al mismo tiempo:
#   1. Archivo en logs/etl.log (para auditoría y diagnóstico posterior)
#   2. Consola (para ver el progreso en tiempo real)
#
# Nivel INFO: registra mensajes informativos y de error, pero no debug

def configurar_logging():
    """
    Configura el sistema de logging del ETL.

    Crea dos "handlers" (manejadores):
      - FileHandler: escribe en el archivo de log
      - StreamHandler: muestra en la consola
    Ambos usan el mismo formato con fecha, nivel y mensaje.

    No recibe parámetros ni devuelve nada.
    Modifica el logger raíz (root logger) globalmente.
    """
    # Crear la carpeta de logs si no existe
    # exist_ok=True evita el error si ya existe (no lanza excepción)
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

    # Formato de cada línea de log:
    # 2024-01-15 10:30:45 | INFO | Mensaje aquí
    formato = "%(asctime)s | %(levelname)-8s | %(message)s"
    fecha_formato = "%Y-%m-%d %H:%M:%S"

    # basicConfig configura el logger raíz una sola vez
    # Cualquier llamada a logging.info() en cualquier parte del script
    # usará esta configuración
    logging.basicConfig(
        level=logging.INFO,           # Registrar INFO, WARNING, ERROR, CRITICAL
        format=formato,
        datefmt=fecha_formato,
        handlers=[
            # FileHandler: guarda en archivo (mode="a" = append, no sobreescribe)
            logging.FileHandler(LOG_FILE, mode="a", encoding="utf-8"),
            # StreamHandler: muestra en la consola (sys.stdout por defecto)
            logging.StreamHandler(),
        ]
    )
    logging.info("="*60)
    logging.info("INICIO DEL PROCESO ETL")
    logging.info("="*60)


# ===========================================================
# FASE 1: EXTRACT (Extracción de datos)
# ===========================================================
# Objetivo: Leer datos desde sus fuentes originales SIN modificarlos.
# La regla del ETL: en Extract solo leemos, nunca transformamos.
# Si algo falla aquí, no tiene sentido continuar.

def extraer_csv(ruta_archivo, nombre_fuente):
    """
    Lee un archivo CSV y lo convierte en un DataFrame de pandas.

    ¿Por qué esta función en lugar de llamar pd.read_csv() directamente?
    Porque centraliza el manejo de errores: si el archivo no existe
    o tiene problemas de encoding, el error se registra y el script
    puede decidir si continuar o parar.

    Parámetros:
        ruta_archivo (str): Ruta absoluta al archivo CSV.
        nombre_fuente (str): Nombre descriptivo para el log (ej: "Lima", "Bogotá").

    Devuelve:
        pd.DataFrame: El contenido del CSV como tabla de pandas.
                      Si falla, devuelve None.

    Ejemplo de uso:
        df_lima = extraer_csv("/data/raw/ventas_lima.csv", "Lima")
    """
    logging.info(f"[EXTRACT] Leyendo CSV: {nombre_fuente} ({ruta_archivo})")

    try:
        # pd.read_csv() lee el archivo y crea un DataFrame
        # encoding="utf-8": los archivos vienen con caracteres especiales
        #   (tildes en "Bogotá", ñ en "año") que UTF-8 soporta correctamente
        # dtype=str: leer TODAS las columnas como texto inicialmente
        #   Razón: evitar que pandas interprete "01-01-2024" como número
        #   o que descarte ceros iniciales en códigos como "P001"
        #   La conversión de tipos la hacemos nosotros en Transform
        df = pd.read_csv(ruta_archivo, encoding="utf-8", dtype=str)

        logging.info(f"[EXTRACT]   → {len(df)} filas leídas desde {nombre_fuente}")
        return df

    except FileNotFoundError:
        # El archivo no existe: registramos el error y devolvemos None
        # El código que llama a esta función debe manejar el None
        logging.error(f"[EXTRACT] Archivo no encontrado: {ruta_archivo}")
        return None

    except Exception as e:
        # Captura cualquier otro error inesperado (permisos, corrupción, etc.)
        logging.error(f"[EXTRACT] Error al leer {nombre_fuente}: {e}")
        return None


def extraer_tipo_cambio(api_url):
    """
    Consulta una API REST para obtener los tipos de cambio respecto al USD.

    ¿Por qué consultar una API en lugar de hardcodear los valores?
    Los tipos de cambio fluctúan diariamente. Hardcodearlos significaría
    resultados incorrectos. La API nos da valores actualizados en tiempo real.

    La API que usamos (exchangerate-api.com) devuelve un JSON así:
    {
        "base": "USD",
        "rates": {
            "PEN": 3.72,   ← 1 USD = 3.72 soles peruanos
            "COP": 4050.0, ← 1 USD = 4050 pesos colombianos
            "MXN": 17.5,
            ...
        }
    }

    Parámetros:
        api_url (str): URL completa de la API de tipo de cambio.

    Devuelve:
        dict: Diccionario {"PEN": 3.72, "COP": 4050.0, ...}
              Si falla la API, devuelve tasas de respaldo hardcodeadas.

    Ejemplo de uso:
        tasas = extraer_tipo_cambio("https://api.exchangerate-api.com/v4/latest/USD")
        precio_usd = precio_pen / tasas["PEN"]
    """
    logging.info(f"[EXTRACT] Consultando API de tipo de cambio: {api_url}")

    try:
        # requests.get() hace una petición HTTP GET a la URL
        # timeout=10: si la API no responde en 10 segundos, lanza un error
        # (sin timeout, el script podría quedar colgado indefinidamente)
        respuesta = requests.get(api_url, timeout=10)

        # raise_for_status() lanza una excepción si el código HTTP es un error
        # (4xx = error del cliente, 5xx = error del servidor)
        # Ej: si la API está caída devuelve 503, esto lo convierte en excepción
        respuesta.raise_for_status()

        # .json() convierte el cuerpo de la respuesta de texto JSON a dict Python
        # Es equivalente a: json.loads(respuesta.text)
        datos = respuesta.json()

        # Extraemos solo el sub-diccionario "rates" que tiene las tasas
        tasas = datos.get("rates", {})
        logging.info(f"[EXTRACT]   → Tipo de cambio obtenido. PEN={tasas.get('PEN')}, COP={tasas.get('COP')}")
        return tasas

    except requests.exceptions.ConnectionError:
        logging.warning("[EXTRACT] Sin conexión a internet. Usando tasas de respaldo.")

    except requests.exceptions.Timeout:
        logging.warning("[EXTRACT] API tardó demasiado. Usando tasas de respaldo.")

    except requests.exceptions.HTTPError as e:
        logging.warning(f"[EXTRACT] Error HTTP de la API: {e}. Usando tasas de respaldo.")

    except Exception as e:
        logging.warning(f"[EXTRACT] Error inesperado con la API: {e}. Usando tasas de respaldo.")

    # TASAS DE RESPALDO: si la API falla, usamos valores aproximados
    # Esto garantiza que el ETL no se detenga por un problema externo
    # En producción, estas tasas vendrían de una caché o un archivo local
    tasas_respaldo = {"PEN": 3.72, "COP": 4050.0, "USD": 1.0}
    logging.info(f"[EXTRACT]   → Usando tasas de respaldo: {tasas_respaldo}")
    return tasas_respaldo


def extraer_catalogo_productos(ruta_db):
    """
    Lee la tabla de productos desde una base de datos SQLite.

    ¿Por qué usar SQLite para el catálogo?
    En muchas empresas el catálogo maestro de productos vive en un ERP
    (sistema de gestión empresarial) que se puede exportar o consultar
    vía SQL. SQLite simula ese escenario sin necesitar un servidor.

    Parámetros:
        ruta_db (str): Ruta al archivo .db de SQLite.

    Devuelve:
        pd.DataFrame: Tabla de productos con columnas:
                      id_producto, nombre, categoria, costo_usd
                      Si falla, devuelve None.

    Ejemplo de uso:
        catalogo = extraer_catalogo_productos("/data/raw/catalogo.db")
    """
    logging.info(f"[EXTRACT] Leyendo catálogo de productos desde: {ruta_db}")

    try:
        # Creamos un "engine" (motor de base de datos) de SQLAlchemy
        # La cadena de conexión para SQLite es: "sqlite:///ruta/al/archivo.db"
        # Los tres /// significan ruta relativa; cuatro //// = ruta absoluta en Windows
        # Usamos f"sqlite:///{ruta_db}" para construir la ruta dinámica
        engine = create_engine(f"sqlite:///{ruta_db}")

        # pd.read_sql() ejecuta una consulta SQL y devuelve el resultado como DataFrame
        # Es mucho más cómodo que sqlite3.cursor.fetchall() + crear DataFrame manual
        # La consulta SELECT * FROM productos trae todas las columnas y filas
        df_catalogo = pd.read_sql("SELECT * FROM productos", engine)

        logging.info(f"[EXTRACT]   → {len(df_catalogo)} productos en catálogo")
        return df_catalogo

    except Exception as e:
        logging.error(f"[EXTRACT] Error al leer catálogo: {e}")
        return None


# ===========================================================
# FASE 2: TRANSFORM (Transformación de datos)
# ===========================================================
# Objetivo: Limpiar, unificar y enriquecer los datos extraídos.
# Esta fase es la más compleja del ETL: aquí se aplica la lógica
# de negocio y se garantiza la calidad de los datos.

def unificar_fuentes(df_lima, df_bogota):
    """
    Combina los DataFrames de Lima y Bogotá en una sola tabla unificada.

    ¿Por qué una función separada para esto?
    Porque en un ETL real puede haber 10 sucursales. Esta función
    puede recibir una lista de DataFrames y apilarlos todos.

    La operación se llama "apilado vertical" o UNION en SQL:
    tomamos las mismas columnas de cada fuente y las ponemos una debajo de la otra.

    Parámetros:
        df_lima (pd.DataFrame): Ventas de la sucursal Lima.
        df_bogota (pd.DataFrame): Ventas de la sucursal Bogotá.

    Devuelve:
        pd.DataFrame: DataFrame unificado con todas las ventas de ambas sucursales.
                      Los índices se reinician (0, 1, 2, ...) para evitar duplicados.
    """
    logging.info("[TRANSFORM] Unificando fuentes de datos...")

    # pd.concat() apila DataFrames verticalmente (como SQL UNION ALL)
    # ignore_index=True: reinicia el índice de 0 en adelante
    #   Sin esto, el DataFrame unificado tendría índices repetidos (0,1,2,0,1,2)
    #   lo que causaría problemas en operaciones posteriores
    df_unificado = pd.concat([df_lima, df_bogota], ignore_index=True)

    logging.info(f"[TRANSFORM]   → Filas después de unificar: {len(df_unificado)}")
    return df_unificado


def limpiar_nulos(df):
    """
    Elimina o maneja filas con valores faltantes (NaN/nulos).

    ¿Qué es un valor nulo en pandas?
    Cuando una celda está vacía, pandas la representa como NaN (Not a Number).
    Por ejemplo, en nuestro CSV de Lima, V009 tiene precio_unitario vacío.

    Estrategia de limpieza:
    - precio_unitario nulo → no podemos calcular el monto de la venta → descartar fila
    - cantidad nula → no podemos calcular el monto → descartar fila
    - Otros nulos → reportar pero mantener

    Parámetros:
        df (pd.DataFrame): DataFrame con posibles valores nulos.

    Devuelve:
        pd.DataFrame: DataFrame sin filas con nulos en columnas críticas.
    """
    logging.info("[TRANSFORM] Limpiando valores nulos...")

    filas_antes = len(df)

    # Primero reemplazamos strings vacíos ("") por NaN real de pandas
    # Esto es necesario porque leímos todo como dtype=str en el Extract
    # pd.NA y float('nan') son distintos; replace('', pd.NA) unifica ambos
    df = df.replace("", pd.NA)

    # dropna() elimina filas donde las columnas especificadas sean NaN
    # subset=['precio_unitario', 'cantidad']: solo revisamos estas columnas críticas
    # how='any': si CUALQUIERA de las columnas tiene NaN, elimina la fila
    df = df.dropna(subset=["precio_unitario", "cantidad"])

    filas_eliminadas = filas_antes - len(df)
    logging.info(f"[TRANSFORM]   → {filas_eliminadas} filas eliminadas por nulos")
    logging.info(f"[TRANSFORM]   → {len(df)} filas restantes")

    return df


def eliminar_duplicados(df):
    """
    Detecta y elimina filas duplicadas basándose en el ID de venta.

    ¿Por qué pueden existir duplicados?
    - Errores en el sistema fuente (doble registro)
    - Reintentos de carga automática que insertaron la misma venta dos veces
    - Archivos exportados que se solapan con períodos anteriores

    Estrategia:
    Si el mismo id_venta aparece más de una vez, mantenemos la PRIMERA ocurrencia
    y descartamos las repeticiones.

    Parámetros:
        df (pd.DataFrame): DataFrame que puede contener duplicados.

    Devuelve:
        pd.DataFrame: DataFrame sin filas duplicadas por id_venta.
    """
    logging.info("[TRANSFORM] Eliminando duplicados...")

    filas_antes = len(df)

    # drop_duplicates() elimina filas repetidas
    # subset=['id_venta']: considera duplicado si id_venta es igual (ignora otras columnas)
    #   Sin subset, exigiría que TODAS las columnas sean idénticas
    # keep='first': de los duplicados, mantiene el primero que apareció
    # inplace=False: no modifica el original, devuelve uno nuevo (más seguro)
    df = df.drop_duplicates(subset=["id_venta"], keep="first")

    filas_eliminadas = filas_antes - len(df)
    logging.info(f"[TRANSFORM]   → {filas_eliminadas} duplicados eliminados")
    logging.info(f"[TRANSFORM]   → {len(df)} filas únicas")

    # Reiniciar el índice después de eliminar filas para que sea secuencial (0,1,2,...)
    # drop=True: no agregar el índice viejo como columna nueva
    return df.reset_index(drop=True)


def parsear_fechas(df):
    """
    Convierte la columna 'fecha' de texto a tipo fecha (datetime) de pandas.

    ¿Por qué es necesario convertir fechas?
    pandas lee todo como texto (str) cuando usamos dtype=str.
    Para filtrar por rango de fechas, ordenar cronológicamente o agrupar
    por mes/año, necesitamos que la columna sea de tipo datetime, no str.

    Problema real: nuestros datos tienen dos formatos de fecha:
    - Lima:   "2024-01-15" (formato ISO: YYYY-MM-DD)
    - Bogotá: "19-01-2024" (formato europeo: DD-MM-YYYY)

    pd.to_datetime con format='mixed' intenta parsear ambos automáticamente.
    Las fechas que no puede parsear (formato completamente inválido) se
    convierten en NaT (Not a Time), el equivalente de NaN para fechas.

    Parámetros:
        df (pd.DataFrame): DataFrame con columna 'fecha' como texto.

    Devuelve:
        pd.DataFrame: DataFrame con 'fecha' como datetime y sin filas con NaT.
    """
    logging.info("[TRANSFORM] Parseando y validando fechas...")

    # pd.to_datetime() convierte texto a tipo datetime
    # errors='coerce': si no puede convertir, pone NaT (en lugar de lanzar excepción)
    # format='mixed': intenta varios formatos de fecha automáticamente
    #   Alternativa: format='%Y-%m-%d' es más estricto pero falla con formatos mixtos
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce", format="mixed")

    # Contar cuántas fechas fallaron (quedaron como NaT)
    fechas_invalidas = df["fecha"].isna().sum()
    if fechas_invalidas > 0:
        logging.warning(f"[TRANSFORM]   → {fechas_invalidas} fechas inválidas (serán descartadas)")

    # Descartar filas donde la fecha no se pudo parsear
    # Una venta sin fecha válida no sirve para análisis temporales
    df = df.dropna(subset=["fecha"])

    logging.info(f"[TRANSFORM]   → Rango de fechas: {df['fecha'].min().date()} al {df['fecha'].max().date()}")
    return df.reset_index(drop=True)


def convertir_tipos_numericos(df):
    """
    Convierte las columnas numéricas de texto (str) a números reales.

    ¿Por qué convertir? Leímos todo como str para evitar interpretaciones
    incorrectas de pandas. Ahora necesitamos hacer aritmética:
    monto_total = cantidad × precio_unitario

    Esta operación no es posible si ambas columnas son texto.

    Parámetros:
        df (pd.DataFrame): DataFrame con columnas numéricas como str.

    Devuelve:
        pd.DataFrame: DataFrame con 'cantidad' como int y
                      'precio_unitario' como float.
    """
    logging.info("[TRANSFORM] Convirtiendo tipos numéricos...")

    # pd.to_numeric() convierte texto a número
    # errors='coerce': si hay texto no convertible, lo convierte en NaN
    #   (importante: mejor NaN que un error que pare todo el proceso)
    df["cantidad"]        = pd.to_numeric(df["cantidad"],        errors="coerce")
    df["precio_unitario"] = pd.to_numeric(df["precio_unitario"], errors="coerce")

    # Eliminar filas donde la conversión falló (quedaron como NaN)
    df = df.dropna(subset=["cantidad", "precio_unitario"])

    # Asegurar que cantidad sea entero (no tiene sentido vender 2.5 unidades)
    # .astype(int) falla si hay NaN, por eso lo hacemos DESPUÉS del dropna
    df["cantidad"] = df["cantidad"].astype(int)

    logging.info(f"[TRANSFORM]   → Tipos numéricos convertidos correctamente")
    return df.reset_index(drop=True)


def convertir_a_usd(df, tasas_cambio):
    """
    Convierte todos los precios y montos a dólares estadounidenses (USD).

    ¿Por qué convertir a USD?
    Las sucursales trabajan en monedas locales (PEN, COP). Para comparar
    ventas entre sucursales necesitamos una moneda común. USD es el estándar
    en análisis financiero internacional.

    Fórmula de conversión:
        precio_USD = precio_moneda_local / tasa_de_cambio

    Ejemplo:
        precio_PEN = 150.00 (soles)
        tasa PEN   = 3.72   (1 USD = 3.72 soles)
        precio_USD = 150.00 / 3.72 = 40.32 USD

    Parámetros:
        df (pd.DataFrame): DataFrame con columnas 'precio_unitario' y 'moneda'.
        tasas_cambio (dict): Diccionario {"PEN": 3.72, "COP": 4050.0, ...}

    Devuelve:
        pd.DataFrame: DataFrame con nueva columna 'precio_usd' y 'monto_total_usd'.
    """
    logging.info("[TRANSFORM] Convirtiendo montos a USD...")

    def precio_a_usd(row):
        """
        Función auxiliar que convierte una sola fila al precio en USD.

        Se aplica fila por fila con df.apply(axis=1).
        Recibe una fila (pd.Series) y devuelve el precio en USD (float).
        """
        moneda = row["moneda"]
        precio = row["precio_unitario"]

        # Obtener la tasa de cambio para esta moneda
        # .get(moneda, 1.0): si la moneda no está en el diccionario, usamos 1.0
        # (tratamos la moneda desconocida como si ya fuera USD)
        tasa = tasas_cambio.get(moneda, 1.0)

        if tasa == 0:
            # Protección contra división por cero (si la API devuelve 0 por error)
            return 0.0

        # División: precio en moneda local ÷ tasa = precio en USD
        return round(precio / tasa, 4)

    # df.apply(funcion, axis=1): aplica la función a cada fila (axis=1 = por filas)
    # Es más eficiente que un for loop para procesar grandes volúmenes
    df["precio_usd"] = df.apply(precio_a_usd, axis=1)

    # Calcular el monto total de la venta en USD
    # Operación vectorizada: multiplica cada elemento de las columnas elemento a elemento
    # Mucho más rápido que un for loop
    df["monto_total_usd"] = df["precio_usd"] * df["cantidad"]

    logging.info(f"[TRANSFORM]   → Conversión completada. Monto total USD: ${df['monto_total_usd'].sum():,.2f}")
    return df


def enriquecer_con_catalogo(df_ventas, df_catalogo):
    """
    Agrega información del catálogo de productos a las ventas.

    ¿Por qué "enriquecer"?
    Las ventas solo tienen el código del producto (P001, P002...).
    Para el análisis necesitamos el nombre y categoría del producto.
    Esta operación se llama "enriquecimiento" o "lookup join".

    Es equivalente a un SQL JOIN:
        SELECT v.*, p.nombre, p.categoria
        FROM ventas v
        LEFT JOIN productos p ON v.id_producto = p.id_producto

    Parámetros:
        df_ventas (pd.DataFrame): Ventas con columna 'id_producto'.
        df_catalogo (pd.DataFrame): Catálogo con id_producto, nombre, categoria.

    Devuelve:
        pd.DataFrame: Ventas enriquecidas con nombre y categoría del producto.
    """
    logging.info("[TRANSFORM] Enriqueciendo ventas con catálogo de productos...")

    # Seleccionamos solo las columnas del catálogo que nos interesan
    # Evitamos traer columnas innecesarias que generarían columnas duplicadas
    catalogo_reducido = df_catalogo[["id_producto", "nombre", "categoria"]]

    # pd.merge() hace el JOIN entre dos DataFrames
    # on="id_producto": columna común entre ambos DataFrames (clave de unión)
    # how="left": LEFT JOIN → mantiene TODAS las filas de df_ventas
    #   aunque el producto no esté en el catálogo (aparecerá con NaN en nombre/categoria)
    #   Si usáramos how="inner", perderíamos ventas de productos no catalogados
    df_enriquecido = pd.merge(df_ventas, catalogo_reducido, on="id_producto", how="left")

    # Contar cuántas ventas no encontraron su producto en el catálogo
    sin_catalogo = df_enriquecido["nombre"].isna().sum()
    if sin_catalogo > 0:
        logging.warning(f"[TRANSFORM]   → {sin_catalogo} ventas con productos no en catálogo")
    else:
        logging.info("[TRANSFORM]   → Todos los productos encontrados en catálogo")

    return df_enriquecido


def calcular_kpis(df):
    """
    Calcula los KPIs (Key Performance Indicators) del negocio.

    KPI = Indicador Clave de Rendimiento. Son métricas que resumen
    el desempeño del negocio para toma de decisiones.

    Los KPIs que calculamos:
    1. Ventas totales por sucursal (en USD)
    2. Producto más vendido (por cantidad total)
    3. Ticket promedio por sucursal (monto promedio por transacción)
    4. Ventas por categoría de producto
    5. Ventas por día

    Parámetros:
        df (pd.DataFrame): DataFrame limpio y enriquecido con todas las ventas.

    Devuelve:
        dict: Diccionario con los DataFrames de cada KPI.
              {"ventas_por_sucursal": df, "producto_mas_vendido": df, ...}
    """
    logging.info("[TRANSFORM] Calculando KPIs de negocio...")

    kpis = {}

    # ─── KPI 1: Ventas totales por sucursal ────────────────────────────────
    # groupby("sucursal"): agrupa todas las filas por el valor de la columna "sucursal"
    # ["monto_total_usd"]: seleccionamos solo esta columna para agregar
    # .agg(): aplica funciones de agregación
    #   sum → total vendido en USD
    #   count → número de transacciones
    # .round(2): redondear a 2 decimales para presentación
    kpis["ventas_por_sucursal"] = (
        df.groupby("sucursal")["monto_total_usd"]
        .agg(total_usd="sum", num_transacciones="count")
        .round(2)
        .reset_index()
    )

    # ─── KPI 2: Productos más vendidos por cantidad ─────────────────────────
    kpis["productos_mas_vendidos"] = (
        df.groupby(["id_producto", "nombre"])["cantidad"]
        .sum()
        .sort_values(ascending=False)  # Ordenar de mayor a menor
        .reset_index()
        .rename(columns={"cantidad": "total_unidades"})
    )

    # ─── KPI 3: Ticket promedio por sucursal ────────────────────────────────
    # El "ticket promedio" es cuánto gasta en promedio un cliente por compra
    # = suma de todos los montos / número de transacciones
    kpis["ticket_promedio"] = (
        df.groupby("sucursal")["monto_total_usd"]
        .mean()
        .round(2)
        .reset_index()
        .rename(columns={"monto_total_usd": "ticket_promedio_usd"})
    )

    # ─── KPI 4: Ventas por categoría de producto ────────────────────────────
    kpis["ventas_por_categoria"] = (
        df.groupby("categoria")["monto_total_usd"]
        .agg(total_usd="sum", num_productos_vendidos="count")
        .round(2)
        .sort_values("total_usd", ascending=False)
        .reset_index()
    )

    # ─── KPI 5: Evolución de ventas diarias ─────────────────────────────────
    # dt.date extrae solo la parte de fecha (sin hora) de un datetime
    df["fecha_dia"] = df["fecha"].dt.date
    kpis["ventas_diarias"] = (
        df.groupby("fecha_dia")["monto_total_usd"]
        .sum()
        .round(2)
        .reset_index()
        .rename(columns={"monto_total_usd": "total_dia_usd"})
    )

    # Registrar en el log un resumen de los KPIs más importantes
    for nombre, df_kpi in kpis.items():
        logging.info(f"[TRANSFORM]   → KPI '{nombre}': {len(df_kpi)} grupos calculados")

    return kpis


# ===========================================================
# FASE 3: LOAD (Carga de datos)
# ===========================================================
# Objetivo: Persistir los datos limpios y los KPIs en la base de datos final.
# Esta fase escribe en el destino; los errores aquí son los más graves
# porque ya procesamos todo y perderíamos el trabajo hecho.

def cargar_datos_limpios(df, engine):
    """
    Guarda el DataFrame con las ventas limpias y enriquecidas en SQLite.

    ¿Por qué guardar en una base de datos y no en otro CSV?
    - Una base de datos permite consultas SQL eficientes para análisis
    - Múltiples usuarios pueden consultar simultáneamente
    - Se pueden agregar índices para acelerar búsquedas
    - Es el formato que consumen herramientas de BI (Tableau, Power BI)

    Parámetros:
        df (pd.DataFrame): DataFrame con todas las ventas procesadas.
        engine: Motor SQLAlchemy para conectar con la base de datos.

    Devuelve:
        int: Número de filas insertadas. -1 si hubo error.
    """
    logging.info("[LOAD] Guardando datos limpios en base de datos...")

    try:
        # df.to_sql() inserta el DataFrame como una tabla en la base de datos
        # name="ventas_limpias": nombre de la tabla SQL a crear/reemplazar
        # con=engine: la conexión a la base de datos
        # if_exists="replace": si la tabla ya existe, la elimina y la recrea
        #   Alternativa "append": agrega filas sin borrar las existentes
        #   Usamos "replace" porque cada ejecución del ETL es una carga completa
        # index=False: no guardar el índice de pandas como columna en SQL
        #   (el índice 0,1,2 de pandas no tiene valor de negocio)
        filas = df.to_sql(
            name="ventas_limpias",
            con=engine,
            if_exists="replace",
            index=False
        )

        logging.info(f"[LOAD]   → {filas} filas insertadas en tabla 'ventas_limpias'")
        return filas

    except Exception as e:
        logging.error(f"[LOAD] Error al guardar datos limpios: {e}")
        return -1


def cargar_kpis(kpis, engine):
    """
    Guarda cada tabla de KPIs como una tabla separada en la base de datos.

    ¿Por qué tablas separadas para cada KPI?
    Las herramientas de BI y reportes suelen consultar vistas pre-calculadas
    en lugar de recalcular los KPIs desde los datos crudos cada vez.
    Esto hace los dashboards mucho más rápidos.

    Parámetros:
        kpis (dict): Diccionario {"nombre_kpi": DataFrame, ...}
        engine: Motor SQLAlchemy para conectar con la base de datos.

    Devuelve:
        None
    """
    logging.info("[LOAD] Guardando tablas de KPIs...")

    for nombre_kpi, df_kpi in kpis.items():
        try:
            # El nombre de la tabla SQL será "kpi_" + nombre del KPI
            # Ej: "kpi_ventas_por_sucursal", "kpi_ticket_promedio"
            nombre_tabla = f"kpi_{nombre_kpi}"

            df_kpi.to_sql(
                name=nombre_tabla,
                con=engine,
                if_exists="replace",
                index=False
            )
            logging.info(f"[LOAD]   → KPI '{nombre_tabla}': {len(df_kpi)} filas guardadas")

        except Exception as e:
            logging.error(f"[LOAD] Error al guardar KPI '{nombre_kpi}': {e}")


def generar_resumen_log(df_final, kpis, tiempo_inicio):
    """
    Genera un resumen ejecutivo del proceso ETL en el log.

    Este resumen es la "hoja de ruta" del proceso: permite a quien
    revise los logs saber rápidamente si el ETL fue exitoso y
    cuántos datos procesó sin necesidad de ir a la base de datos.

    Parámetros:
        df_final (pd.DataFrame): DataFrame con todas las ventas procesadas.
        kpis (dict): Diccionario con los KPIs calculados.
        tiempo_inicio (datetime): Momento en que empezó el ETL.

    Devuelve:
        None (solo escribe en el log)
    """
    # Calcular cuánto tiempo tomó todo el proceso
    tiempo_fin = datetime.now()
    duracion   = (tiempo_fin - tiempo_inicio).total_seconds()

    logging.info("")
    logging.info("="*60)
    logging.info("RESUMEN DEL PROCESO ETL")
    logging.info("="*60)
    logging.info(f"  Hora inicio:           {tiempo_inicio.strftime('%Y-%m-%d %H:%M:%S')}")
    logging.info(f"  Hora fin:              {tiempo_fin.strftime('%Y-%m-%d %H:%M:%S')}")
    logging.info(f"  Duración total:        {duracion:.2f} segundos")
    logging.info(f"  Filas procesadas:      {len(df_final)}")
    logging.info(f"  Sucursales:            {df_final['sucursal'].nunique()}")
    logging.info(f"  Productos únicos:      {df_final['id_producto'].nunique()}")
    logging.info(f"  Rango de fechas:       {df_final['fecha'].min().date()} → {df_final['fecha'].max().date()}")
    logging.info(f"  Total vendido (USD):   ${df_final['monto_total_usd'].sum():,.2f}")
    logging.info("")

    # Mostrar el top KPI: ventas por sucursal
    if "ventas_por_sucursal" in kpis:
        logging.info("  VENTAS POR SUCURSAL:")
        for _, fila in kpis["ventas_por_sucursal"].iterrows():
            logging.info(f"    {fila['sucursal']:15s} → ${fila['total_usd']:>10,.2f} USD  ({int(fila['num_transacciones'])} ventas)")

    # Mostrar producto más vendido
    if "productos_mas_vendidos" in kpis:
        top = kpis["productos_mas_vendidos"].iloc[0]
        logging.info(f"\n  PRODUCTO MÁS VENDIDO:  {top['nombre']} ({int(top['total_unidades'])} unidades)")

    logging.info("="*60)
    logging.info("ETL COMPLETADO EXITOSAMENTE")
    logging.info("="*60)


# ===========================================================
# FUNCIÓN PRINCIPAL: Orquestador del ETL
# ===========================================================
# Esta función llama a todas las demás en el orden correcto.
# Es el "director de orquesta" que coordina Extract → Transform → Load.

def main():
    """
    Función principal que orquesta todo el pipeline ETL.

    Ejecuta las tres fases en orden:
    1. EXTRACT: Lee datos de CSV, API y SQLite
    2. TRANSFORM: Limpia, unifica, convierte y calcula KPIs
    3. LOAD: Guarda resultados en SQLite de salida

    El uso de try/except en cada fase permite que el script
    registre exactamente dónde falló sin mostrar un error críptico.
    """
    # Registrar el momento de inicio para calcular la duración total
    tiempo_inicio = datetime.now()

    # Configurar el sistema de logging ANTES de cualquier otra operación
    configurar_logging()

    logging.info(f"Directorio base del proyecto: {RUTA_BASE}")

    # ─── FASE 1: EXTRACT ──────────────────────────────────────────────────

    logging.info("")
    logging.info("─── FASE 1: EXTRACT ────────────────────────────────────")

    # Extraer CSV de Lima (ventas en Soles PEN)
    df_lima = extraer_csv(RUTA_CSV_LIMA, "Lima")
    if df_lima is None:
        # Si no podemos leer Lima, abortamos: es un dato crítico
        logging.critical("No se pudo leer el CSV de Lima. Abortando ETL.")
        return

    # Extraer CSV de Bogotá (ventas en Pesos COP)
    df_bogota = extraer_csv(RUTA_CSV_BOGOTA, "Bogotá")
    if df_bogota is None:
        logging.critical("No se pudo leer el CSV de Bogotá. Abortando ETL.")
        return

    # Extraer tipo de cambio desde la API
    # Si falla la API, extraer_tipo_cambio() devuelve tasas de respaldo
    # Por eso no abortamos aquí, el ETL puede continuar con valores aproximados
    tasas_cambio = extraer_tipo_cambio(API_URL)

    # Extraer catálogo de productos desde SQLite
    df_catalogo = extraer_catalogo_productos(RUTA_DB_CATALOGO)
    if df_catalogo is None:
        logging.critical("No se pudo leer el catálogo de productos. Abortando ETL.")
        return

    logging.info("─── FASE 1 completada exitosamente ─────────────────────")

    # ─── FASE 2: TRANSFORM ────────────────────────────────────────────────

    logging.info("")
    logging.info("─── FASE 2: TRANSFORM ──────────────────────────────────")

    # Cada función transforma el DataFrame y devuelve uno nuevo
    # Pasamos el resultado de una función a la siguiente (pipeline encadenado)

    # Paso 1: Apilar las dos fuentes en un solo DataFrame
    df = unificar_fuentes(df_lima, df_bogota)

    # Paso 2: Reemplazar vacíos y eliminar filas sin datos críticos
    df = limpiar_nulos(df)

    # Paso 3: Detectar y eliminar ventas duplicadas
    df = eliminar_duplicados(df)

    # Paso 4: Convertir texto a fechas reales y descartar fechas inválidas
    df = parsear_fechas(df)

    # Paso 5: Convertir texto a números para poder hacer aritmética
    df = convertir_tipos_numericos(df)

    # Paso 6: Convertir todos los montos a USD usando los tipos de cambio
    df = convertir_a_usd(df, tasas_cambio)

    # Paso 7: Agregar nombre y categoría del producto desde el catálogo
    df = enriquecer_con_catalogo(df, df_catalogo)

    # Paso 8: Calcular los KPIs de negocio
    kpis = calcular_kpis(df)

    logging.info("─── FASE 2 completada exitosamente ─────────────────────")

    # ─── FASE 3: LOAD ─────────────────────────────────────────────────────

    logging.info("")
    logging.info("─── FASE 3: LOAD ───────────────────────────────────────")

    # Crear la carpeta de salida si no existe
    os.makedirs(os.path.dirname(DB_SALIDA), exist_ok=True)

    # Crear el motor de SQLAlchemy para la base de datos de salida
    # Esta es la base de datos DESTINO (diferente al catálogo de entrada)
    engine_salida = create_engine(f"sqlite:///{DB_SALIDA}")
    logging.info(f"[LOAD] Base de datos destino: {DB_SALIDA}")

    # Guardar las ventas limpias y enriquecidas
    cargar_datos_limpios(df, engine_salida)

    # Guardar cada KPI como tabla separada
    cargar_kpis(kpis, engine_salida)

    # También guardar el DataFrame procesado como CSV para revisión
    ruta_csv_salida = os.path.join(RUTA_BASE, "data", "output", "ventas_procesadas.csv")
    df.to_csv(ruta_csv_salida, index=False, encoding="utf-8")
    logging.info(f"[LOAD]   → CSV de salida guardado en: {ruta_csv_salida}")

    logging.info("─── FASE 3 completada exitosamente ─────────────────────")

    # ─── RESUMEN FINAL ────────────────────────────────────────────────────

    generar_resumen_log(df, kpis, tiempo_inicio)


# ===========================================================
# PUNTO DE ENTRADA DEL SCRIPT
# ===========================================================
# Esta sección es la convención estándar de Python para scripts ejecutables.
#
# ¿Qué significa `if __name__ == "__main__"`?
# Cuando Python ejecuta un archivo, asigna la variable __name__:
#   - Si el archivo se ejecuta DIRECTAMENTE: __name__ = "__main__"
#   - Si el archivo se IMPORTA desde otro: __name__ = nombre del módulo
#
# Esta condición garantiza que main() SOLO se ejecute cuando corremos
# este script directamente (python main.py), no cuando otro archivo
# lo importe como módulo. Es una buena práctica que separa la lógica
# de ejecución de la lógica de definición.

if __name__ == "__main__":
    main()
