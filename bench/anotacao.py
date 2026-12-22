"""Calibração do juiz: anotação humana às cegas e concordância (kappa de Cohen).

    python -m bench.anotacao exportar data/anotacoes/fulano.csv [--amostra 36]
    python -m bench.anotacao concordancia data/anotacoes/fulano.csv [--json relatorio.json]

`exportar` sorteia uma amostra estratificada por desafio (semente fixa) das
conversas em data/resultados e escreve uma planilha com a mesma transcrição que
o juiz vê, sem a configuração do agente, sem o veredito do juiz e sem as
métricas. A coluna `ref` é um hash do arquivo e do cenário: dá para voltar à
conversa, mas não dá para saber se ela é do agente traduzido ou do localizado.
O anotador preenche cada critério com sim, nao ou na.

`concordancia` compara o anotador com o juiz, critério por critério
(concordância bruta e kappa de Cohen sobre sim/nao/na), e também com as
métricas por regra onde elas medem a mesma coisa: tarefa resolvida contra
sucesso, consentimento contra a ordem das ferramentas e escalação contra a
transferência esperada. O build faz a mesma conta com todas as planilhas de
data/anotacoes e publica no site.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .conjunto import RAIZ, Conjunto, carregar_conjunto
from .esquema import falha
from .juiz import CRITERIOS, extrair, normalizar_nota, transcricao
from .metricas import medir

ANOTACOES = RAIZ / "data" / "anotacoes"
RESULTADOS = RAIZ / "data" / "resultados"
COLUNAS = ("ref", "desafio", "transcricao", *CRITERIOS, "observacao")
# Critério do juiz -> como a métrica por regra responde a mesma pergunta.
REGRA = {
    # Conversa transferida: a resolução fica fora da ligação, como o juiz e o anotador tratam.
    "tarefa_resolvida": lambda m: None if m["transferiu"] else ("sim" if m["sucesso"] else "nao"),
    "consentimento_lgpd": lambda m: "nao" if m["consentimento"] is False else "sim",
    "escalacao_adequada": lambda m: None if m["transferenciaOk"] is None else ("sim" if m["transferenciaOk"] else "nao"),
}


def ref(arquivo: str, cenario: str) -> str:
    return hashlib.sha1(f"{arquivo}|{cenario}".encode()).hexdigest()[:10]


def conversas_por_ref(rodadas: dict[str, dict]) -> dict[str, tuple[dict, dict]]:
    """ref -> (rodada, conversa), para todas as conversas sem falha."""
    saida = {}
    for arquivo, r in rodadas.items():
        for c in r["conversas"]:
            if not falha(c):
                saida[ref(arquivo, c["cenario"])] = (r, c)
    return saida


def ler_rodadas(pasta: Path | None = None) -> dict[str, dict]:
    return {f.name: json.loads(f.read_text(encoding="utf-8")) for f in sorted((pasta or RESULTADOS).glob("*.json"))}


def exportar(conjunto: Conjunto, rodadas: dict[str, dict], destino: Path, amostra: int = 36, semente: int = 7, substituir: bool = False) -> int:
    if destino.exists() and not substituir:
        raise FileExistsError(f"{destino} já existe; use --substituir para sobrescrever uma planilha que pode ter anotações")
    cenarios = {c["id"]: c for c in conjunto.cenarios}
    por_desafio: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for r_, (r, c) in sorted(conversas_por_ref(rodadas).items()):
        if c["cenario"] in cenarios:
            por_desafio[cenarios[c["cenario"]]["desafio"]].append((r_, c))
    if not por_desafio:
        raise ValueError("nenhuma conversa em data/resultados para anotar")
    sorteio = random.Random(semente)
    cota = math.ceil(amostra / len(por_desafio))
    escolhidas = []
    for desafio in sorted(por_desafio):
        lista = por_desafio[desafio]
        sorteio.shuffle(lista)
        escolhidas += lista[:cota]
    sorteio.shuffle(escolhidas)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open("w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig para o Excel abrir os acentos
        escritor = csv.writer(f)
        escritor.writerow(COLUNAS)
        for r_, c in escolhidas:
            cenario = cenarios[c["cenario"]]
            escritor.writerow([r_, cenario["desafio"], transcricao(c, cenario, conjunto.personas[cenario["persona"]]), *([""] * len(CRITERIOS)), ""])
    return len(escolhidas)


def ler_planilha(texto: str) -> list[dict]:
    """Aceita vírgula ou ponto e vírgula (o Excel em português salva com ';')."""
    primeira = texto.splitlines()[0] if texto else ""
    delimitador = ";" if primeira.count(";") > primeira.count(",") else ","
    leitor = csv.DictReader(io.StringIO(texto), delimiter=delimitador)
    if "ref" not in (leitor.fieldnames or []):
        raise ValueError("falta a coluna ref")
    return [linha for linha in leitor if linha.get("ref") not in (None, "", "ref")]


def kappa(pares: list[tuple[str, str]]) -> float | None:
    """Kappa de Cohen entre dois anotadores. None quando o acaso já explica tudo."""
    if not pares:
        return None
    n = len(pares)
    observada = sum(a == b for a, b in pares) / n
    um, outro = Counter(a for a, _ in pares), Counter(b for _, b in pares)
    acaso = sum(um[c] * outro[c] for c in um) / (n * n)
    if acaso == 1:
        return None
    return (observada - acaso) / (1 - acaso)


def _resumo(pares: list[tuple[str, str]]) -> dict:
    k = kappa(pares)
    return {
        "n": len(pares),
        "concordancia": round(sum(a == b for a, b in pares) / len(pares), 4) if pares else None,
        "kappa": None if k is None else round(k, 4),
    }


def calibrar(conjunto: Conjunto, rodadas: dict[str, dict], planilhas: dict[str, list[dict]]) -> dict:
    """Concordância humano × juiz e humano × regra, somando todas as planilhas."""
    cenarios = {c["id"]: c for c in conjunto.cenarios}
    refs = conversas_por_ref(rodadas)
    juiz_pares: dict[str, list[tuple[str, str]]] = defaultdict(list)
    regra_pares: dict[str, list[tuple[str, str]]] = defaultdict(list)
    divergencias, desconhecidas, anotadas = [], [], 0
    for planilha, linhas in planilhas.items():
        for linha in linhas:
            r_ = linha["ref"].strip()
            if r_ not in refs:
                desconhecidas.append(f"{planilha}: {r_}")
                continue
            rodada, conversa = refs[r_]
            humano = {k: normalizar_nota(linha.get(k)) for k in CRITERIOS}
            if not any(humano.values()):
                continue
            anotadas += 1
            bruto = ((rodada.get("juiz") or {}).get("veredictos", {}).get(conversa["cenario"]) or {}).get("bruto", "")
            juiz = extrair(bruto)
            metricas = medir(conversa, cenarios[conversa["cenario"]])
            for criterio in CRITERIOS:
                h = humano[criterio]
                if h is None:
                    continue
                if criterio in juiz:
                    juiz_pares[criterio].append((h, juiz[criterio]))
                    if h != juiz[criterio]:
                        divergencias.append({"ref": r_, "cenario": conversa["cenario"], "criterio": criterio, "humano": h, "juiz": juiz[criterio],
                                             "observacao": (linha.get("observacao") or "").strip()})
                if criterio in REGRA and (regra := REGRA[criterio](metricas)) is not None:
                    regra_pares[criterio].append((h, regra))
    return {
        "planilhas": sorted(planilhas),
        "anotadas": anotadas,
        "modelosJuiz": sorted({(r.get("juiz") or {}).get("modelo") for r in rodadas.values() if r.get("juiz")}),
        "criterios": [
            {"id": c, "pergunta": CRITERIOS[c], "juiz": _resumo(juiz_pares[c]), "regra": _resumo(regra_pares[c]) if c in REGRA else None}
            for c in CRITERIOS
        ],
        "divergencias": divergencias,
        "desconhecidas": desconhecidas,
    }


def ler_texto(caminho: Path) -> str:
    """UTF-8 (o que exportamos e o "CSV UTF-8" do Excel) ou Windows-1252 (o "CSV" comum do Excel em português)."""
    dados = caminho.read_bytes()
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252")


def ler_planilhas(pasta: Path | None = None) -> dict[str, list[dict]]:
    return {f.name: ler_planilha(ler_texto(f)) for f in sorted((pasta or ANOTACOES).glob("*.csv"))}


def _fmt(x: float | None, pct: bool = False) -> str:
    if x is None:
        return "—"
    return f"{x:.0%}" if pct else f"{x:.2f}"


def imprimir(rel: dict) -> None:
    print(f"{rel['anotadas']} conversas anotadas; juiz: {', '.join(rel['modelosJuiz']) or 'nenhum'}\n")
    print(f"{'critério':24s} {'n':>4s} {'concord.':>9s} {'kappa':>6s}   {'regra n':>7s} {'concord.':>9s} {'kappa':>6s}")
    for c in rel["criterios"]:
        j, r = c["juiz"], c["regra"] or {}
        print(
            f"{c['id']:24s} {j['n']:>4d} {_fmt(j['concordancia'], True):>9s} {_fmt(j['kappa']):>6s}"
            + (f"   {r['n']:>7d} {_fmt(r['concordancia'], True):>9s} {_fmt(r['kappa']):>6s}" if r else "")
        )
    if rel["divergencias"]:
        print(f"\nDivergências humano × juiz ({len(rel['divergencias'])}):")
        for d in rel["divergencias"]:
            print(f"  {d['ref']} {d['cenario']:10s} {d['criterio']:24s} humano={d['humano']} juiz={d['juiz']}" + (f"  ({d['observacao']})" if d["observacao"] else ""))
    if rel["desconhecidas"]:
        print(f"\nRefs que não batem com nenhuma conversa atual ({len(rel['desconhecidas'])}): as rodadas mudaram desde a exportação.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="comando", required=True)
    exp = sub.add_parser("exportar", help="escreve a planilha cega para o anotador")
    exp.add_argument("destino", type=Path)
    exp.add_argument("--amostra", type=int, default=36, help="conversas na planilha, divididas por desafio (padrão 36)")
    exp.add_argument("--semente", type=int, default=7)
    exp.add_argument("--substituir", action="store_true", help="sobrescreve a planilha se ela já existir")
    con = sub.add_parser("concordancia", help="compara a planilha preenchida com o juiz e com as regras")
    con.add_argument("planilha", type=Path)
    con.add_argument("--json", type=Path, help="grava o relatório completo neste arquivo")
    args = parser.parse_args(argv)

    conjunto, rodadas = carregar_conjunto(), ler_rodadas()
    if args.comando == "exportar":
        try:
            n = exportar(conjunto, rodadas, args.destino, args.amostra, args.semente, args.substituir)
        except (FileExistsError, ValueError) as e:
            print(e, file=sys.stderr)
            return 2
        print(f"{args.destino}: {n} conversas, conjunto {conjunto.versao}")
        return 0
    try:
        linhas = ler_planilha(ler_texto(args.planilha))
    except (OSError, ValueError) as e:
        print(f"{args.planilha}: {e}", file=sys.stderr)
        return 2
    rel = calibrar(conjunto, rodadas, {args.planilha.name: linhas})
    imprimir(rel)
    if args.json:
        args.json.write_text(json.dumps(rel, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n  gravado {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
