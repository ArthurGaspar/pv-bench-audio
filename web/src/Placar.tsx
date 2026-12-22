import { curto, irPara, pct, seg, type Benchmark } from "./dados";
import { Painel, SemRodadas } from "./ui";

export function Placar({ dados }: { dados: Benchmark }) {
  if (!dados.placar.length) return <SemRodadas />;
  const titulo = (id: string) => dados.configs.find((c) => c.id === id)?.titulo ?? id;
  return (
    <div className="coluna">
      <Painel titulo={`Placar · ${dados.placar.length} combinações de agente e configuração`}>
        <div className="rolagem">
          <table className="tabela densa">
            <thead>
              <tr>
                <th>#</th>
                <th>plataforma</th>
                <th>modelo do agente</th>
                <th>configuração</th>
                <th className="num">sucesso</th>
                <th className="num">IC 95%</th>
                <th className="num">entidades</th>
                <th className="num">deriva</th>
                <th className="num">consent.</th>
                <th className="num">transf.</th>
                <th className="num">latência</th>
                <th className="num">p90</th>
                <th className="num">exec.</th>
              </tr>
            </thead>
            <tbody>
              {dados.placar.map((p, i) => (
                <tr key={p.chave} className="clicavel" onClick={() => irPara("conversas", { modelo: p.modelo, config: p.config })}>
                  <td className="mono">{i + 1}</td>
                  <td>{p.plataforma}</td>
                  <td className="mono">{curto(p.modelo)}</td>
                  <td>{titulo(p.config)}</td>
                  <td className="num forte">
                    <Barra v={p.sucesso} /> {pct(p.sucesso)}
                  </td>
                  <td className="num">{p.ic95 ? `${pct(p.ic95[0])}–${pct(p.ic95[1])}` : "—"}</td>
                  <td className="num">{pct(p.entidades)}</td>
                  <td className="num">{pct(p.deriva.taxa)}</td>
                  <td className="num">{pct(p.consentimento.taxa)}</td>
                  <td className="num">{pct(p.transferencia.taxa)}</td>
                  <td className="num">{seg(p.latencia)}</td>
                  <td className="num">{seg(p.latenciaP90)}</td>
                  <td className="num">{p.execucoes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Painel>
      <Painel titulo="Sucesso por desafio">
        <div className="rolagem">
          <table className="tabela densa">
            <thead>
              <tr>
                <th>agente · configuração</th>
                {dados.desafios.map((d) => (
                  <th key={d.id} className="num" title={d.descricao}>
                    {d.id}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {dados.placar.map((p) => (
                <tr key={p.chave}>
                  <td className="mono">
                    {curto(p.modelo)} · {p.config}
                  </td>
                  {dados.desafios.map((d) => {
                    const v = p.porDesafio[d.id];
                    return (
                      <td
                        key={d.id}
                        className="num celula clicavel"
                        style={{ "--v": v ?? 0 } as React.CSSProperties}
                        onClick={() => irPara("conversas", { modelo: p.modelo, config: p.config, desafio: d.id })}
                        title={`${d.titulo}: ${pct(v)}`}
                      >
                        {pct(v)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="nota">
          Latência em modo texto é o tempo de resposta do LLM do agente por turno, ferramentas incluídas; não é a latência de voz.
          Deriva é a fração de conversas com alguma marca de português de Portugal ou de espanhol na fala do agente.
        </p>
      </Painel>
    </div>
  );
}

function Barra({ v }: { v: number }) {
  return (
    <span className="barra-mini" aria-hidden="true">
      <span style={{ width: `${v * 100}%` }} />
    </span>
  );
}
