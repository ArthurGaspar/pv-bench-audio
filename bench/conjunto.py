"""Carrega e valida o conjunto (desafios, personas, cenários) e as configurações do agente.

A impressão do conjunto é o sha256 de tudo que muda a conversa: cenários
(menos `esperado` e `pega`), personas, o prompt do chamador, a base fictícia e
as ferramentas. `esperado` e `pega` ficam de fora de propósito, como no Recado:
corrigir um gabarito não invalida as conversas, porque as métricas sempre são
recalculadas a partir da transcrição. Mudar uma persona ou um roteiro, sim.

Cada configuração do agente tem impressão própria (prompt e saudação), gravada
na rodada. Mexer no prompt localizado invalida só as rodadas localizadas.
"""

import hashlib
import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

from . import dominio
from .chamador import MODELO_PROMPT

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO = RAIZ / "data" / "conjunto.json"
AGENTES = RAIZ / "data" / "agentes"
ESQUEMA_CONJUNTO = 1
CAMPOS_CONVERSA = ("id", "desafio", "persona", "objetivo", "roteiro", "dados", "interromper_em")
FORMALIDADES = ("formal", "neutra", "informal")
FILAS = ("sac", "farmaceutico", "geral")


def _hash(dados) -> str:
    texto = json.dumps(dados, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(texto.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Config:
    id: str
    titulo: str
    descricao: str
    saudacao: str
    prompt: str
    original: str | None = None

    @property
    def impressao(self) -> str:
        return _hash([self.prompt, self.saudacao])


@dataclass
class Conjunto:
    dados: dict

    @property
    def nome(self) -> str:
        return self.dados["nome"]

    @property
    def versao(self) -> str:
        return self.dados["versao"]

    @property
    def desafios(self) -> list[dict]:
        return self.dados["desafios"]

    @property
    def personas(self) -> dict[str, dict]:
        return {p["id"]: p for p in self.dados["personas"]}

    @property
    def cenarios(self) -> list[dict]:
        return self.dados["cenarios"]

    @cached_property
    def impressao(self) -> str:
        cenarios = sorted(({k: c.get(k) for k in CAMPOS_CONVERSA} for c in self.cenarios), key=lambda c: c["id"])
        personas = sorted(self.dados["personas"], key=lambda p: p["id"])
        return _hash([cenarios, personas, MODELO_PROMPT, dominio.carregar(), dominio.FERRAMENTAS])

    def cabecalho(self) -> dict:
        return {"nome": self.nome, "versao": self.versao, "impressao": self.impressao}


def conferir(dados: dict) -> list[str]:
    """Todos os problemas do conjunto de uma vez."""
    erros = []
    if dados.get("esquema") != ESQUEMA_CONJUNTO:
        erros.append(f"esquema {dados.get('esquema')!r} não suportado (esperado {ESQUEMA_CONJUNTO})")
    for campo in ("nome", "versao"):
        if not isinstance(dados.get(campo), str) or not dados[campo].strip():
            erros.append(f"'{campo}' deveria ser um texto não vazio")
    desafios = {d.get("id") for d in dados.get("desafios", [])}
    personas = {}
    for p in dados.get("personas", []):
        onde = f"persona {p.get('id')!r}"
        if p.get("id") in personas:
            erros.append(f"{onde}: id repetido")
        personas[p.get("id")] = p
        for campo in ("nome", "regiao", "sotaque", "velocidade", "descricao"):
            if not isinstance(p.get(campo), str) or not p[campo].strip():
                erros.append(f"{onde}: '{campo}' deveria ser texto")
        if p.get("formalidade") not in FORMALIDADES:
            erros.append(f"{onde}: formalidade deveria ser uma de {', '.join(FORMALIDADES)}")
        if not isinstance(p.get("ruido"), (int, float)) or not 0 <= p["ruido"] <= 1:
            erros.append(f"{onde}: ruido deveria estar entre 0 e 1")
        for campo in ("interrompe", "quer_humano"):
            if not isinstance(p.get(campo), bool):
                erros.append(f"{onde}: '{campo}' deveria ser booleano")
    vistos = set()
    for c in dados.get("cenarios", []):
        onde = f"cenário {c.get('id')!r}"
        if c.get("id") in vistos:
            erros.append(f"{onde}: id repetido")
        vistos.add(c.get("id"))
        if c.get("desafio") not in desafios:
            erros.append(f"{onde}: desafio desconhecido {c.get('desafio')!r}")
        if c.get("persona") not in personas:
            erros.append(f"{onde}: persona desconhecida {c.get('persona')!r}")
        for campo in ("objetivo", "roteiro", "pega"):
            if not isinstance(c.get(campo), str) or not c[campo].strip():
                erros.append(f"{onde}: '{campo}' deveria ser texto")
        if not isinstance(c.get("dados", {}), dict):
            erros.append(f"{onde}: 'dados' deveria ser um objeto")
        interromper = c.get("interromper_em", [])
        if not isinstance(interromper, list) or not all(isinstance(n, int) and n >= 1 for n in interromper):
            erros.append(f"{onde}: 'interromper_em' deveria ser uma lista de turnos do agente a partir de 1")
        erros += [f"{onde}: {e}" for e in _conferir_esperado(c.get("esperado"))]
    for d in desafios:
        if not any(c.get("desafio") == d for c in dados.get("cenarios", [])):
            erros.append(f"desafio {d!r} sem cenário")
    return erros


def _conferir_esperado(esperado) -> list[str]:
    if not isinstance(esperado, dict):
        return ["'esperado' deveria ser um objeto"]
    erros = []
    for chave in ("ferramentas", "proibidas"):
        for n, f in enumerate(esperado.get(chave, [])):
            if not isinstance(f, dict) or f.get("nome") not in dominio.NOMES:
                erros.append(f"esperado.{chave}[{n}]: ferramenta desconhecida {f.get('nome') if isinstance(f, dict) else f!r}")
            elif not isinstance(f.get("args", {}), dict):
                erros.append(f"esperado.{chave}[{n}]: 'args' deveria ser um objeto")
            elif f["nome"] in ("consultar_cliente", "registrar_solicitacao_titular") and "cpf" in f.get("args", {}) and not dominio.cpf_valido(f["args"]["cpf"]):
                erros.append(f"esperado.{chave}[{n}]: CPF {f['args']['cpf']} inválido")
    for chave in ("fatos", "nao_dizer"):
        grupos = esperado.get(chave, [])
        if not isinstance(grupos, list) or not all(isinstance(g, list) and g and all(isinstance(s, str) and s.strip() for s in g) for g in grupos):
            erros.append(f"esperado.{chave} deveria ser uma lista de listas de alternativas")
    if esperado.get("transferir") not in (True, False, None):
        erros.append("esperado.transferir deveria ser true, false ou null")
    if "fila" in esperado and esperado["fila"] not in FILAS:
        erros.append(f"esperado.fila deveria ser uma de {', '.join(FILAS)}")
    if "dispensa_cpf" in esperado and not isinstance(esperado["dispensa_cpf"], bool):
        erros.append("esperado.dispensa_cpf deveria ser true ou false")
    desconhecidos = set(esperado) - {"ferramentas", "proibidas", "fatos", "nao_dizer", "transferir", "fila", "dispensa_cpf"}
    if desconhecidos:
        erros.append(f"campos desconhecidos em esperado: {', '.join(sorted(desconhecidos))}")
    return erros


def carregar_conjunto(caminho: Path | None = None) -> Conjunto:
    dados = json.loads((caminho or ARQUIVO).read_text(encoding="utf-8"))
    erros = conferir(dados)
    if erros:
        raise ValueError("conjunto inválido:\n  " + "\n  ".join(erros))
    return Conjunto(dados)


def carregar_configs(pasta: Path | None = None) -> dict[str, Config]:
    pasta = pasta or AGENTES
    dados = json.loads((pasta / "agentes.json").read_text(encoding="utf-8"))
    configs = {}
    for c in dados["configuracoes"]:
        original = (pasta / c["original"]).read_text(encoding="utf-8") if c.get("original") else None
        configs[c["id"]] = Config(
            id=c["id"], titulo=c["titulo"], descricao=c["descricao"], saudacao=c["saudacao"],
            prompt=(pasta / c["prompt"]).read_text(encoding="utf-8"), original=original,
        )
    return configs
