import json

import httpx
import pytest
from fastapi.testclient import TestClient

from api.main import EntradaPrediccion, app, predecir
from src.agente.llm import ClienteHTTP, usar_cliente
from src.agente.motor import (
    MENSAJE_DATO,
    MENSAJE_FALLO,
    MENSAJE_FUERA,
    MENSAJE_INVALIDA,
    ejecutar,
)

cliente_http = TestClient(app)


class Guion:
    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.prompts = []

    def completar(self, prompt):
        self.prompts.append(prompt)
        if not self.respuestas:
            raise RuntimeError("el guion no tiene más respuestas")
        return self.respuestas.pop(0)


def _resultado(confirmar=False, practica="Cromatografia"):
    return {
        "texto": "cromatografia",
        "practica": practica,
        "probabilidad": 0.42 if confirmar else 0.91,
        "confirmar": confirmar,
        "alternativas": [
            {"practica": practica, "probabilidad": 0.42 if confirmar else 0.91},
            {"practica": "Cromatografia en papel", "probabilidad": 0.4 if confirmar else 0.05},
        ],
        "reactivos_sugeridos": [
            {"reactivo": "ACETATO DE ETILO", "tipo": "reactivo", "proporcion": 0.67, "sesiones": 12}
        ],
        "base_reactivos": "practica",
        "siglas_base": [],
        "nota_reactivos": "Conteo de las salidas del kardex.",
    }


def _prohibida(texto):
    raise AssertionError(f"no debía llamar a predecir con {texto!r}")


@pytest.fixture(autouse=True)
def _sin_cliente_de_prueba():
    usar_cliente(None)
    yield
    usar_cliente(None)


def test_solicitud_valida_usa_el_modelo_real():
    texto = "LAB 4 cromatografia"
    directo = predecir(EntradaPrediccion(texto=texto))
    assert directo["confirmar"] is False

    def herramienta(recibido):
        assert recibido == texto
        return predecir(EntradaPrediccion(texto=recibido, top_k=3))

    guion = Guion(['{"ruta":"clasificar"}', '{"ruta":"responder"}'])
    salida = ejecutar(texto, cliente=guion, herramienta=herramienta)
    herramienta_log = salida["registro"]["herramientas"][0]

    assert salida["ruta"] == "responder"
    assert herramienta_log["nombre"] == "predecir"
    assert herramienta_log["argumentos"] == {"texto": texto, "top_k": 3}
    assert herramienta_log["error"] is None
    assert herramienta_log["resultado"]["practica"] == directo["practica"]
    assert directo["practica"] in salida["respuesta"]
    for reactivo in herramienta_log["resultado"]["reactivos_sugeridos"][:8]:
        assert reactivo["reactivo"] in salida["respuesta"]
    assert len(guion.prompts) == 2


def test_solicitud_valida_en_ruta_de_confirmacion():
    def herramienta(texto):
        return _resultado(confirmar=True)

    guion = Guion(['{"ruta":"clasificar"}', '{"ruta":"pedir_confirmacion"}'])
    salida = ejecutar("cromatografia en papel", cliente=guion, herramienta=herramienta)

    assert salida["ruta"] == "pedir_confirmacion"
    assert len(salida["registro"]["herramientas"]) == 1
    assert "Elija una" in salida["respuesta"]
    assert "Cromatografia" in salida["respuesta"]
    assert "Cromatografia en papel" in salida["respuesta"]
    assert "La práctica oficial es" not in salida["respuesta"]


def test_si_el_clasificador_pide_confirmar_no_se_cierra_la_practica():
    guion = Guion(['{"ruta":"clasificar"}', '{"ruta":"responder"}'])
    salida = ejecutar("bioseguridad", cliente=guion, herramienta=lambda texto: _resultado(confirmar=True))
    paso = salida["registro"]["decisiones"][1]

    assert salida["ruta"] == "pedir_confirmacion"
    assert paso["ruta_modelo"] == "responder"
    assert "ajuste" in paso
    assert "Elija una" in salida["respuesta"]


def test_solicitud_incompleta_pide_el_dato_sin_herramienta():
    salida = ejecutar("hola", cliente=Guion(['{"ruta":"pedir_dato"}']), herramienta=_prohibida)

    assert salida["ruta"] == "pedir_dato"
    assert salida["respuesta"] == MENSAJE_DATO
    assert salida["registro"]["herramientas"] == []


def test_fuera_de_alcance_no_llama_al_clasificador():
    salida = ejecutar(
        "cuál es la capital de Francia",
        cliente=Guion(['{"ruta":"fuera_de_alcance"}']),
        herramienta=_prohibida,
    )

    assert salida["ruta"] == "fuera_de_alcance"
    assert salida["respuesta"] == MENSAJE_FUERA
    assert salida["registro"]["herramientas"] == []


def test_fallo_del_servicio_responde_sin_inventar_practica():
    def herramienta(texto):
        raise RuntimeError("servicio de predicción no disponible")

    salida = ejecutar("LAB 4 cromatografia", cliente=Guion(['{"ruta":"clasificar"}']), herramienta=herramienta)
    herramienta_log = salida["registro"]["herramientas"][0]

    assert salida["ruta"] == "fallo_servicio"
    assert salida["respuesta"] == MENSAJE_FALLO
    assert "Cromatografia" not in salida["respuesta"]
    assert herramienta_log["resultado"] is None
    assert herramienta_log["error"] == "servicio de predicción no disponible"
    assert len(salida["registro"]["decisiones"]) == 1


def test_decision_ilegible_no_llama_la_herramienta():
    guion = Guion(["no sé", "todavía no"])
    salida = ejecutar("alcanos", cliente=guion, herramienta=_prohibida)

    assert salida["ruta"] == "decision_invalida"
    assert salida["respuesta"] == MENSAJE_INVALIDA
    assert len(guion.prompts) == 2
    assert salida["registro"]["herramientas"] == []


def test_una_segunda_ruta_invalida_no_vuelve_a_llamar_la_herramienta():
    llamadas = {"n": 0}

    def herramienta(texto):
        llamadas["n"] += 1
        return _resultado(confirmar=False)

    guion = Guion(['{"ruta":"clasificar"}', '{"ruta":"clasificar"}', "tampoco"])
    salida = ejecutar("alcanos", cliente=guion, herramienta=herramienta)

    assert llamadas["n"] == 1
    assert salida["ruta"] == "responder"
    assert "Cromatografia" in salida["respuesta"]
    assert any("marca confirmar" in error for error in salida["registro"]["errores"])


def test_la_herramienta_recibe_el_texto_original():
    visto = {}

    def herramienta(texto):
        visto["texto"] = texto
        return _resultado()

    ejecutar("  no se reescribe  ", cliente=Guion(['{"ruta": "clasificar"}', '{"ruta":"responder"}']), herramienta=herramienta)
    assert visto["texto"] == "  no se reescribe  "


def test_guarda_la_bitacora(tmp_path):
    destino = tmp_path / "agente.jsonl"
    ejecutar("hola", cliente=Guion(['{"ruta":"pedir_dato"}']), herramienta=_prohibida, bitacora=destino)
    linea = json.loads(destino.read_text(encoding="utf-8"))
    assert linea["ruta"] == "pedir_dato"
    assert linea["texto"] == "hola"
    assert linea["registro"]["herramientas"] == []


def test_cliente_http_pide_json_sin_inventar_la_ruta():
    visto = {}

    def handler(request: httpx.Request):
        visto["body"] = json.loads(request.content)
        visto["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ruta": "pedir_dato"}'}}]})

    cliente = ClienteHTTP(
        "http://127.0.0.1:9/v1",
        "llama3.2",
        api_key="sek",
        transporte=httpx.MockTransport(handler),
    )
    assert cliente.completar("hola") == '{"ruta": "pedir_dato"}'
    assert visto["body"]["model"] == "llama3.2"
    assert visto["body"]["temperature"] == 0
    assert visto["body"]["messages"][1]["content"] == "hola"
    assert visto["auth"] == "Bearer sek"


def test_api_rechaza_texto_vacio():
    assert cliente_http.post("/agente", json={"texto": "   "}).status_code == 422


def test_api_incompleta_no_llama_al_modelo_de_practicas():
    usar_cliente(Guion(['{"ruta":"pedir_dato"}']))
    respuesta = cliente_http.post("/agente", json={"texto": "hola"})
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["ruta"] == "pedir_dato"
    assert cuerpo["registro"]["herramientas"] == []


def test_api_fallo_simulado():
    usar_cliente(Guion(['{"ruta":"clasificar"}']))
    respuesta = cliente_http.post("/agente", json={"texto": "LAB 4 cromatografia", "simular_fallo": True})
    cuerpo = respuesta.json()
    assert respuesta.status_code == 200
    assert cuerpo["ruta"] == "fallo_servicio"
    assert cuerpo["respuesta"] == MENSAJE_FALLO
    assert cuerpo["registro"]["herramientas"][0]["resultado"] is None
    assert "no disponible" in cuerpo["registro"]["herramientas"][0]["error"]


def test_api_valida_usa_el_clasificador_real():
    usar_cliente(Guion(['{"ruta":"clasificar"}', '{"ruta":"responder"}']))
    respuesta = cliente_http.post("/agente", json={"texto": "LAB 4 cromatografia"})
    cuerpo = respuesta.json()
    practica = cuerpo["registro"]["herramientas"][0]["resultado"]["practica"]
    assert respuesta.status_code == 200
    assert cuerpo["ruta"] == "responder"
    assert practica
    assert practica in cuerpo["respuesta"]
    assert cuerpo["registro"]["herramientas"][0]["error"] is None
