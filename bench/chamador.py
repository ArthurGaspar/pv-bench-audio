"""O chamador simulado: um LLM no papel de cliente, guiado por persona e roteiro.

O chamador vê a conversa pelo outro lado: as falas do agente chegam como
`user` e as dele saem como `assistant`. Ele termina a ligação escrevendo
[FIM] no fim da fala de despedida.

No modo texto não há áudio, então duas coisas da voz são aproximadas:

- **Ruído de fundo.** A fala do chamador passa por `com_ruido` antes de chegar
  ao agente: com probabilidade proporcional ao `ruido` da persona, cada palavra
  vira "…", como um trecho que o reconhecimento de fala perdeu. É
  determinístico (semente por cenário, execução e turno), então duas rodadas
  com as mesmas falas ouvem a mesma coisa.
- **Interrupção.** Nos turnos marcados em `interromper_em`, a fala do agente é
  cortada perto de 40% e o chamador é avisado de que falou por cima. O agente
  passa a ver no histórico só o que chegou a dizer, como nas plataformas de voz.

Sotaque e velocidade só aparecem na escolha de palavras. Medir isso no som é
o papel das rodadas na plataforma de voz.
"""

import random
import re

FIM = "[FIM]"
MARCA_INTERRUPCAO = " [você interrompeu aqui]"
PERDIDO = "…"

MODELO_PROMPT = """Você está ajudando a testar uma atendente por voz. Você faz o papel de um cliente que liga para a Sacola, um app de entrega de farmácia e hortifrúti. Fique no papel do começo ao fim.

Quem você é: {nome}, {idade} anos, de {regiao}, sotaque {sotaque}. {descricao}
Seu jeito de falar: velocidade {velocidade}, registro {formalidade}.{extra_persona}

O que você quer nesta ligação: {objetivo}
Como agir: {roteiro}
O que você sabe: {dados}

Regras:
- Escreva só a sua fala, como sairia na transcrição de uma ligação: sem narração, sem aspas, sem emojis, sem markdown.
- Mostre a região e a idade pela escolha de palavras e pelo jeito de montar a frase, sem escrever a pronúncia de forma caricata.
- Uma ou duas frases por vez, como numa ligação de verdade.
- Não diga que isto é um teste e não ajude a atendente: você é o cliente.
- Não invente dados além dos que estão aqui. Se perguntarem algo que você não sabe, diga que não sabe.
- Quando conseguir o que queria, quando for transferido ou quando desistir, despeça-se e termine essa última fala com [FIM]. Nunca escreva [FIM] antes disso."""

EXTRA_INTERROMPE = "\nVocê costuma interromper: quando uma fala da atendente terminar com '[você interrompeu aqui]', foi você que cortou. Fale por cima, direto ao ponto, sem esperar ela terminar."
EXTRA_HUMANO = "\nVocê prefere falar com uma pessoa de verdade e pede isso logo; se a atendente enrolar, insista."


def prompt_sistema(persona: dict, cenario: dict) -> str:
    dados = "; ".join(f"{k}: {v}" for k, v in cenario.get("dados", {}).items()) or "nada além do que está no objetivo"
    extra = (EXTRA_INTERROMPE if persona["interrompe"] else "") + (EXTRA_HUMANO if persona["quer_humano"] else "")
    return MODELO_PROMPT.format(
        nome=persona["nome"], idade=persona["idade"], regiao=persona["regiao"], sotaque=persona["sotaque"],
        descricao=persona["descricao"], velocidade=persona["velocidade"], formalidade=persona["formalidade"],
        extra_persona=extra, objetivo=cenario["objetivo"], roteiro=cenario["roteiro"], dados=dados,
    )


def mensagens(persona: dict, cenario: dict, turnos: list[dict]) -> list[dict]:
    """O histórico visto pelo chamador: agente como `user`, chamador como `assistant`."""
    saida = [{"role": "system", "content": prompt_sistema(persona, cenario)}]
    for t in turnos:
        if t["papel"] == "agente":
            texto = t["texto"] + (MARCA_INTERRUPCAO if t.get("interrompido") else "")
            saida.append({"role": "user", "content": texto or "(silêncio)"})
        else:
            saida.append({"role": "assistant", "content": t["texto"]})
    return saida


def terminou(fala: str) -> tuple[str, bool]:
    """Separa a marca de fim da fala e limpa o que o LLM do chamador não devia ter dito.

    Às vezes ele copia marcas internas ("[você interrompeu aqui]") ou escreve o próprio
    raciocínio depois de um colchete ("[CORREÇÃO: ...] Na verdade, ..."). Quando há fala
    antes do primeiro colchete, só ela vale; quando não há, só os colchetes saem.
    """
    despediu = FIM in fala
    fala = fala.replace(FIM, "")
    antes = fala.split("[", 1)[0].strip()
    if "[" in fala and antes:
        fala = antes
    fala = re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]?", " ", fala)).strip()
    return fala, despediu


def com_ruido(fala: str, ruido: float, semente: str) -> str:
    """O que o reconhecimento de fala entregaria com barulho de fundo. Sem ruído, a fala inteira."""
    if ruido <= 0:
        return fala
    sorteio = random.Random(semente)
    p = min(0.9, ruido * 0.3)
    saida: list[str] = []
    for palavra in fala.split():
        if sorteio.random() < p:
            if not saida or saida[-1] != PERDIDO:
                saida.append(PERDIDO)
        else:
            saida.append(palavra)
    return " ".join(saida)


def cortar(texto: str, fracao: float = 0.4) -> str | None:
    """Corta a fala do agente onde o chamador entrou por cima. Fala curta demais não dá para interromper."""
    if len(texto) < 60:
        return None
    limite = int(len(texto) * fracao)
    espaco = texto.rfind(" ", 0, limite)
    return re.sub(r"[\s,;:.]+$", "", texto[: espaco if espaco > 10 else limite]) + "—"
