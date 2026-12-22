# Amostra de voz: ElevenLabs

O modo texto não mede o que só existe com áudio: latência até a primeira palavra, barge-in, reconhecimento de CPF falado com sotaque e ruído, pronúncia de nomes de remédio. A amostra de voz roda os mesmos cenários numa plataforma real, em poucas ligações.

## Como funciona

```powershell
python -m bench.voz saldo                                    # créditos usados no ciclo
python -m bench.voz sincronizar                              # cria ou atualiza secret, ferramentas e agentes
python -m bench.voz ligar --config localizado --cenarios cpf-02 --confirmar --gravar
```

- **Agente:** criado pela API com o prompt e a saudação de `data/agentes/` e a voz "River", a única neutra verificada em português entre as vozes padrão; não há voz brasileira. A autenticação fica ligada, para ninguém ligar para o agente com o id. Os ids ficam em `data/agentes/elevenlabs.json`, fora do git.
- **LLM:** o mesmo do modo texto (`openai/gpt-oss-120b`), configurado como "custom LLM" apontando para a API compatível com OpenAI da Groq. A chave da Groq fica guardada como *secret* na conta ElevenLabs. O LLM não é cobrado pela plataforma; gasta a cota da Groq.
- **Ferramentas:** as oito da Sacola, como *client tools*. A plataforma pede pela conexão WebSocket, `bench.voz` executa `dominio.executar` localmente e devolve o resultado. Não precisa de servidor público.
- **Chamador:** o mesmo LLM com persona do modo texto. A fala vira áudio com o edge-tts (vozes neurais da Microsoft, gratuito, sem gastar créditos da ElevenLabs), com velocidade por persona e ruído de fundo misturado na intensidade `ruido`. É enviada em quadros de 100 ms, em tempo real, como um microfone.
- **Gravação:** com `--gravar`, cada ligação vira um WAV em `data/audio/` (fora do git), com as duas vozes na linha do tempo em que se ouviram.

## O que é medido a mais

Fica gravado em `conversa["voz"]` de cada rodada em `data/resultados/voz/`:

- **`latencias`:** do fim da fala do cliente ao primeiro áudio da atendente, por turno.
- **`barge_in`:** quando o cliente fala por cima, se a plataforma detectou a interrupção e em quantos segundos.
- **`atendente_cortou_cliente`:** quantas vezes a atendente começou a falar antes de o cliente terminar.
- **`ouvido`** em cada fala do cliente: o que o reconhecimento de fala da plataforma transcreveu.
- **`creditos`:** o custo da ligação, lido da própria conversa na API. O contador da assinatura atrasa alguns minutos.

As métricas por regra (`bench.metricas`) valem igual para as conversas de voz.

## Custo

No plano gratuito são 10.000 créditos por mês, compartilhados por tudo na ElevenLabs. Uma ligação de agente custou **~450 créditos por minuto**, quase tudo pelo minuto de voz; o LLM próprio sai de graça. As 9 ligações da amostra levaram 83 s em média.

Proteções do `bench.voz`:

- nada liga sem `--confirmar`;
- o saldo é conferido antes de cada ligação, e o script para se restar menos de 1.500 créditos;
- cada ligação tem teto de 150 s.

## Limitações conhecidas

- **Barge-in pouco exercitado:** sintetizar a fala do chamador leva ~5 s, então ele raramente entra por cima da atendente. Gerar a fala de interrupção em paralelo com a fala da atendente resolveria.
- **Turnos longos:** a fala degenerada do gpt-oss ("(aguardando resposta)… ainda está aí?") é falada em voz alta e alonga as ligações.
- **Sem comparação em voz:** o saldo gratuito não cobre comparar traduzido × localizado em voz; essa comparação fica no modo texto.

## Plataformas consideradas

Preços de dezembro de 2026:

| Plataforma | Gratuito |
|---|---|
| ElevenLabs Agents (escolhida) | 10.000 créditos/mês, cerca de 20 minutos de agente |
| Vapi | crédito inicial de ~US$ 5; com chaves próprias, US$ 0,05/min de plataforma |
| Retell | US$ 10 de crédito |

## Fontes

- [ElevenLabs Agents WebSocket API](https://elevenlabs.io/docs/agents-platform/api-reference/agents-platform/websocket)
- [ElevenLabs custom LLM](https://elevenlabs.io/docs/agents-platform/customization/llm/custom-llm)
- [ElevenLabs client tools](https://elevenlabs.io/docs/agents-platform/customization/tools/client-tools)
- [ElevenLabs pricing](https://elevenlabs.io/pricing)
- [Vapi: provider keys](https://docs.vapi.ai/customization/provider-keys)
