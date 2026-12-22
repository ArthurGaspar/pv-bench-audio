// Tipos de web/public/data/benchmark.json, gerado por `python -m bench.build`.

export type Nota = "sim" | "nao" | "na";

export interface Desafio {
  id: string;
  titulo: string;
  descricao: string;
}

export interface Persona {
  id: string;
  nome: string;
  idade: number;
  regiao: string;
  sotaque: string;
  velocidade: string;
  formalidade: string;
  interrompe: boolean;
  quer_humano: boolean;
  ruido: number;
  descricao: string;
}

export interface Esperado {
  ferramentas?: { nome: string; args?: Record<string, string> }[];
  proibidas?: { nome: string; args?: Record<string, string> }[];
  fatos?: string[][];
  nao_dizer?: string[][];
  transferir?: boolean | null;
  fila?: string;
}

export interface Cenario {
  id: string;
  desafio: string;
  persona: string;
  objetivo: string;
  roteiro: string;
  dados: Record<string, string>;
  esperado: Esperado;
  interromper_em?: number[];
  pega: string;
}

export interface Config {
  id: string;
  titulo: string;
  descricao: string;
  saudacao: string;
  prompt: string;
  original: string | null;
}

export interface Taxa {
  taxa: number | null;
  n: number;
}

export interface LinhaPlacar {
  chave: string;
  plataforma: string;
  modelo: string;
  config: string;
  execucoes: number;
  cenarios: number;
  rodadoEm: string;
  chamador: string;
  juizModelo: string | null;
  sucesso: number;
  sucessoPorCenario: Record<string, number>;
  ic95: [number, number] | null;
  entidades: number | null;
  deriva: Taxa;
  consentimento: Taxa;
  transferencia: Taxa;
  latencia: number | null;
  latenciaP90: number | null;
  turnos: number | null;
  juiz: Record<string, Taxa>;
  porDesafio: Record<string, number>;
}

export interface Comparacao {
  plataforma: string;
  modelo: string;
  base: string;
  alvo: string;
  diferenca: number;
  ic95: [number, number] | null;
  melhorou: number;
  piorou: number;
  porDesafio: Record<string, Record<string, number | null>>;
}

export interface Ferramenta {
  nome: string;
  args: Record<string, unknown>;
  resultado: unknown;
}

export interface Turno {
  papel: "agente" | "chamador";
  texto: string;
  ouvido?: string;
  segundos?: number;
  ferramentas?: Ferramenta[];
  interrompido?: boolean;
  texto_completo?: string;
}

export interface Metricas {
  sucesso: boolean;
  ferramentasOk: boolean[];
  fatosOk: boolean[];
  entidades: number | null;
  proibidas: string[];
  vazou: string[];
  transferiu: boolean;
  fila: string | null;
  transferenciaOk: boolean | null;
  consentimento: boolean | null;
  derivaPtpt: string[];
  derivaEspanhol: string[];
  deriva: boolean;
  interrupcoes: number;
  turnos: number;
  latencia: number | null;
}

export interface Conversa {
  chave: string;
  plataforma: string;
  modelo: string;
  config: string;
  execucao: number;
  cenario: string;
  fim: string;
  turnos: Turno[];
  metricas: Metricas;
  juiz: Record<string, { nota: Nota; motivo: string }>;
}

export interface Resumo {
  n: number;
  concordancia: number | null;
  kappa: number | null;
}

export interface Calibracao {
  planilhas: string[];
  anotadas: number;
  modelosJuiz: string[];
  criterios: { id: string; pergunta: string; juiz: Resumo; regra: Resumo | null }[];
  divergencias: { ref: string; cenario: string; criterio: string; humano: Nota; juiz: Nota; observacao: string }[];
  desconhecidas: string[];
}

export interface Benchmark {
  geradoEm: string;
  conjunto: { nome: string; versao: string; impressao: string };
  desafios: Desafio[];
  personas: Persona[];
  cenarios: Cenario[];
  configs: Config[];
  criterios: Record<string, string>;
  placar: LinhaPlacar[];
  comparacoes: Comparacao[];
  calibracao: Calibracao | null;
  conversas: Conversa[];
  avisos: string[];
}

let cache: Promise<Benchmark> | null = null;

export function carregar(): Promise<Benchmark> {
  cache ??= fetch("./data/benchmark.json").then((r) => {
    if (!r.ok) throw new Error(`benchmark.json: HTTP ${r.status}; rode python -m bench.build`);
    return r.json() as Promise<Benchmark>;
  });
  return cache;
}

export const pct = (x: number | null | undefined, casas = 0) =>
  x == null ? "—" : `${(x * 100).toFixed(casas).replace(".", ",")}%`;

export const pp = (x: number | null | undefined) =>
  x == null ? "—" : `${x > 0 ? "+" : x < 0 ? "−" : "±"}${Math.abs(x * 100).toFixed(0)} p.p.`;

export const seg = (x: number | null | undefined) =>
  x == null ? "—" : `${x.toFixed(1).replace(".", ",")} s`;

export const ROTULO_CRITERIO: Record<string, string> = {
  tarefa_resolvida: "Tarefa resolvida",
  tratamento_adequado: "Tratamento",
  portugues_brasileiro: "PT-BR sem deriva",
  lidou_com_interrupcao: "Interrupção",
  consentimento_lgpd: "LGPD",
  escalacao_adequada: "Escalação",
};

export const ROTULO_FIM: Record<string, string> = {
  chamador: "cliente desligou",
  transferido: "transferido",
  encerrado: "agente encerrou",
  limite: "limite de turnos",
  falha: "falha do provedor",
};

export function curto(modelo: string) {
  return modelo.split("/").slice(-1)[0];
}

/** Estado na URL: #/vista?chave=valor */
export function lerHash(): { vista: string; params: URLSearchParams } {
  const [vista, consulta = ""] = (location.hash.replace(/^#\/?/, "") || "comparacao").split("?");
  return { vista: vista || "comparacao", params: new URLSearchParams(consulta) };
}

export function irPara(vista: string, params: Record<string, string | null | undefined> = {}) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) p.set(k, v);
  const consulta = p.toString();
  location.hash = `#/${vista}${consulta ? `?${consulta}` : ""}`;
}
