# KonteksIA

KonteksIA extrae contexto útil desde archivos PDF y genera:

- Markdown por página
- Tablas en `CSV` y, cuando aplica, `XLSX`
- Imágenes embebidas
- Chunks listos para consumo por LLMs
- Un `.zip` con todos los artefactos

Incluye dos formas de uso:

- Interfaz web con Flask
- CLI para procesar PDFs desde terminal

## Requisitos

- Python 3.11 o superior
- `pip`

## Instalación

1. Clona el repositorio.

Por SSH:

```bash
git clone git@github.com:ricardious/KonteksIA.git
cd KonteksIA
```

Por HTTPS:

```bash
git clone https://github.com/ricardious/KonteksIA.git
cd KonteksIA
```

2. Crea y activa un entorno virtual.

En Linux o macOS:

```bash
python -m venv .venv
source .venv/bin/activate
```

En Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

3. Instala dependencias:

```bash
pip install -r requirements.txt
```

Si quieres ejecutar pruebas también instala `pytest`:

```bash
pip install pytest
```

## Ejecutar la interfaz web

Arranca la aplicación:

```bash
python app.py
```

Luego abre en tu navegador:

```text
http://localhost:8501
```

Desde ahí puedes subir un PDF, ajustar opciones de extracción y descargar el resultado.

## Ejecutar desde CLI

Uso básico:

```bash
python -m konteksia.cli ruta/al/archivo.pdf
```

Esto genera por defecto:

```text
konteksia_output.zip
```

Ejemplo con opciones:

```bash
python -m konteksia.cli documento.pdf \
  --mode fidelity \
  --dpi 170 \
  --margins 0 \
  --table-strategy lines_strict \
  --output resultado.zip
```

### Opciones disponibles

- `--mode`: `quick`, `fidelity`, `ocr`
- `--dpi`: resolución entre 72 y 300
- `--margins`: margen de análisis
- `--table-strategy`: `lines_strict`, `lines`, `text`, `explicit`
- `--extract-words`: habilita extracción de palabras
- `--output`: nombre del zip de salida

## Qué genera

El procesamiento produce un archivo `.zip` con los artefactos extraídos del PDF. Dependiendo del contenido del documento, puede incluir:

- Markdown consolidado
- Índice de chunks en JSONL
- Imágenes detectadas
- Tablas exportadas
- Manifest con metadatos del procesamiento

## Estructura del proyecto

```text
app.py                 Entrada de la app web
konteksia/cli.py       CLI principal
konteksia/core/        Lógica de extracción y empaquetado
konteksia/web/         Rutas, templates y estáticos
tests/                 Pruebas de cache y chunking
```

## Pruebas

Si instalaste `pytest`, ejecuta:

```bash
python -m pytest -q
```

## Notas

- El proyecto usa una caché local en `.konteksia_cache/` para evitar reprocesar PDFs idénticos con la misma configuración.
- `.venv/`, cachés y archivos temporales ya están excluidos del control de versiones por `.gitignore`.
