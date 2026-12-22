import { useEffect, useMemo, useState } from "react";
import { Comparacao } from "./Comparacao";
import { Conversas } from "./Conversas";
import { carregar, curto, irPara, lerHash, type Benchmark } from "./dados";
import { Desafios } from "./Desafios";
import { Juiz } from "./Juiz";
import { Metodo } from "./Metodo";
import { Placar } from "./Placar";
import { useDados } from "./ui";

type Tema = "claro" | "escuro";
const VISTAS = [
  { id: "comparacao", rotulo: "Comparação", tecla: "1" },
  { id: "placar", rotulo: "Placar", tecla: "2" },
  { id: "conversas", rotulo: "Conversas", tecla: "3" },
  { id: "desafios", rotulo: "Desafios", tecla: "4" },
  { id: "juiz", rotulo: "Juiz", tecla: "5" },
];

function temaInicial(): Tema {
  try {
    const salvo = localStorage.getItem("sotaque-tema");
    if (salvo === "claro" || salvo === "escuro") return salvo;
  } catch {
    /* sem armazenamento: segue o sistema */
  }
  return matchMedia("(prefers-color-scheme: dark)").matches ? "escuro" : "claro";
}

export function App() {
  const { dados, erro } = useDados(carregar);
  const [rota, setRota] = useState(lerHash);
  const [tema, setTema] = useState<Tema>(temaInicial);
  const [metodo, setMetodo] = useState(false);

  useEffect(() => {
    const mudar = () => setRota(lerHash());
    addEventListener("hashchange", mudar);
    return () => removeEventListener("hashchange", mudar);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = tema === "escuro" ? "dark" : "light";
    try {
      localStorage.setItem("sotaque-tema", tema);
    } catch {
      /* tema só desta visita */
    }
  }, [tema]);
  useEffect(() => {
    const tecla = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement || e.metaKey || e.ctrlKey || e.altKey) return;
      const vista = VISTAS.find((v) => v.tecla === e.key);
      if (vista) irPara(vista.id);
      if (e.key === "m") setMetodo((m) => !m);
    };
    addEventListener("keydown", tecla);
    return () => removeEventListener("keydown", tecla);
  }, []);

  const vista = VISTAS.some((v) => v.id === rota.vista) ? rota.vista : "comparacao";

  return (
    <div className="shell">
      <header className="barra">
        <a className="marca" href="#/comparacao" aria-label="sotaque bench, início">
          <span className="marca-onda" aria-hidden="true">
            <i />
            <i />
            <i />
            <i />
          </span>
          sotaque<span>/bench</span>
        </a>
        {dados && (
          <span className="barra-meta mono">
            conjunto {dados.conjunto.versao} · {dados.cenarios.length} cenários · {dados.desafios.length} desafios
          </span>
        )}
        <div className="barra-acoes">
          <button className="botao" onClick={() => setMetodo(true)} title="Método (m)">
            Método
          </button>
          <button
            className="botao icone"
            onClick={() => setTema((t) => (t === "claro" ? "escuro" : "claro"))}
            aria-label={`Ativar tema ${tema === "claro" ? "escuro" : "claro"}`}
          >
            {tema === "claro" ? "◐" : "◑"}
          </button>
        </div>
      </header>

      <nav className="trilho" aria-label="Vistas">
        {VISTAS.map((v) => (
          <a key={v.id} href={`#/${v.id}`} aria-current={vista === v.id ? "page" : undefined}>
            <span>{v.rotulo}</span>
            <kbd>{v.tecla}</kbd>
          </a>
        ))}
      </nav>

      <main className="area" id="conteudo">
        {erro && (
          <div className="vazio">
            <strong>Sem dados</strong>
            <p>{erro}</p>
          </div>
        )}
        {!dados && !erro && <div className="vazio">carregando…</div>}
        {dados && <Vista vista={vista} dados={dados} params={rota.params} />}
      </main>

      <footer className="status mono">
        {dados ? <Status dados={dados} /> : <span>—</span>}
        <a href="https://github.com/arthurgaspar/sotaque-bench">código e dados ↗</a>
      </footer>

      {metodo && dados && <Metodo dados={dados} fechar={() => setMetodo(false)} />}
    </div>
  );
}

function Vista({ vista, dados, params }: { vista: string; dados: Benchmark; params: URLSearchParams }) {
  switch (vista) {
    case "placar":
      return <Placar dados={dados} />;
    case "conversas":
      return <Conversas dados={dados} params={params} />;
    case "desafios":
      return <Desafios dados={dados} params={params} />;
    case "juiz":
      return <Juiz dados={dados} />;
    default:
      return <Comparacao dados={dados} params={params} />;
  }
}

function Status({ dados }: { dados: Benchmark }) {
  const modelos = useMemo(() => [...new Set(dados.placar.map((p) => curto(p.modelo)))], [dados]);
  return (
    <>
      <span>
        <i className={`led ${dados.placar.length ? "ok" : ""}`} aria-hidden="true" />
        {dados.placar.length} rodada(s) no placar{modelos.length ? `: ${modelos.join(", ")}` : ""}
      </span>
      <span>impressão {dados.conjunto.impressao.slice(7, 19)}</span>
      <span>gerado {new Date(dados.geradoEm).toLocaleString("pt-BR")}</span>
      {dados.avisos.length > 0 && (
        <span className="aviso" title={dados.avisos.join("\n")}>
          {dados.avisos.length} aviso(s)
        </span>
      )}
    </>
  );
}
