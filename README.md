# 🛒 Pipeline ETL de Ventas Retail

> 📁 **Repositorio:** [github.com/znmaki/retail-sales-etl](https://github.com/znmaki/retail-sales-etl)

Pipeline de datos escrito en Python que consolida ventas de múltiples sucursales en distintas monedas, las limpia, convierte todo a USD y genera métricas de negocio listas para análisis.

Incluye dos versiones del mismo pipeline: una en un solo script con comentarios detallados para aprender paso a paso, y otra organizada en módulos como se haría en un proyecto real. Ambas soportan un modo simulación (`--dry-run`) que muestra qué haría el proceso sin escribir nada en disco.

---

## ⚡ Quick Start — correrlo en 5 pasos

```bash
# 1. Crear el entorno virtual (solo la primera vez)
python -m venv venv

# 2. Activarlo
venv\Scripts\activate          # Windows
# source venv/bin/activate     # Mac / Linux

# 3. Instalar las librerías (solo la primera vez)
pip install -r requirements.txt --only-binary=:all:

# 4. Generar los datos de prueba (solo la primera vez)
python preparar_datos.py

# 5. Correr el pipeline
python main_v2.py
```

> **¿Quieres probarlo sin que escriba nada?**
> ```bash
> python main_v2.py --dry-run
> ```

---

## ¿Qué problema resuelve?

Una empresa tiene sucursales en Lima (soles) y Bogotá (pesos colombianos). Cada una exporta sus ventas en un archivo CSV con su propio formato. El problema: no hay forma de comparar ambas porque están en monedas distintas, pueden tener datos incompletos o repetidos, y los archivos llegan de forma separada.

Este proyecto automatiza todo eso:

1. **Lee** los archivos de ventas de cada sucursal
2. **Consulta** el tipo de cambio del día desde internet
3. **Limpia** los datos (elimina ventas sin precio, duplicados, fechas inválidas)
4. **Convierte** todos los montos a USD para poder compararlos
5. **Calcula** métricas útiles: qué sucursal vendió más, qué producto se vende más, cuánto gasta en promedio un cliente
6. **Guarda** todo limpio en una base de datos lista para abrir en Excel o herramientas de análisis

---

## ¿Qué hay dentro del proyecto?

```
proyecto_etl/
│
├── main.py               ← Versión simple: todo el proceso en un solo archivo (ideal para aprender)
├── main_v2.py            ← Versión organizada: cada parte del proceso en su propio módulo
├── preparar_datos.py     ← Genera los archivos de prueba para que el pipeline tenga algo que procesar
│
├── config/
│   └── settings.py       ← Un solo lugar donde viven todas las rutas, URLs y configuraciones
│
├── src/
│   ├── extract/          ← Todo lo relacionado con LEER datos
│   │   ├── csv_extractor.py    → Lee los archivos CSV de las sucursales
│   │   ├── api_extractor.py    → Consulta la API del tipo de cambio por internet
│   │   └── db_extractor.py     → Lee el catálogo de productos desde una base de datos
│   │
│   ├── transform/        ← Todo lo relacionado con LIMPIAR y PREPARAR datos
│   │   ├── cleaners.py         → Junta los archivos de sucursales, quita filas vacías y repetidas
│   │   ├── validators.py       → Verifica que las fechas sean fechas, los números sean números, etc.
│   │   └── transformers.py     → Convierte monedas a USD y calcula las métricas de negocio
│   │
│   ├── load/             ← Todo lo relacionado con GUARDAR resultados
│   │   └── db_loader.py        → Guarda las ventas limpias y métricas en SQLite y CSV
│   │
│   └── utils/            ← Herramientas que usa todo el proyecto
│       ├── logger.py           → Registra en un archivo qué hizo el pipeline y cuándo
│       └── helpers.py          → Funciones pequeñas reutilizables (medir tiempo, crear carpetas, etc.)
│
├── data/
│   ├── raw/              ← Archivos de entrada (los que llegan de las sucursales)
│   └── output/           ← Archivos de salida (los que genera el pipeline)
│
├── logs/                 ← Registro histórico de cada vez que corrió el pipeline
├── .env                  ← Configuración del entorno (URL de la API, rutas)
└── requirements.txt      ← Lista de librerías que necesita el proyecto
```

### Las métricas que calcula

| Métrica | ¿Para qué sirve? |
|---|---|
| Ventas totales por sucursal | Comparar rendimiento entre Lima y Bogotá |
| Producto más vendido | Saber qué reponer primero en inventario |
| Ticket promedio | Cuánto gasta en promedio un cliente por compra |
| Ventas por categoría | Qué tipo de productos generan más ingresos |
| Evolución de ventas diaria | Ver si las ventas suben o bajan día a día |

---

## Requisitos

- Python 3.10 o superior
- Conexión a internet (para consultar el tipo de cambio en tiempo real — si no hay conexión, el pipeline usa valores de respaldo automáticamente)

---

## Instalación y setup

### 1. Clonar el repositorio

```bash
git clone https://github.com/znmaki/retail-sales-etl.git
cd retail-sales-etl
```

### 2. Crear el entorno virtual

El entorno virtual es una carpeta dentro del proyecto que contiene todas las librerías. Así no se mezclan con otros proyectos de Python que tengas.

```bash
python -m venv venv
```

Activarlo:

```bash
# Windows
venv\Scripts\activate

# Mac / Linux
source venv/bin/activate
```

> Sabrás que está activo porque el nombre `(venv)` aparece al inicio de la línea en la terminal.

### 3. Instalar las dependencias

```bash
pip install -r requirements.txt --only-binary=:all:
```

> El flag `--only-binary=:all:` evita que pip intente compilar librerías desde cero, lo que requeriría herramientas de compilación adicionales.

### 4. Generar los datos de prueba

Este paso crea los archivos CSV de ventas simuladas y la base de datos del catálogo de productos. Solo hay que hacerlo una vez.

```bash
python preparar_datos.py
```

---

## Uso

### Ejecutar el pipeline completo

```bash
python main_v2.py
```

### Probar sin escribir nada (modo simulación)

Si quieres ver qué haría el pipeline sin que modifique ningún archivo ni base de datos:

```bash
python main_v2.py --dry-run
```

En este modo el pipeline lee y procesa todo igual, pero en lugar de guardar los resultados los muestra en pantalla. Útil para verificar que todo está bien antes de correr en producción.

### Ver la ayuda

```bash
python main_v2.py --help
```

---

## Dependencias

| Librería | Versión | Para qué se usa |
|---|---|---|
| `pandas` | 3.x | Leer CSVs, limpiar datos y calcular métricas sobre tablas |
| `sqlalchemy` | 2.x | Conectar con bases de datos SQLite (tanto para leer el catálogo como para guardar resultados) |
| `requests` | 2.x | Consultar la API de tipo de cambio por internet |
| `python-dotenv` | 1.x | Leer el archivo `.env` con la configuración del entorno |
| `openpyxl` | 3.x | Motor que pandas necesita para abrir y guardar archivos Excel |

---

## Dónde ver los resultados

Después de correr `python main_v2.py`, los resultados quedan en:

| Archivo | Qué contiene |
|---|---|
| `data/output/ventas_etl.db` | Base de datos SQLite con las ventas limpias y todas las métricas. Se puede abrir con [DB Browser for SQLite](https://sqlitebrowser.org/) (gratis) |
| `data/output/ventas_procesadas.csv` | Las ventas limpias en formato CSV, listo para abrir en Excel |
| `logs/etl.log` | Registro de cada paso que ejecutó el pipeline, con hora exacta |

---

## Versiones del pipeline

Este proyecto tiene dos versiones del mismo pipeline:

**`main.py` — Versión para aprender**
Todo el proceso está escrito en un solo archivo con comentarios muy detallados explicando cada línea. Ideal para entender cómo funciona un ETL de principio a fin sin saltar entre archivos.

**`main_v2.py` — Versión para producción**
El mismo proceso dividido en módulos organizados por responsabilidad. Es la forma en que se construiría este tipo de proyecto en un equipo real.
