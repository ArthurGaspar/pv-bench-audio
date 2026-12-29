"""Junta rodadas, vereditos do juiz e anotações num JSON só, para o site ler.

    python -m bench.build

Offline: lê data/conjunto.json, data/agentes/, data/resultados/*.json e
data/anotacoes/*.csv, e escreve web/public/data/benchmark.json. É o passo que
o CI roda, já que o CI não tem modelo.

Todas as métricas são recalculadas das transcrições (`bench.metricas`) e todos
os vereditos são extraídos de novo do texto bruto do juiz. Só rodadas que
cobrem todos os cenários sem falha do provedor entram no placar.

Uma linha do placar é uma combinação de plataforma, modelo e configuração;
com várias execuções, cada cenário vale a média das execuções. O IC 95% vem de
bootstrap sobre os cenários. A comparação localizado × traduzido é pareada por
cenário (mesmo modelo, mesma plataforma): o bootstrap reamostra cenários e
recalcula a diferença média, então a variação entre cenários difíceis e fáceis
não entra duas vezes.

Sem rodada nenhuma, o build escreve o JSON com placar vazio: o site mostra o
conjunto e o método, e o CI não quebra antes da primeira rodada.
"""

import json
import random
import statistics
from collections import defaultdict
from datetime import datetime, timezone

from .anotacao import calibrar, ler_planilhas
from .conjunto import RAIZ, carregar_configs, carregar_conjunto
from .esquema import conferir_estrutura, conferir_rodada
from .juiz import CRITERIOS, extrair_completo
from .metricas import medir

RESULTADOS = RAIZ / "data" / "resultados"
SAIDA = RAIZ / "web" / "public" / "data"
REAMOSTRAS = 2000
# O ciclo de iteração do prompt: cada par vira uma comparação pareada por cenário.
CICLO = (("traduzido", "localizado"), ("localizado", "localizado-v2"), ("traduzido", "localizado-v2"))


def bootstrap(valores: list[float], reamostras: int = REAMOSTRAS, semente: int = 0) -> tuple[float, float] | None:
    """IC de 95% da média, reamostrando. Semente fixa: o build é determinístico."""
    if not valores:
        return None
    n = len(valores)
    sorteio = random.Random(semente)
    medias = sorted(sum(sorteio.choices(valores, k=n)) / n for _ in range(reamostras))
    return round(medias[int(0.025 * reamostras)], 4), round(medias[int(0.975 * reamostras) - 1], 4)


def _media(valores) -> float | None:
    valores = [v for v in valores if v is not None]
    return round(statistics.fmean(valores), 4) if valores else None


def _taxa(valores) -> dict:
    """Fração de verdadeiros entre os que se aplicam (None fica de fora)."""
    aplicaveis = [v for v in valores if v is not None]
    return {"taxa": round(sum(aplicaveis) / len(aplicaveis), 4) if aplicaveis else None, "n": len(aplicaveis)}


def ler_rodadas(arquivos) -> dict[str, dict]:
    rodadas, erros = {}, []
    for f in arquivos:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            erros.append(f"{f.name}: JSON inválido: {e}")
            continue
        erros += [f"{f.name}: {e}" for e in conferir_estrutura(r)]
        rodadas[f.name] = r
    if erros:
        raise ValueError("rodadas com estrutura inválida:\n  " + "\n  ".join(erros))
    return rodadas


def avaliar(rodada: dict, conversas: list[dict], cenarios: dict[str, dict]) -> list[dict]:
    """Cada conversa com métricas e veredito do juiz recalculados."""
    veredictos = (rodada.get("juiz") or {}).get("veredictos", {})
    saida = []
    for c in conversas:
        juiz = extrair_completo((veredictos.get(c["cenario"]) or {}).get("bruto", ""))
        saida.append({**c, "metricas": medir(c, cenarios[c["cenario"]]), "juiz": juiz})
    return saida


def linha_placar(chave: tuple, execucoes: list[dict], cenarios: dict[str, dict]) -> dict:
    """Junta as execuções completas de uma combinação plataforma/modelo/config."""
    por_cenario: dict[str, list[dict]] = defaultdict(list)
    for r in execucoes:
        for c in r["avaliadas"]:
            por_cenario[c["cenario"]].append(c)
    ids = sorted(por_cenario)
    sucesso = [statistics.fmean(c["metricas"]["sucesso"] for c in por_cenario[i]) for i in ids]
    todas = [c for i in ids for c in por_cenario[i]]
    latencias = sorted(l for c in todas for l in c["metricas"]["latencias"])
    por_desafio: dict[str, list[float]] = defaultdict(list)
    for i, s in zip(ids, sucesso):
        por_desafio[cenarios[i]["desafio"]].append(s)
    juiz = {}
    for criterio in CRITERIOS:
        notas = [c["juiz"][criterio]["nota"] for c in todas if criterio in c["juiz"] and c["juiz"][criterio]["nota"] != "na"]
        juiz[criterio] = {"taxa": round(notas.count("sim") / len(notas), 4) if notas else None, "n": len(notas)}
    plataforma, modelo, config = chave
    return {
        "chave": "/".join(chave),
        "plataforma": plataforma,
        "modelo": modelo,
        "config": config,
        "execucoes": len(execucoes),
        "cenarios": len(ids),
        "rodadoEm": max(r["rodadoEm"] for r in execucoes),
        "chamador": execucoes[0]["chamador"]["modelo"],
        "juizModelo": (execucoes[0].get("juiz") or {}).get("modelo"),
        "sucesso": round(statistics.fmean(sucesso), 4),
        "sucessoPorCenario": dict(zip(ids, [round(s, 4) for s in sucesso])),
        "ic95": bootstrap(sucesso),
        "entidades": _media(c["metricas"]["entidades"] for c in todas),
        "deriva": _taxa([c["metricas"]["deriva"] for c in todas]),
        "consentimento": _taxa([c["metricas"]["consentimento"] for c in todas]),
        "cpfSemPrecisar": _taxa([c["metricas"]["cpfSemPrecisar"] for c in todas]),
        "transferencia": _taxa([c["metricas"]["transferenciaOk"] for c in todas]),
        "latencia": round(statistics.median(latencias), 2) if latencias else None,
        "latenciaP90": round(latencias[min(len(latencias) - 1, int(0.9 * len(latencias)))], 2) if latencias else None,
        "turnos": _media(c["metricas"]["turnos"] for c in todas),
        "juiz": juiz,
        "porDesafio": {d: round(statistics.fmean(v), 4) for d, v in sorted(por_desafio.items())},
    }


def comparar(placar: list[dict]) -> list[dict]:
    """Uma comparação pareada por cenário para cada par do CICLO que a plataforma e o modelo têm."""
    por_agente: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for p in placar:
        por_agente[(p["plataforma"], p["modelo"])][p["config"]] = p
    saida = []
    for (plataforma, modelo), configs in sorted(por_agente.items()):
        for de, para in CICLO:
            if de not in configs or para not in configs:
                continue
            base, alvo = configs[de], configs[para]
            ids = sorted(set(base["sucessoPorCenario"]) & set(alvo["sucessoPorCenario"]))
            diferencas = [alvo["sucessoPorCenario"][i] - base["sucessoPorCenario"][i] for i in ids]
            saida.append({
                "plataforma": plataforma,
                "modelo": modelo,
                "base": de,
                "alvo": para,
                "diferenca": round(statistics.fmean(diferencas), 4),
                "ic95": bootstrap(diferencas),
                "melhorou": sum(d > 0 for d in diferencas),
                "piorou": sum(d < 0 for d in diferencas),
                "porDesafio": {d: {de: base["porDesafio"].get(d), para: alvo["porDesafio"].get(d)} for d in base["porDesafio"]},
            })
    return saida


def escrever(nome: str, dados) -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    caminho = SAIDA / nome
    caminho.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  {caminho.relative_to(RAIZ)} ({caminho.stat().st_size / 1024:.0f} KB)")


def montar(conjunto, configs, rodadas: dict[str, dict], planilhas: dict[str, list[dict]]) -> dict:
    cenarios = {c["id"]: c for c in conjunto.cenarios}
    avisos: list[str] = []
    vistas: set[tuple] = set()
    por_chave: dict[tuple, list[dict]] = defaultdict(list)
    for arquivo, r in sorted(rodadas.items()):
        chave = (r["plataforma"], r["modelo"], r["config"])
        if (*chave, r["execucao"]) in vistas:
            raise ValueError(f"{arquivo}: rodada repetida para {'/'.join(chave)} execução {r['execucao']}")
        vistas.add((*chave, r["execucao"]))
        validas, faltando = conferir_rodada(r, conjunto, configs)
        if faltando:
            avisos.append(f"{arquivo}: {len(faltando)} cenário(s) sem conversa válida ({', '.join(sorted(faltando)[:5])}); fora do placar até completar")
            continue
        if not r.get("juiz"):
            avisos.append(f"{arquivo}: sem juiz; rode `python -m bench.julgar`")
        por_chave[chave].append({**r, "arquivo": arquivo, "avaliadas": avaliar(r, validas, cenarios)})

    placar = [linha_placar(chave, execs, cenarios) for chave, execs in por_chave.items()]
    placar.sort(key=lambda p: (-p["sucesso"], p["latencia"] or 0))
    conversas = []
    for chave, execs in por_chave.items():
        r = min(execs, key=lambda r: r["execucao"])  # uma conversa por cenário: a da menor execução
        for c in r["avaliadas"]:
            conversas.append({"chave": "/".join(chave), "plataforma": chave[0], "modelo": chave[1], "config": chave[2], "execucao": r["execucao"], **c})

    return {
        "geradoEm": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "conjunto": conjunto.cabecalho(),
        "desafios": conjunto.desafios,
        "personas": conjunto.dados["personas"],
        "cenarios": conjunto.cenarios,
        "configs": [c.__dict__ for c in configs.values()],
        "criterios": CRITERIOS,
        "placar": placar,
        "comparacoes": comparar(placar),
        "calibracao": calibrar(conjunto, rodadas, planilhas) if planilhas else None,
        "conversas": conversas,
        "avisos": avisos,
    }


def main() -> None:
    conjunto, configs = carregar_conjunto(), carregar_configs()
    rodadas = ler_rodadas(sorted(RESULTADOS.glob("*.json")))
    dados = montar(conjunto, configs, rodadas, ler_planilhas())
    escrever("benchmark.json", dados)
    if not dados["placar"]:
        print("  nenhuma rodada completa ainda: o site vai mostrar só o conjunto e o método")
    for p in dados["placar"]:
        ic = f"IC95 {p['ic95'][0]:.0%}-{p['ic95'][1]:.0%}" if p["ic95"] else ""
        print(f"  {p['chave']:56s} sucesso {p['sucesso']:.0%} {ic}  latência {p['latencia']}s")
    for c in dados["comparacoes"]:
        print(f"  {c['modelo']}: {c['alvo']} - {c['base']} = {c['diferenca']:+.0%} (IC95 {c['ic95'][0]:+.0%} a {c['ic95'][1]:+.0%})")
    for aviso in dados["avisos"]:
        print(f"  aviso: {aviso}")


if __name__ == "__main__":
    main()
