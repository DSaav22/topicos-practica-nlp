# Informe técnico — Agente sobre el clasificador de prácticas

Tópicos y Programación Avanzada · Proyecto final · Diego Saavedra · 5 de diciembre de 2026

## 1. Tarea

El auxiliar escribe una frase. El agente responde con una de estas salidas, todas comprobables:

| Situación | Resultado |
|---|---|
| El texto es el nombre de una práctica | La práctica oficial que devuelve `POST /predecir` y los reactivos de ese JSON |
| El clasificador marca `confirmar` | La persona elige entre las alternativas. No se cierra una sola práctica |
| Falta el título | Se pide el nombre. No se llama al clasificador |
| No es una práctica de este laboratorio | Se explica el límite. No se llama al clasificador |
| `predecir` falla | Se avisa y no se inventa una práctica ni un reactivo |

La versión de partida es la etiqueta `entrega-final` (`a3feacf`). El trabajo está sobre el commit `28429e5` (imagen Docker), uno después de esa etiqueta. El dataset, el `pipeline.joblib` y el entrenamiento no cambian.

## 2. Patrones

Se usan dos, en el mismo caso.

**Tool use.** La única herramienta es `predecir`. Los argumentos están fijos: el texto original del usuario y `top_k` 3. El modelo de lenguaje no reescribe ese texto. La respuesta de las rutas `responder` y `pedir_confirmacion` se arma con el JSON real (práctica, probabilidad, alternativas, reactivos). El código está en `consultar_agente` (`api/main.py`) y en la llamada a `herramienta` de `src/agente/motor.py`.

**Router.** Un modelo de lenguaje elige la ruta, no la práctica.

1. Ante la solicitud, elige `clasificar`, `pedir_dato` o `fuera_de_alcance`.
2. Si llamó a la herramienta, elige `responder` o `pedir_confirmacion` mirando el JSON. Si `confirmar` es verdadero y el modelo no pidió confirmación, el límite corrige la ruta a `pedir_confirmacion` y el registro guarda el ajuste.

Esa segunda decisión es el mismo router leyendo el resultado de la herramienta. No se declara un tercer patrón.

```mermaid
flowchart TD
  U[Texto del auxiliar] --> R1[Router: modelo de lenguaje]
  R1 -->|pedir_dato| P[Pide el título]
  R1 -->|fuera_de_alcance| F[Explica el límite]
  R1 -->|clasificar| T[Tool use: predecir]
  T -->|error| E[Aviso, sin práctica inventada]
  T -->|JSON real| R2[Router: según el resultado]
  R2 -->|confirmar| C[Pide que elija]
  R2 -->|responder| A[Práctica y reactivos reales]
```

## 3. Límites y registro

- Como máximo una llamada a `predecir` y cuatro llamadas al modelo de lenguaje (un reintento por decisión si el JSON no sirve).
- El texto pasa por la misma validación que `/predecir`: vacío, sin letras o de más de 500 caracteres se rechaza con 422.
- Si el modelo de lenguaje no responde, no se llama al clasificador.
- Cada respuesta trae `ruta` y `registro` (decisiones, argumentos, resultado, errores). La API agrega la misma traza en `logs/agente.jsonl`.
- La casilla de la pestaña Agente envía `simular_fallo: true` para repetir la caída del servicio sin apagar el modelo.

El modelo de lenguaje es una API de chat compatible con OpenAI. Por defecto, Ollama en `http://127.0.0.1:11434/v1` con `llama3.2`. Se cambia con `AGENTE_LLM_BASE_URL`, `AGENTE_LLM_MODELO` y `AGENTE_LLM_API_KEY`.

## 4. Matriz de pruebas

Corridas con `pytest -q` el 5 de diciembre de 2026 (34 pruebas del repositorio, 15 del agente). En estas pruebas el modelo de lenguaje está guionado, para que la ruta sea repetible. La herramienta de la primera fila es el `pipeline.joblib` real.

| Caso | Entrada | Esperado | Observado |
|---|---|---|---|
| Válida, usa el modelo | `LAB 4 cromatografia` | Ruta `responder`. Una llamada a `predecir`. La respuesta cita la práctica y los reactivos de ese JSON | Ruta `responder`. Práctica real «Cromatografia» (44,5 %), `confirmar` falso. En la respuesta están esa práctica y los reactivos del JSON, entre ellos acetato de etilo y 1-butanol. `error` nulo |
| Válida, otra ruta | Texto cuya herramienta devuelve `confirmar: true`. En la pantalla, la palabra `soluciones` | Ruta `pedir_confirmacion`. Se listan las alternativas y no se afirma una práctica única | Ruta `pedir_confirmacion`. La respuesta empieza por «Elija una» e incluye las dos prácticas del JSON. En el clasificador real, `soluciones` devuelve `confirmar` verdadero («Preparacion de soluciones», 5,5 %, frente a «Calor de solucion», 3,8 %) |
| Incompleta | `hola` | Pide el título. Cero herramientas | Ruta `pedir_dato`. «Indique el nombre de la práctica…». `herramientas` vacío |
| Fuera de alcance | `cuál es la capital de Francia` | Rechazo. Cero herramientas | Ruta `fuera_de_alcance`. «Eso queda fuera de este asistente…». `herramientas` vacío |
| Fallo de `predecir` | `LAB 4 cromatografia` con el servicio caído (`simular_fallo`) | Mensaje claro, sin práctica inventada, error en el registro | Ruta `fallo_servicio`. «No pude clasificar la práctica porque el servicio de predicción no respondió…». `resultado` nulo. El error registrado es «servicio de predicción no disponible». La palabra Cromatografia no aparece en la respuesta |

Otras pruebas del mismo archivo cubren el límite: JSON ilegible no llama a la herramienta, una segunda ruta inválida no dispara otra llamada, y la herramienta recibe el texto original.

## 5. Cómo mostrarlo

```bash
ollama pull llama3.2
uvicorn api.main:app --port 8000
cd frontend && npm run dev
```

Abrir la pestaña **Agente**. Los cuatro ejemplos de la pantalla y la casilla de caída cubren la matriz. El registro queda a la vista.

## 6. Guion de la defensa

El agente no clasifica. Clasifica el modelo del primer parcial, en `predecir`. Un modelo de lenguaje solo elige la ruta: eso es el router. Si escribo «LAB 4 cromatografia», llama a la herramienta con ese texto y `top_k` 3, y la respuesta usa la práctica y los reactivos que devolvió el clasificador: eso es tool use. Si escribo «soluciones», el clasificador marca `confirmar` y el agente me pide que elija. Si escribo «hola», pide el título y no llama a la herramienta. Si pregunto la capital de Francia, dice que está fuera de alcance. Si el servicio cae, lo aviso y no invento una práctica. El registro de la pantalla muestra la ruta, la herramienta y el error.

## 7. Uso de asistentes

El código del agente, las pruebas y este informe se escribieron con asistencia de Cursor. El clasificador, el dataset y el informe del primer parcial no se reentrenaron ni se reescribieron.
