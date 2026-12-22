import { useEffect, useState, type ReactNode } from "react";

export function useDados<T>(carregar: () => Promise<T>) {
  const [estado, setEstado] = useState<{ dados: T | null; erro: string | null }>({ dados: null, erro: null });
  useEffect(() => {
    let vivo = true;
    carregar().then(
      (dados) => vivo && setEstado({ dados, erro: null }),
      (e) => vivo && setEstado({ dados: null, erro: String(e.message ?? e) }),
    );
    return () => {
      vivo = false;
    };
  }, [carregar]);
  return estado;
}

export function Vazio({ titulo, children }: { titulo: string; children?: ReactNode }) {
  return (
    <div className="vazio" role="status">
      <strong>{titulo}</strong>
      {children}
    </div>
  );
}

export function SemRodadas() {
  return (
    <Vazio titulo="Nenhuma rodada no placar">
      <p>O conjunto e as configurações estão em Desafios e Método. Para gerar a primeira rodada:</p>
      <pre className="comando">
        python -m bench.run lotes/fumaca.json{"\n"}python -m bench.run lotes/exemplo.json{"\n"}python -m bench.julgar --modelo gemini/gemini-3.1-flash-lite{"\n"}python -m bench.build
      </pre>
    </Vazio>
  );
}

/** Verdadeiro, falso ou não se aplica, sempre com símbolo e texto além da cor. */
export function Selo({ valor, sim = "sim", nao = "não" }: { valor: boolean | null | undefined; sim?: string; nao?: string }) {
  if (valor == null) return <span className="selo na">— n/a</span>;
  return <span className={`selo ${valor ? "ok" : "nao"}`}>{valor ? `✓ ${sim}` : `× ${nao}`}</span>;
}

export function Painel({ titulo, acoes, children, className = "" }: { titulo: ReactNode; acoes?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`painel ${className}`}>
      <header className="painel-topo">
        <h2>{titulo}</h2>
        {acoes && <div className="painel-acoes">{acoes}</div>}
      </header>
      <div className="painel-corpo">{children}</div>
    </section>
  );
}
