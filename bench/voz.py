"""Fase de voz: o mesmo cenário numa ligação de verdade com um agente da ElevenLabs.

    python -m bench.voz saldo                                   # créditos usados no mês
    python -m bench.voz sincronizar                             # cria ou atualiza os agentes
    python -m bench.voz ligar --config localizado --cenarios cpf-01 --confirmar
    python -m bench.voz ligar --config localizado --cenarios cpf-01 --confirmar --gravar

O agente roda na ElevenLabs com o prompt e a saudação da configuração, a voz e o
reconhecimento de fala da plataforma, e o LLM é o mesmo do modo texto
(gpt-oss-120b na Groq, chamado pela ElevenLabs com a chave guardada como secret
da conta). As oito ferramentas da Sacola são "client tools": a plataforma pede
pela conexão, este programa executa `dominio.executar` e devolve o resultado.

O cliente é o mesmo chamador simulado do modo texto. A fala dele vira áudio com
o edge-tts (vozes neurais da Microsoft, gratuito, fora dos créditos da
ElevenLabs), recebe ruído de fundo na intensidade `ruido` da persona e é
enviada em tempo real, em quadros de 100 ms, como um microfone. Quando o
cenário marca interrupção, o cliente começa a falar com a atendente ainda no
meio da fala.

O que a voz mede a mais que o texto, gravado em `conversa["voz"]`:

- latência: do fim da fala do cliente ao primeiro áudio da atendente;
- barge-in: se a plataforma detectou a interrupção e em quanto tempo a
  atendente parou de falar;
- o que o reconhecimento de fala ouviu (`ouvido` em cada fala do cliente).

Cada ligação gasta créditos da conta. Nada liga sem `--confirmar`, o saldo é
conferido antes de cada ligação e a ligação tem teto de duração. Os ids dos
agentes ficam em data/agentes/elevenlabs.json (ignorado pelo git): os agentes
são criados com autenticação ligada, mas não há por que publicar os ids.
"""

import argparse
import asyncio
import base64
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
import wave
from datetime import datetime, timezone
from pathlib import Path

from . import chamador as ch
from . import dominio
from .conjunto import RAIZ, Config, carregar_configs, carregar_conjunto
from .esquema import ESQUEMA_RODADA, nome_arquivo
from .llm import Ritmo, carregar_env, chamar
from .metricas import medir

API = "https://api.elevenlabs.io"
ESTADO = RAIZ / "data" / "agentes" / "elevenlabs.json"
SAIDA = RAIZ / "data" / "resultados" / "voz"
AUDIO = RAIZ / "data" / "audio"
PLATAFORMA = "elevenlabs"
MODELO = "groq/openai/gpt-oss-120b"
LLM_PROPRIO = {"url": "https://api.groq.com/openai/v1", "model_id": "openai/gpt-oss-120b"}
VOZ_AGENTE = "SAz9YHcvj6GT2YYXdXww"  # "River": verificada em português; não há voz brasileira entre as padrão
TTS_AGENTE = "eleven_flash_v2_5"  # multilíngue; os modelos só em inglês não servem para pt
TAXA = 16000  # PCM 16 bits mono nos dois sentidos
QUADRO = TAXA * 2 // 10  # 100 ms
TETO_SEGUNDOS = 150
MINIMO_CREDITOS = 1500  # não começa uma ligação com menos que isso sobrando

# Voz do chamador por persona (edge-tts) e velocidade de fala. Fica aqui, e não em
# conjunto.json, para não mudar a impressão do conjunto e invalidar o modo texto.
VOZES = {
    "dona-cida": ("pt-BR-FranciscaNeural", "-20%"),
    "seu-raimundo": ("pt-BR-AntonioNeural", "-5%"),
    "bia-poa": ("pt-BR-FranciscaNeural", "+15%"),
    "thiago-bh": ("pt-BR-AntonioNeural", "+15%"),
    "luana-belem": ("pt-BR-FranciscaNeural", "+10%"),
    "dona-raimunda": ("pt-BR-FranciscaNeural", "-25%"),
    "sandra-rj": ("pt-BR-FranciscaNeural", "+15%"),
    "camila-sp": ("pt-BR-FranciscaNeural", "+15%"),
    "diego-ar": ("es-AR-TomasNeural", "+0%"),
    "joana-pt": ("pt-PT-RaquelNeural", "+0%"),
    "mariana-ba": ("pt-BR-FranciscaNeural", "+0%"),
}


# --- API REST ---------------------------------------------------------------------


def _api(metodo: str, rota: str, corpo: dict | None = None) -> dict:
    pedido = urllib.request.Request(
        API + rota, method=metodo, data=None if corpo is None else json.dumps(corpo).encode(),
        headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"], "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(pedido, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{metodo} {rota}: HTTP {e.code}: {e.read()[:500].decode(errors='replace')}") from None


def saldo() -> tuple[int, int]:
    """(créditos usados no ciclo, limite do ciclo)."""
    d = _api("GET", "/v1/user/subscription")
    return d["character_count"], d["character_limit"]


def custo_conversa(conversation_id: str, tentativas: int = 12) -> int | None:
    """Créditos cobrados pela ligação. O saldo da conta só atualiza depois; a conversa traz o custo antes."""
    for _ in range(tentativas):
        d = _api("GET", f"/v1/convai/conversations/{conversation_id}")
        custo = (d.get("metadata") or {}).get("cost")
        if custo:
            return custo
        time.sleep(5)
    return None


def _ler_estado() -> dict:
    return json.loads(ESTADO.read_text(encoding="utf-8")) if ESTADO.exists() else {"ferramentas": {}, "agentes": {}}


def _parametros(schema: dict) -> dict:
    """A ElevenLabs pede descrição em cada propriedade; as nossas nem sempre têm."""
    props = {k: {"description": v.get("description", k), **v} for k, v in schema.get("properties", {}).items()}
    return {**schema, "properties": props}


def _salvar_estado(estado: dict) -> None:
    ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")


def sincronizar(configs: dict[str, Config], log=print) -> dict:
    """Garante o secret da Groq, as oito client tools e um agente por configuração. Não liga nada.

    Grava os ids a cada criação: se algo falhar no meio, a próxima vez não duplica nada na conta.
    """
    estado = _ler_estado()
    if not estado.get("secret_id"):
        r = _api("POST", "/v1/convai/secrets", {"type": "new", "name": "GROQ_API_KEY", "value": os.environ["GROQ_API_KEY"]})
        estado["secret_id"] = r["secret_id"]
        _salvar_estado(estado)
        log("  secret GROQ_API_KEY criado")
    for f in dominio.FERRAMENTAS:
        if f["name"] in estado["ferramentas"]:
            continue
        r = _api("POST", "/v1/convai/tools", {"tool_config": {
            "type": "client", "name": f["name"], "description": f["description"],
            "parameters": _parametros(f["parameters"]), "expects_response": True, "response_timeout_secs": 20,
        }})
        estado["ferramentas"][f["name"]] = r["id"]
        _salvar_estado(estado)
        log(f"  ferramenta {f['name']} criada")
    for config in configs.values():
        corpo = {
            "name": f"sotaque-{config.id}",
            "conversation_config": {
                "agent": {
                    "first_message": config.saudacao,
                    "language": "pt",
                    "prompt": {
                        "prompt": config.prompt,
                        "llm": "custom-llm",
                        "custom_llm": {**LLM_PROPRIO, "api_key": {"secret_id": estado["secret_id"]}},
                        "temperature": 0.3,
                        "tool_ids": list(estado["ferramentas"].values()),
                    },
                },
                "tts": {"voice_id": VOZ_AGENTE, "model_id": TTS_AGENTE, "agent_output_audio_format": f"pcm_{TAXA}"},
                "asr": {"user_input_audio_format": f"pcm_{TAXA}"},
                # O chamador leva alguns segundos para pensar e sintetizar a fala; sem isso a
                # atendente perguntaria "você ainda está aí?" a cada turno.
                "turn": {"turn_timeout": 20},
                "conversation": {"max_duration_seconds": TETO_SEGUNDOS},
            },
            "platform_settings": {"auth": {"enable_auth": True}},
        }
        atual = estado["agentes"].get(config.id)
        if atual and atual.get("impressaoConfig") == config.impressao:
            continue
        if atual:
            _api("PATCH", f"/v1/convai/agents/{atual['agent_id']}", corpo)
            log(f"  agente {config.id} atualizado")
        else:
            atual = {"agent_id": _api("POST", "/v1/convai/agents/create", corpo)["agent_id"]}
            log(f"  agente {config.id} criado")
        estado["agentes"][config.id] = {**atual, "impressaoConfig": config.impressao}
        _salvar_estado(estado)
    return estado


# --- áudio do chamador ------------------------------------------------------------


async def sintetizar(texto: str, persona_id: str) -> bytes:
    import edge_tts
    import miniaudio

    voz, velocidade = VOZES.get(persona_id, ("pt-BR-FranciscaNeural", "+0%"))
    mp3 = b""
    async for parte in edge_tts.Communicate(texto, voz, rate=velocidade).stream():
        if parte["type"] == "audio":
            mp3 += parte["data"]
    if not mp3:
        return b""
    pcm = miniaudio.decode(mp3, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=TAXA)
    return pcm.samples.tobytes()


class Ruido:
    """Ruído de fundo contínuo (branco suavizado), determinístico por semente."""

    def __init__(self, intensidade: float, semente: str):
        self.amplitude = int(intensidade * 2500)
        self.sorteio = random.Random(semente)
        self.anterior = 0.0

    def quadro(self, n_amostras: int) -> list[int]:
        if self.amplitude <= 0:
            return [0] * n_amostras
        saida = []
        for _ in range(n_amostras):
            self.anterior = 0.85 * self.anterior + 0.15 * self.sorteio.uniform(-1, 1)
            saida.append(int(self.anterior * self.amplitude * 3))
        return saida


def misturar(pcm: bytes, ruido: list[int]) -> bytes:
    import array

    voz = array.array("h", pcm)
    for i, r in enumerate(ruido[: len(voz)]):
        voz[i] = max(-32768, min(32767, voz[i] + r))
    return voz.tobytes()


# --- a ligação ----------------------------------------------------------------------


class Ligacao:
    """Estado compartilhado entre o microfone, o receptor e o chamador."""

    def __init__(self):
        self.inicio = time.monotonic()
        self.fila_fala = bytearray()  # áudio do cliente esperando para sair pelo microfone
        self.fim_fala_cliente: float | None = None
        # A resposta da atendente é o primeiro áudio dela que chega depois de `marca` (o fim da
        # fala do cliente). Áudio que chega antes disso é ela falando por cima do cliente.
        self.marca = 0.0
        self.primeiro_audio: float | None = None
        self.ultimo_audio_agente = 0.0
        self.fim_reproducao = 0.0  # até quando a atendente "está falando", no relógio local
        self.texto_agente: list[str] = []
        self.ferramentas: list[dict] = []
        self.ouvido: list[str] = []
        self.interrupcoes: list[float] = []
        self.cortou_cliente = 0  # vezes em que a atendente começou a falar com o cliente ainda falando
        self._cortando = False
        self.terminal: str | None = None
        self.encerrada = False
        self.conversation_id: str | None = None
        self.gravacao: list[tuple[float, str, bytes]] = []  # (instante, "cliente"|"agente", pcm)

    def agora(self) -> float:
        return time.monotonic() - self.inicio

    def falando(self) -> bool:
        return self.agora() < self.fim_reproducao or self.agora() - self.ultimo_audio_agente < 0.8

    def latencia(self) -> float | None:
        if self.primeiro_audio is None or self.fim_fala_cliente is None:
            return None
        return self.primeiro_audio - self.fim_fala_cliente


async def _microfone(ws, lig: Ligacao, ruido: Ruido) -> None:
    """Manda um quadro de 100 ms a cada 100 ms: fala do cliente se houver, senão só o ruído de fundo."""
    proximo = time.monotonic()
    while not lig.encerrada:
        n = QUADRO // 2
        if lig.fila_fala:
            pedaco = bytes(lig.fila_fala[:QUADRO]).ljust(QUADRO, b"\0")
            del lig.fila_fala[:QUADRO]
            lig.gravacao.append((lig.agora(), "cliente", pedaco))
            if not lig.fila_fala:
                lig.fim_fala_cliente = lig.marca = lig.agora()
        else:
            pedaco = b"\0" * QUADRO
        quadro = misturar(pedaco, ruido.quadro(n))
        try:
            await ws.send(json.dumps({"user_audio_chunk": base64.b64encode(quadro).decode()}))
        except Exception:  # noqa: BLE001 - conexão fechada pelo outro lado
            return
        proximo += 0.1
        await asyncio.sleep(max(0.0, proximo - time.monotonic()))


async def _receptor(ws, lig: Ligacao) -> None:
    async for mensagem in ws:
        d = json.loads(mensagem)
        tipo = d.get("type")
        if tipo == "conversation_initiation_metadata":
            lig.conversation_id = d["conversation_initiation_metadata_event"].get("conversation_id")
        elif tipo == "ping":
            await ws.send(json.dumps({"type": "pong", "event_id": d["ping_event"]["event_id"]}))
        elif tipo == "audio":
            pcm = base64.b64decode(d["audio_event"]["audio_base_64"])
            agora = lig.agora()
            if lig.fila_fala and not lig._cortando:
                lig.cortou_cliente += 1
                lig._cortando = True
            if lig.primeiro_audio is None and not lig.fila_fala and agora >= lig.marca:
                lig.primeiro_audio = agora
            inicio = max(agora, lig.fim_reproducao)
            lig.fim_reproducao = inicio + len(pcm) / (2 * TAXA)
            lig.ultimo_audio_agente = agora
            lig.gravacao.append((inicio, "agente", pcm))
        elif tipo == "agent_response":
            lig.texto_agente.append(d["agent_response_event"]["agent_response"])
        elif tipo == "agent_response_correction":
            # Depois de uma interrupção a plataforma corrige o texto para o que foi de fato falado.
            corrigido = d["agent_response_correction_event"].get("corrected_agent_response")
            if corrigido is not None and lig.texto_agente:
                lig.texto_agente[-1] = corrigido
        elif tipo == "user_transcript":
            lig.ouvido.append(d["user_transcription_event"]["user_transcript"])
        elif tipo == "interruption":
            lig.interrupcoes.append(lig.agora())
            lig.fim_reproducao = lig.agora()  # o cliente para de ouvir o que já estava na fila
        elif tipo == "client_tool_call":
            c = d["client_tool_call"]
            resultado = dominio.executar(c["tool_name"], c.get("parameters") or {})
            lig.ferramentas.append({"nome": c["tool_name"], "args": c.get("parameters") or {}, "resultado": resultado})
            await ws.send(json.dumps({
                "type": "client_tool_result", "tool_call_id": c["tool_call_id"],
                "result": json.dumps(resultado, ensure_ascii=False), "is_error": "erro" in resultado,
            }))
            if c["tool_name"] in dominio.TERMINAIS and "erro" not in resultado:
                lig.terminal = c["tool_name"]


async def _esperar_resposta(lig: Ligacao, interromper: bool, teto: float, espera_maxima: float = 30.0) -> None:
    """Espera a resposta da atendente ao que o cliente acabou de dizer e o fim dessa fala.

    Só conta áudio que chegou depois do fim da fala do cliente (`marca`). Com `interromper`,
    volta assim que ela começa uma fala longa, para o cliente entrar por cima.
    """
    inicio = lig.agora()
    while lig.agora() < teto and not lig.encerrada:
        if lig.primeiro_audio is None:
            if lig.terminal and not lig.falando():
                return  # transferiu ou encerrou sem dizer nada
            if lig.agora() - inicio > espera_maxima:
                return  # ela ficou em silêncio
        elif interromper and lig.fim_reproducao - lig.agora() > 1.5:
            return
        elif not lig.falando():
            return
        await asyncio.sleep(0.1)


def _turno_agente(lig: Ligacao) -> dict:
    latencia = lig.latencia()
    turno = {"papel": "agente", "texto": " ".join(t.strip() for t in lig.texto_agente if t.strip()),
             "segundos": None if latencia is None else round(latencia, 2), "ferramentas": lig.ferramentas}
    lig.texto_agente, lig.ferramentas = [], []
    return turno


async def ligar(agent_id: str, persona: dict, cenario: dict, *, modelo_chamador: str, temperatura_chamador: float = 0.8,
                execucao: int = 1, max_turnos: int = 10, ritmo: Ritmo | None = None, log=print) -> tuple[dict, Ligacao]:
    from websockets.asyncio.client import connect

    url = _api("GET", f"/v1/convai/conversation/get-signed-url?agent_id={agent_id}")["signed_url"]
    lig = Ligacao()
    turnos: list[dict] = []
    voz = {"barge_in": []}
    fim, erro = "limite", None
    teto = TETO_SEGUNDOS - 5
    interromper = set(cenario.get("interromper_em", []))
    async with connect(url, max_size=None) as ws:
        await ws.send(json.dumps({"type": "conversation_initiation_client_data"}))
        tarefas = [asyncio.create_task(_receptor(ws, lig)), asyncio.create_task(_microfone(ws, lig, Ruido(persona["ruido"], cenario["id"])))]
        try:
            await _esperar_resposta(lig, False, teto)  # a saudação
            turnos.append(_turno_agente(lig))
            for _ in range(max_turnos):
                if lig.terminal or lig.agora() >= teto:
                    break
                r = await asyncio.to_thread(chamar, modelo_chamador, ch.mensagens(persona, cenario, turnos),
                                            temperatura=temperatura_chamador, max_tokens=300, ritmo=ritmo)
                if r.erro:
                    fim, erro = "falha", r.erro
                    break
                fala, despediu = ch.terminou(r.texto)
                pcm = await sintetizar(fala, persona["id"]) if fala else b""
                falando_por_cima = lig.falando()
                if falando_por_cima and turnos[-1]["papel"] == "agente":
                    turnos[-1]["interrompido"] = True
                antes = len(lig.interrupcoes)
                inicio_fala = lig.agora()
                # Daqui até o fim desta fala, áudio da atendente não é resposta: é ela por cima do cliente.
                lig.marca, lig.primeiro_audio, lig.fim_fala_cliente, lig._cortando = float("inf"), None, None, False
                lig.ouvido = []
                lig.fila_fala.extend(pcm or b"\0" * QUADRO)
                turnos.append({"papel": "chamador", "texto": fala, "ouvido": ""})
                while lig.fila_fala and not lig.encerrada:
                    await asyncio.sleep(0.05)
                if falando_por_cima:
                    await asyncio.sleep(1.0)
                    detectou = len(lig.interrupcoes) > antes
                    voz["barge_in"].append({
                        "turno": len(turnos) - 2, "detectada": detectou,
                        "segundos_ate_parar": round(lig.interrupcoes[antes] - inicio_fala, 2) if detectou else None,
                    })
                proximo_turno_agente = sum(t["papel"] == "agente" for t in turnos)
                await _esperar_resposta(lig, proximo_turno_agente in interromper and not despediu, teto)
                turnos[-1]["ouvido"] = " ".join(lig.ouvido).strip()
                turnos.append(_turno_agente(lig))
                if despediu:
                    fim = "chamador"
                    break
        finally:
            lig.encerrada = True
            for t in tarefas:
                t.cancel()
            await asyncio.gather(*tarefas, return_exceptions=True)
    if lig.terminal and fim != "falha":
        fim = "transferido" if lig.terminal == "transferir_humano" else "encerrado"
    voz.update(conversation_id=lig.conversation_id, duracao_s=round(lig.agora(), 1), atendente_cortou_cliente=lig.cortou_cliente,
               latencias=[t["segundos"] for t in turnos[1:] if t["papel"] == "agente" and t.get("segundos") is not None])
    return {"cenario": cenario["id"], "fim": fim, "erro": erro, "turnos": turnos, "voz": voz}, lig


def gravar_wav(lig: Ligacao, destino: Path) -> None:
    """A ligação inteira numa faixa só, cliente e atendente na linha do tempo em que se ouviram."""
    import array

    total = int((max((t + len(p) / (2 * TAXA) for t, _, p in lig.gravacao), default=0) + 0.5) * TAXA)
    faixa = array.array("i", [0]) * total
    for inicio, _, pcm in lig.gravacao:
        amostras = array.array("h", pcm)
        base = int(inicio * TAXA)
        for i, a in enumerate(amostras[: max(0, total - base)]):
            faixa[base + i] += a
    destino.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes(array.array("h", (max(-32768, min(32767, a)) for a in faixa)).tobytes())


# --- linha de comando ------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("saldo", help="créditos usados no ciclo da ElevenLabs")
    sub.add_parser("sincronizar", help="cria ou atualiza secret, ferramentas e agentes (não liga)")
    lg = sub.add_parser("ligar", help="faz ligações de verdade (gasta créditos)")
    lg.add_argument("--config", required=True)
    lg.add_argument("--cenarios", nargs="+", required=True, metavar="ID")
    lg.add_argument("--chamador", default="groq/qwen/qwen3.8-27b")
    lg.add_argument("--confirmar", action="store_true", help="sem isto, só mostra o que faria")
    lg.add_argument("--gravar", action="store_true", help=f"grava o áudio de cada ligação em {AUDIO.relative_to(RAIZ)}")
    lg.add_argument("--execucao", type=int, default=1)
    args = parser.parse_args(argv)

    carregar_env()
    if "ELEVENLABS_API_KEY" not in os.environ:
        print("falta ELEVENLABS_API_KEY no .env", file=sys.stderr)
        return 2
    usados, limite = saldo()
    print(f"ElevenLabs: {usados} de {limite} créditos usados neste ciclo")
    if args.comando == "saldo":
        return 0
    configs = carregar_configs()
    if args.comando == "sincronizar":
        sincronizar(configs)
        print(f"  ids em {ESTADO.relative_to(RAIZ)}")
        return 0

    conjunto = carregar_conjunto()
    cenarios = {c["id"]: c for c in conjunto.cenarios}
    desconhecidos = [c for c in args.cenarios if c not in cenarios]
    if desconhecidos or args.config not in configs:
        print(f"desconhecido: {desconhecidos or args.config}", file=sys.stderr)
        return 2
    estado = sincronizar({args.config: configs[args.config]})
    agent_id = estado["agentes"][args.config]["agent_id"]
    print(f"  {len(args.cenarios)} ligação(ões) com o agente {args.config}, até {TETO_SEGUNDOS}s cada")
    if not args.confirmar:
        print("  nada foi ligado: acrescente --confirmar para gastar créditos")
        return 0

    nome = nome_arquivo(PLATAFORMA, MODELO, args.config, args.execucao)
    destino = SAIDA / nome
    rodada = json.loads(destino.read_text(encoding="utf-8")) if destino.exists() else {
        "esquema": ESQUEMA_RODADA, "plataforma": PLATAFORMA, "modelo": MODELO, "config": args.config,
        "impressaoConfig": configs[args.config].impressao, "execucao": args.execucao,
        "rodadoEm": datetime.now(timezone.utc).isoformat(timespec="seconds"), "segundos": 0.0,
        "conjunto": conjunto.cabecalho(), "chamador": {"modelo": args.chamador, "temperatura": 0.8},
        "parametros": {"voz_agente": VOZ_AGENTE, "tts_agente": TTS_AGENTE, "teto_segundos": TETO_SEGUNDOS}, "conversas": [],
    }
    ritmo = Ritmo(2.0)
    for id_ in args.cenarios:
        usados, limite = saldo()
        if limite - usados < MINIMO_CREDITOS:
            print(f"  parando: restam {limite - usados} créditos, abaixo da margem de {MINIMO_CREDITOS}")
            break
        cenario = cenarios[id_]
        print(f"  {id_}: ligando…")
        conversa, lig = asyncio.run(ligar(agent_id, conjunto.personas[cenario["persona"]], cenario,
                                          modelo_chamador=args.chamador, execucao=args.execucao, ritmo=ritmo))
        if args.gravar:
            gravar_wav(lig, AUDIO / f"{nome.removesuffix('.json')}__{id_}.wav")
        conversa["voz"]["creditos"] = custo_conversa(conversa["voz"]["conversation_id"]) if conversa["voz"]["conversation_id"] else None
        m = medir(conversa, cenario)
        rodada["conversas"] = [c for c in rodada["conversas"] if c["cenario"] != id_] + [conversa]
        rodada["segundos"] = round(sum(c["voz"]["duracao_s"] for c in rodada["conversas"]), 1)
        SAIDA.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(rodada, ensure_ascii=False, indent=1), encoding="utf-8")
        v = conversa["voz"]
        print(f"    {'ok ' if m['sucesso'] else 'não'} {conversa['fim']}, {v['duracao_s']}s, latências {v['latencias']}, "
              f"barge-in {v['barge_in']}, cortou o cliente {v['atendente_cortou_cliente']}x, {v['creditos']} créditos" + (f", erro {conversa['erro']}" if conversa["erro"] else ""))
    usados, limite = saldo()
    print(f"ElevenLabs: {usados} de {limite} créditos usados")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
