"""Cliente mínimo (sem dependências) para LLMs gratuitos com API compatível com OpenAI
(/chat/completions + tools). Configurado por variável de ambiente ou arquivo `.env` na raiz:

    GEMINI_API_KEY=...     → Google Gemini (camada gratuita, https://aistudio.google.com/apikey)
    GROQ_API_KEY=...       → Groq (camada gratuita, https://console.groq.com/keys)
    OLLAMA_MODEL=llama3.1  → Ollama local (https://ollama.com), sem chave e sem internet
    AGENTE_LLM_URL / AGENTE_LLM_MODELO / AGENTE_LLM_CHAVE → qualquer outro compatível

Sem nada configurado, o agente funciona no modo offline (intérprete de intenções por regras).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from django.conf import settings

PROVEDORES = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.5-flash-lite", "Google Gemini"),
    "groq": ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile", "Groq · Llama 3.3"),
    "ollama": ("http://localhost:11434/v1", "llama3.1", "Ollama (local)"),
}


class ErroLLM(Exception):
    pass


def _dotenv() -> dict:
    arq = Path(settings.BASE_DIR) / ".env"
    if not arq.exists():
        return {}
    env = {}
    for linha in arq.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            k, v = linha.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def configuracao() -> dict | None:
    if getattr(settings, "AGENTE_LLM_DESLIGADO", False):
        return None
    env = {**_dotenv(), **os.environ}
    if env.get("AGENTE_LLM_URL"):
        return {"url": env["AGENTE_LLM_URL"].rstrip("/"), "modelo": env.get("AGENTE_LLM_MODELO", ""),
                "chave": env.get("AGENTE_LLM_CHAVE", ""), "nome": env.get("AGENTE_LLM_MODELO", "LLM")}
    for var, prov in (("GEMINI_API_KEY", "gemini"), ("GROQ_API_KEY", "groq")):
        if env.get(var):
            url, modelo, nome = PROVEDORES[prov]
            modelo = env.get("AGENTE_LLM_MODELO", modelo)
            return {"url": url, "modelo": modelo, "chave": env[var], "nome": f"{nome} ({modelo})"}
    if env.get("OLLAMA_MODEL"):
        url, _, nome = PROVEDORES["ollama"]
        return {"url": env.get("OLLAMA_URL", url).rstrip("/"), "modelo": env["OLLAMA_MODEL"], "chave": "ollama",
                "nome": f"{nome} · {env['OLLAMA_MODEL']}"}
    return None


def completar(cfg: dict, mensagens: list, ferramentas: list | None = None, timeout: int = 40) -> dict:
    """Uma chamada a /chat/completions. Devolve a `message` do primeiro choice."""
    corpo = {"model": cfg["modelo"], "messages": mensagens, "temperature": 0.2}
    if ferramentas:
        corpo["tools"] = ferramentas
        corpo["tool_choice"] = "auto"
    req = urllib.request.Request(
        cfg["url"] + "/chat/completions", data=json.dumps(corpo).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {cfg['chave']}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            dados = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detalhe = e.read().decode("utf-8", "ignore")[:300]
        raise ErroLLM(f"HTTP {e.code}: {detalhe}") from e
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise ErroLLM(str(e)) from e
    try:
        return dados["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as e:
        raise ErroLLM(f"Resposta inesperada: {str(dados)[:200]}") from e
