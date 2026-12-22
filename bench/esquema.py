"""Esquema versionado dos arquivos de rodada (`data/resultados/*.json`).

Rodada, esquema 1:

    {"esquema": 1,
     "plataforma": "local" | "vapi" | ...,       # onde o agente rodou
     "modelo": "groq/openai/gpt-oss-120b",       # LLM do agente
     "config": "localizado",                     # id em data/agentes/agentes.json
     "impressaoConfig": "sha256:...",            # prompt + saudação usados
     "execucao": 1,
     "rodadoEm": "ISO 8601", "segundos": 812.4,
     "conjunto": {"nome", "versao", "impressao"},
     "chamador": {"modelo": "...", "temperatura": 0.8},
     "parametros": {...},                        # temperatura do agente, max_turnos, extra
     "conversas": [<conversa, ver bench.conversa>],
     "juiz": {"modelo": "...", "veredictos": {"cpf-01": {"bruto": "...", "segundos": 1.2, "erro": null}}}}  # opcional

Uma rodada é uma combinação de plataforma, modelo, configuração e execução.
Rodadas com conjunto ou prompt diferentes dos atuais são recusadas no build:
a conversa teria sido outra.
"""

import re
from datetime import datetime

ESQUEMA_RODADA = 1
FINS = ("chamador", "transferido", "encerrado", "limite", "falha")


def nome_arquivo(plataforma: str, modelo: str, config: str, execucao: int = 1) -> str:
    """local, groq/openai/gpt-oss-120b, localizado -> local__groq__openai__gpt-oss-120b__localizado.json"""
    def limpo(s: str) -> str:
        s = re.sub(r"[^A-Za-z0-9._-]", "_", s.replace("/", "__"))
        return re.sub(r"\.{2,}", "_", s).lstrip(".") or "x"
    return "__".join(map(limpo, (plataforma, modelo, config))) + ("" if execucao == 1 else f"__e{execucao}") + ".json"


def falha(conversa: dict) -> bool:
    return conversa.get("fim") == "falha"


def conferir_estrutura(r) -> list[str]:
    if not isinstance(r, dict):
        return ["rodada deveria ser um objeto"]
    erros = []
    if r.get("esquema") != ESQUEMA_RODADA:
        erros.append(f"esquema {r.get('esquema')!r} não suportado (esperado {ESQUEMA_RODADA})")
    for campo in ("plataforma", "modelo", "config", "impressaoConfig"):
        if not isinstance(r.get(campo), str) or not r[campo].strip():
            erros.append(f"'{campo}' deveria ser um texto não vazio")
    execucao = r.get("execucao")
    if not isinstance(execucao, int) or isinstance(execucao, bool) or execucao < 1:
        erros.append(f"'execucao' deveria ser um inteiro a partir de 1, veio {execucao!r}")
    try:
        datetime.fromisoformat(str(r.get("rodadoEm")))
    except ValueError:
        erros.append(f"'rodadoEm' deveria ser uma data ISO 8601, veio {r.get('rodadoEm')!r}")
    conjunto = r.get("conjunto")
    if not (isinstance(conjunto, dict) and all(isinstance(conjunto.get(c), str) for c in ("nome", "versao", "impressao"))):
        erros.append("'conjunto' deveria ter 'nome', 'versao' e 'impressao' como texto")
    if not isinstance((r.get("chamador") or {}).get("modelo"), str):
        erros.append("'chamador.modelo' deveria ser texto")
    conversas = r.get("conversas")
    if not isinstance(conversas, list) or not conversas:
        erros.append("'conversas' deveria ser uma lista não vazia")
        return erros
    for n, c in enumerate(conversas):
        onde = f"conversas[{n}] ({c.get('cenario', 'sem cenário') if isinstance(c, dict) else '?'})"
        if not isinstance(c, dict) or not isinstance(c.get("cenario"), str):
            erros.append(f"{onde}: deveria ser um objeto com 'cenario'")
            continue
        if c.get("fim") not in FINS:
            erros.append(f"{onde}: 'fim' deveria ser um de {', '.join(FINS)}")
        turnos = c.get("turnos")
        if not isinstance(turnos, list) or not turnos:
            erros.append(f"{onde}: 'turnos' deveria ser uma lista não vazia")
            continue
        for m, t in enumerate(turnos):
            if not isinstance(t, dict) or t.get("papel") not in ("agente", "chamador") or not isinstance(t.get("texto"), str):
                erros.append(f"{onde}: turnos[{m}] deveria ter 'papel' (agente ou chamador) e 'texto'")
            elif t["papel"] == "agente" and not isinstance(t.get("ferramentas", []), list):
                erros.append(f"{onde}: turnos[{m}].ferramentas deveria ser uma lista")
    juiz = r.get("juiz")
    if juiz is not None and not (isinstance(juiz, dict) and isinstance(juiz.get("modelo"), str) and isinstance(juiz.get("veredictos"), dict)):
        erros.append("'juiz' deveria ter 'modelo' e 'veredictos'")
    return erros


def conferir_rodada(r: dict, conjunto, configs: dict) -> tuple[list[dict], set[str]]:
    """Confere a rodada contra o conjunto e a configuração atuais.

    Devolve as conversas válidas (sem falha do provedor) e os cenários que
    faltam. Levanta ValueError com todos os problemas encontrados.
    """
    nome = f"{r['plataforma']}/{r['modelo']}/{r['config']}"
    erros = []
    if r["conjunto"]["nome"] != conjunto.nome:
        erros.append(f"rodada do conjunto {r['conjunto']['nome']!r}, não de {conjunto.nome!r}")
    elif r["conjunto"]["impressao"] != conjunto.impressao:
        erros.append(
            f"conjunto diferente do atual (rodada na versão {r['conjunto']['versao']}, conjunto na {conjunto.versao}); rode de novo"
        )
    config = configs.get(r["config"])
    if config is None:
        erros.append(f"configuração desconhecida {r['config']!r}")
    elif config.impressao != r["impressaoConfig"]:
        erros.append(f"o prompt da configuração {r['config']} mudou desde a rodada; rode de novo")
    ids = {c["id"] for c in conjunto.cenarios}
    vistos: set[str] = set()
    validas = []
    for c in r["conversas"]:
        if c["cenario"] in vistos:
            erros.append(f"cenário repetido {c['cenario']}")
            continue
        vistos.add(c["cenario"])
        if c["cenario"] not in ids:
            erros.append(f"cenário desconhecido {c['cenario']}")
        elif not falha(c):
            validas.append(c)
    if erros:
        raise ValueError(f"{nome}: " + f"\n  {nome}: ".join(erros))
    return validas, ids - {c["cenario"] for c in validas}
