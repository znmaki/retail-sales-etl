# ============================================================
# preparar_datos.py
# ============================================================
# Este script genera los datos de prueba que el ETL va a consumir.
# Simula lo que en un proyecto real ya existiría:
#   - Archivos CSV exportados desde sistemas de sucursales
#   - Una base de datos SQLite con el catálogo de productos
#
# Se ejecuta UNA SOLA VEZ antes de correr main.py
# ============================================================

# csv: módulo estándar de Python para escribir archivos CSV
# No necesita instalarse, viene incluido con Python
import csv

# os: módulo estándar para interactuar con el sistema de archivos
# Lo usamos para construir rutas de carpetas de forma segura
import os

# sqlite3: módulo estándar para crear y manipular bases de datos SQLite
# SQLite guarda toda la base de datos en UN SOLO ARCHIVO .db
# No requiere servidor, es ideal para prototipos y proyectos pequeños
import sqlite3

# random: para generar cantidades y montos aleatorios en los datos de prueba
import random

# ============================================================
# PASO 1: Crear archivo CSV de ventas - Sucursal Lima (moneda: Soles PEN)
# ============================================================

# Definimos la ruta usando os.path.join para que funcione en Windows, Mac y Linux
# __file__ es la ruta del script actual; dirname() obtiene su carpeta
carpeta_raw = os.path.join(os.path.dirname(__file__), "data", "raw")

# Datos simulados de ventas de la sucursal de Lima
# Cada fila es: id_venta, fecha, sucursal, id_producto, cantidad, precio_unitario, moneda
ventas_lima = [
    ["id_venta", "fecha",       "sucursal", "id_producto", "cantidad", "precio_unitario", "moneda"],
    ["V001",     "2024-01-15",  "Lima",     "P001",        3,          150.00,            "PEN"],
    ["V002",     "2024-01-15",  "Lima",     "P003",        1,          890.00,            "PEN"],
    ["V003",     "2024-01-16",  "Lima",     "P002",        5,          45.50,             "PEN"],
    ["V004",     "2024-01-16",  "Lima",     "P001",        2,          150.00,            "PEN"],
    ["V005",     "2024-01-17",  "Lima",     "P004",        1,          1200.00,           "PEN"],
    ["V006",     "2024-01-17",  "Lima",     "P002",        8,          45.50,             "PEN"],
    ["V007",     "2024-01-18",  "Lima",     "P003",        2,          890.00,            "PEN"],
    ["V008",     "2024-01-18",  "Lima",     "P005",        4,          230.00,            "PEN"],
    # Fila con valor nulo simulado (precio vacío) → la fase Transform debe manejar esto
    ["V009",     "2024-01-19",  "Lima",     "P001",        1,          "",                "PEN"],
    # Fila duplicada intencional → la fase Transform debe detectar y eliminar esto
    ["V002",     "2024-01-15",  "Lima",     "P003",        1,          890.00,            "PEN"],
]

ruta_csv_lima = os.path.join(carpeta_raw, "ventas_lima.csv")
with open(ruta_csv_lima, "w", newline="", encoding="utf-8") as f:
    # encoding="utf-8" porque los nombres de productos pueden tener tildes y ñ
    writer = csv.writer(f)
    writer.writerows(ventas_lima)
print(f"✅ Creado: {ruta_csv_lima}")

# ============================================================
# PASO 2: Crear archivo CSV de ventas - Sucursal Bogotá (moneda: Pesos COP)
# ============================================================

ventas_bogota = [
    ["id_venta", "fecha",       "sucursal", "id_producto", "cantidad", "precio_unitario", "moneda"],
    ["B001",     "2024-01-15",  "Bogotá",   "P002",        10,         18000.00,          "COP"],
    ["B002",     "2024-01-15",  "Bogotá",   "P001",        2,          60000.00,          "COP"],
    ["B003",     "2024-01-16",  "Bogotá",   "P005",        3,          92000.00,          "COP"],
    ["B004",     "2024-01-16",  "Bogotá",   "P003",        1,          356000.00,         "COP"],
    ["B005",     "2024-01-17",  "Bogotá",   "P004",        2,          480000.00,         "COP"],
    ["B006",     "2024-01-17",  "Bogotá",   "P001",        5,          60000.00,          "COP"],
    ["B007",     "2024-01-18",  "Bogotá",   "P002",        7,          18000.00,          "COP"],
    ["B008",     "2024-01-19",  "Bogotá",   "P003",        2,          356000.00,         "COP"],
    # Fila con fecha mal formateada → Transform debe manejar o descartar
    ["B009",     "19-01-2024",  "Bogotá",   "P005",        1,          92000.00,          "COP"],
]

ruta_csv_bogota = os.path.join(carpeta_raw, "ventas_bogota.csv")
with open(ruta_csv_bogota, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerows(ventas_bogota)
print(f"✅ Creado: {ruta_csv_bogota}")

# ============================================================
# PASO 3: Crear base de datos SQLite con catálogo de productos
# ============================================================
# El catálogo viene desde un sistema ERP interno de la empresa
# Se almacena en SQLite y el ETL lo lee con SQLAlchemy

ruta_db_catalogo = os.path.join(carpeta_raw, "catalogo.db")

# connect() abre el archivo .db; si no existe, lo crea automáticamente
conn = sqlite3.connect(ruta_db_catalogo)
cursor = conn.cursor()

# Creamos la tabla de productos (catálogo maestro)
cursor.execute("""
    CREATE TABLE IF NOT EXISTS productos (
        id_producto     TEXT PRIMARY KEY,
        nombre          TEXT NOT NULL,
        categoria       TEXT NOT NULL,
        costo_usd       REAL NOT NULL
    )
""")

# Insertamos los productos que aparecen en las ventas
productos = [
    ("P001", "Auriculares Bluetooth",   "Electrónica",   12.50),
    ("P002", "Cable USB-C",             "Accesorios",     2.30),
    ("P003", "Teclado Mecánico",        "Periféricos",   45.00),
    ("P004", "Monitor 24 pulgadas",     "Periféricos",  120.00),
    ("P005", "Mouse Inalámbrico",       "Accesorios",    18.00),
]

# INSERT OR IGNORE: si el producto ya existe, no falla, simplemente lo omite
# Útil para correr el script varias veces sin error
cursor.executemany(
    "INSERT OR IGNORE INTO productos VALUES (?, ?, ?, ?)",
    productos
)

conn.commit()
conn.close()
print(f"✅ Creado: {ruta_db_catalogo} con {len(productos)} productos")

# ============================================================
# PASO 4: Crear archivo .env con configuración del entorno
# ============================================================
# El archivo .env almacena valores de configuración que pueden cambiar
# entre entornos (desarrollo, producción) sin tocar el código fuente

ruta_env = os.path.join(os.path.dirname(__file__), ".env")
contenido_env = """# ============================================================
# Archivo .env - Configuración del entorno
# NUNCA subir este archivo a Git (agregar al .gitignore)
# ============================================================

# URL de la API pública de tipo de cambio
# Usamos exchangerate-api.com en su capa gratuita (sin token)
API_TIPO_CAMBIO=https://api.exchangerate-api.com/v4/latest/USD

# Ruta de la base de datos donde se guardarán los resultados del ETL
DB_SALIDA=data/output/ventas_etl.db

# Ruta del archivo de log
LOG_FILE=logs/etl.log
"""

with open(ruta_env, "w", encoding="utf-8") as f:
    f.write(contenido_env)
print(f"✅ Creado: {ruta_env}")

print("\n🎉 Datos de prueba listos. Ahora puedes ejecutar main.py")
