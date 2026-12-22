# Fase de voz: plataforma e custo

O modo texto não mede o que só existe com áudio: latência até a primeira palavra, barge-in de verdade, reconhecimento de CPF falado com sotaque e ruído, e a pronúncia de nomes de remédio. Essa fase roda o mesmo conjunto numa plataforma de voz, numa amostra pequena para caber no crédito gratuito.

## Escolha: Vapi

Pesquisa de dezembro de 2026 (preços mudam; confira na hora de criar a conta):

| Plataforma | Gratuito | Depois |
|---|---|---|
| Vapi | crédito inicial de ~US$ 5 (algumas fontes dizem US$ 10) | US$ 0,05/min de plataforma + provedores |
| ElevenLabs Agents | 15 min/mês no plano Free | US$ 0,08/min extra |
| Retell | US$ 10 de crédito | a partir de US$ 0,07/min, ~US$ 0,11–0,15 realista |

A Vapi deixa usar chaves próprias dos provedores (Integrations no painel). Com chave própria, ela cobra só os US$ 0,05/min da plataforma, e o resto sai do plano de cada provedor:

- **LLM**: Groq, com a mesma chave do modo texto (plano gratuito);
- **STT**: Deepgram, com crédito de cadastro, modelo com `pt-BR`;
- **TTS**: Azure Speech, com camada gratuita mensal e vozes `pt-BR` neurais;
- **transporte**: chamada web ou WebSocket, sem número de telefone, para não pagar telefonia.

Com ~US$ 5, dá uns 100 minutos de plataforma. Uma amostra de 1 cenário por desafio × 2 configurações são 18 chamadas de ~1,5 min, cerca de 27 min (US$ 1,35), e sobra crédito para refazer.

## O que falta implementar

1. `bench/plataformas/vapi.py`: criar ou atualizar dois assistentes (traduzido e localizado) pela API da Vapi a partir de `data/agentes/`, com as mesmas oito ferramentas.
2. As ferramentas precisam de um endpoint que a Vapi chame (`server.url`). Para rodar local, um servidor HTTP mínimo sobre `bench.dominio.executar` exposto por túnel. Isso precisa ser verificado na documentação atual antes de escrever.
3. O chamador em áudio: a fala do chamador simulado vira áudio por TTS com voz da região da persona, com ruído de fundo mixado pela intensidade `ruido`, e é enviada pelo transporte WebSocket. A transcrição e os eventos da chamada voltam pela API da Vapi e são gravados no mesmo formato de conversa, com `plataforma: "vapi"`.
4. Métricas novas só da voz: tempo até a primeira palavra do agente, se ele parou de falar quando o chamador entrou por cima, e a taxa de erro do STT nos dígitos.

O esquema da rodada já tem `plataforma`, então rodadas de voz e de texto convivem no mesmo placar.

## Fontes

- [Vapi: provider keys](https://docs.vapi.ai/customization/provider-keys)
- [Vapi pricing breakdown (voiceai.guide)](https://voiceai.guide/vapi-review/pricing)
- [Vapi: crédito de US$ 5 (omidsaffari.com)](https://omidsaffari.com/blog/vapi-pricing)
- [ElevenLabs Agents pricing 2026 (stork.ai)](https://www.stork.ai/blog/elevenlabs-agents-pricing-2026)
- [Retell AI pricing (conversiongems)](https://www.conversiongems.com/tools/retell-2cb43)
