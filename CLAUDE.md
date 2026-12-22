# CLAUDE.md

Benchmark de agentes de voz em português brasileiro. Harness em Python (`bench/`) que põe um agente (LLM com ferramentas) para conversar com um chamador simulado (LLM com persona), mede por regra e por um juiz LLM calibrado; painel estático em React (`web/`). Mesmos padrões do `recado-bench`: lotes como especificação de rodada, resultados brutos versionados, bootstrap, anotação às cegas.

## Comandos

```powershell
pip install -r requirements.txt          # litellm + pytest
python -m pytest -q                      # testes; não chamam modelo
python -m bench.build                    # data/ -> web/public/data/benchmark.json (offline)
cd web; npm ci; npm run dev              # painel local; precisa do build acima antes
cd web; npm run build                    # tsc --noEmit + vite build -> web/dist

python -m bench.run lotes/exemplo.json [--so-validar] [--cenarios ID|desafio ...] [--pular-prontos] [--do-zero]
python -m bench.julgar --modelo gemini/gemini-3.1-flash-lite [--intervalo 4] [--refazer]
python -m bench.anotacao exportar data/anotacoes/X.csv
python -m bench.anotacao concordancia data/anotacoes/X.csv [--json rel.json]
python -m bench.voz saldo | sincronizar | ligar --config localizado --cenarios ID... --confirmar [--gravar]
```

`bench.run` e `bench.julgar` chamam modelos de verdade (cota de plano gratuito ou dinheiro), e `bench.voz ligar` gasta créditos da ElevenLabs (~450 por minuto; o plano gratuito tem 10.000 por mês). Não rode nenhum deles sem o usuário pedir. Para validar mudanças, use `pytest` e `bench.build`, como o CI faz.

## Arquitetura

- `data/conjunto.json`: desafios, personas e cenários (objetivo, roteiro e dados do chamador, `esperado`, `pega`). `data/dominio.json`: base fictícia. `data/agentes/`: configurações (prompt + saudação).
- `bench/dominio.py`: as oito ferramentas e sua execução determinística. Catálogo só com nome do Sudeste e princípio ativo, de propósito.
- `bench/chamador.py`: prompt do chamador, ruído simulado (`com_ruido`, determinístico) e corte de interrupção.
- `bench/conversa.py`: `AgenteLocal` (LLM + ferramentas via LiteLLM) e o laço `conversar`.
- `bench/metricas.py`: métricas por regra a partir da transcrição. `bench/juiz.py`: rubrica, transcrição cega, extração do veredito.
- `bench/esquema.py`: esquema da rodada, `nome_arquivo`, conferência contra conjunto e configuração.
- `bench/run.py`: lote, checkpoint em `data/resultados/.parcial/*.jsonl` e retomada. `bench/julgar.py`: grava o veredito bruto dentro da rodada.
- `bench/voz.py`: amostra de voz na ElevenLabs (agente com LLM próprio na Groq, ferramentas como client tools, chamador com edge-tts por WebSocket). Rodadas em `data/resultados/voz/`, fora do placar. Detalhes em `docs/voz.md`.
- `bench/anotacao.py`: planilha cega e kappa (juiz × humano, regra × humano). `bench/build.py`: placar, comparação pareada, calibração.
- `web/src/`: shell de app (barra, trilho, status). Vistas: `Comparacao`, `Placar`, `Conversas`, `Desafios`, `Juiz`; método em modal (`Metodo`). Estado na URL por hash.

## Invariantes

- **Métricas nunca são confiadas.** São recalculadas da transcrição no build; o veredito do juiz é extraído de novo do texto bruto.
- **Juiz e anotador veem a mesma transcrição**, sem a configuração do agente e sem `pega`. Não vaze isso em `juiz.transcricao`.
- **Impressão do conjunto**: sha256 de cenários (sem `esperado`/`pega`), personas, prompt do chamador, base e ferramentas. Mudar qualquer um invalida as rodadas; mudar `esperado` ou `pega` não. **Impressão da configuração**: prompt + saudação, gravada na rodada.
- **Só rodadas completas entram no placar**: todos os cenários, nenhuma conversa com `fim: "falha"`.
- **As duas configurações só diferem no prompt e na saudação.** Ferramentas, cenários e modelo são os mesmos; é isso que torna a comparação justa.
- Falha do provedor vira conversa com `fim: "falha"` e `erro` no formato `NomeDaExcecao: mensagem`; a retomada refaz só essas.

## Convenções

- Tudo em português: identificadores, mensagens, docstrings, commits (`tipo(escopo): descrição`).
- Python 3.11+, só biblioteca padrão além do `litellm` (importado dentro de `llm.chamar`).
- Erros de validação acumulados e reportados juntos.
- JSON com `encoding="utf-8"` e `ensure_ascii=False`.
- Web: React 19 + Vite + TypeScript estrito, sem biblioteca de UI; tokens CSS em `styles.css` com tema claro/escuro (`data-theme`, mais `prefers-color-scheme`). Cores do gráfico validadas com o validador do skill dataviz.
- Sem nome de autor em README, site ou anúncios.
