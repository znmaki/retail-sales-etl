# ============================================================
# src/utils/helpers.py - Funciones auxiliares reutilizables
# ============================================================
#
# PROPÓSITO DE ESTE MÓDULO:
#   Contener pequeñas funciones de utilidad que son usadas por
#   múltiples módulos del proyecto y que NO pertenecen
#   específicamente a Extract, Transform ni Load.
#
# PRINCIPIO: DRY (Don't Repeat Yourself - No te repitas)
#   En lugar de copiar la misma lógica en varios archivos,
#   la centralizamos aquí. Si hay un bug, lo corregimos en
#   un solo lugar.
#
# EJEMPLOS DE FUNCIONES EN ESTE MÓDULO:
#   - Crear carpetas si no existen (lo usan varios módulos)
#   - Medir y registrar tiempo de ejecución
#   - Formatear números para reportes
#   - Construir cadenas de conexión a bases de datos
# ============================================================

# os: para operaciones del sistema de archivos
import os

# time: para medir duración de operaciones del ETL
import time

# pathlib.Path: para trabajar con rutas de forma segura entre sistemas operativos
from pathlib import Path

# datetime: para trabajar con fechas y horas en los reportes
from datetime import datetime

# typing: anotaciones de tipo que hacen el código más legible y fácil de verificar
# Callable es el tipo para "una función que se puede llamar"
# Any es el tipo comodín cuando no sabemos el tipo exacto
from typing import Callable, Any

# Importamos el logger del proyecto para registrar eventos desde helpers
from src.utils.logger import get_logger

logger = get_logger()


# ============================================================
# FUNCIONES DE SISTEMA DE ARCHIVOS
# ============================================================

def crear_carpetas_necesarias(*rutas: Path) -> None:
    """
    Crea una o más carpetas si no existen. No falla si ya existen.

    ¿Por qué recibir *rutas en lugar de una sola ruta?
    El asterisco (*) permite pasar cualquier cantidad de argumentos.
    Así se pueden crear varias carpetas en una sola llamada:
        crear_carpetas_necesarias(ruta_output, ruta_logs, ruta_raw)

    ¿Por qué exist_ok=True?
    Sin este parámetro, os.makedirs() lanzaría un error si la carpeta
    ya existe. Con exist_ok=True simplemente no hace nada si ya existe.

    Parámetros:
        *rutas (Path): Una o más rutas de carpetas a crear.

    Devuelve:
        None
    """
    for ruta in rutas:
        os.makedirs(ruta, exist_ok=True)
        logger.debug(f"[helpers] Carpeta verificada/creada: {ruta}")


# ============================================================
# DECORADOR DE TIEMPO DE EJECUCIÓN
# ============================================================
# Un "decorador" en Python es una función que envuelve a otra función
# para agregar comportamiento extra sin modificar la función original.
# Se aplica con @medir_tiempo antes de la definición de la función.
#
# Ejemplo de uso:
#   @medir_tiempo
#   def mi_funcion():
#       ...
# → Cada vez que se llame mi_funcion(), medirá y logeará el tiempo

def medir_tiempo(funcion: Callable) -> Callable:
    """
    Decorador que mide y registra el tiempo de ejecución de una función.

    Un decorador es una función que recibe otra función como argumento
    y devuelve una función "mejorada" con comportamiento adicional.
    En este caso, agrega medición de tiempo automática.

    ¿Por qué usar un decorador en lugar de medir el tiempo manualmente?
    Sin decorador, tendríamos que escribir esto en cada función:
        inicio = time.time()
        resultado = mi_funcion()
        fin = time.time()
        logger.info(f"Duración: {fin - inicio:.2f}s")

    Con el decorador, esa lógica se escribe UNA sola vez aquí y se aplica
    con solo escribir @medir_tiempo antes de cualquier función.

    Parámetros:
        funcion (Callable): La función a decorar.

    Devuelve:
        Callable: La misma función envuelta con medición de tiempo.

    Ejemplo de uso:
        @medir_tiempo
        def extraer_csv(ruta):
            ...
        # → Al llamar extraer_csv(), el log registrará cuánto tardó
    """
    # functools.wraps preserva el nombre y docstring original de la función
    # Sin esto, todas las funciones decoradas tendrían nombre "wrapper"
    import functools

    @functools.wraps(funcion)
    def wrapper(*args, **kwargs) -> Any:
        """
        Función envolvente (wrapper) que ejecuta la función original
        midiendo el tiempo que tarda.

        *args y **kwargs permiten pasar cualquier argumento a la función
        original sin conocerlos de antemano.
        """
        inicio = time.time()
        logger.debug(f"[timer] Iniciando: {funcion.__name__}()")

        try:
            # Ejecutar la función original con sus argumentos
            resultado = funcion(*args, **kwargs)
            duracion = time.time() - inicio
            logger.info(f"[timer] {funcion.__name__}() completado en {duracion:.3f}s")
            return resultado

        except Exception as e:
            duracion = time.time() - inicio
            # Registrar el error con el tiempo que pasó antes de fallar
            logger.error(f"[timer] {funcion.__name__}() falló después de {duracion:.3f}s → {e}")
            # Re-lanzar la excepción para que el código que llamó la función
            # sepa que algo falló (no la "tragamos" silenciosamente)
            raise

    return wrapper


# ============================================================
# FUNCIONES DE FORMATO PARA REPORTES
# ============================================================

def formatear_moneda(valor: float, simbolo: str = "$", decimales: int = 2) -> str:
    """
    Formatea un número como cadena de moneda con separadores de miles.

    ¿Por qué una función para formatear en lugar de f-string directamente?
    Porque el formato de moneda puede cambiar (símbolo, decimales, separadores)
    y al centralizarlo aquí, el cambio aplica a todos los reportes del proyecto.

    Parámetros:
        valor (float): El número a formatear.
        simbolo (str): Símbolo de moneda. Default "$".
        decimales (int): Dígitos decimales. Default 2.

    Devuelve:
        str: Número formateado. Ejemplo: "$1,234.56"

    Ejemplo:
        formatear_moneda(1234.5678) → "$1,234.57"
        formatear_moneda(1234.5, "S/") → "S/1,234.50"
    """
    # :,.2f es el formato de Python para separadores de miles y 2 decimales
    # La f del formato es "float" y la , activa el separador de miles
    return f"{simbolo}{valor:,.{decimales}f}"


def formatear_porcentaje(valor: float, decimales: int = 1) -> str:
    """
    Formatea un número decimal como porcentaje legible.

    Parámetros:
        valor (float): Número entre 0 y 1 (ej: 0.753 = 75.3%).
        decimales (int): Dígitos decimales. Default 1.

    Devuelve:
        str: Porcentaje formateado. Ejemplo: "75.3%"
    """
    return f"{valor * 100:.{decimales}f}%"


# ============================================================
# FUNCIONES DE VALIDACIÓN DE ENTORNO
# ============================================================

def verificar_archivos_entrada(*rutas: Path) -> bool:
    """
    Verifica que todos los archivos de entrada existen antes de iniciar el ETL.

    ¿Por qué verificar antes del ETL en lugar de dejar que falle después?
    Si verificamos al inicio y reportamos todos los archivos faltantes de una vez,
    el usuario puede corregir todos los problemas antes de relanzar el proceso.
    Si lo dejamos fallar durante el ETL, solo veríamos el primer archivo faltante.

    Parámetros:
        *rutas (Path): Rutas a los archivos que deben existir.

    Devuelve:
        bool: True si TODOS los archivos existen. False si alguno falta.
    """
    todos_existen = True
    for ruta in rutas:
        if not Path(ruta).exists():
            logger.error(f"[helpers] Archivo requerido no encontrado: {ruta}")
            todos_existen = False
        else:
            logger.debug(f"[helpers] Archivo verificado: {ruta}")
    return todos_existen


# ============================================================
# FUNCIONES DE REPORTE EN CONSOLA
# ============================================================

def imprimir_separador(titulo: str = "", ancho: int = 60, caracter: str = "─") -> None:
    """
    Imprime una línea decorativa en el log para separar secciones visualmente.

    Parámetros:
        titulo (str): Texto a centrar en la línea. Default "" (línea vacía).
        ancho (int): Ancho total de la línea. Default 60.
        caracter (str): Carácter de relleno. Default "─".

    Ejemplo:
        imprimir_separador("EXTRACT")
        → "──────────────── EXTRACT ────────────────────────────────"
    """
    if titulo:
        # Centrar el título con caracteres de relleno a ambos lados
        linea = f" {titulo} ".center(ancho, caracter)
    else:
        linea = caracter * ancho
    logger.info(linea)


def generar_timestamp() -> str:
    """
    Devuelve el timestamp actual en formato legible para nombres de archivo.

    Útil para nombrar archivos de log o exportaciones con fecha y hora,
    evitando sobreescribir archivos de ejecuciones anteriores.

    Devuelve:
        str: Timestamp en formato "20240115_103045" (YYYYMMDD_HHMMSS).

    Ejemplo:
        nombre = f"reporte_{generar_timestamp()}.csv"
        → "reporte_20240115_103045.csv"
    """
    return datetime.now().strftime("%Y%m%d_%H%M%S")
