import { useState } from "react";
import { curto, irPara, pct, pp, ROTULO_CRITERIO, seg, type Benchmark, type LinhaPlacar } from "./dados";
import { Painel, SemRodadas } from "./ui";

const LARGURA = 560;
const ESQ = 150;
const DIR = 70;
const LINHA = 34;

export function Comparacao({ dados, params }: { dados: Benchmark; params: URLSearchParams }) {
  const comps = dados.comparacoes;
  if (!comps.length) return <SemRodadas />;
  const escolhida = comps.find((c) => `${c.plataforma}/${c.modelo}` === params.get("agente")) ?? comps[0];
  const linha = (config: string) =>
    dados.placar.find((p) => p.plataforma === escolhida.plataforma && p.modelo === escolhida.modelo && p.config === config)!;
  const base = linha(escolhida.base);
  const alvo = linha(escolhida.alvo);
  const titulo = (id: string) => dados.configs.find((c) => c.id === id)?.titulo ?? id;

  return (
    <div className="grade-comparacao">
      <div className="faixa-filtros">
        <label>
          agente
          <select
            value={`${escolhida.plataforma}/${escolhida.modelo}`}
            onChange={(e) => irPara("comparacao", { agente: e.target.value })}
          >
            {comps.map((c) => (
              <option key={`${c.plataforma}/${c.modelo}`} value={`${c.plataforma}/${c.modelo}`}>
                {c.plataforma} · {curto(c.modelo)}
              </option>
            ))}
          </select>
        </label>
        <span className="legenda">
          <i className="ponto base" /> {titulo(escolhida.base)}
          <i className="ponto alvo" /> {titulo(escolhida.alvo)}
        </span>
      </div>

      <div className="tiles">
        <Tile rotulo={`sucesso · ${titulo(escolhida.base)}`} valor={pct(base.sucesso)} detalhe={ic(base)} />
        <Tile rotulo={`sucesso · ${titulo(escolhida.alvo)}`} valor={pct(alvo.sucesso)} detalhe={ic(alvo)} />
        <Tile
          rotulo="diferença pareada por cenário"
          valor={pp(escolhida.diferenca)}
          detalhe={escolhida.ic95 ? `IC 95% ${pp(escolhida.ic95[0])} a ${pp(escolhida.ic95[1])}` : ""}
          destaque
        />
        <Tile rotulo="cenários" valor={`${escolhida.melhorou} ↑ · ${escolhida.piorou} ↓`} detalhe={`de ${base.cenarios}; o resto empatou`} />
      </div>

      <Painel titulo="Sucesso da tarefa por desafio" className="painel-grafico">
        <Halteres comp={escolhida} dados={dados} />
      </Painel>

      <Painel titulo="Métricas lado a lado">
        <TabelaMetricas base={base} alvo={alvo} tituloBase={titulo(escolhida.base)} tituloAlvo={titulo(escolhida.alvo)} />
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

/** Halteres: um traço por desafio, do traduzido ao localizado, na mesma escala de 0 a 100%. */
function Halteres({ comp, dados }: { comp: Benchmark["comparacoes"][number]; dados: Benchmark }) {
  const [foco, setFoco] = useState<string | null>(null);
  const x = (v: number) => ESQ + v * (LARGURA - ESQ - DIR);
  const altura = dados.desafios.length * LINHA + 40;
  return (
    <figure className="halteres">
      <svg viewBox={`0 0 ${LARGURA} ${altura}`} role="img" aria-label="Sucesso por desafio, configuração traduzida contra localizada">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line className="grade" x1={x(t)} x2={x(t)} y1={14} y2={altura - 22} />
            <text className="eixo" x={x(t)} y={altura - 6} textAnchor="middle">
              {t * 100}%
            </text>
          </g>
        ))}
        {(() => {
          // Rótulo direto das duas séries, sobre a primeira linha.
          const v = comp.porDesafio[dados.desafios[0].id] ?? {};
          const a = v[comp.base] ?? 0;
          const b = v[comp.alvo] ?? 0;
          const perto = Math.abs(x(a) - x(b)) < 70;
          return (
            <g className="rotulo-serie">
              <text x={x(a)} y={8} textAnchor={perto && a <= b ? "end" : "middle"}>{comp.base}</text>
              <text x={x(b)} y={8} textAnchor={perto && b < a ? "end" : perto ? "start" : "middle"}>{comp.alvo}</text>
            </g>
          );
        })()}
        {dados.desafios.map((d, i) => {
          const v = comp.porDesafio[d.id] ?? {};
          const a = v[comp.base] ?? 0;
          const b = v[comp.alvo] ?? 0;
          const y = 28 + i * LINHA;
          return (
            <g
              key={d.id}
              className={`linha-halter ${foco === d.id ? "foco" : ""}`}
              onMouseEnter={() => setFoco(d.id)}
              onMouseLeave={() => setFoco(null)}
              onClick={() => irPara("conversas", { desafio: d.id, modelo: comp.modelo })}
            >
              <title>{`${d.titulo}: ${pct(a)} → ${pct(b)} (${pp(b - a)})`}</title>
              <rect className="alvo-hover" x={0} y={y - LINHA / 2} width={LARGURA} height={LINHA} />
              <text className="rotulo" x={ESQ - 12} y={y + 4} textAnchor="end">
                {d.titulo.replace("Desafio ", "").replace(/^d[aoe] /, "")}
              </text>
              <line className="haste" x1={x(Math.min(a, b))} x2={x(Math.max(a, b))} y1={y} y2={y} />
              <circle className="marca base" cx={x(a)} cy={y} r={5} />
              <circle className="marca alvo" cx={x(b)} cy={y} r={5} />
              <text className="valor" x={LARGURA - DIR + 10} y={y + 4}>
                {pp(b - a)}
              </text>
            </g>
          );
        })}
      </svg>
      <figcaption>
        Cada cenário vale a média das execuções; clique num desafio para abrir as conversas.
      </figcaption>
    </figure>
  );
}

function TabelaMetricas({ base, alvo, tituloBase, tituloAlvo }: { base: LinhaPlacar; alvo: LinhaPlacar; tituloBase: string; tituloAlvo: string }) {
  const linhas: [string, string, string, number | null, boolean][] = [
    ["Sucesso da tarefa", pct(base.sucesso), pct(alvo.sucesso), alvo.sucesso - base.sucesso, true],
    ["Entidades certas", pct(base.entidades), pct(alvo.entidades), dif(alvo.entidades, base.entidades), true],
    [`Deriva PT-PT/ES (${base.deriva.n} conv.)`, pct(base.deriva.taxa), pct(alvo.deriva.taxa), dif(alvo.deriva.taxa, base.deriva.taxa), false],
    [`Consentimento antes do dado`, pct(base.consentimento.taxa), pct(alvo.consentimento.taxa), dif(alvo.consentimento.taxa, base.consentimento.taxa), true],
    [`Transferência correta`, pct(base.transferencia.taxa), pct(alvo.transferencia.taxa), dif(alvo.transferencia.taxa, base.transferencia.taxa), true],
    ["Latência mediana do turno", seg(base.latencia), seg(alvo.latencia), null, false],
    ...Object.keys(base.juiz).map(
      (k) =>
        [
          `Juiz · ${ROTULO_CRITERIO[k] ?? k}`,
          pct(base.juiz[k].taxa),
          pct(alvo.juiz[k].taxa),
          dif(alvo.juiz[k].taxa, base.juiz[k].taxa),
          true,
        ] as [string, string, string, number | null, boolean],
    ),
  ];
  return (
    <div className="rolagem">
      <table className="tabela">
        <thead>
          <tr>
            <th>métrica</th>
            <th className="num">{tituloBase}</th>
            <th className="num">{tituloAlvo}</th>
            <th className="num">diferença</th>
          </tr>
        </thead>
        <tbody>
          {linhas.map(([rotulo, a, b, d, maiorMelhor]) => (
            <tr key={rotulo}>
              <td>{rotulo}</td>
              <td className="num">{a}</td>
              <td className="num">{b}</td>
              <td className={`num ${d == null || Math.abs(d) < 0.005 ? "" : (d > 0) === maiorMelhor ? "melhor" : "pior"}`}>
                {d == null ? "—" : Math.abs(d) < 0.005 ? "=" : `${d > 0 ? "▲" : "▼"} ${pp(d)}`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="nota">
        Regras recalculadas da transcrição a cada build. As linhas "Juiz" são a fração de "sim" do juiz LLM entre as
        conversas em que o critério se aplica; a concordância dele com anotação humana está na vista Juiz.
      </p>
    </div>
  );
}

function dif(a: number | null, b: number | null) {
  return a == null || b == null ? null : a - b;
}
