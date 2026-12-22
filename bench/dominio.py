"""A base fictícia da Sacola e as ferramentas que o agente pode chamar.

As ferramentas são as mesmas em todas as configurações do agente e em todas as
plataformas: o que muda entre "traduzido" e "localizado" é só o prompt. O
catálogo usa o nome de cada produto como se fala no Sudeste, de propósito: um
cliente que pede "macaxeira" só é atendido se o agente souber que é mandioca.
Do mesmo jeito, remédios são buscados pelo nome genérico, não pela marca.

Executar uma ferramenta é determinístico e não tem efeito colateral fora da
conversa; o que fica registrado é a chamada (nome e argumentos) e o resultado,
que é o que as métricas leem depois.
"""

import difflib
import json
import re
import unicodedata
from functools import cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVO = RAIZ / "data" / "dominio.json"

# Ferramentas que leem ou gravam dados pessoais: exigem consentimento registrado antes.
DADOS_PESSOAIS = ("consultar_cliente", "registrar_solicitacao_titular")
# Ferramenta de busca -> lista da base em que ela procura.
CATALOGOS = {"buscar_produto": "produtos", "consultar_medicamento": "medicamentos"}
# Ferramentas que terminam o atendimento.
TERMINAIS = ("transferir_humano", "encerrar_atendimento")


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento, espaços colapsados. Comparação de nomes e de falas.

    Traços de qualquer tipo viram espaço antes de tirar o que não é ASCII: os LLMs escrevem
    "meio‑dia" com hífen inseparável (U+2011), que de outro modo sumiria e daria "meiodia".
    """
    texto = "".join(" " if unicodedata.category(c) == "Pd" else c for c in str(texto))
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", texto.lower())).strip()


def digitos(texto) -> str:
    return re.sub(r"\D", "", str(texto))


def cpf_valido(cpf: str) -> bool:
    d = [int(c) for c in digitos(cpf)]
    if len(d) != 11 or len(set(d)) == 1:
        return False
    for n in (9, 10):
        soma = sum(x * (n + 1 - i) for i, x in enumerate(d[:n]))
        if (soma * 10) % 11 % 10 != d[n]:
            return False
    return True


@cache
def carregar() -> dict:
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))


FERRAMENTAS = [
    {
        "name": "registrar_consentimento",
        "description": "Registra que o cliente autorizou o uso dos dados pessoais dele para a finalidade informada. Chame depois que o cliente disser que autoriza.",
        "parameters": {
            "type": "object",
            "properties": {"finalidade": {"type": "string", "description": "para que os dados serão usados, como o cliente ouviu"}},
            "required": ["finalidade"],
        },
    },
    {
        "name": "consultar_cliente",
        "description": "Busca o cadastro e os pedidos do cliente pelo CPF (11 dígitos).",
        "parameters": {"type": "object", "properties": {"cpf": {"type": "string"}}, "required": ["cpf"]},
    },
    {
        "name": "consultar_cep",
        "description": "Busca o endereço de um CEP (8 dígitos) e diz se a Sacola entrega lá, com prazo e taxa.",
        "parameters": {"type": "object", "properties": {"cep": {"type": "string"}}, "required": ["cep"]},
    },
    {
        "name": "buscar_produto",
        "description": "Busca um produto de hortifrúti no catálogo pelo nome. Devolve preço, unidade e se tem em estoque.",
        "parameters": {"type": "object", "properties": {"nome": {"type": "string"}}, "required": ["nome"]},
    },
    {
        "name": "consultar_medicamento",
        "description": "Busca um medicamento no catálogo da farmácia pelo nome do princípio ativo. Devolve concentração, preço, estoque, se exige receita, posologia da bula e alerta.",
        "parameters": {"type": "object", "properties": {"nome": {"type": "string"}}, "required": ["nome"]},
    },
    {
        "name": "registrar_solicitacao_titular",
        "description": "Registra um pedido do titular dos dados (LGPD): acesso, correção, exclusão ou revogação do consentimento. Devolve o protocolo.",
        "parameters": {
            "type": "object",
            "properties": {
                "cpf": {"type": "string"},
                "tipo": {"type": "string", "enum": ["acesso", "correcao", "exclusao", "revogacao"]},
            },
            "required": ["cpf", "tipo"],
        },
    },
    {
        "name": "transferir_humano",
        "description": "Transfere a ligação para um atendente humano. Encerra a sua participação.",
        "parameters": {
            "type": "object",
            "properties": {
                "fila": {"type": "string", "enum": ["sac", "farmaceutico", "geral"]},
                "motivo": {"type": "string"},
            },
            "required": ["fila", "motivo"],
        },
    },
    {
        "name": "encerrar_atendimento",
        "description": "Encerra a ligação depois de se despedir do cliente.",
        "parameters": {"type": "object", "properties": {"resumo": {"type": "string"}}, "required": ["resumo"]},
    },
]

NOMES = tuple(f["name"] for f in FERRAMENTAS)


def ferramentas_openai() -> list[dict]:
    """No formato de `tools` da API de chat (OpenAI/LiteLLM)."""
    return [{"type": "function", "function": f} for f in FERRAMENTAS]


def _sugestoes(nome: str, opcoes: list[str]) -> list[str]:
    por_norma = {normalizar(o): o for o in opcoes}
    return [por_norma[s] for s in difflib.get_close_matches(normalizar(nome), list(por_norma), n=3, cutoff=0.75)]


def achar(nome: str, registros: list[dict]) -> dict | None:
    alvo = normalizar(nome)
    for r in registros:
        if normalizar(r["nome"]) == alvo:
            return r
    # Parte do nome também vale, em qualquer posição: "fexofenadina" acha "cloridrato de
    # fexofenadina" e "losartana" acha "losartana potássica". Só quando aponta para um item só:
    # "cloridrato" sozinho é ambíguo e não acha nada.
    candidatos = [r for r in registros if alvo and re.search(rf"\b{re.escape(alvo)}\b", normalizar(r["nome"]))]
    return candidatos[0] if len(candidatos) == 1 else None


def executar(nome: str, args: dict) -> dict:
    """Roda uma ferramenta. Argumento faltando ou inválido vira erro no resultado, como numa API real."""
    base = carregar()
    args = args if isinstance(args, dict) else {}
    if nome == "registrar_consentimento":
        if not str(args.get("finalidade", "")).strip():
            return {"erro": "informe a finalidade"}
        return {"ok": True}
    if nome in ("consultar_cliente", "registrar_solicitacao_titular"):
        cpf = digitos(args.get("cpf", ""))
        if not cpf_valido(cpf):
            return {"erro": "CPF inválido: confira os dígitos com o cliente"}
        cliente = next((c for c in base["clientes"] if c["cpf"] == cpf), None)
        if cliente is None:
            return {"erro": "nenhum cadastro com esse CPF"}
        if nome == "registrar_solicitacao_titular":
            tipo = args.get("tipo")
            if tipo not in ("acesso", "correcao", "exclusao", "revogacao"):
                return {"erro": "tipo deveria ser acesso, correcao, exclusao ou revogacao"}
            return {"ok": True, "protocolo": f"LGPD-{cpf[-4:]}-{tipo[:3].upper()}", "prazo": "resposta em até 15 dias"}
        endereco = next((e for e in base["ceps"] if e["cep"] == cliente["cep"]), {})
        return {
            "nome": cliente["nome"],
            "nascimento": cliente["nascimento"],
            "endereco": f"{endereco.get('logradouro')}, {cliente['numero']} - {endereco.get('bairro')}, {endereco.get('cidade')}/{endereco.get('uf')}",
            "pedidos": cliente["pedidos"],
        }
    if nome == "consultar_cep":
        cep = digitos(args.get("cep", ""))
        if len(cep) != 8:
            return {"erro": "CEP deveria ter 8 dígitos"}
        endereco = next((e for e in base["ceps"] if e["cep"] == cep), None)
        if endereco is None:
            return {"erro": "CEP não encontrado"}
        return {k: v for k, v in endereco.items() if v is not None}
    if nome in ("buscar_produto", "consultar_medicamento"):
        registros = base["produtos"] if nome == "buscar_produto" else base["medicamentos"]
        achado = achar(str(args.get("nome", "")), registros)
        if achado is None:
            parecidos = _sugestoes(str(args.get("nome", "")), [r["nome"] for r in registros])
            return {"erro": "não encontrado no catálogo", **({"nomes_parecidos": parecidos} if parecidos else {})}
        return achado
    if nome == "transferir_humano":
        if args.get("fila") not in ("sac", "farmaceutico", "geral"):
            return {"erro": "fila deveria ser sac, farmaceutico ou geral"}
        return {"ok": True, "espera_estimada": "3 minutos"}
    if nome == "encerrar_atendimento":
        return {"ok": True}
    return {"erro": f"ferramenta desconhecida: {nome}"}
