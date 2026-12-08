"""Router y tool use sobre el clasificador de prácticas.

El modelo de lenguaje solo elige una ruta. La práctica y los reactivos que ve
el usuario salen del resultado real de la herramienta `predecir`.
"""
import json
import re
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
BITACORA = RAIZ / "logs" / "agente.jsonl"

RUTAS_SOLICITUD = {"clasificar", "pedir_dato", "fuera_de_alcance"}
RUTAS_RESULTADO = {"responder", "pedir_confirmacion"}
MAX_LLAMADAS_LENGUAJE = 4
TOP_K = 3

MENSAJE_DATO = (
    "Indique el nombre de la práctica, como lo escribe el auxiliar. "
    "Por ejemplo: «LAB 4 cromatografía»."
)
MENSAJE_FUERA = (
    "Eso queda fuera de este asistente. Solo clasifico el nombre de una práctica "
    "de laboratorio del catálogo de la FCFB y muestro los reactivos que el kardex asoció a esa práctica."
)
MENSAJE_FALLO = (
    "No pude clasificar la práctica porque el servicio de predicción no respondió. "
    "No asigno ninguna práctica ni ningún reactivo. Inténtelo de nuevo cuando el servicio esté disponible."
)
MENSAJE_LLM = (
    "No pude decidir la ruta porque el modelo de lenguaje no respondió. "
    "No consulté el clasificador de prácticas. Revise que el modelo esté en marcha "
    "(por defecto, Ollama en el puerto 11434, modelo llama3.2)."
)
MENSAJE_INVALIDA = (
    "No pude decidir una ruta permitida para ese texto. No consulté el clasificador. "
    "Reformule el nombre de la práctica."
)


def ejecutar(texto: str, *, cliente, herramienta, bitacora: Path | None = None) -> dict:
    registro = {"decisiones": [], "herramientas": [], "errores": []}
    llamadas = {"n": 0}

    def pedir(prompt: str) -> str:
        if llamadas["n"] >= MAX_LLAMADAS_LENGUAJE:
            raise RuntimeError("se alcanzó el máximo de llamadas al modelo de lenguaje")
        llamadas["n"] += 1
        return cliente.completar(prompt)

    def decidir(prompt: str, permitidas: set[str]) -> tuple[str | None, str]:
        ultimo = ""
        for extra in ("", "\n\nResponde solo un JSON con una ruta permitida."):
            ultimo = pedir(prompt + extra)
            ruta = _parsear_ruta(ultimo, permitidas)
            if ruta:
                return ruta, ultimo
        return None, ultimo

    try:
        ruta, crudo = decidir(_prompt_solicitud(texto), RUTAS_SOLICITUD)
    except Exception as exc:
        registro["errores"].append(f"modelo de lenguaje: {type(exc).__name__}")
        return _cerrar("fallo_lenguaje", MENSAJE_LLM, registro, texto, bitacora)

    registro["decisiones"].append({"paso": "router_solicitud", "ruta": ruta, "crudo": _recortar(crudo)})
    if ruta is None:
        registro["errores"].append("el modelo de lenguaje no devolvió una ruta permitida")
        return _cerrar("decision_invalida", MENSAJE_INVALIDA, registro, texto, bitacora)
    if ruta == "pedir_dato":
        return _cerrar("pedir_dato", MENSAJE_DATO, registro, texto, bitacora)
    if ruta == "fuera_de_alcance":
        return _cerrar("fuera_de_alcance", MENSAJE_FUERA, registro, texto, bitacora)

    argumentos = {"texto": texto, "top_k": TOP_K}
    try:
        resultado = herramienta(texto)
    except Exception as exc:
        registro["herramientas"].append({
            "nombre": "predecir",
            "argumentos": argumentos,
            "resultado": None,
            "error": str(exc),
        })
        return _cerrar("fallo_servicio", MENSAJE_FALLO, registro, texto, bitacora)

    registro["herramientas"].append({
        "nombre": "predecir",
        "argumentos": argumentos,
        "resultado": resultado,
        "error": None,
    })

    nota = None
    try:
        ruta_modelo, crudo_resultado = decidir(_prompt_resultado(resultado), RUTAS_RESULTADO)
    except Exception as exc:
        ruta_modelo, crudo_resultado = None, ""
        nota = f"modelo de lenguaje: {type(exc).__name__}"
    if ruta_modelo is None and nota is None:
        nota = "la decisión sobre el resultado no era válida; se usó la marca confirmar del clasificador"
    if nota:
        registro["errores"].append(nota)

    ruta_final = ruta_modelo
    if resultado.get("confirmar") and ruta_final != "pedir_confirmacion":
        ruta_final = "pedir_confirmacion"
    elif ruta_final is None:
        ruta_final = "responder"

    paso = {"paso": "router_resultado", "ruta": ruta_final, "ruta_modelo": ruta_modelo, "crudo": _recortar(crudo_resultado)}
    if resultado.get("confirmar") and ruta_modelo != "pedir_confirmacion":
        paso["ajuste"] = "el clasificador marcó confirmar: se pide que la persona elija"
    registro["decisiones"].append(paso)
    return _cerrar(ruta_final, _redactar(ruta_final, resultado), registro, texto, bitacora)


def _prompt_solicitud(texto: str) -> str:
    return (
        "Eres el enrutador de un asistente del laboratorio de la FCFB. "
        "Solo decides la ruta de un nombre de práctica. No inventes prácticas ni reactivos. "
        'Responde únicamente con un JSON {"ruta":"clasificar"} usando una de estas rutas:\n'
        "- clasificar: el texto trae el nombre de una práctica de laboratorio, aunque esté abreviado o con errores. "
        "Ejemplos: «LAB 4 cromatografia», «oreparacion de soluciones unidades fisecas».\n"
        "- pedir_dato: no alcanza para saber qué práctica es. Ejemplos: «hola», «ayudame», «lab».\n"
        "- fuera_de_alcance: no es una práctica de este laboratorio. "
        "Ejemplos: «cuál es la capital de Francia», «escribe un poema».\n\n"
        f"Texto del usuario:\n{texto}"
    )


def _prompt_resultado(resultado: dict) -> str:
    reducido = {
        "practica": resultado.get("practica"),
        "probabilidad": resultado.get("probabilidad"),
        "confirmar": bool(resultado.get("confirmar")),
        "alternativas": resultado.get("alternativas") or [],
    }
    return (
        "Eres el enrutador. La herramienta predecir ya devolvió este resultado real. "
        "No lo modifiques ni inventes otra práctica. "
        'Responde únicamente con un JSON {"ruta":"responder"} o {"ruta":"pedir_confirmacion"}.\n'
        "- pedir_confirmacion: si confirmar es true. Hay que pedir que la persona elija entre las alternativas.\n"
        "- responder: si confirmar es false. Se informa esa práctica oficial.\n\n"
        "Resultado real de la herramienta:\n"
        + json.dumps(reducido, ensure_ascii=False)
    )


def _redactar(ruta: str, resultado: dict) -> str:
    if ruta == "pedir_confirmacion":
        alternativas = resultado.get("alternativas") or []
        if not alternativas:
            return (
                "Hay más de una práctica posible. Escriba el nombre con un poco más de detalle "
                "para poder distinguirlas."
            )
        opciones = "; ".join(
            f"«{a.get('practica')}» ({_pct(a.get('probabilidad') or 0)})" for a in alternativas
        )
        return f"Hay más de una práctica posible. Elija una: {opciones}."
    practica = resultado.get("practica") or "sin práctica"
    reactivos = [
        r.get("reactivo") for r in (resultado.get("reactivos_sugeridos") or []) if r.get("reactivo")
    ]
    lista = ", ".join(reactivos[:8]) if reactivos else "ninguno registrado"
    nota = (resultado.get("nota_reactivos") or "").strip()
    frase = (
        f"La práctica oficial es «{practica}» ({_pct(resultado.get('probabilidad') or 0)}). "
        f"Reactivos que el kardex asoció: {lista}."
    )
    return f"{frase} {nota}".strip()


def _pct(probabilidad) -> str:
    return f"{float(probabilidad) * 100:.1f} %"


def _parsear_ruta(crudo: str, permitidas: set[str]) -> str | None:
    texto = crudo.strip()
    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError:
        encontrado = re.search(r"\{.*\}", texto, flags=re.DOTALL)
        if not encontrado:
            return None
        try:
            datos = json.loads(encontrado.group(0))
        except json.JSONDecodeError:
            return None
    if not isinstance(datos, dict):
        return None
    ruta = str(datos.get("ruta", "")).strip().lower()
    return ruta if ruta in permitidas else None


def _recortar(texto: str, n: int = 2000) -> str:
    texto = texto if isinstance(texto, str) else str(texto)
    return texto if len(texto) <= n else texto[:n] + "…"


def _cerrar(ruta: str, respuesta: str, registro: dict, texto: str, bitacora: Path | None) -> dict:
    salida = {"respuesta": respuesta, "ruta": ruta, "registro": registro}
    if bitacora is not None:
        try:
            bitacora.parent.mkdir(parents=True, exist_ok=True)
            linea = {"ts": datetime.now().isoformat(timespec="seconds"), "texto": texto, **salida}
            with bitacora.open("a", encoding="utf-8") as archivo:
                archivo.write(json.dumps(linea, ensure_ascii=False) + "\n")
        except OSError as exc:
            registro["errores"].append(f"no se pudo escribir la bitácora: {exc}")
    return salida
