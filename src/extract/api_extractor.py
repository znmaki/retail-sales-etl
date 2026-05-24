# ============================================================
# src/extract/api_extractor.py - Extractor de datos desde APIs REST
# ============================================================
#
# PROPÓSITO DE ESTE MÓDULO:
#   Consultar la API de tipo de cambio y devolver los rates
#   que el pipeline necesita para convertir montos a USD.
#
# ¿QUÉ ES UNA API REST?
#   Application Programming Interface (Interfaz de Programación de Aplicaciones).
#   Una REST API es un servicio web que responde a peticiones HTTP con datos
#   en formato JSON. En este ETL la usamos para obtener tipos de cambio
#   actualizados sin hardcodear valores que cambian diariamente.
#
# PATRÓN CIRCUIT BREAKER (simplificado):
#   Si la API falla, en lugar de detener todo el ETL, devolvemos
#   tasas de respaldo. El log registra claramente que se usaron
#   tasas de respaldo, para que el analista lo sepa al revisar resultados.
# ============================================================

# requests: librería HTTP para Python
# Es la librería estándar de facto para consumir APIs REST.
# Más simple que urllib (módulo estándar) porque:
#   - response.json() parsea el JSON automáticamente
#   - response.raise_for_status() simplifica el manejo de errores HTTP
#   - API más intuitiva en general
import requests

# Importamos configuración, logger y decorador de tiempo
from config.settings import Settings
from src.utils.logger import get_logger
from src.utils.helpers import medir_tiempo

logger = get_logger()


class APIExtractor:
    """
    Clase responsable de obtener datos externos a través de APIs REST.

    Actualmente se usa para obtener tipos de cambio, pero el diseño
    permite reutilizarla para cualquier API que el proyecto necesite
    en el futuro (ej: API de precios, API de catálogo externo, etc.).

    Atributos:
        url (str): URL de la API a consultar.
        timeout (int): Segundos máximos de espera por respuesta.
        tasas_respaldo (dict): Tasas a usar si la API no responde.

    Ejemplo de uso:
        extractor = APIExtractor()
        tasas = extractor.obtener_tipos_de_cambio()
        precio_usd = precio_pen / tasas["PEN"]
    """

    def __init__(
        self,
        url: str = None,
        timeout: int = None,
        tasas_respaldo: dict = None
    ):
        """
        Inicializa el extractor con configuración de la API.

        Parámetros:
            url (str): URL de la API. Si es None, usa Settings.API_URL_TIPO_CAMBIO.
            timeout (int): Segundos de espera. Si es None, usa Settings.API_TIMEOUT.
            tasas_respaldo (dict): Tasas a usar si la API falla.
                                   Si es None, usa Settings.TASAS_RESPALDO.
        """
        # Si no se proporcionan valores, usamos los de la configuración central
        # El patrón "valor or default" permite sobreescribir en tests
        self.url = url or Settings.API_URL_TIPO_CAMBIO
        self.timeout = timeout or Settings.API_TIMEOUT
        self.tasas_respaldo = tasas_respaldo or Settings.TASAS_RESPALDO.copy()

        logger.debug(f"[APIExtractor] Inicializado → URL: {self.url}, timeout: {self.timeout}s")

    @medir_tiempo
    def obtener_tipos_de_cambio(self) -> dict:
        """
        Consulta la API y devuelve un diccionario con los tipos de cambio.

        La API de exchangerate-api.com devuelve un JSON con esta estructura:
        {
            "base": "USD",
            "date": "2024-01-15",
            "rates": {
                "PEN": 3.72,
                "COP": 4050.0,
                "EUR": 0.92,
                ...
            }
        }

        Extraemos solo el sub-diccionario "rates" que contiene las tasas.

        Estrategia de resiliencia:
        - Si hay error de conexión → devuelve tasas_respaldo
        - Si la API tarda más del timeout → devuelve tasas_respaldo
        - Si la API devuelve un error HTTP → devuelve tasas_respaldo
        - Si el JSON no tiene el formato esperado → devuelve tasas_respaldo

        En todos los casos, se registra el motivo en el log para trazabilidad.

        Devuelve:
            dict: {"PEN": 3.72, "COP": 4050.0, "USD": 1.0, ...}
                  Si la API falla, devuelve las tasas de respaldo.
        """
        logger.info(f"[APIExtractor] Consultando tipos de cambio en: {self.url}")

        try:
            # requests.get() hace una petición HTTP GET
            # timeout=self.timeout: si no hay respuesta en N segundos, lanza Timeout
            # Sin timeout el script podría quedar colgado indefinidamente si la API
            # está caída pero mantiene la conexión abierta (comportamiento silencioso)
            respuesta = requests.get(self.url, timeout=self.timeout)

            # raise_for_status() convierte códigos HTTP 4xx y 5xx en excepciones
            # 4xx = error del cliente (ej: 404 Not Found, 401 Unauthorized)
            # 5xx = error del servidor (ej: 503 Service Unavailable)
            # Si el código es 2xx (éxito), no hace nada
            respuesta.raise_for_status()

            # Parsear el cuerpo de la respuesta de JSON a dict Python
            datos = respuesta.json()

            # Extraer solo las tasas de cambio del JSON
            # .get("rates", {}) devuelve {} si la clave "rates" no existe
            # (más seguro que datos["rates"] que lanzaría KeyError)
            tasas = datos.get("rates", {})

            if not tasas:
                # La API respondió exitosamente pero sin tasas → anómalo
                logger.warning("[APIExtractor] La API respondió pero sin tasas. Usando respaldo.")
                return self.tasas_respaldo

            # Asegurar que siempre tengamos USD = 1.0 (moneda base)
            # Aunque la API debería incluirlo, mejor no depender de eso
            tasas["USD"] = 1.0

            logger.info(
                f"[APIExtractor] Tasas obtenidas. "
                f"PEN={tasas.get('PEN', 'N/A')}, "
                f"COP={tasas.get('COP', 'N/A')}"
            )
            return tasas

        except requests.exceptions.ConnectionError:
            # No hay conexión a internet o la URL es incorrecta
            logger.warning("[APIExtractor] Sin conexión a internet. Usando tasas de respaldo.")

        except requests.exceptions.Timeout:
            # La API no respondió dentro del tiempo límite
            logger.warning(
                f"[APIExtractor] API no respondió en {self.timeout}s. "
                f"Usando tasas de respaldo."
            )

        except requests.exceptions.HTTPError as e:
            # La API respondió con un código de error HTTP
            logger.warning(f"[APIExtractor] Error HTTP {e.response.status_code}: {e}. "
                           f"Usando tasas de respaldo.")

        except ValueError as e:
            # El cuerpo de la respuesta no es JSON válido
            logger.warning(f"[APIExtractor] La API no devolvió JSON válido: {e}. "
                           f"Usando tasas de respaldo.")

        except Exception as e:
            # Cualquier otro error inesperado
            logger.warning(f"[APIExtractor] Error inesperado: {e}. Usando tasas de respaldo.")

        # Si llegamos aquí, algo falló → devolver tasas de respaldo
        logger.info(f"[APIExtractor] Tasas de respaldo: {self.tasas_respaldo}")
        return self.tasas_respaldo
