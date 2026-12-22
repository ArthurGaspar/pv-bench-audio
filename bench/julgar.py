"""Passa o juiz LLM nas conversas gravadas em data/resultados.

    python -m bench.julgar --modelo gemini/gemini-3.1-flash-lite --intervalo 4
    python -m bench.julgar --modelo gemini/gemini-3.1-flash-lite --refazer   # julga tudo de novo
    python -m bench.julgar --modelo ... data/resultados/local__x__localizado.json

O veredito bruto vai para dentro do arquivo da rodada (campo `juiz`), gravado
a cada conversa: interromper e rodar de novo continua de onde parou. Trocar o
modelo do juiz exige `--refazer`, para não misturar juízes numa rodada.

Use um juiz de outra família que o agente, para não premiar o próprio estilo.
Temperatura 0: o juiz deve ser o mais repetível possível.
"""

import argparse
import json
import sys
from pathlib import Path

from .conjunto import carregar_conjunto
from .esquema import falha
from .juiz import extrair, prompt
from .llm import Ritmo, carregar_env, chamar
from .run import SAIDA


def julgar_arquivo(arquivo: Path, modelo: str, ritmo: Ritmo, refazer: bool, log=print) -> tuple[int, int]:
    """Devolve (julgadas agora, ilegíveis ou com falha)."""
    conjunto = carregar_conjunto()
    cenarios = {c["id"]: c for c in conjunto.cenarios}
    rodada = json.loads(arquivo.read_text(encoding="utf-8"))
    juiz = rodada.get("juiz") or {}
    if refazer or juiz.get("modelo") != modelo:
        if juiz and not refazer:
            raise SystemExit(f"{arquivo.name}: julgado por {juiz.get('modelo')}; use --refazer para trocar de juiz")
        juiz = {"modelo": modelo, "veredictos": {}}
    rodada["juiz"] = juiz
    feitas = problemas = 0
    for conversa in rodada["conversas"]:
        id_ = conversa["cenario"]
        anterior = juiz["veredictos"].get(id_)
        if falha(conversa) or id_ not in cenarios or (anterior and not anterior.get("erro") and extrair(anterior["bruto"])):
            continue
        cenario = cenarios[id_]
        texto = prompt(conversa, cenario, conjunto.personas[cenario["persona"]])
        r = chamar(modelo, [{"role": "user", "content": texto}], temperatura=0.0, max_tokens=1200, ritmo=ritmo)
        juiz["veredictos"][id_] = {"bruto": r.texto, "segundos": round(r.segundos, 2), "erro": r.erro}
        ok = not r.erro and extrair(r.texto)
        feitas += 1
        problemas += not ok
        log(f"    {id_:10s} " + (", ".join(f"{k}={v}" for k, v in extrair(r.texto).items()) if ok else f"sem veredito: {r.erro or 'resposta ilegível'}"))
        arquivo.write_text(json.dumps(rodada, ensure_ascii=False, indent=1), encoding="utf-8")
    return feitas, problemas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("arquivos", nargs="*", type=Path, help="rodadas a julgar (padrão: todas em data/resultados)")
    parser.add_argument("--modelo", required=True, help="modelo do juiz, no formato do LiteLLM")
    parser.add_argument("--intervalo", type=float, default=0.0, help="segundos mínimos entre chamadas")
    parser.add_argument("--refazer", action="store_true", help="descarta os veredictos existentes")
    args = parser.parse_args(argv)

    arquivos = args.arquivos or sorted(SAIDA.glob("*.json"))
    if not arquivos:
        print("Sem rodadas em data/resultados; rode `python -m bench.run` primeiro.", file=sys.stderr)
        return 2
    carregar_env()
    ritmo = Ritmo(args.intervalo)
    total_problemas = 0
    for arquivo in arquivos:
        print(f"  {arquivo.name}")
        feitas, problemas = julgar_arquivo(arquivo, args.modelo, ritmo, args.refazer)
        total_problemas += problemas
        print(f"    {feitas} julgadas" + (f", {problemas} sem veredito (rode de novo para refazer essas)" if problemas else ""))
    return 1 if total_problemas else 0


if __name__ == "__main__":
    raise SystemExit(main())
