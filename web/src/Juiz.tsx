import { pct, ROTULO_CRITERIO, type Benchmark, type Resumo } from "./dados";
import { Painel, Vazio } from "./ui";

/** Leitura usual do kappa (Landis e Koch), só como orientação. */
function faixa(k: number | null) {
  if (k == null) return "—";
  if (k < 0.2) return "fraca";
  if (k < 0.4) return "razoável";
  if (k < 0.6) return "moderada";
  if (k < 0.8) return "substancial";
  return "quase perfeita";
}

export function Juiz({ dados }: { dados: Benchmark }) {
  const cal = dados.calibracao;
  if (!cal || !cal.anotadas)
    return (
      <Vazio titulo="Juiz ainda não calibrado">
        <p>
          A concordância entre o juiz LLM e a anotação humana às cegas aparece aqui depois que uma planilha preenchida estiver em
          data/anotacoes.
        </p>
        <pre className="comando">
          python -m bench.anotacao exportar data/anotacoes/anotador.csv{"\n"}# preencher sim / nao / na em cada critério{"\n"}python -m bench.anotacao concordancia data/anotacoes/anotador.csv{"\n"}python -m bench.build
        </pre>
      </Vazio>
    );
  return (
    <div className="coluna">
      <Painel titulo={`Calibração · ${cal.anotadas} conversas anotadas às cegas · juiz ${cal.modelosJuiz.join(", ") || "—"}`}>
        <div className="rolagem">
          <table className="tabela">
            <thead>
              <tr>
                <th>critério</th>
                <th className="num">n</th>
                <th className="num">concordância</th>
                <th className="num">κ juiz × humano</th>
                <th>leitura</th>
                <th className="num">κ regra × humano</th>
              </tr>
            </thead>
            <tbody>
              {cal.criterios.map((c) => (
                <tr key={c.id} title={c.pergunta}>
                  <td>{ROTULO_CRITERIO[c.id] ?? c.id}</td>
                  <td className="num">{c.juiz.n}</td>
                  <td className="num">{pct(c.juiz.concordancia)}</td>
                  <td className="num forte">{kappa(c.juiz)}</td>
                  <td>{faixa(c.juiz.kappa)}</td>
                  <td className="num">{c.regra ? `${kappa(c.regra)} (n ${c.regra.n})` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="nota">
          Kappa de Cohen sobre sim / não / não se aplica. A planilha mostra a mesma transcrição que o juiz vê, sem a configuração
          do agente, sem o veredito do juiz e sem as métricas. "Regra × humano" compara o anotador com a métrica determinística
          equivalente (sucesso, ordem do consentimento, transferência esperada). Kappa baixo com concordância alta indica que um
          valor domina a amostra. Planilhas: {cal.planilhas.join(", ")}.
        </p>
      </Painel>
      {cal.divergencias.length > 0 && (
        <Painel titulo={`${cal.divergencias.length} divergências humano × juiz`}>
          <div className="rolagem">
            <table className="tabela densa">
              <thead>
                <tr>
                  <th>ref</th>
                  <th>cenário</th>
                  <th>critério</th>
                  <th>humano</th>
                  <th>juiz</th>
                  <th>observação</th>
                </tr>
              </thead>
              <tbody>
                {cal.divergencias.map((d, i) => (
                  <tr key={i}>
                    <td className="mono">{d.ref}</td>
                    <td className="mono">{d.cenario}</td>
                    <td>{ROTULO_CRITERIO[d.criterio] ?? d.criterio}</td>
                    <td>{d.humano}</td>
                    <td>{d.juiz}</td>
                    <td>{d.observacao}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Painel>
      )}
    </div>
  );
}

function kappa(r: Resumo) {
  return r.kappa == null ? "—" : r.kappa.toFixed(2).replace(".", ",");
}
