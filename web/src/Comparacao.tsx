import { useState } from "react";
import { corConfig, curto, irPara, ORDEM_CONFIGS, pct, pp, ROTULO_CRITERIO, seg, type Benchmark, type LinhaPlacar } from "./dados";
import { Painel, SemRodadas } from "./ui";

const LARGURA = 560;
const ESQ = 150;
const DIR = 70;
const LINHA = 34;

type Comp = Benchmark["comparacoes"][number];

export function Comparacao({ dados, params }: { dados: Benchmark; params: URLSearchParams }) {
  const comps = dados.comparacoes;
  if (!comps.length) return <SemRodadas />;
  const agentes = [...new Set(comps.map((c) => `${c.plataforma}/${c.modelo}`))];
  const agente = agentes.includes(params.get("agente") ?? "") ? params.get("agente")! : agentes[0];
  const doAgente = comps.filter((c) => `${c.plataforma}/${c.modelo}` === agente);
  // Por padrão, o último passo do ciclo que existe (v1 → v2), que é o que conta a história.
  const par = doAgente.find((c) => `${c.base}>${c.alvo}` === params.get("par")) ?? doAgente.find((c) => c.base === "localizado") ?? doAgente[0];
  const linhas = ORDEM_CONFIGS.map((id) => dados.placar.find((p) => `${p.plataforma}/${p.modelo}` === agente && p.config === id)).filter(
    (p): p is LinhaPlacar => !!p,
  );
  const titulo = (id: string) => dados.configs.find((c) => c.id === id)?.titulo ?? id;
  const linha = (id: string) => linhas.find((l) => l.config === id)!;
  const base = linha(par.base);
  const alvo = linha(par.alvo);
  const ir = (mudanca: Record<string, string>) => irPara("comparacao", { agente, par: `${par.base}>${par.alvo}`, ...mudanca });

  return (
    <div className="grade-comparacao">
      <div className="faixa-filtros">
        {agentes.length > 1 && (
          <label>
            agente
            <select value={agente} onChange={(e) => irPara("comparacao", { agente: e.target.value })}>
              {agentes.map((a) => (
                <option key={a} value={a}>
                  {a.split("/")[0]} · {curto(a)}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className="pares" role="radiogroup" aria-label="Comparação">
          {doAgente.map((c) => (
            <button
              key={`${c.base}>${c.alvo}`}
              role="radio"
              aria-checked={c === par}
              onClick={() => ir({ par: `${c.base}>${c.alvo}` })}
            >
              <i className={`ponto ${corConfig(c.base)}`} /> {titulo(c.base)} → <i className={`ponto ${corConfig(c.alvo)}`} /> {titulo(c.alvo)}
            </button>
          ))}
        </div>
        <span className="legenda">
          {linhas.map((l) => (
            <span key={l.config}>
              <i className={`ponto ${corConfig(l.config)}`} /> {titulo(l.config)}
            </span>
          ))}
        </span>
      </div>

      <div className="tiles">
        <Tile rotulo={`sucesso · ${titulo(par.base)}`} valor={pct(base.sucesso)} detalhe={ic(base)} />
        <Tile rotulo={`sucesso · ${titulo(par.alvo)}`} valor={pct(alvo.sucesso)} detalhe={ic(alvo)} />
        <Tile
          rotulo={`diferença pareada · ${par.melhorou} ↑ ${par.piorou} ↓`}
          valor={pp(par.diferenca)}
          detalhe={par.ic95 ? `IC 95% ${pp(par.ic95[0])} a ${pp(par.ic95[1])}` : ""}
        />
        <Tile
          rotulo="pediu CPF sem precisar"
          valor={linhas.map((l) => (l.cpfSemPrecisar.taxa == null ? "—" : `${Math.round(l.cpfSemPrecisar.taxa * l.cpfSemPrecisar.n)}`)).join(" → ")}
          detalhe={`de ${linhas[0]?.cpfSemPrecisar.n ?? 0} cenários que dispensam CPF · ${linhas.map((l) => titulo(l.config)).join(" → ")}`}
          destaque
        />
      </div>

      <Painel titulo="Sucesso da tarefa por desafio" className="painel-grafico">
        <Pontos par={par} linhas={linhas} dados={dados} titulo={titulo} />
      </Painel>

      <Painel titulo="Métricas por configuração">
        <TabelaMetricas linhas={linhas} base={base} alvo={alvo} titulo={titulo} />
      </Painel>
    </div>
  );
}

function ic(l: LinhaPlacar) {
  return l.ic95 ? `IC 95% ${pct(l.ic95[0])}–${pct(l.ic95[1])} · ${l.execucoes}× execução` : "";
}

function Tile({ rotulo, valor, detalhe, destaque }: { rotulo: string; valor: string; detalhe: string; destaque?: boolean }) {
  return (
    <div className={`tile ${destaque ? "destaque" : ""}`}>
      <span className="tile-rotulo">{rotulo}</span>
      <strong>{valor}</strong>
      <span className="tile-detalhe">{detalhe}</span>
    </div>
  );
}

/** Um ponto por configuração em cada desafio, na mesma escala de 0 a 100%. A coluna da direita é a diferença do par escolhido. */
function Pontos({ par, linhas, dados, titulo }: { par: Comp; linhas: LinhaPlacar[]; dados: Benchmark; titulo: (id: string) => string }) {
  const [foco, setFoco] = useState<string | null>(null);
  const x = (v: number) => ESQ + v * (LARGURA - ESQ - DIR);
  const altura = dados.desafios.length * LINHA + 40;
  const valor = (l: LinhaPlacar, desafio: string) => l.porDesafio[desafio] ?? 0;
  return (
    <figure className="halteres">
      <svg viewBox={`0 0 ${LARGURA} ${altura}`} role="img" aria-label={`Sucesso por desafio: ${linhas.map((l) => titulo(l.config)).join(", ")}`}>
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line className="grade" x1={x(t)} x2={x(t)} y1={14} y2={altura - 22} />
            <text className="eixo" x={x(t)} y={altura - 6} textAnchor="middle">
              {t * 100}%
            </text>
          </g>
        ))}
        <text className="eixo" x={LARGURA - DIR + 10} y={8}>
          {titulo(par.alvo).replace("Localizado ", "")} − {titulo(par.base).replace("De fábrica, ", "").replace("Localizado ", "")}
        </text>
        {dados.desafios.map((d, i) => {
          const y = 28 + i * LINHA;
          const vs = linhas.map((l) => valor(l, d.id));
          const dif = valor(linhas.find((l) => l.config === par.alvo)!, d.id) - valor(linhas.find((l) => l.config === par.base)!, d.id);
          return (
            <g
              key={d.id}
              className={`linha-halter ${foco === d.id ? "foco" : ""}`}
              onMouseEnter={() => setFoco(d.id)}
              onMouseLeave={() => setFoco(null)}
              onClick={() => irPara("conversas", { desafio: d.id })}
            >
              <title>{`${d.titulo}: ${linhas.map((l) => `${titulo(l.config)} ${pct(valor(l, d.id))}`).join(" · ")}`}</title>
              <rect className="alvo-hover" x={0} y={y - LINHA / 2} width={LARGURA} height={LINHA} />
              <text className="rotulo" x={ESQ - 12} y={y + 4} textAnchor="end">
                {d.titulo.replace("Desafio ", "").replace(/^d[aoe] /, "")}
              </text>
              <line className="haste" x1={x(Math.min(...vs))} x2={x(Math.max(...vs))} y1={y} y2={y} />
              {linhas.map((l, j) => {
                // Pontos no mesmo valor se deslocam um pouco na vertical para não se esconderem.
                const iguais = linhas.slice(0, j).filter((o) => valor(o, d.id) === valor(l, d.id)).length;
                return <circle key={l.config} className={`marca ${corConfig(l.config)}`} cx={x(valor(l, d.id))} cy={y + (iguais ? iguais * 5 - 2.5 : 0)} r={5} />;
              })}
              <text className="valor" x={LARGURA - DIR + 10} y={y + 4}>
                {pp(dif)}
              </text>
            </g>
          );
        })}
      </svg>
      <figcaption>Cada cenário vale a média das execuções; cada desafio tem 3 cenários. Clique num desafio para abrir as conversas.</figcaption>
    </figure>
  );
}

type Linha = [rotulo: string, valores: (number | null)[], formato: (v: number | null) => string, maiorMelhor: boolean | null];

function TabelaMetricas({ linhas, base, alvo, titulo }: { linhas: LinhaPlacar[]; base: LinhaPlacar; alvo: LinhaPlacar; titulo: (id: string) => string }) {
  const iBase = linhas.indexOf(base);
  const iAlvo = linhas.indexOf(alvo);
  const tabela: Linha[] = [
    ["Sucesso da tarefa", linhas.map((l) => l.sucesso), (v) => pct(v), true],
    ["Pediu CPF sem precisar", linhas.map((l) => l.cpfSemPrecisar.taxa), (v) => pct(v), false],
    ["Entidades certas", linhas.map((l) => l.entidades), (v) => pct(v), true],
    ["Deriva PT-PT/ES", linhas.map((l) => l.deriva.taxa), (v) => pct(v), false],
    ["Consentimento antes do dado", linhas.map((l) => l.consentimento.taxa), (v) => pct(v), true],
    ["Transferência correta", linhas.map((l) => l.transferencia.taxa), (v) => pct(v), true],
    ["Latência mediana do turno", linhas.map((l) => l.latencia), (v) => seg(v), null],
    ...Object.keys(base.juiz).map((k): Linha => [`Juiz · ${ROTULO_CRITERIO[k] ?? k}`, linhas.map((l) => l.juiz[k]?.taxa ?? null), (v) => pct(v), true]),
  ];
  return (
    <div className="rolagem">
      <table className="tabela">
        <thead>
          <tr>
            <th>métrica</th>
            {linhas.map((l) => (
              <th key={l.config} className="num">
                <i className={`ponto ${corConfig(l.config)}`} /> {titulo(l.config)}
              </th>
            ))}
            <th className="num">par escolhido</th>
          </tr>
        </thead>
        <tbody>
          {tabela.map(([rotulo, valores, formato, maiorMelhor]) => {
            const a = valores[iBase];
            const b = valores[iAlvo];
            const d = a == null || b == null ? null : b - a;
            const classe = d == null || maiorMelhor == null || Math.abs(d) < 0.005 ? "" : (d > 0) === maiorMelhor ? "melhor" : "pior";
            return (
              <tr key={rotulo} className={rotulo === "Pediu CPF sem precisar" ? "linha-destaque" : ""}>
                <td>{rotulo}</td>
                {valores.map((v, j) => (
                  <td key={j} className="num">
                    {formato(v)}
                  </td>
                ))}
                <td className={`num ${classe}`}>{d == null || maiorMelhor == null ? "—" : Math.abs(d) < 0.005 ? "=" : `${d > 0 ? "▲" : "▼"} ${pp(d)}`}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="nota">
        Regras recalculadas da transcrição a cada build. "Pediu CPF sem precisar" conta, nos cenários de preço, estoque, bula e
        cobertura de CEP, os pedidos de CPF ou de consentimento feitos antes de o agente responder. As linhas "Juiz" são a fração de
        "sim" do juiz LLM; a concordância dele com anotação humana está na vista Juiz.
      </p>
    </div>
  );
}
