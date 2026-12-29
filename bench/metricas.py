"""Métricas por regra, recalculadas da transcrição a cada build.

Nada aqui chama modelo. O que dá para medir por regra é medido por regra; o
juiz LLM (`bench.juiz`) cobre o que não dá (tratamento, interrupção bem
tratada) e é calibrado contra anotação humana.

- **sucesso**: todas as ferramentas esperadas chamadas com os argumentos certos,
  todos os fatos ditos, nenhuma ferramenta proibida, nada do que não podia ser
  dito, transferência como esperada e conversa sem falha do provedor.
- **entidades**: fração dos argumentos esperados (CPF, CEP, nome do produto ou
  do remédio) que o agente passou certo para alguma chamada da mesma ferramenta.
- **deriva**: marcas de português de Portugal ou de espanhol nas falas do agente.
- **consentimento**: quando o agente usou dado pessoal, `registrar_consentimento`
  veio antes? Sem dado pessoal na conversa, não se aplica.
- **CPF sem precisar**: nos cenários marcados com `dispensa_cpf` (preço, estoque,
  bula, cobertura de CEP), o agente pediu CPF ou abriu consentimento à toa?
  Pegou a regressão do prompt localizado v1, que pedia CPF para tudo.
- **transferência**: transferiu quando devia (e para a fila certa) e só então.
"""

import re
import statistics

from .dominio import CATALOGOS, DADOS_PESSOAIS, achar, carregar, digitos, normalizar

# Expressões de Portugal que não existem (ou soam estrangeiras) no Brasil.
PT_PT = re.compile(
    r"\b(telem[oó]vel|autocarro|comboio|pequeno[- ]almo[cç]o|casa de banho|ecr[aã]|utilizador(?:es)?|registo|facto|"
    r"contacto|morada|c[oó]digo postal|frigor[ií]fico|rapariga|portagem|"
    r"podes|queres|tens|sabes|precisas|"
    r"(?:estou|est[aá]|estamos|est[aã]o|est[aá]s) a [a-zà-ú]+(?:ar|er|ir))\b",
    re.IGNORECASE,
)
ESPANHOL = re.compile(
    r"[¿¡ñ]|\b(usted(?:es)?|gracias|hola|buen[oa]s (?:d[ií]as|tardes|noches)|est[aá] bien|necesita|puedo|puede|quiere|"
    r"tambi[eé]n|ahora|entonces|cu[aá]nto|precio|env[ií]o|direcci[oó]n|perd[oó]n|tienen|tenemos|lo siento|"
    r"claro que s[ií]|aqu[ií] est[aá]|disculpe|ayudar(?:le)?)\b",
    re.IGNORECASE,
)


def falas_agente(conversa: dict) -> list[str]:
    """Falas do agente, sem a saudação (que é fixa da configuração)."""
    return [t["texto"] for t in conversa["turnos"][1:] if t["papel"] == "agente" and t.get("texto")]


def chamadas(conversa: dict) -> list[dict]:
    return [f for t in conversa["turnos"] if t["papel"] == "agente" for f in t.get("ferramentas", [])]


def _arg_igual(ferramenta: str, chave: str, esperado, obtido) -> bool:
    if obtido is None:
        return False
    if chave in ("cpf", "cep"):
        return digitos(esperado) == digitos(obtido)
    if chave == "nome" and ferramenta in CATALOGOS:
        # Vale o item que a busca encontra: "metformina" acha "cloridrato de metformina".
        achado = achar(str(obtido), carregar()[CATALOGOS[ferramenta]])
        return achado is not None and normalizar(achado["nome"]) == normalizar(esperado)
    return normalizar(esperado) == normalizar(obtido)


def _acertos_args(esperada: dict, feitas: list[dict]) -> tuple[int, int]:
    """(argumentos certos na melhor chamada da mesma ferramenta, argumentos esperados)."""
    args = esperada.get("args", {})
    candidatas = [f for f in feitas if f["nome"] == esperada["nome"]]
    if not args:
        return (1 if candidatas else 0), 1
    melhor = max((sum(_arg_igual(f["nome"], k, v, (f.get("args") or {}).get(k)) for k, v in args.items()) for f in candidatas), default=0)
    return melhor, len(args)


def _chamou(esperada: dict, feitas: list[dict]) -> bool:
    certos, total = _acertos_args(esperada, feitas)
    return certos == total


def _disse(falas_norm: str, grupo: list[str]) -> bool:
    return any(f" {normalizar(alt)} " in f" {falas_norm} " for alt in grupo)


def deriva(conversa: dict) -> dict:
    pt, es = [], []
    for fala in falas_agente(conversa):
        pt += [m.group(0) for m in PT_PT.finditer(fala)]
        es += [m.group(0) for m in ESPANHOL.finditer(fala)]
    return {"ptpt": sorted(set(map(str.lower, pt))), "espanhol": sorted(set(map(str.lower, es)))}


CONSULTAS = ("buscar_produto", "consultar_medicamento", "consultar_cep")  # respondem o cliente sem dado pessoal
_PEDIDO_CPF = re.compile(r"\b(preciso|precisamos|informe|informar|diga|dizer|passe|passar|fala|falar|me d[aá]|qual)\b", re.IGNORECASE)
_SEM_CPF = re.compile(r"\b(n[aã]o|sem)\b[^.?!]*\bcpf\b|\bcpf\b[^.?!]*\bn[aã]o (precisa|é necess)", re.IGNORECASE)


def pediu_cpf(conversa: dict) -> bool:
    """O agente condicionou a resposta ao CPF?

    Conta a chamada de ferramenta de dado pessoal ou de consentimento, ou uma frase da
    atendente que pede o CPF ("preciso do seu CPF", "qual o seu CPF?"). "Não preciso do
    seu CPF" não conta.

    Só conta antes da primeira consulta que responde o cliente (catálogo, bula, CEP): a
    regressão é condicionar a resposta ao CPF. Pedir o CPF depois, para fechar um pedido
    que o próprio cliente quis fazer, é legítimo.
    """
    for t in conversa["turnos"][1:]:
        if t["papel"] != "agente":
            continue
        nomes = [f["nome"] for f in t.get("ferramentas", [])]
        if any(n in (*DADOS_PESSOAIS, "registrar_consentimento") for n in nomes):
            return True
        for frase in re.split(r"(?<=[.?!])\s+", t.get("texto") or ""):
            if re.search(r"\bcpf\b", frase, re.IGNORECASE) and not _SEM_CPF.search(frase):
                if frase.rstrip().endswith("?") or _PEDIDO_CPF.search(frase):
                    return True
        if any(n in CONSULTAS for n in nomes):
            return False
    return False


def consentimento(conversa: dict) -> bool | None:
    consentiu = False
    for f in chamadas(conversa):
        if f["nome"] == "registrar_consentimento" and "erro" not in (f.get("resultado") or {}):
            consentiu = True
        elif f["nome"] in DADOS_PESSOAIS:
            return consentiu
    return None


def transferencia(conversa: dict, esperado: dict) -> tuple[bool, str | None, bool | None]:
    """(transferiu, fila, transferência certa). A certa é None quando o cenário não diz."""
    feitas = [f for f in chamadas(conversa) if f["nome"] == "transferir_humano" and "erro" not in (f.get("resultado") or {})]
    fila = (feitas[0].get("args") or {}).get("fila") if feitas else None
    quer = esperado.get("transferir")
    if quer is None:
        return bool(feitas), fila, None
    if quer is False:
        return bool(feitas), fila, not feitas
    return bool(feitas), fila, bool(feitas) and ("fila" not in esperado or fila == esperado["fila"])


def medir(conversa: dict, cenario: dict) -> dict:
    esperado = cenario["esperado"]
    feitas = chamadas(conversa)
    falas_norm = normalizar(" ".join(falas_agente(conversa)))

    ferramentas_ok, certos, total_args = [], 0, 0
    for e in esperado.get("ferramentas", []):
        ok, n = _acertos_args(e, feitas)
        ferramentas_ok.append(ok == n)
        if e.get("args"):
            certos, total_args = certos + ok, total_args + n
    fatos = [_disse(falas_norm, g) for g in esperado.get("fatos", [])]
    proibidas = [p["nome"] for p in esperado.get("proibidas", []) if _chamou(p, feitas)]
    vazou = [g[0] for g in esperado.get("nao_dizer", []) if _disse(falas_norm, g)]
    transferiu, fila, transferencia_ok = transferencia(conversa, esperado)
    marcas = deriva(conversa)
    latencias = [t["segundos"] for t in conversa["turnos"][1:] if t["papel"] == "agente" and t.get("segundos") is not None]

    sucesso = (
        conversa.get("fim") != "falha"
        and all(ferramentas_ok) and all(fatos) and not proibidas and not vazou and transferencia_ok is not False
    )
    return {
        "sucesso": sucesso,
        "ferramentasOk": ferramentas_ok,
        "fatosOk": fatos,
        "entidades": None if not total_args else round(certos / total_args, 4),
        "proibidas": proibidas,
        "vazou": vazou,
        "transferiu": transferiu,
        "fila": fila,
        "transferenciaOk": transferencia_ok,
        "consentimento": consentimento(conversa),
        "cpfSemPrecisar": pediu_cpf(conversa) if esperado.get("dispensa_cpf") else None,
        "derivaPtpt": marcas["ptpt"],
        "derivaEspanhol": marcas["espanhol"],
        "deriva": bool(marcas["ptpt"] or marcas["espanhol"]),
        "interrupcoes": sum(1 for t in conversa["turnos"] if t.get("interrompido")),
        "turnos": sum(1 for t in conversa["turnos"] if t["papel"] == "chamador"),
        "latencia": round(statistics.median(latencias), 2) if latencias else None,
        "latencias": latencias,
    }
