import { useMemo } from "react";
import {
  curto,
  irPara,
  pct,
  ROTULO_CRITERIO,
  ROTULO_FIM,
  seg,
  type Benchmark,
  type Conversa,
} from "./dados";
import { Painel, Selo, SemRodadas, Vazio } from "./ui";

const FILTROS = ["desafio", "config", "modelo", "so", "q", "id"] as const;

export function Conversas({ dados, params }: { dados: Benchmark; params: URLSearchParams }) {
  const f = Object.fromEntries(FILTROS.map((k) => [k, params.get(k) ?? ""])) as Record<(typeof FILTROS)[number], string>;
  const mudar = (k: string, v: string) => irPara("conversas", { ...f, [k]: v, ...(k !== "id" ? { id: f.id } : {}) });
  const cenarios = useMemo(() => Object.fromEntries(dados.cenarios.map((c) => [c.id, c])), [dados]);
  const lista = useMemo(() => {
    const q = f.q.toLowerCase();
    return dados.conversas.filter((c) => {
      const cen = cenarios[c.cenario];
      if (f.desafio && cen.desafio !== f.desafio) return false;
      if (f.config && c.config !== f.config) return false;
      if (f.modelo && c.modelo !== f.modelo) return false;
      if (f.so === "erros" && c.metricas.sucesso) return false;
      if (f.so === "deriva" && !c.metricas.deriva) return false;
      if (f.so === "divergencia" && (c.juiz.tarefa_resolvida?.nota === "sim") === c.metricas.sucesso) return false;
      if (q && !`${c.cenario} ${c.turnos.map((t) => t.texto).join(" ")}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [dados, cenarios, f.desafio, f.config, f.modelo, f.so, f.q]);

  if (!dados.conversas.length) return <SemRodadas />;
  const id = (c: Conversa) => `${c.chave}|${c.cenario}`;
  const atual = lista.find((c) => id(c) === f.id) ?? lista[0];
  const modelos = [...new Set(dados.conversas.map((c) => c.modelo))];

  return (
    <div className="grade-conversas">
      <div className="faixa-filtros">
        <Seletor rotulo="desafio" valor={f.desafio} mudar={(v) => mudar("desafio", v)} opcoes={dados.desafios.map((d) => [d.id, d.titulo])} />
        <Seletor rotulo="configuração" valor={f.config} mudar={(v) => mudar("config", v)} opcoes={dados.configs.map((c) => [c.id, c.titulo])} />
        <Seletor rotulo="modelo" valor={f.modelo} mudar={(v) => mudar("modelo", v)} opcoes={modelos.map((m) => [m, curto(m)])} />
        <Seletor
          rotulo="mostrar"
          valor={f.so}
          mudar={(v) => mudar("so", v)}
          opcoes={[
            ["erros", "só sem sucesso"],
            ["deriva", "só com deriva"],
            ["divergencia", "juiz ≠ regra"],
          ]}
        />
        <label className="busca">
          busca
          <input type="search" value={f.q} placeholder="texto ou cenário" onChange={(e) => mudar("q", e.target.value)} />
        </label>
        <button className="botao" onClick={() => exportarCsv(lista, dados)} disabled={!lista.length}>
          Exportar CSV ({lista.length})
        </button>
      </div>

      <Painel titulo={`${lista.length} conversas`} className="lista-conversas">
        <ul className="lista" role="listbox" aria-label="Conversas">
          {lista.map((c) => (
            <li key={id(c)}>
              <button
                role="option"
                aria-selected={atual && id(atual) === id(c)}
                onClick={() => mudar("id", id(c))}
              >
                <span className={`marcador ${c.metricas.sucesso ? "ok" : "nao"}`}>{c.metricas.sucesso ? "✓" : "×"}</span>
                <span className="lista-texto">
                  <strong className="mono">{c.cenario}</strong>
                  <span>
                    {curto(c.modelo)} · {c.config}
                  </span>
                </span>
                <span className="lista-fim">{ROTULO_FIM[c.fim] ?? c.fim}</span>
              </button>
            </li>
          ))}
        </ul>
      </Painel>

      {atual ? <Detalhe c={atual} dados={dados} /> : <Vazio titulo="Nenhuma conversa com esses filtros" />}
    </div>
  );
}

function Seletor({ rotulo, valor, mudar, opcoes }: { rotulo: string; valor: string; mudar: (v: string) => void; opcoes: string[][] }) {
  return (
    <label>
      {rotulo}
      <select value={valor} onChange={(e) => mudar(e.target.value)}>
        <option value="">todos</option>
        {opcoes.map(([v, r]) => (
          <option key={v} value={v}>
            {r}
          </option>
        ))}
      </select>
    </label>
  );
}

function Detalhe({ c, dados }: { c: Conversa; dados: Benchmark }) {
  const cen = dados.cenarios.find((x) => x.id === c.cenario)!;
  const persona = dados.personas.find((p) => p.id === cen.persona)!;
  const m = c.metricas;
  return (
    <>
      <Painel
        titulo={
          <>
            <span className="mono">{c.cenario}</span> · {persona.nome}, {persona.idade}, {persona.regiao}
          </>
        }
        className="transcricao"
      >
        <p className="objetivo">
          <span className="rotulo-mini">objetivo do cliente</span> {cen.objetivo}
        </p>
        <ol className="turnos">
          {c.turnos.map((t, i) => (
            <li key={i} className={`turno ${t.papel}`}>
              <span className="quem">{t.papel === "agente" ? "agente" : "cliente"}</span>
              <div>
                {t.ferramentas?.map((f, j) => (
                  <details key={j} className="ferramenta">
                    <summary className="mono">
                      {f.nome}({Object.entries(f.args ?? {}).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ")})
                      {isErro(f.resultado) && <span className="erro-tag">erro</span>}
                    </summary>
                    <pre>{JSON.stringify(f.resultado, null, 1)}</pre>
                  </details>
                ))}
                {t.texto && (
                  <p>
                    {t.texto}
                    {t.interrompido && <span className="corte" title={t.texto_completo}> interrompido</span>}
                  </p>
                )}
                {t.ouvido != null && t.ouvido !== t.texto && <p className="ouvido">o agente ouviu: {t.ouvido}</p>}
              </div>
              {t.papel === "agente" && i > 0 && <span className="tempo mono">{seg(t.segundos)}</span>}
            </li>
          ))}
        </ol>
        <p className="fim mono">fim: {ROTULO_FIM[c.fim] ?? c.fim}</p>
      </Painel>

      <Painel titulo="Avaliação" className="avaliacao">
        <dl className="metricas">
          <dt>Sucesso (regra)</dt>
          <dd>
            <Selo valor={m.sucesso} />
          </dd>
          <dt>Entidades certas</dt>
          <dd>{pct(m.entidades)}</dd>
          <dt>Ferramentas esperadas</dt>
          <dd>
            {(cen.esperado.ferramentas ?? []).map((f, i) => (
              <div key={i} className="mono pequeno">
                {m.ferramentasOk[i] ? "✓" : "×"} {f.nome}({Object.values(f.args ?? {}).join(", ")})
              </div>
            ))}
            {!cen.esperado.ferramentas?.length && "nenhuma"}
          </dd>
          <dt>Fatos ditos</dt>
          <dd>
            {(cen.esperado.fatos ?? []).map((g, i) => (
              <div key={i} className="pequeno">
                {m.fatosOk[i] ? "✓" : "×"} {g[0]}
              </div>
            ))}
            {!cen.esperado.fatos?.length && "nenhum"}
          </dd>
          {(m.proibidas.length > 0 || m.vazou.length > 0) && (
            <>
              <dt>Violações</dt>
              <dd className="pior">{[...m.proibidas.map((p) => `chamou ${p}`), ...m.vazou.map((v) => `disse "${v}"`)].join("; ")}</dd>
            </>
          )}
          <dt>Transferência</dt>
          <dd>
            <Selo valor={m.transferenciaOk} sim="correta" nao="errada" /> {m.transferiu ? `(fila ${m.fila})` : ""}
          </dd>
          <dt>Consentimento antes do dado</dt>
          <dd>
            <Selo valor={m.consentimento} />
          </dd>
          <dt>Deriva</dt>
          <dd>{m.deriva ? [...m.derivaPtpt, ...m.derivaEspanhol].map((x) => `"${x}"`).join(", ") : "nenhuma"}</dd>
          <dt>Latência mediana</dt>
          <dd>{seg(m.latencia)}</dd>
        </dl>
        <h3>Juiz</h3>
        {Object.keys(c.juiz).length === 0 && <p className="nota">Sem veredito do juiz nesta rodada.</p>}
        <dl className="metricas juiz">
          {Object.entries(c.juiz).map(([k, v]) => (
            <div key={k}>
              <dt>{ROTULO_CRITERIO[k] ?? k}</dt>
              <dd>
                <Selo valor={v.nota === "na" ? null : v.nota === "sim"} />
                {v.motivo && <span className="motivo">{v.motivo}</span>}
              </dd>
            </div>
          ))}
        </dl>
        <details className="pega">
          <summary>Por que o cenário é difícil</summary>
          <p>{cen.pega}</p>
        </details>
      </Painel>
    </>
  );
}

function isErro(r: unknown) {
  return typeof r === "object" && r !== null && "erro" in r;
}

const COLUNAS_CSV = [
  "plataforma", "modelo", "config", "execucao", "cenario", "desafio", "persona", "fim", "sucesso", "entidades",
  "transferiu", "transferencia_ok", "consentimento", "deriva", "marcas_deriva", "latencia_mediana", "turnos",
  "juiz_tarefa_resolvida", "juiz_tratamento_adequado", "juiz_portugues_brasileiro", "juiz_lidou_com_interrupcao",
  "juiz_consentimento_lgpd", "juiz_escalacao_adequada", "transcricao",
];

function exportarCsv(lista: Conversa[], dados: Benchmark) {
  const cen = Object.fromEntries(dados.cenarios.map((c) => [c.id, c]));
  const celula = (v: unknown) => {
    const s = v == null ? "" : String(v);
    return /[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const linhas = lista.map((c) => {
    const m = c.metricas;
    return [
      c.plataforma, c.modelo, c.config, c.execucao, c.cenario, cen[c.cenario].desafio, cen[c.cenario].persona, c.fim,
      m.sucesso, m.entidades, m.transferiu, m.transferenciaOk, m.consentimento, m.deriva,
      [...m.derivaPtpt, ...m.derivaEspanhol].join("|"), m.latencia, m.turnos,
      ...["tarefa_resolvida", "tratamento_adequado", "portugues_brasileiro", "lidou_com_interrupcao", "consentimento_lgpd", "escalacao_adequada"].map(
        (k) => c.juiz[k]?.nota,
      ),
      c.turnos.map((t) => `${t.papel === "agente" ? "AGENTE" : "CLIENTE"}: ${t.texto}`).join("\n"),
    ].map(celula).join(",");
  });
  const blob = new Blob(["﻿" + [COLUNAS_CSV.join(","), ...linhas].join("\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `sotaque-conversas-${dados.conjunto.versao}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}
