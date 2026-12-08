"""Cliente de un modelo de lenguaje con la API de chat de OpenAI.

Por defecto habla con Ollama en esta máquina, sin clave. Otro servicio se
configura con AGENTE_LLM_BASE_URL, AGENTE_LLM_MODELO y AGENTE_LLM_API_KEY.
"""
import os

import httpx

_reemplazo = None


def usar_cliente(cliente):
    """Permite que las pruebas sustituyan el modelo de lenguaje."""
    global _reemplazo
    _reemplazo = cliente


def obtener_cliente():
    if _reemplazo is not None:
        return _reemplazo
    return ClienteHTTP.desde_entorno()


class ClienteHTTP:
    def __init__(self, base_url: str, modelo: str, api_key: str = "", timeout: httpx.Timeout | None = None,
                 transporte: httpx.BaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.modelo = modelo
        self.api_key = api_key
        self.timeout = timeout or httpx.Timeout(connect=3.0, read=60.0, write=10.0, pool=3.0)
        self.transporte = transporte

    @classmethod
    def desde_entorno(cls) -> "ClienteHTTP":
        return cls(
            base_url=os.environ.get("AGENTE_LLM_BASE_URL", "http://127.0.0.1:11434/v1"),
            modelo=os.environ.get("AGENTE_LLM_MODELO", "llama3.2"),
            api_key=os.environ.get("AGENTE_LLM_API_KEY", ""),
        )

    def completar(self, prompt: str) -> str:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        cuerpo = {
            "model": self.modelo,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": "Respondes únicamente con un objeto JSON."},
                {"role": "user", "content": prompt},
            ],
        }
        with httpx.Client(transport=self.transporte, timeout=self.timeout) as cliente:
            respuesta = cliente.post(f"{self.base_url}/chat/completions", headers=headers, json=cuerpo)
        respuesta.raise_for_status()
        return respuesta.json()["choices"][0]["message"]["content"]
