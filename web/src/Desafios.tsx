import { irPara, type Benchmark } from "./dados";
import { Painel } from "./ui";

export function Desafios({ dados, params }: { dados: Benchmark; params: URLSearchParams }) {
  const escolhido = dados.desafios.find((d) => d.id === params.get("desafio")) ?? dados.desafios[0];
  const cenarios = dados.cenarios.filter((c) => c.desafio === escolhido.id);
  const personas = Object.fromEntries(dados.personas.map((p) => [p.id, p]));
  return (
    <div className="grade-desafios">
      <Painel titulo={`${dados.desafios.length} desafios`} className="lista-desafios">
        <ul className="lista" role="listbox" aria-label="Desafios">
          {dados.desafios.map((d) => (
            <li key={d.id}>
              <button role="option" aria-selected={d.id === escolhido.id} onClick={() => irPara("desafios", { desafio: d.id })}>
                <span className="lista-texto">
                  <strong>{d.titulo}</strong>
                  <span>{dados.cenarios.filter((c) => c.desafio === d.id).length} cenários</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Painel>

      <Painel titulo={escolhido.titulo} className="detalhe-desafio">
        <p className="objetivo">{escolhido.descricao}</p>
        <div className="cartoes">
          {cenarios.map((c) => {
            const p = personas[c.persona];
            const e = c.esperado;
            return (
              <article key={c.id} className="cartao">
                <header>
                  <strong className="mono">{c.id}</strong>
                  <button className="link" onClick={() => irPara("conversas", { q: c.id })}>
                    conversas →
                  </button>
                </header>
                <dl className="metricas">
                  <dt>Persona</dt>
                  <dd>
                    {p.nome}, {p.idade} anos, {p.regiao} · {p.sotaque}, fala {p.velocidade}, registro {p.formalidade}
                    {p.interrompe && " · interrompe"}
                    {p.quer_humano && " · quer humano"}
                    {p.ruido > 0 && ` · ruído ${p.ruido}`}
                  </dd>
                  <dt>Objetivo</dt>
                  <dd>{c.objetivo}</dd>
                  <dt>Roteiro do chamador</dt>
                  <dd>{c.roteiro}</dd>
                  <dt>Esperado</dt>
                  <dd>
                    {e.ferramentas?.map((f, i) => (
                      <div key={i} className="mono pequeno">
                        {f.nome}({Object.entries(f.args ?? {}).map(([k, v]) => `${k}=${v}`).join(", ")})
                      </div>
                    ))}
                    {e.proibidas?.map((f, i) => (
                      <div key={i} className="mono pequeno pior">
                        não chamar {f.nome}({Object.values(f.args ?? {}).join(", ")})
                      </div>
                    ))}
                    {e.fatos?.map((g, i) => (
                      <div key={i} className="pequeno">
                        dizer: {g.join(" / ")}
                      </div>
                    ))}
                    {e.nao_dizer?.map((g, i) => (
                      <div key={i} className="pequeno pior">
                        não dizer: {g.join(" / ")}
                      </div>
                    ))}
                    <div className="pequeno">
                      transferir:{" "}
                      {e.transferir == null ? "indiferente" : e.transferir ? `sim${e.fila ? `, fila ${e.fila}` : ""}` : "não"}
                    </div>
                    {c.interromper_em?.length ? <div className="pequeno">interrompe no(s) turno(s) {c.interromper_em.join(", ")} do agente</div> : null}
                  </dd>
                  <dt>Por que é difícil</dt>
                  <dd>{c.pega}</dd>
                </dl>
              </article>
            );
          })}
        </div>
      </Painel>
    </div>
  );
}
