"""Chamada de LLM via LiteLLM, com nova tentativa nas falhas passageiras.

Agente, chamador e juiz passam todos por aqui. O LiteLLM é importado só dentro
de `chamar`: testes, validação e build não precisam dele.
"""

import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
OLLAMA = os.environ.get("OLLAMA_API_BASE", "http://localhost:11434")
ESPERAS_RETENTATIVA = (10.0, 30.0)  # segundos antes da 2ª e da 3ª tentativa


@dataclass
class Resposta:
    texto: str = ""
    chamadas: list[dict] = field(default_factory=list)  # [{"id", "nome", "args"}]
    segundos: float = 0.0
    erro: str | None = None  # "NomeDaExcecao: mensagem" quando o provedor falhou


def carregar_env(caminho: Path | None = None) -> list[str]:
    """Lê chaves de API de um `.env` na raiz (NOME=valor por linha). Não sobrescreve o ambiente."""
    caminho = caminho or RAIZ / ".env"
    if not caminho.exists():
        return []
    carregados = []
    for linha in caminho.read_text(encoding="utf-8-sig").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        nome, valor = linha.removeprefix("export ").split("=", 1)
        nome, valor = nome.strip(), valor.strip().strip("\"'")
        if nome and nome not in os.environ:
            os.environ[nome] = valor
            carregados.append(nome)
    return carregados


class Ritmo:
    """Garante um intervalo mínimo entre o início de duas chamadas ao mesmo provedor (limites por minuto)."""

    def __init__(self, intervalo: float = 0.0):
        self.intervalo = intervalo
        self._proxima = 0.0
        self._trava = threading.Lock()

    def esperar(self) -> None:
        if self.intervalo <= 0:
            return
        with self._trava:
            agora = time.monotonic()
            vez = max(agora, self._proxima)
            self._proxima = vez + self.intervalo
        time.sleep(max(0.0, vez - agora))


def _args(bruto) -> dict:
    if isinstance(bruto, dict):
        return bruto
    try:
        args = json.loads(bruto or "{}")
    except json.JSONDecodeError:
        return {"_bruto": str(bruto)}
    return args if isinstance(args, dict) else {"_bruto": str(bruto)}


def chamar(
    modelo: str,
    mensagens: list[dict],
    *,
    ferramentas: list[dict] | None = None,
    temperatura: float = 0.0,
    max_tokens: int = 600,
    extra: dict | None = None,
    ritmo: Ritmo | None = None,
) -> Resposta:
    """Uma chamada de chat. Falha do provedor vira `erro`, não exceção: quem chama decide o que fazer."""
    import litellm

    litellm.suppress_debug_info = True
    opcoes = dict(extra or {})
    if modelo.startswith("ollama") and "api_base" not in opcoes:
        opcoes["api_base"] = OLLAMA
    if ferramentas:
        opcoes["tools"] = ferramentas
        # O LiteLLM 1.106 importa o tratamento de ferramentas MCP sempre que recebe `tools`,
        # o que exige o pacote `mcp`. Nossas ferramentas são funções comuns.
        opcoes["_skip_mcp_handler"] = True
    transitorias = tuple(
        getattr(litellm, nome)
        for nome in ("RateLimitError", "Timeout", "APIConnectionError", "ServiceUnavailableError", "InternalServerError")
        if hasattr(litellm, nome)
    )
    for espera in ESPERAS_RETENTATIVA + (None,):
        if ritmo:
            ritmo.esperar()
        inicio = time.perf_counter()
        try:
            r = litellm.completion(
                model=modelo, messages=mensagens, temperature=temperatura, max_tokens=max_tokens, timeout=120, **opcoes,
            )
            msg = r.choices[0].message
            chamadas = [
                {"id": c.id, "nome": c.function.name, "args": _args(c.function.arguments)}
                for c in (getattr(msg, "tool_calls", None) or [])
            ]
            # O tempo é o da tentativa que deu certo: a espera entre tentativas não é latência do modelo.
            return Resposta((msg.content or "").strip(), chamadas, time.perf_counter() - inicio)
        except Exception as e:  # noqa: BLE001 - qualquer falha do provedor é registrada
            if espera is not None and isinstance(e, transitorias):
                time.sleep(espera)
                continue
            return Resposta(segundos=time.perf_counter() - inicio, erro=f"{type(e).__name__}: {e}"[:300])
    raise AssertionError("inalcançável")
