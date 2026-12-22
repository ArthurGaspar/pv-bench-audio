"""Roda as conversas a partir de uma especificação de lote.

    python -m bench.run lotes/exemplo.json
    python -m bench.run lotes/exemplo.json --so-validar        # confere a especificação e para
    python -m bench.run lotes/exemplo.json --cenarios cpf-01 sac   # só esses cenários ou desafios (fora do placar)
    python -m bench.run lotes/exemplo.json --pular-prontos     # não refaz rodadas completas e atuais
    python -m bench.run lotes/exemplo.json --do-zero           # ignora parciais

Especificação (JSON):

    {
      "esquema": 1,
      "descricao": "...",
      "chamador": {"modelo": "groq/qwen/qwen3.8-27b", "temperatura": 0.8, "intervalo": 2},
      "padrao": {"configs": ["traduzido", "localizado"], "execucoes": 1, "temperatura": 0.3,
                 "max_turnos": 12, "max_tokens": 600, "paralelo": 1, "intervalo": 2},
      "agentes": [
        "groq/openai/gpt-oss-120b",
        {"modelo": "gemini/gemini-3.1-flash-lite", "intervalo": 5, "extra": {"reasoning_effort": "low"}}
      ]
    }

Cada agente roda cada configuração `execucoes` vezes; cada combinação é uma
rodada com arquivo e checkpoint próprios. Cada conversa vai para
data/resultados/.parcial/ assim que termina; rodar o mesmo lote de novo retoma
de onde parou e refaz só as conversas que falharam por causa do provedor.

`intervalo` é o mínimo de segundos entre duas chamadas ao mesmo provedor
(o prefixo antes da primeira barra). Agente e chamador no mesmo provedor
dividem o mesmo limite, então vale o maior intervalo dos dois.

Chama modelos de verdade: custa cota do plano gratuito ou dinheiro. Chaves
ficam num `.env` na raiz (ignorado pelo git).
"""

import argparse
import json
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from .conjunto import RAIZ, Conjunto, Config, carregar_configs, carregar_conjunto
from .conversa import MAX_TURNOS, AgenteLocal, conversar
from .esquema import ESQUEMA_RODADA, falha, nome_arquivo
from .llm import Ritmo, carregar_env
from .metricas import medir

SAIDA = RAIZ / "data" / "resultados"
PARCIAL = SAIDA / ".parcial"
ESQUEMA_LOTE = 1
PLATAFORMAS = ("local",)
OPCOES = {
    "configs": list, "execucoes": int, "temperatura": float, "max_turnos": int, "max_tokens": int,
    "paralelo": int, "intervalo": float, "extra": dict, "plataforma": str,
}


def conferir_spec(spec, configs: dict[str, Config]) -> list[str]:
    if not isinstance(spec, dict):
        return ["a especificação deveria ser um objeto"]
    erros = []
    if spec.get("esquema") != ESQUEMA_LOTE:
        erros.append(f"esquema {spec.get('esquema')!r} não suportado (esperado {ESQUEMA_LOTE})")
    desconhecidos = set(spec) - {"esquema", "descricao", "cenarios", "chamador", "padrao", "agentes"}
    if desconhecidos:
        erros.append(f"campos desconhecidos: {', '.join(sorted(desconhecidos))}")
    chamador = spec.get("chamador")
    if not isinstance(chamador, dict) or not isinstance(chamador.get("modelo"), str):
        erros.append("'chamador.modelo' é obrigatório")
    elif set(chamador) - {"modelo", "temperatura", "intervalo", "extra"}:
        erros.append(f"campos desconhecidos em chamador: {', '.join(sorted(set(chamador) - {'modelo', 'temperatura', 'intervalo', 'extra'}))}")
    erros += [f"padrao: {e}" for e in _conferir_opcoes(spec.get("padrao", {}), configs)]
    agentes = spec.get("agentes")
    if not isinstance(agentes, list) or not agentes:
        return erros + ["'agentes' deveria ser uma lista não vazia"]
    vistos = set()
    for n, entrada in enumerate(agentes):
        entrada = {"modelo": entrada} if isinstance(entrada, str) else entrada
        if not isinstance(entrada, dict) or not isinstance(entrada.get("modelo"), str) or not entrada["modelo"]:
            erros.append(f"agentes[{n}]: deveria ser um nome de modelo ou um objeto com 'modelo'")
            continue
        chave = (entrada.get("plataforma", "local"), entrada["modelo"])
        if chave in vistos:
            erros.append(f"agentes[{n}]: {entrada['modelo']} repetido")
        vistos.add(chave)
        erros += [f"agentes[{n}] ({entrada['modelo']}): {e}" for e in _conferir_opcoes({k: v for k, v in entrada.items() if k != "modelo"}, configs)]
    return erros


def _conferir_opcoes(opcoes, configs) -> list[str]:
    if not isinstance(opcoes, dict):
        return ["deveria ser um objeto"]
    erros = []
    for chave, valor in opcoes.items():
        tipo = OPCOES.get(chave)
        if tipo is None:
            erros.append(f"opção desconhecida {chave!r}")
        elif isinstance(valor, bool) or not isinstance(valor, (int, float) if tipo is float else tipo):
            erros.append(f"{chave} deveria ser {tipo.__name__}")
        elif tipo is int and valor < 1:
            erros.append(f"{chave} deveria ser pelo menos 1")
        elif chave == "configs" and (not valor or set(valor) - set(configs)):
            erros.append(f"configs deveria listar ids de {', '.join(configs)}")
        elif chave == "plataforma" and valor not in PLATAFORMAS:
            erros.append(f"plataforma {valor!r} ainda não implementada (há: {', '.join(PLATAFORMAS)})")
        elif chave == "intervalo" and valor < 0:
            erros.append("intervalo não pode ser negativo")
    return erros


def planejar(spec: dict) -> list[dict]:
    """Uma entrada por agente, com o padrão aplicado."""
    padrao = {
        "plataforma": "local", "configs": ["traduzido", "localizado"], "execucoes": 1, "temperatura": 0.3,
        "max_turnos": MAX_TURNOS, "max_tokens": 600, "paralelo": 1, "intervalo": 0.0, "extra": None,
        **spec.get("padrao", {}),
    }
    return [{**padrao, **({"modelo": a} if isinstance(a, str) else a)} for a in spec["agentes"]]


def filtrar(conjunto: Conjunto, selecao: list[str] | None) -> list[dict]:
    """Cenários pelo id ou pelo desafio."""
    if not selecao:
        return conjunto.cenarios
    conhecidos = {c["id"] for c in conjunto.cenarios} | {d["id"] for d in conjunto.desafios}
    if set(selecao) - conhecidos:
        raise SystemExit(f"cenário ou desafio desconhecido: {', '.join(sorted(set(selecao) - conhecidos))}")
    return [c for c in conjunto.cenarios if c["id"] in selecao or c["desafio"] in selecao]


def _provedor(modelo: str) -> str:
    return modelo.split("/", 1)[0]


def ler_parcial(caminho: Path, impressao: str, impressao_config: str) -> tuple[str | None, dict[str, dict]]:
    """Conversas já feitas numa execução interrompida. As que falharam no provedor ficam de fora e são refeitas."""
    if not caminho.exists():
        return None, {}
    linhas = [json.loads(l) for l in caminho.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not linhas or linhas[0].get("impressao") != impressao or linhas[0].get("impressaoConfig") != impressao_config:
        return None, {}
    return linhas[0].get("rodadoEm"), {c["cenario"]: c for c in linhas[1:] if not falha(c)}


def rodar(
    plano: dict, config: Config, conjunto: Conjunto, cenarios: list[dict], chamador: dict, ritmos: dict[str, Ritmo],
    *, execucao: int = 1, parcial: Path | None = None, log=print,
) -> dict:
    rodado_em, feitas = ler_parcial(parcial, conjunto.impressao, config.impressao) if parcial else (None, {})
    ids = {c["id"] for c in cenarios}
    feitas = {k: v for k, v in feitas.items() if k in ids}
    inicio = rodado_em or datetime.now(timezone.utc).isoformat(timespec="seconds")
    pendentes = [c for c in cenarios if c["id"] not in feitas]
    if feitas:
        log(f"    retomando: {len(feitas)} de {len(cenarios)} conversas já feitas")

    trava = threading.Lock()
    arquivo = None
    if parcial:
        parcial.parent.mkdir(parents=True, exist_ok=True)
        arquivo = parcial.open("w", encoding="utf-8")
        cabecalho = {"impressao": conjunto.impressao, "impressaoConfig": config.impressao, "rodadoEm": inicio}
        for linha in [cabecalho, *feitas.values()]:
            arquivo.write(json.dumps(linha, ensure_ascii=False) + "\n")
        arquivo.flush()
    contagem = {"n": len(feitas), "sucessos": sum(medir(c, next(x for x in cenarios if x["id"] == k))["sucesso"] for k, c in feitas.items())}
    personas = conjunto.personas

    def uma(cenario: dict) -> dict:
        agente = AgenteLocal(
            plano["modelo"], config, temperatura=plano["temperatura"], max_tokens=plano["max_tokens"],
            extra=plano["extra"], ritmo=ritmos[_provedor(plano["modelo"])],
        )
        inicio_conversa = time.perf_counter()
        conversa = conversar(
            agente, personas[cenario["persona"]], cenario, modelo_chamador=chamador["modelo"],
            temperatura_chamador=chamador.get("temperatura", 0.8), execucao=execucao, max_turnos=plano["max_turnos"],
            ritmo_chamador=ritmos[_provedor(chamador["modelo"])], extra_chamador=chamador.get("extra"),
        )
        conversa["segundos"] = round(time.perf_counter() - inicio_conversa, 1)
        m = medir(conversa, cenario)
        with trava:
            if arquivo and not arquivo.closed:
                arquivo.write(json.dumps(conversa, ensure_ascii=False) + "\n")
                arquivo.flush()
            contagem["n"] += 1
            contagem["sucessos"] += m["sucesso"]
            estado = f"falha: {conversa['erro']}" if falha(conversa) else f"{'ok ' if m['sucesso'] else 'não'} {conversa['fim']}, {m['turnos']} turnos"
            log(f"    {contagem['n']:3d}/{len(cenarios)} {cenario['id']:10s} {estado}")
        return conversa

    pool = ThreadPoolExecutor(max_workers=max(1, plano["paralelo"]))
    try:
        novas = list(pool.map(uma, pendentes))
        pool.shutdown()
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    finally:
        if arquivo:
            arquivo.close()

    por_id = {**feitas, **{c["cenario"]: c for c in novas}}
    conversas = [por_id[c["id"]] for c in cenarios]
    return {
        "esquema": ESQUEMA_RODADA,
        "plataforma": plano["plataforma"],
        "modelo": plano["modelo"],
        "config": config.id,
        "impressaoConfig": config.impressao,
        "execucao": execucao,
        "rodadoEm": inicio,
        "segundos": round(sum(c.get("segundos", 0) for c in conversas), 1),
        "conjunto": conjunto.cabecalho(),
        "chamador": {"modelo": chamador["modelo"], "temperatura": chamador.get("temperatura", 0.8)},
        "parametros": {k: plano[k] for k in ("temperatura", "max_turnos", "max_tokens", "paralelo", "intervalo", "extra")},
        "conversas": conversas,
    }


def pronto(arquivo: Path, conjunto: Conjunto, config: Config) -> bool:
    """Já existe rodada completa, sem falha, com o conjunto e o prompt atuais?"""
    if not arquivo.exists():
        return False
    try:
        r = json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if (r.get("conjunto") or {}).get("impressao") != conjunto.impressao or r.get("impressaoConfig") != config.impressao:
        return False
    ok = {c["cenario"] for c in r.get("conversas", []) if not falha(c)}
    return {c["id"] for c in conjunto.cenarios} <= ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("spec", type=Path, help="arquivo JSON com a especificação do lote")
    parser.add_argument("--so-validar", action="store_true", help="confere a especificação e o conjunto, sem chamar modelo")
    parser.add_argument("--cenarios", nargs="+", metavar="ID", help="só estes cenários ou desafios; grava em data/resultados/.parcial/selecao__*, fora do placar")
    parser.add_argument("--pular-prontos", action="store_true", help="não refaz rodadas completas e atuais")
    parser.add_argument("--do-zero", action="store_true", help="ignora conversas parciais de execuções interrompidas")
    parser.add_argument("--apenas", nargs="+", metavar="TRECHO", help="só os agentes cujo modelo contém algum destes trechos")
    args = parser.parse_args(argv)

    conjunto, configs = carregar_conjunto(), carregar_configs()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"não consegui ler {args.spec}: {e}", file=sys.stderr)
        return 2
    erros = conferir_spec(spec, configs)
    if erros:
        print(f"{args.spec}: especificação inválida:\n  " + "\n  ".join(erros), file=sys.stderr)
        return 2
    planos = planejar(spec)
    if args.apenas:
        planos = [p for p in planos if any(t in p["modelo"] for t in args.apenas)]
        if not planos:
            print(f"nenhum agente de {args.spec.name} contém {', '.join(args.apenas)}", file=sys.stderr)
            return 2
    cenarios = filtrar(conjunto, args.cenarios or spec.get("cenarios"))
    parcial_so = bool(args.cenarios or spec.get("cenarios"))
    chamador = spec["chamador"]
    print(f"Lote {args.spec.name}: {len(planos)} agente(s), {len(cenarios)} cenários do conjunto {conjunto.nome} {conjunto.versao}")
    print(f"  chamador {chamador['modelo']} (temperatura {chamador.get('temperatura', 0.8)})")
    for p in planos:
        print(f"  {p['plataforma']}/{p['modelo']:34s} {', '.join(p['configs'])} × {p['execucoes']}, temperatura {p['temperatura']}, até {p['max_turnos']} turnos")
    if args.so_validar:
        return 0
    carregar_env()

    # Um ritmo por provedor, com o maior intervalo pedido por quem usa aquele provedor.
    intervalos: dict[str, float] = {}
    for modelo, intervalo in [(chamador["modelo"], chamador.get("intervalo", 0.0))] + [(p["modelo"], p["intervalo"]) for p in planos]:
        intervalos[_provedor(modelo)] = max(intervalos.get(_provedor(modelo), 0.0), intervalo)
    ritmos = {prov: Ritmo(i) for prov, i in intervalos.items()}

    resumo: list[tuple[str, str]] = []
    for p in planos:
        for config_id in p["configs"]:
            config = configs[config_id]
            for execucao in range(1, p["execucoes"] + 1):
                nome = nome_arquivo(p["plataforma"], p["modelo"], config_id, execucao)
                rotulo = f"{p['modelo']} · {config_id}" + (f" #{execucao}" if p["execucoes"] > 1 else "")
                print(f"\n  {rotulo}")
                if args.pular_prontos and not parcial_so and pronto(SAIDA / nome, conjunto, config):
                    print("    já tem rodada completa e atual; pulando")
                    resumo.append((rotulo, "pulado"))
                    continue
                parcial = None if parcial_so else PARCIAL / nome.replace(".json", ".jsonl")
                if parcial and args.do_zero:
                    parcial.unlink(missing_ok=True)
                try:
                    r = rodar(p, config, conjunto, cenarios, chamador, ritmos, execucao=execucao, parcial=parcial)
                except KeyboardInterrupt:
                    print("\nInterrompido. Rode o mesmo lote para retomar; as conversas prontas ficaram salvas.")
                    resumo.append((rotulo, "interrompido"))
                    return _resumo(resumo, falhou=True)
                except Exception as e:  # noqa: BLE001 - um agente quebrado não derruba os outros
                    traceback.print_exc()
                    resumo.append((rotulo, f"falhou: {type(e).__name__}: {e}"))
                    continue
                falhas = sum(falha(c) for c in r["conversas"])
                sucessos = sum(medir(c, s)["sucesso"] for c, s in zip(r["conversas"], cenarios))
                estado = f"{sucessos}/{len(cenarios)} com sucesso"
                if parcial_so:
                    # Fora de data/resultados (o build não lê) e ignorado pelo git: só para inspecionar.
                    PARCIAL.mkdir(parents=True, exist_ok=True)
                    selecao = PARCIAL / f"selecao__{nome}"
                    selecao.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
                    estado += f" (seleção de cenários: fora do placar, gravado em {selecao.relative_to(RAIZ)})"
                else:
                    SAIDA.mkdir(parents=True, exist_ok=True)
                    (SAIDA / nome).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
                    if falhas:
                        estado += f", {falhas} falha(s) do provedor: rode o lote de novo para refazer só essas"
                    else:
                        parcial.unlink(missing_ok=True)
                resumo.append((rotulo, estado))
    return _resumo(resumo, falhou=False)


def _resumo(resumo: list[tuple[str, str]], falhou: bool) -> int:
    print("\nResumo")
    for rotulo, estado in resumo:
        print(f"  {rotulo:50s} {estado}")
    return 1 if falhou or any(e.startswith(("falhou", "interrompido")) or "falha(s)" in e for _, e in resumo) else 0


if __name__ == "__main__":
    raise SystemExit(main())
