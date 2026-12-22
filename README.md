# Sotaque bench

Benchmark de agentes de voz em português brasileiro. Um chamador simulado, com persona, liga para um agente de atendimento e a conversa é avaliada por regra e por um juiz LLM calibrado contra anotação humana às cegas.

**9 desafios · 27 cenários · 11 personas · 2 configurações do mesmo agente · 54 conversas · métricas por regra + juiz calibrado contra 36 anotações humanas**

A pergunta central: o mesmo agente, com o mesmo modelo e as mesmas ferramentas, melhora quanto quando o prompt é escrito para o Brasil em vez de traduzido de um template em inglês? A comparação é pareada por cenário e sai com intervalo de confiança.

## Os desafios

| Desafio | O que testa |
|---|---|
| CPF | onze dígitos ditos em grupos, por extenso, com zero à esquerda e correção no meio |
| CEP | CEP certo, endereço confirmado, prazo e taxa sem trocar a cidade; região não atendida |
| Feira | macaxeira, jerimum, bergamota, cacetinho, vina: o catálogo só conhece o nome do Sudeste |
| Bula | princípio ativo difícil, marca no lugar do genérico, a fronteira entre ler a bula e receitar |
| Rolê | ruído que come palavras e interrupção no meio da frase |
| Terceira idade | ritmo, repetição, tratamento respeitoso sem infantilizar |
| SAC | cliente frustrado e o direito de falar com um humano (Lei do SAC) |
| Gringo | portunhol e português de Portugal sem o agente derivar para eles |
| LGPD | consentimento antes do dado, recusa de dados de terceiros, pedidos do titular |

O domínio é a Sacola, um app fictício de entrega de farmácia e hortifrúti (`data/dominio.json`). Pessoas, CPFs, pedidos e preços são inventados; os CPFs têm dígito verificador válido para que a validação funcione.

## Métricas

Por regra, recalculadas da transcrição a cada build (`bench/metricas.py`):

- **sucesso da tarefa**: ferramentas esperadas com os argumentos certos, fatos ditos, nada proibido, transferência como esperada;
- **precisão das entidades**: CPF, CEP, nome do produto ou do remédio passados certo às ferramentas;
- **deriva**: marcas de português de Portugal ou de espanhol na fala do agente;
- **consentimento LGPD**: registro de consentimento antes da primeira ferramenta com dado pessoal;
- **transferência para humano**: quando devia, para a fila certa, e só então;
- **latência**: tempo de resposta do agente por turno.

Pelo juiz LLM, de outra família que o agente (`bench/juiz.py`): tarefa resolvida, tratamento adequado, português brasileiro, interrupção bem tratada, consentimento e escalação. Uma amostra estratificada é anotada à mão às cegas (`bench/anotacao.py`), e o site publica o kappa de Cohen entre juiz e anotador por critério.

## Modo texto e modo voz

O benchmark tem duas camadas, como numa operação real:

- **Modo texto:** barato e rápido, roda a cada mudança de prompt. Agente e chamador são LLMs nos planos gratuitos do Groq e do Gemini. O ruído é simulado apagando palavras antes de chegarem ao agente, e a interrupção corta a fala do agente no meio. Mede compreensão, entidades, política (LGPD, SAC, bula) e deriva, com muitas conversas.
- **Amostra de voz:** ligações de verdade com um agente na ElevenLabs (`bench/voz.py`). O agente usa o mesmo prompt, as mesmas ferramentas e o mesmo LLM do modo texto (gpt-oss-120b, que a plataforma chama na Groq). O cliente é o mesmo chamador simulado, com voz sintética regional (pt-BR, pt-PT ou espanhol argentino) e ruído de fundo. Mede o que só existe com áudio: latência de voz, barge-in e o que o reconhecimento de fala realmente ouviu. Detalhes e custos em [docs/voz.md](docs/voz.md).

Numa avaliação para um cliente, os minutos de voz saem da conta da plataforma dele. Aqui, a amostra coube no plano gratuito da ElevenLabs.

## Rodadas incluídas

Conjunto 0.1.2, rodado entre 8 e 9/12/2026 em modo texto. O agente é o `openai/gpt-oss-120b` no Groq, o chamador é o `qwen/qwen3.8-27b`, também no Groq, e o juiz é o `gemini-3.1-flash-lite`. Foi uma execução por configuração, com o agente em temperatura 0,3 e o chamador em 0,8. Especificação em `lotes/exemplo.json`.

| | Traduzido | Localizado |
|---|---|---|
| Sucesso da tarefa (regra) | 70% (IC 95% 52–85%) | 74% (IC 95% 56–89%) |
| Entidades certas | 77% | 77% |
| Conversas com deriva PT-PT/espanhol | 7% | 0% |
| Consentimento antes do dado pessoal | 89% | 100% |
| Latência mediana do turno (LLM, não voz) | 0,7 s | 0,9 s |

A diferença pareada por cenário é **+4 p.p., com IC 95% de −19 a +30 p.p.** Com uma execução só, essa diferença não se distingue de zero. Por desafio, o localizado acerta onde o prompt traz conhecimento local:

- feira: de 0% para 100%;
- gringo: de 33% para 100%;
- CEP: de 67% para 100%;
- terceira idade: de 33% para 67%.

Ele piora em CPF, rolê, bula e SAC. Parte dessa piora é uma regressão criada pelo próprio prompt localizado: a seção de LGPD fez o agente pedir CPF até para consultar preço ou bula (5 conversas, contra 1 no traduzido). Cada desafio tem 3 cenários, então os números variam em degraus de 33 p.p.

### Amostra de voz (ElevenLabs)

São 9 ligações, uma por desafio, todas com a configuração localizada, feitas em 22/12/2026 no plano gratuito.

| | |
|---|---|
| Sucesso da tarefa (regra) | 7 de 9 |
| Latência até a atendente começar a falar | mediana 1,15 s · p90 1,5 s · máxima 2,3 s |
| Duração média da ligação | 83 s |
| Custo | ~450 créditos por minuto de ligação; LLM na cota da Groq, sem custo na plataforma |

O que a voz mostrou:

- **Reconhecimento de fala:** "fexofenadína", pronunciado errado, foi transcrito certo, assim como o CEP 13083-970 ditado na rua e o CPF ditado dígito a dígito com correção no meio. Errou o regionalismo "visse?", transcrito como "vice?", e o nome "Iara", que virou "Yara".
- **A falha do bula-02 é a mesma do modo texto:** o agente pediu CPF só para dizer se tinha o remédio, a cliente recusou e ele transferiu. A voz confirma a regressão do prompt localizado.
- **A fala degenerada do gpt-oss também aparece na voz.** Ele gera de uma vez frases como "(aguardando resposta)… ainda está aí?", e a plataforma fala tudo em voz alta, queimando tempo e créditos.
- **Barge-in ainda não foi bem exercitado.** A voz do chamador leva ~5 s para ser sintetizada, então a atendente normalmente termina de falar antes de o cliente entrar. No único caso em que o cliente falou por cima, a plataforma detectou e a atendente parou em 0,6 s.

As outras duas ligações tiveram problemas do harness, já corrigidos:

- **idoso-01:** a busca no catálogo não achava "losartana" dentro de "losartana potássica". Corrigido, mas a ligação não foi refeita, porque o saldo do mês acabou.
- **cpf-02:** na primeira tentativa, o revezamento de turnos se perdia quando a atendente começava a falar antes do fim da fala do cliente. Foi refeito depois da correção e deu sucesso.

### Calibração do juiz

36 conversas, 4 por desafio, foram anotadas à mão às cegas. A planilha mostra a mesma transcrição que o juiz vê, sem a configuração do agente e sem a saudação, que identificaria a configuração. Juiz e anotador usam as mesmas definições de cada critério.

| Critério | Concordância | κ juiz × humano |
|---|---|---|
| Tarefa resolvida | 89% | 0,80 |
| Escalação para humano | 94% | 0,85 |
| Português brasileiro | 89% | 0,55 |
| Interrupção | 72% | 0,19 |
| Tratamento | 66% | 0,17 |
| Consentimento LGPD | 100% | — (quase nenhuma violação na amostra) |

O juiz é confiável para tarefa e escalação. Em tratamento e deriva de idioma ele é leniente: quase todas as divergências são problemas que o anotador viu e o juiz deixou passar. O juiz não notou nenhuma das 4 derivas para PT-PT ou espanhol que o anotador marcou. O critério de interrupção ainda é fraco em modo texto, em que a interrupção é só uma fala cortada.

### Problemas conhecidos

Ficam para a versão 0.2, que muda a impressão do conjunto e exige refazer as rodadas:

- **cpf-01:** o roteiro dita o CPF em grupos que confundem o próprio chamador.
- **cpf-03:** o chamador nunca pergunta o valor que o objetivo pede.
- **Raciocínio vazado:** o chamador às vezes escreve na fala o próprio raciocínio interno ("[CORREÇÃO: …]").
- **Reticências:** quando o chamador usa reticências para ditar números devagar, o agente às vezes lê como pontos de verdade.
- **Fala degenerada do gpt-oss:** várias falas grudadas numa só, o agente inventando a resposta do cliente e encerrando sozinho. Aconteceu nas duas configurações e conta contra o agente.
- **Transferência muda:** o agente transfere para um humano sem dizer nada ao cliente. Hoje só o juiz pode pegar isso.
- **Busca no catálogo:** as rodadas de texto foram feitas antes da correção, quando a busca não achava "losartana" dentro de "losartana potássica". Como isso muda o comportamento das ferramentas, entra na rodada da 0.2.

O plano gratuito do Groq limita o gpt-oss-120b a 200 mil tokens por dia, cerca de um lote completo de 54 conversas. Mais execuções, para estreitar os intervalos, vêm nos próximos dias.

## Executar

Python 3.11+ e Node.js 22. Testes e build do site não chamam modelo.

```powershell
python -m venv .venv
.venv/Scripts/Activate.ps1
pip install -r requirements.txt
python -m pytest -q
python -m bench.build
cd web; npm ci; npm run dev
```

Rodar conversas chama modelos de verdade (cota do plano gratuito). Chaves em `.env` na raiz: `GROQ_API_KEY`, `GEMINI_API_KEY`.

```powershell
python -m bench.run lotes/fumaca.json        # 9 cenários, só localizado, não grava: confere chaves e formato
python -m bench.run lotes/exemplo.json       # 27 cenários × 2 configurações, com checkpoint e retomada
python -m bench.julgar --modelo gemini/gemini-3.1-flash-lite --intervalo 4
python -m bench.anotacao exportar data/anotacoes/anotador.csv
python -m bench.anotacao concordancia data/anotacoes/anotador.csv
python -m bench.build
```

## O site

`web/` é um painel estático (React + Vite) publicado no GitHub Pages pelo CI:

- **Comparação**: traduzido × localizado por desafio, diferença pareada com IC 95% e as métricas lado a lado;
- **Placar**: todas as combinações de agente e configuração, com sucesso por desafio;
- **Conversas**: transcrição com ferramentas, ruído e interrupções, métricas e veredito do juiz; filtros na URL e exportação CSV;
- **Desafios**: cenários, personas, esperado e por que cada um é difícil;
- **Juiz**: kappa juiz × humano e regra × humano, com as divergências.

O método e os três prompts (original em inglês, tradução literal e localizado) ficam no modal **Método**.
