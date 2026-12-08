# Práctica oficial a partir del nombre escrito

Proyecto integrador de **Tópicos y Programación Avanzada** (primer parcial). Clasifica el nombre de una práctica de laboratorio, escrito a mano por docentes y auxiliares, en la **práctica oficial del catálogo**. Luego muestra los reactivos que el kardex asoció a esa práctica. Los datos vienen del Laboratorio Académico de la FCFB — UAGRM, y el servicio está pensado para integrarse al sistema BioFarm.

- Tarea: clasificación de texto en español, con 266 prácticas y 4.565 nombres etiquetados.
- NLP: normalización, tokenización, stop words, stemming (Snowball) y lematización (spaCy) comparados, n-gramas y TF-IDF.
- Modelos: regresión logística (en producción) y Naive Bayes, comparados contra dos líneas base.
- Backend: FastAPI. Frontend: React + Vite.

Informe técnico: [`docs/informe.md`](docs/informe.md) · Diapositivas: [`docs/diapositivas.pptx`](docs/diapositivas.pptx) · Notebook: [`notebooks/01_eda_y_experimentos.ipynb`](notebooks/01_eda_y_experimentos.ipynb)

![Predicción](docs/img/prediccion.png)

## Resultados

| Modelo | macro-F1 CV | Exactitud prueba | Exactitud prueba manual |
|---|---|---|---|
| **Regresión logística** (lemma, palabras 1–2 + caracteres 3–5, C=0,3) | **0,887** | **0,970** | **0,902** |
| Naive Bayes (Complement, stem, alpha=0,1) | 0,689 | 0,871 | 0,878 |
| Regla de similitud (rapidfuzz) | — | 1,000* | 0,756 |
| Clase más frecuente | — | 0,003 | 0,037 |

\* La regla armó las etiquetas de esa prueba. La prueba manual tiene textos que la regla no supo unir, etiquetados a mano. El detalle está en el informe.

## Instalación desde cero

Requisitos: Python 3.12 y Node.js 20 o superior.

```bash
git clone <url-del-repo> topicos-practica-nlp
cd topicos-practica-nlp

# Backend y modelo
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt   # incluye el modelo es_core_news_sm de spaCy

# Frontend
cd frontend
npm install
cd ..
```

## Ejecutar

En dos terminales:

```bash
# 1. API  ->  http://localhost:8000  (documentación en /docs)
uvicorn api.main:app --port 8000

# 2. Frontend  ->  http://localhost:5173
cd frontend
npm run dev
```

El modelo ya entrenado está en `models/pipeline.joblib`, así que no hace falta entrenar para usar el sistema.

## Reentrenar (un solo comando)

```bash
python -m src.models.entrenar
```

Parte de los CSV sin datos de personas (`data/processed/dataset.csv` y `data/etiquetas/`). Compara stemming y lematización, unigramas, uni + bigramas y uni + bi + caracteres, con los tres modelos. Ajusta `C` y `alpha` con validación cruzada y guarda `models/pipeline.joblib`, `models/metricas.json` y `models/experimentos.csv`. La semilla es 42 y tarda unos 3 minutos.

Para regenerar todo desde las planillas originales (no versionadas porque tienen datos personales; ver [`data/raw/README.md`](data/raw/README.md)):

```bash
python -m src.models.entrenar --desde-crudos
```

## Pruebas

```bash
pytest -q
```

## Agente (parcial final)

El mismo servicio expone `POST /agente`. Un modelo de lenguaje elige la ruta y, cuando corresponde, llama a `predecir` como herramienta. La práctica y los reactivos de la respuesta son los que devuelve ese clasificador. La pantalla tiene una pestaña **Agente**.

Rutas: clasificar y responder, pedir confirmación si el clasificador lo marca, pedir el título, rechazar lo que no es una práctica del laboratorio, y avisar si `predecir` falla. Cada respuesta incluye el registro (decisiones, herramienta, errores) y se agrega una línea en `logs/agente.jsonl`.

Hace falta un modelo de lenguaje con API de chat compatible con OpenAI. Por defecto se usa Ollama en esta máquina, sin clave:

```bash
# Instalar Ollama desde https://ollama.com y luego:
ollama pull llama3.2
```

La API y el frontend se levantan como en la sección anterior. Variables, si el modelo no es el de por defecto:

```bash
# PowerShell
$env:AGENTE_LLM_BASE_URL = "http://127.0.0.1:11434/v1"   # o https://api.groq.com/openai/v1
$env:AGENTE_LLM_MODELO = "llama3.2"
$env:AGENTE_LLM_API_KEY = ""                             # obligatoria solo si el servicio la pide
```

```bash
curl -X POST http://localhost:8000/agente -H "Content-Type: application/json" \
     -d "{\"texto\": \"LAB 4 cromatografia\"}"
```

Para la evidencia de servicio caído, la pantalla tiene la casilla «Simular caída del servicio de predicción», que envía `simular_fallo: true`. Esa llamada no inventa una práctica.

Versión de partida de este agente: la etiqueta `entrega-final`, más el commit de la imagen Docker que está encima de esa etiqueta. El entrenamiento del clasificador no cambia. Informe: [`docs/informe-agente.md`](docs/informe-agente.md).

## Ejemplo de la API

```bash
curl -X POST http://localhost:8000/predecir -H "Content-Type: application/json" \
     -d "{\"texto\": \"LAB 4 cromatografia\"}"
```

```json
{
  "practica": "Cromatografia",
  "probabilidad": 0.4455,
  "confirmar": false,
  "alternativas": [{"practica": "Cromatografia", "probabilidad": 0.4455}, "..."],
  "reactivos_sugeridos": [
    {"reactivo": "ACETATO DE ETILO", "tipo": "reactivo", "proporcion": 0.667, "sesiones": 12},
    {"reactivo": "1-BUTANOL", "tipo": "reactivo", "proporcion": 0.583, "sesiones": 12}, "..."
  ],
  "base_reactivos": "practica",
  "siglas_base": []
}
```

La lista de reactivos sale por conteo, no del modelo. Para cada práctica se cuenta en qué parte de sus sesiones salió cada reactivo, del kardex de reactivos, o cada medio de cultivo, del kardex de microbiología. Se muestran hasta 12 por tipo, desde el 25 % de las sesiones. Si la práctica no tiene salidas propias, `base_reactivos` vale `"asignatura"` y se muestran los reactivos más usados en sus siglas. Hay sugerencia para 260 de las 266 prácticas: 200 con su propio registro y 60 por asignatura.

![Reactivos estimados al escribir el título](docs/img/reactivos.png)

## Despliegue con Docker (integración con BioFarm)

La imagen lleva solo la API, el modelo entrenado y las dos tablas que lee (`catalogo.csv` y `reactivos_por_practica.csv`); no incluye planillas ni datos de personas.

```bash
docker build -t practica-nlp .
docker run --rm -p 8001:8000 practica-nlp      # http://localhost:8001/salud
```

En BioFarm (rama `topicos`) el servicio `practica-nlp` de `docker-compose.yml` construye esta imagen desde `../topicos-practica-nlp` y queda solo en la red interna. Laravel lo consume con `PRACTICA_NLP_URL=http://practica-nlp:8000` en `POST /api/formularios-generales/sugerir-practica`. Si la variable está vacía o el servicio no responde, el formulario general sigue funcionando sin sugerencias.

## Estructura

```
data/
  raw/          planillas originales (no versionadas)
  processed/    atenciones, kardex, microbiología, dataset, catálogo y reactivos por práctica (sin personas)
  etiquetas/    variantes.csv, fusiones_manuales.csv, prueba_manual.csv
notebooks/      análisis exploratorio y experimentos
src/
  data/         extracción y etiquetado
  nlp/          pipeline de preprocesamiento
  models/       construcción del pipeline y entrenamiento
  agente/       enrutador y cliente del modelo de lenguaje
api/            FastAPI
frontend/       React + Vite
tests/          pytest
docs/           informe del primer parcial, informe del agente, diapositivas y capturas
logs/           bitácora del agente (no se versiona)
models/         pipeline.joblib, metricas.json, experimentos.csv
```
