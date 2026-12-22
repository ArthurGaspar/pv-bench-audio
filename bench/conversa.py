"""Uma conversa em modo texto entre o agente (LLM com ferramentas) e o chamador simulado.

Formato de uma conversa gravada:

    {"cenario": "cpf-01", "fim": "chamador" | "transferido" | "encerrado" | "limite" | "falha",
     "erro": null | "NomeDaExcecao: mensagem",
     "turnos": [
       {"papel": "agente", "texto": "...", "segundos": 1.2, "ferramentas": [{"nome", "args", "resultado"}],
        "interrompido": true, "texto_completo": "..."},     # os dois últimos só quando cortado
       {"papel": "chamador", "texto": "o que o chamador disse", "ouvido": "o que chegou ao agente"}
     ]}

O agente responde a cada fala com até `MAX_RODADAS_FERRAMENTA` rodadas de
ferramentas antes do texto. Quando o provedor recusa a resposta porque o
modelo gerou argumentos de ferramenta que não são JSON, o harness tenta de
novo e, se o erro persistir, registra a chamada como `chamada_invalida` e o
turno fica sem fala: conta contra o agente, não como falha do provedor. Uma ferramenta terminal (transferir, encerrar)
fecha a conversa depois daquela resposta.
"""

import json

from . import chamador as ch
from . import dominio
from .conjunto import Config
from .llm import Resposta, Ritmo, chamar

MAX_RODADAS_FERRAMENTA = 5
MAX_TURNOS = 12


TENTATIVAS_CHAMADA_INVALIDA = 2
INVALIDA = "chamada_invalida"


def chamada_invalida(erro: str) -> bool:
    """O provedor recusou a resposta porque o modelo gerou uma chamada de ferramenta malformada."""
    return "Failed to parse tool call arguments" in erro or "tool_use_failed" in erro


class Falha(Exception):
    """O provedor não respondeu; a conversa inteira é refeita na retomada."""


class AgenteLocal:
    """O agente rodando direto num LLM via LiteLLM, com o prompt e as ferramentas da configuração."""

    def __init__(self, modelo: str, config: Config, *, temperatura: float = 0.3, max_tokens: int = 600,
                 extra: dict | None = None, ritmo: Ritmo | None = None):
        self.modelo, self.config = modelo, config
        self.temperatura, self.max_tokens, self.extra, self.ritmo = temperatura, max_tokens, extra, ritmo
        self.historico: list[dict] = []

    def iniciar(self) -> str:
        self.historico = [
            {"role": "system", "content": self.config.prompt},
            {"role": "assistant", "content": self.config.saudacao},
        ]
        return self.config.saudacao

    def cortar_ultima(self, texto: str) -> None:
        """O chamador interrompeu: o agente só chegou a dizer `texto`."""
        for msg in reversed(self.historico):
            if msg["role"] == "assistant" and msg.get("content"):
                msg["content"] = texto
                return

    def responder(self, fala: str) -> tuple[str, list[dict], float, bool]:
        """Devolve (texto, ferramentas chamadas, segundos, terminou)."""
        self.historico.append({"role": "user", "content": fala or "(silêncio)"})
        usadas: list[dict] = []
        segundos = 0.0
        for _ in range(MAX_RODADAS_FERRAMENTA + 1):
            for _tentativa in range(TENTATIVAS_CHAMADA_INVALIDA + 1):
                r: Resposta = chamar(
                    self.modelo, self.historico, ferramentas=dominio.ferramentas_openai(), temperatura=self.temperatura,
                    max_tokens=self.max_tokens, extra=self.extra, ritmo=self.ritmo,
                )
                segundos += r.segundos
                if not (r.erro and chamada_invalida(r.erro)):
                    break
            if r.erro and chamada_invalida(r.erro):
                # O modelo insistiu em gerar argumentos que não são JSON: é erro dele, não do provedor.
                # O turno fica sem fala e a conversa segue, como um atendente que travou.
                usadas.append({"nome": INVALIDA, "args": {}, "resultado": {"erro": r.erro}})
                return "", usadas, segundos, False
            if r.erro:
                raise Falha(r.erro)
            if not r.chamadas:
                self.historico.append({"role": "assistant", "content": r.texto})
                return r.texto, usadas, segundos, False
            self.historico.append({
                "role": "assistant", "content": r.texto or None,
                "tool_calls": [
                    {"id": c["id"], "type": "function", "function": {"name": c["nome"], "arguments": json.dumps(c["args"], ensure_ascii=False)}}
                    for c in r.chamadas
                ],
            })
            terminal = False
            for c in r.chamadas:
                resultado = dominio.executar(c["nome"], c["args"])
                usadas.append({"nome": c["nome"], "args": c["args"], "resultado": resultado})
                self.historico.append({
                    "role": "tool", "tool_call_id": c["id"], "name": c["nome"], "content": json.dumps(resultado, ensure_ascii=False),
                })
                terminal |= c["nome"] in dominio.TERMINAIS and "erro" not in resultado
            if terminal:
                # O que ele falou junto da transferência é a última fala; não há mais turno.
                self.historico.append({"role": "assistant", "content": r.texto})
                return r.texto, usadas, segundos, True
        return "", usadas, segundos, False  # rodou ferramenta em círculo sem nunca falar


def conversar(
    agente: AgenteLocal,
    persona: dict,
    cenario: dict,
    *,
    modelo_chamador: str,
    temperatura_chamador: float = 0.8,
    execucao: int = 1,
    max_turnos: int = MAX_TURNOS,
    ritmo_chamador: Ritmo | None = None,
    extra_chamador: dict | None = None,
) -> dict:
    turnos: list[dict] = [{"papel": "agente", "texto": agente.iniciar(), "segundos": 0.0, "ferramentas": []}]
    interromper = set(cenario.get("interromper_em", []))
    fim = "limite"
    try:
        for n in range(1, max_turnos + 1):
            ultimo = turnos[-1]
            agentes_ate_aqui = sum(t["papel"] == "agente" for t in turnos) - 1  # a saudação é o turno 0
            if agentes_ate_aqui in interromper:
                cortado = ch.cortar(ultimo["texto"])
                if cortado:
                    ultimo.update(interrompido=True, texto_completo=ultimo["texto"], texto=cortado)
                    agente.cortar_ultima(cortado)

            r = chamar(
                modelo_chamador, ch.mensagens(persona, cenario, turnos), temperatura=temperatura_chamador,
                max_tokens=300, extra=extra_chamador, ritmo=ritmo_chamador,
            )
            if r.erro:
                raise Falha(r.erro)
            fala, despediu = ch.terminou(r.texto)
            ouvido = ch.com_ruido(fala, persona["ruido"], f"{cenario['id']}|{execucao}|{n}")
            turnos.append({"papel": "chamador", "texto": fala, "ouvido": ouvido})

            texto, ferramentas, segundos, terminal = agente.responder(ouvido)
            turnos.append({"papel": "agente", "texto": texto, "segundos": round(segundos, 2), "ferramentas": ferramentas})
            if terminal:
                fim = "transferido" if any(f["nome"] == "transferir_humano" for f in ferramentas) else "encerrado"
                break
            if despediu:
                fim = "chamador"
                break
    except Falha as e:
        return {"cenario": cenario["id"], "fim": "falha", "erro": str(e)[:300], "turnos": turnos}
    return {"cenario": cenario["id"], "fim": fim, "erro": None, "turnos": turnos}
