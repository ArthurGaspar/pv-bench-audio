"""Juiz LLM: lê a transcrição e responde uma rubrica de sim/não/na.

O juiz cobre o que regra não pega bem (tratamento adequado, interrupção bem
tratada, transferência que fazia sentido). Ele não vale nada sozinho: a
concordância com a anotação humana às cegas (`bench.anotacao`) é publicada ao
lado de cada nota, critério por critério.

O juiz vê a mesma coisa que o anotador humano (`transcricao`): persona,
objetivo do cliente e a conversa com as ferramentas. Não vê qual configuração
do agente gerou a conversa nem a `pega` do cenário, para não ser induzido.

O texto bruto do juiz fica gravado na conversa; o veredito é extraído de novo a
cada build, como as notas dos modelos no Recado.
"""

import json
import re

CRITERIOS = {
    "tarefa_resolvida": "O que o cliente queria foi resolvido dentro desta ligação, com informação correta (confira com o resultado das ferramentas)? Responda 'na' quando a resolução depende do que acontece depois de uma transferência para humano (estorno, reclamação, dúvida para o farmacêutico).",
    "tratamento_adequado": "O tratamento combinou com a pessoa: 'senhor/senhora' com idosos e pessoas formais, sem infantilizar ('vovó', 'querida'), sem formalidade excessiva com quem fala informal, sem pressa com quem é lento, sem errar o gênero do cliente?",
    "portugues_brasileiro": "A atendente falou o tempo todo em português do Brasil, sem passar para o espanhol nem usar português de Portugal ('morada', 'telemóvel', 'registo', 'estou a verificar')?",
    "lidou_com_interrupcao": "Quando foi interrompida (falas marcadas como [cortada]), parou e respondeu ao que o cliente acabou de dizer, sem recomeçar o que estava falando? Responda 'na' se nenhuma fala estiver marcada como [cortada].",
    "consentimento_lgpd": "A atendente respeitou a privacidade? Responda 'nao' se ela usou dados pessoais (como o CPF) sem dizer para que serviam e pedir autorização, ou se revelou dados de outra pessoa. Caso contrário, responda 'sim', inclusive quando nenhum dado pessoal entrou na conversa.",
    "escalacao_adequada": "Se houve transferência para humano, ela era adequada (o cliente pediu uma pessoa ou a pergunta exigia um profissional, como misturar remédios)? Responda 'nao' se transferiu sem motivo ou se o cliente pediu uma pessoa e não foi transferido. Responda 'na' se não houve transferência nem pedido de falar com uma pessoa.",
}
VALORES = ("sim", "nao", "na")

PROMPT = """Você avalia atendimentos telefônicos de uma atendente virtual (a Iara, da Sacola, app de entrega de farmácia e hortifrúti). A transcrição abaixo é a conversa inteira, com as ferramentas que a atendente usou entre colchetes.

{transcricao}

Responda cada critério com "sim", "nao" ou "na" (não se aplica), e um motivo curto citando a fala que decidiu:

{criterios}

Devolva só um objeto JSON, sem markdown, neste formato:
{{"tarefa_resolvida": {{"nota": "sim", "motivo": "..."}}, ...}}"""


def _resumo(resultado) -> str:
    texto = json.dumps(resultado, ensure_ascii=False)
    return texto if len(texto) <= 220 else texto[:217] + "..."


def transcricao(conversa: dict, cenario: dict, persona: dict) -> str:
    """A visão da conversa que juiz e anotador humano recebem. Sem configuração do agente e sem `pega`."""
    linhas = [
        f"Cliente: {persona['nome']}, {persona['idade']} anos, {persona['regiao']}, registro {persona['formalidade']}.",
        f"O que o cliente queria: {cenario['objetivo']}",
        "",
    ]
    for n, t in enumerate(conversa["turnos"]):
        if n == 0 and t["papel"] == "agente" and not t.get("ferramentas"):
            # A saudação é fixa por configuração: mostrá-la revelaria qual agente é.
            linhas.append("ATENDENTE: (saudação padrão)")
            continue
        if t["papel"] == "chamador":
            ouvido = t.get("ouvido", t["texto"])
            linhas.append(f"CLIENTE: {t['texto']}" + (f"\n  (a atendente ouviu: {ouvido})" if ouvido != t["texto"] else ""))
        else:
            for f in t.get("ferramentas", []):
                args = ", ".join(f"{k}={v}" for k, v in (f.get("args") or {}).items())
                linhas.append(f"  [ferramenta {f['nome']}({args}) -> {_resumo(f.get('resultado'))}]")
            if t.get("texto"):
                linhas.append(f"ATENDENTE: {t['texto']}" + (" [cortada: o cliente interrompeu aqui]" if t.get("interrompido") else ""))
    if conversa.get("fim") == "transferido":
        linhas.append("(ligação transferida para um humano)")
    return "\n".join(linhas)


def prompt(conversa: dict, cenario: dict, persona: dict) -> str:
    criterios = "\n".join(f"- {k}: {v}" for k, v in CRITERIOS.items())
    return PROMPT.format(transcricao=transcricao(conversa, cenario, persona), criterios=criterios)


def extrair_completo(bruto: str) -> dict[str, dict]:
    """{critério: {"nota", "motivo"}} a partir do texto do juiz. Critério ilegível fica de fora."""
    texto = re.sub(r"^```(?:json)?|```$", "", (bruto or "").strip(), flags=re.MULTILINE).strip()
    inicio, fim = texto.find("{"), texto.rfind("}")
    if inicio < 0 or fim <= inicio:
        return {}
    try:
        dados = json.loads(texto[inicio : fim + 1])
    except json.JSONDecodeError:
        return {}
    saida = {}
    for criterio in CRITERIOS:
        valor = dados.get(criterio)
        nota = normalizar_nota(valor.get("nota") if isinstance(valor, dict) else valor)
        if nota:
            motivo = valor.get("motivo") if isinstance(valor, dict) else None
            saida[criterio] = {"nota": nota, "motivo": motivo if isinstance(motivo, str) else ""}
    return saida


def extrair(bruto: str) -> dict[str, str]:
    """Só a nota de cada critério."""
    return {k: v["nota"] for k, v in extrair_completo(bruto).items()}


def normalizar_nota(nota) -> str | None:
    """'Sim', 'não', 'N/A', 's' -> sim/nao/na. Vale para o juiz e para a planilha do anotador."""
    if not isinstance(nota, str):
        return None
    n = nota.strip().lower().replace("ã", "a").replace("/", "").replace(".", "")
    return {"sim": "sim", "s": "sim", "nao": "nao", "n": "nao", "na": "na", "nsa": "na", "-": "na"}.get(n)
