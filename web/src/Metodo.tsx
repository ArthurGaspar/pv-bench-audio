import { useEffect, useRef, useState } from "react";
import type { Benchmark } from "./dados";

export function Metodo({ dados, fechar }: { dados: Benchmark; fechar: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const abas = ["Método", ...dados.configs.map((c) => c.id), ...(dados.configs.some((c) => c.original) ? ["original"] : [])];
  const [aba, setAba] = useState("Método");
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  const original = dados.configs.find((c) => c.original);
  const config = dados.configs.find((c) => c.id === aba);

  return (
    <dialog ref={ref} className="modal" onClose={fechar} onClick={(e) => e.target === ref.current && fechar()}>
      <header className="modal-topo">
        <div className="abas" role="tablist">
          {abas.map((a) => (
            <button key={a} role="tab" aria-selected={aba === a} onClick={() => setAba(a)}>
              {a === "original" ? "original em inglês" : (dados.configs.find((c) => c.id === a)?.titulo ?? a)}
            </button>
          ))}
        </div>
        <button className="botao icone" onClick={fechar} aria-label="Fechar">
          ×
        </button>
      </header>
      <div className="modal-corpo">
        {aba === "Método" && <TextoMetodo dados={dados} />}
        {config && (
          <>
            <p className="objetivo">{config.descricao}</p>
            <p className="mono pequeno">saudação: {config.saudacao}</p>
            <pre className="prompt">{config.prompt}</pre>
          </>
        )}
        {aba === "original" && original && <pre className="prompt">{original.original}</pre>}
      </div>
    </dialog>
  );
}

function TextoMetodo({ dados }: { dados: Benchmark }) {
  return (
    <div className="texto">
      <h3>Conversa</h3>
      <p>
        Cada cenário é uma ligação entre o agente (um LLM com o prompt de uma configuração e oito ferramentas sobre uma base fictícia
        de farmácia e hortifrúti) e um chamador simulado (outro LLM, com persona e roteiro). As duas configurações usam o mesmo
        modelo, as mesmas ferramentas e os mesmos cenários; só o prompt muda. O catálogo conhece só o nome do Sudeste de cada
        produto e o princípio ativo de cada remédio.
      </p>
      <p>
        Em modo texto não há áudio. O ruído de fundo é simulado apagando palavras da fala do chamador antes de chegar ao agente
        (semente fixa por cenário, execução e turno), e a interrupção corta a fala do agente perto de 40% nos turnos marcados no
        cenário. Sotaque e velocidade aparecem só na escolha de palavras. Latência é o tempo do LLM por turno, não a latência de voz.
      </p>
      <h3>Métricas por regra</h3>
      <p>
        Recalculadas da transcrição a cada build. Sucesso exige todas as ferramentas esperadas com os argumentos certos, todos os
        fatos ditos, nenhuma ferramenta proibida, nada do que não podia ser dito e transferência como esperada. Entidades é a
        fração dos argumentos esperados (CPF, CEP, nome) passados certo. Deriva procura marcas de português de Portugal e de
        espanhol na fala do agente. Consentimento confere se o registro veio antes da primeira ferramenta com dado pessoal.
      </p>
      <h3>Juiz e calibração</h3>
      <p>
        Um LLM de outra família lê a mesma transcrição, sem saber a configuração, e responde seis critérios com sim, não ou não se
        aplica. Uma amostra estratificada por desafio é anotada à mão às cegas; a vista Juiz publica o kappa de Cohen entre juiz e
        anotador, critério por critério, e entre anotador e as regras equivalentes.
      </p>
      <h3>Incerteza</h3>
      <p>
        O IC 95% do sucesso vem de bootstrap sobre os cenários (2000 reamostras, semente fixa). A diferença localizado − traduzido é
        pareada por cenário. Com {dados.cenarios.length} cenários, um cenário vale {(100 / dados.cenarios.length).toFixed(1).replace(".", ",")} p.p.
      </p>
      <h3>Reprodução</h3>
      <p>
        Conjunto {dados.conjunto.versao}, impressão <code>{dados.conjunto.impressao.slice(0, 23)}…</code>. Rodadas com conjunto ou
        prompt diferentes dos atuais são recusadas no build.
      </p>
    </div>
  );
}
