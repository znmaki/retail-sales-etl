# ============================================================
# config/settings.py - Configuración centralizada del proyecto
# ============================================================
#
# PROPÓSITO DE ESTE MÓDULO:
#   Ser la ÚNICA fuente de verdad para toda la configuración
#   del proyecto. En lugar de que cada módulo lea su propia
#   variable de entorno o tenga rutas hardcodeadas, todos
#   importan desde aquí.
#
# VENTAJA DEL PATRÓN "CONFIGURACIÓN CENTRALIZADA":
#   Si mañana cambias la URL de la API o la ruta de la DB,
#   solo modificas este archivo. El resto del código no cambia.
#
# USO EN OTROS MÓDULOS:
#   from config.settings import settings
#   url = settings.API_URL
# ============================================================

# os: para construir rutas absolutas y leer variables de entorno
import os

# pathlib.Path: alternativa moderna a os.path para trabajar con rutas
# Path("/a/b") / "c" es más legible que os.path.join("/a/b", "c")
from pathlib import Path

# load_dotenv: carga el archivo .env como variables de entorno
# Debe llamarse ANTES de cualquier os.getenv() para que los valores estén disponibles
from dotenv import load_dotenv


# ============================================================
# RUTAS BASE DEL PROYECTO
# ============================================================

# Path(__file__) → ruta de este archivo (settings.py)
# .parent        → carpeta config/
# .parent        → carpeta raíz del proyecto (proyecto_etl/)
# .resolve()     → convierte a ruta absoluta (resuelve ".." y symlinks)
RUTA_BASE = Path(__file__).parent.parent.resolve()

# Cargar el .env desde la raíz del proyecto
# override=False: si la variable ya existe en el entorno real, no la sobreescribe
# Útil para no pisar variables de entorno de producción con el .env de desarrollo
load_dotenv(RUTA_BASE / ".env", override=False)


# ============================================================
# CLASE DE CONFIGURACIÓN
# ============================================================
# Usamos una clase con atributos de clase (no de instancia) por dos razones:
# 1. Agrupa toda la configuración bajo un mismo namespace (Settings.DB_SALIDA)
# 2. No necesita instanciarse: los valores se calculan una sola vez al importar
#
# Alternativa: un simple dict o variables sueltas. La clase es mejor porque:
#   - Permite autocompletado en el IDE
#   - Agrupa config relacionada con coherencia visual
#   - Se puede extender con métodos de validación

class Settings:
    """
    Clase que centraliza toda la configuración del proyecto ETL.

    Todos los atributos son de clase (no de instancia), lo que significa
    que se calculan UNA SOLA VEZ cuando Python importa este módulo,
    no cada vez que se crea un objeto Settings.

    Uso recomendado:
        from config.settings import Settings
        ruta = Settings.RUTA_CSV_LIMA
    """

    # Raíz del proyecto (accesible desde cualquier módulo que importe Settings)
    RUTA_BASE       = RUTA_BASE

    # ── Rutas de entrada (datos crudos) ─────────────────────────────────
    # Usamos el operador / de pathlib para concatenar rutas de forma legible
    RUTA_RAW        = RUTA_BASE / "data" / "raw"
    RUTA_CSV_LIMA   = RUTA_RAW / "ventas_lima.csv"
    RUTA_CSV_BOGOTA = RUTA_RAW / "ventas_bogota.csv"
    RUTA_DB_CATALOGO = RUTA_RAW / "catalogo.db"

    # ── Rutas de salida (datos procesados) ───────────────────────────────
    RUTA_OUTPUT     = RUTA_BASE / "data" / "output"
    RUTA_DB_SALIDA  = RUTA_OUTPUT / "ventas_etl.db"
    RUTA_CSV_SALIDA = RUTA_OUTPUT / "ventas_procesadas.csv"

    # ── Rutas de logs ────────────────────────────────────────────────────
    RUTA_LOGS       = RUTA_BASE / "logs"
    RUTA_LOG_FILE   = RUTA_LOGS / "etl.log"

    # ── APIs externas ────────────────────────────────────────────────────
    # os.getenv() lee del entorno; si no existe usa el segundo argumento como default
    # El default apunta a la API gratuita de tipo de cambio
    API_URL_TIPO_CAMBIO: str = os.getenv(
        "API_TIPO_CAMBIO",
        "https://api.exchangerate-api.com/v4/latest/USD"
    )

    # Tiempo máximo de espera para la API (en segundos)
    # Si la API no responde en este tiempo, usamos tasas de respaldo
    API_TIMEOUT: int = 10

    # ── Tasas de respaldo ────────────────────────────────────────────────
    # Si la API falla, usamos estos valores aproximados para no detener el ETL
    # En producción, estas tasas vendrían de una caché local actualizada periódicamente
    TASAS_RESPALDO: dict = {
        "PEN": 3.72,    # 1 USD = 3.72 Soles peruanos
        "COP": 4050.0,  # 1 USD = 4050 Pesos colombianos
        "USD": 1.0,     # 1 USD = 1 USD (sin conversión)
    }

    # ── Configuración de la base de datos ────────────────────────────────
    # Las cadenas de conexión de SQLAlchemy siguen el formato:
    # dialecto+driver://usuario:contraseña@host:puerto/nombre_db
    # Para SQLite (archivo local) se omiten usuario, contraseña y host:
    # "sqlite:///ruta/al/archivo.db"
    @classmethod
    def get_connection_string_catalogo(cls) -> str:
        """
        Construye y devuelve la cadena de conexión SQLAlchemy para el catálogo.

        Es un método de clase (@classmethod) porque necesita acceder a cls.RUTA_DB_CATALOGO.
        Devuelve un str con el formato que SQLAlchemy espera para SQLite.
        """
        return f"sqlite:///{cls.RUTA_DB_CATALOGO}"

    @classmethod
    def get_connection_string_salida(cls) -> str:
        """
        Construye y devuelve la cadena de conexión SQLAlchemy para la DB de salida.

        La base de datos de salida es donde el ETL guarda los datos limpios y KPIs.
        Se crea automáticamente si no existe (comportamiento de SQLite).
        """
        return f"sqlite:///{cls.RUTA_DB_SALIDA}"

    # ── Configuración de transformación ──────────────────────────────────
    # Columnas que son OBLIGATORIAS en el CSV de ventas
    # Si alguna falta, la fila se descarta (no tiene sentido calcular sin estos datos)
    COLUMNAS_CRITICAS: list = ["precio_unitario", "cantidad"]

    # Columna que identifica de forma única una venta (para detectar duplicados)
    COLUMNA_ID_VENTA: str = "id_venta"

    # Moneda base a la que se convierten todos los precios
    MONEDA_BASE: str = "USD"
