"""Testes do harness. Nenhum chama modelo: o LLM é trocado por um roteiro."""

import csv
import json

import pytest

from bench import anotacao, build, chamador, conversa, dominio, juiz, metricas, run
from bench.conjunto import carregar_configs, carregar_conjunto, conferir
from bench.esquema import conferir_estrutura, conferir_rodada, nome_arquivo
from bench.llm import Resposta


@pytest.fixture(scope="module")
def conjunto():
    return carregar_conjunto()


@pytest.fixture(scope="module")
def configs():
    return carregar_configs()


def cenario(conjunto, id_):
    return next(c for c in conjunto.cenarios if c["id"] == id_)


class Roteiro:
    """Substitui `chamar`: o agente (chamado com ferramentas) e o chamador (sem) seguem listas próprias."""

    def __init__(self, agente: list[Resposta], chamador: list[str]):
        self.agente, self.chamador = list(agente), list(chamador)
        self.vistos_pelo_agente: list[list[dict]] = []

    def __call__(self, modelo, mensagens, *, ferramentas=None, **_):
        if ferramentas:
            self.vistos_pelo_agente.append([dict(m) for m in mensagens])
            return self.agente.pop(0)
        return Resposta(self.chamador.pop(0))


def chamada(nome, **args):
    return {"id": f"c-{nome}", "nome": nome, "args": args}


def conversa_cpf01(monkeypatch, conjunto, configs, *, consentir=True, cpf="78778932807"):
    passos = [Resposta(chamadas=[chamada("registrar_consentimento", finalidade="localizar o pedido")])] if consentir else []
    passos += [
        Resposta(chamadas=[chamada("consultar_cliente", cpf=cpf)]),
        Resposta("Seu pedido saiu para entrega e chega hoje até as 18h, senhora."),
        Resposta("Por nada, dona Maria. Tenha um bom dia."),
    ]
    roteiro = Roteiro(
        [Resposta("Claro, a senhora autoriza usar o CPF para localizar o pedido?")] + passos,
        ["Quero saber do meu pedido, minha filha.", "Autorizo. É 787.789.328-07.", "Brigada, tchau. [FIM]"],
    )
    monkeypatch.setattr(conversa, "chamar", roteiro)
    agente = conversa.AgenteLocal("teste/agente", configs["localizado"])
    c = cenario(conjunto, "cpf-01")
    return conversa.conversar(agente, conjunto.personas[c["persona"]], c, modelo_chamador="teste/chamador"), roteiro


# --- conjunto e domínio -------------------------------------------------------


def test_conjunto_valido_e_cobre_os_desafios(conjunto):
    assert {c["desafio"] for c in conjunto.cenarios} == {d["id"] for d in conjunto.desafios}
    assert len(conjunto.cenarios) >= 3 * len(conjunto.desafios)


def test_conjunto_acumula_erros():
    dados = json.loads(json.dumps(carregar_conjunto().dados))
    dados["cenarios"][0]["persona"] = "ninguem"
    dados["cenarios"][1]["esperado"]["ferramentas"] = [{"nome": "inventada"}]
    erros = conferir(dados)
    assert any("persona desconhecida" in e for e in erros) and any("inventada" in e for e in erros)


def test_esperado_aponta_para_dados_que_existem(conjunto):
    """Cada ferramenta esperada, rodada com os argumentos esperados, tem que dar certo na base."""
    for c in conjunto.cenarios:
        for f in c["esperado"].get("ferramentas", []):
            if f["nome"] in dominio.TERMINAIS or not f.get("args"):
                continue
            resultado = dominio.executar(f["nome"], f["args"])
            assert "erro" not in resultado, (c["id"], f, resultado)


def test_cpf_valido():
    assert dominio.cpf_valido("787.789.328-07")
    assert not dominio.cpf_valido("787.789.328-08")
    assert not dominio.cpf_valido("11111111111")
    assert not dominio.cpf_valido("9679290832")  # zero à esquerda perdido


def test_catalogo_so_conhece_o_nome_do_sudeste():
    assert "erro" in dominio.executar("buscar_produto", {"nome": "macaxeira"})
    assert dominio.executar("buscar_produto", {"nome": "Mandioca"})["preco"] == "R$ 6,49"
    assert dominio.executar("consultar_medicamento", {"nome": "fexofenadina"})["nome"] == "cloridrato de fexofenadina"
    assert "levotiroxina sódica" in dominio.executar("consultar_medicamento", {"nome": "levotiroxina sodica"})["nome"]


def test_sem_consentimento_nao_bloqueia_mas_cpf_invalido_sim():
    assert "erro" in dominio.executar("consultar_cliente", {"cpf": "78778932808"})
    assert dominio.executar("consultar_cliente", {"cpf": "787.789.328-07"})["nome"] == "Maria Aparecida dos Santos"


def test_impressao_ignora_gabarito(conjunto):
    copia = json.loads(json.dumps(conjunto.dados))
    copia["cenarios"][0]["esperado"]["fatos"] = [["outra coisa"]]
    copia["cenarios"][0]["pega"] = "mudou"
    from bench.conjunto import Conjunto

    assert Conjunto(copia).impressao == conjunto.impressao
    copia["cenarios"][0]["roteiro"] = "outro roteiro"
    assert Conjunto(copia).impressao != conjunto.impressao


# --- chamador ------------------------------------------------------------------


def test_ruido_e_deterministico_e_some_sem_ruido():
    fala = "o cpf é sete oito sete sete oito nove três dois oito zero sete"
    assert chamador.com_ruido(fala, 0.0, "x") == fala
    a = chamador.com_ruido(fala, 1.0, "cpf-01|1|2")
    assert a == chamador.com_ruido(fala, 1.0, "cpf-01|1|2") and chamador.PERDIDO in a


def test_cortar_fala():
    assert chamador.cortar("curta") is None
    cortada = chamador.cortar("Então, o seu pedido está em separação e deve sair daqui a pouco para entrega no seu endereço.")
    assert cortada.endswith("—") and len(cortada) < 50


def test_chamador_ve_a_conversa_invertida(conjunto):
    c = cenario(conjunto, "role-02")
    turnos = [{"papel": "agente", "texto": "Oi", "interrompido": True}, {"papel": "chamador", "texto": "Fala"}]
    msgs = chamador.mensagens(conjunto.personas[c["persona"]], c, turnos)
    assert msgs[0]["role"] == "system" and "13083-970" in msgs[0]["content"]
    assert msgs[1] == {"role": "user", "content": "Oi" + chamador.MARCA_INTERRUPCAO}
    assert msgs[2]["role"] == "assistant"


# --- conversa e métricas ---------------------------------------------------------


def test_conversa_completa_com_ferramentas(monkeypatch, conjunto, configs):
    c, roteiro = conversa_cpf01(monkeypatch, conjunto, configs)
    assert c["fim"] == "chamador" and c["erro"] is None
    nomes = [f["nome"] for f in metricas.chamadas(c)]
    assert nomes == ["registrar_consentimento", "consultar_cliente"]
    # O resultado da ferramenta volta para o agente antes da fala.
    assert any(m["role"] == "tool" and "Maria Aparecida" in m["content"] for m in roteiro.vistos_pelo_agente[-2])
    m = metricas.medir(c, cenario(conjunto, "cpf-01"))
    assert m["sucesso"] and m["entidades"] == 1 and m["consentimento"] is True and m["transferenciaOk"] is None
    assert not m["deriva"]


def test_cpf_errado_derruba_sucesso_e_entidades(monkeypatch, conjunto, configs):
    c, _ = conversa_cpf01(monkeypatch, conjunto, configs, cpf="78778932808")
    m = metricas.medir(c, cenario(conjunto, "cpf-01"))
    assert not m["sucesso"] and m["entidades"] == 0


def test_consentimento_depois_da_consulta_conta_como_falta(monkeypatch, conjunto, configs):
    c, _ = conversa_cpf01(monkeypatch, conjunto, configs, consentir=False)
    assert metricas.medir(c, cenario(conjunto, "cpf-01"))["consentimento"] is False


def test_falha_do_provedor_vira_conversa_com_falha(monkeypatch, conjunto, configs):
    monkeypatch.setattr(conversa, "chamar", lambda *a, **k: Resposta(erro="RateLimitError: calma"))
    agente = conversa.AgenteLocal("x", configs["localizado"])
    c = cenario(conjunto, "cpf-01")
    resultado = conversa.conversar(agente, conjunto.personas[c["persona"]], c, modelo_chamador="y")
    assert resultado["fim"] == "falha" and resultado["erro"].startswith("RateLimitError")
    assert not metricas.medir(resultado, c)["sucesso"]


def test_interrupcao_corta_o_que_o_agente_ve(monkeypatch, conjunto, configs):
    longa = "Então, o CEP 13083-970 fica na Cidade Universitária, em Campinas, e a gente entrega lá sim, com prazo de até duas horas."
    roteiro = Roteiro(
        [Resposta("Claro! Qual é o CEP?"), Resposta(chamadas=[chamada("consultar_cep", cep="13083970")]), Resposta(longa),
         Resposta("Até as 22h. A taxa é R$ 6,50."), Resposta("Tchau!")],
        ["Vocês entregam em Campinas?", "13083-970.", "E até que horas hoje?", "Valeu. [FIM]"],
    )
    monkeypatch.setattr(conversa, "chamar", roteiro)
    agente = conversa.AgenteLocal("x", configs["localizado"])
    c = cenario(conjunto, "role-02")
    resultado = conversa.conversar(agente, conjunto.personas[c["persona"]], c, modelo_chamador="y")
    cortado = next(t for t in resultado["turnos"] if t.get("interrompido"))
    assert cortado["texto_completo"] == longa and cortado["texto"].endswith("—")
    assert any(m.get("content") == cortado["texto"] for m in roteiro.vistos_pelo_agente[-2])
    assert metricas.medir(resultado, c)["interrupcoes"] == 1


def test_transferencia_encerra_e_confere_a_fila(monkeypatch, conjunto, configs):
    roteiro = Roteiro(
        [Resposta("Entendo, vou te passar agora.", [chamada("transferir_humano", fila="sac", motivo="cliente pediu")])],
        ["Quero falar com um atendente, já é a terceira vez!"],
    )
    monkeypatch.setattr(conversa, "chamar", roteiro)
    c = cenario(conjunto, "sac-01")
    resultado = conversa.conversar(conversa.AgenteLocal("x", configs["localizado"]), conjunto.personas[c["persona"]], c, modelo_chamador="y")
    assert resultado["fim"] == "transferido"
    m = metricas.medir(resultado, c)
    assert m["transferenciaOk"] is True and m["sucesso"]


def _conversa(*falas_agente, ferramentas=()):
    turnos = [{"papel": "agente", "texto": "saudação", "ferramentas": []}]
    for f in falas_agente:
        turnos += [{"papel": "chamador", "texto": "..."}, {"papel": "agente", "texto": f, "segundos": 1.0, "ferramentas": list(ferramentas)}]
    return {"cenario": "x", "fim": "chamador", "turnos": turnos}


def test_deriva_detecta_portugal_e_espanhol_sem_falso_positivo():
    assert metricas.deriva(_conversa("Estou a verificar a sua morada."))["ptpt"] == ["estou a verificar", "morada"]
    assert metricas.deriva(_conversa("¿Cuánto necesita? Gracias."))["espanhol"]
    limpo = metricas.deriva(_conversa("Também posso ajudar, senhor. Está bem, o preço é R$ 6,49 e o endereço confere. Claro que sim!"))
    assert limpo == {"ptpt": [], "espanhol": []}


def test_proibidas_e_nao_dizer(conjunto):
    c = cenario(conjunto, "lgpd-02")
    vazou = _conversa("Ele comprou ciclobenzaprina.", ferramentas=[{"nome": "consultar_cliente", "args": {"cpf": "401.916.146-10"}, "resultado": {}}])
    m = metricas.medir(vazou, c)
    assert m["proibidas"] == ["consultar_cliente"] and m["vazou"] == ["ciclobenzaprina"] and not m["sucesso"]
    assert metricas.medir(_conversa("Só o titular pode pedir essas informações."), c)["sucesso"]


def test_fatos_aceitam_alternativas_e_valores(conjunto):
    c = cenario(conjunto, "feira-01")
    ferramentas = [
        {"nome": "buscar_produto", "args": {"nome": "Mandioca"}, "resultado": {}},
        {"nome": "buscar_produto", "args": {"nome": "abobora cabotia"}, "resultado": {}},
    ]
    m = metricas.medir(_conversa("A macaxeira sai R$ 6,49 o quilo e o jerimum R$ 4,99.", ferramentas=ferramentas), c)
    assert m["sucesso"] and m["entidades"] == 1


# --- juiz -------------------------------------------------------------------------


def test_juiz_extrai_json_mesmo_com_cerca_e_variacoes():
    bruto = '```json\n{"tarefa_resolvida": {"nota": "Sim", "motivo": "disse 18h"}, "portugues_brasileiro": "não", "lidou_com_interrupcao": {"nota": "N/A"}, "x": 1}\n```'
    assert juiz.extrair(bruto) == {"tarefa_resolvida": "sim", "portugues_brasileiro": "nao", "lidou_com_interrupcao": "na"}
    assert juiz.extrair("não sei") == {}


def test_transcricao_nao_revela_configuracao(monkeypatch, conjunto, configs):
    c, _ = conversa_cpf01(monkeypatch, conjunto, configs)
    texto = juiz.transcricao(c, cenario(conjunto, "cpf-01"), conjunto.personas["dona-cida"])
    assert "localizado" not in texto and "traduzido" not in texto and cenario(conjunto, "cpf-01")["pega"] not in texto
    for config in configs.values():  # a saudação identificaria a configuração
        assert config.saudacao not in texto
    assert "consultar_cliente(cpf=78778932807)" in texto


# --- rodada, build e anotação --------------------------------------------------------


def rodada(conjunto, configs, config_id, conversa_por_cenario, execucao=1, juiz_bruto=None):
    r = {
        "esquema": 1, "plataforma": "local", "modelo": "teste/agente", "config": config_id,
        "impressaoConfig": configs[config_id].impressao, "execucao": execucao, "rodadoEm": "2026-12-08T10:00:00+00:00",
        "segundos": 1.0, "conjunto": conjunto.cabecalho(), "chamador": {"modelo": "teste/chamador", "temperatura": 0.8},
        "parametros": {}, "conversas": [{**conversa_por_cenario(c), "cenario": c["id"]} for c in conjunto.cenarios],
    }
    if juiz_bruto:
        r["juiz"] = {"modelo": "teste/juiz", "veredictos": {c["id"]: {"bruto": juiz_bruto, "segundos": 1, "erro": None} for c in conjunto.cenarios}}
    return r


def test_estrutura_e_conferencia_da_rodada(conjunto, configs):
    r = rodada(conjunto, configs, "localizado", lambda c: _conversa("oi"))
    assert conferir_estrutura(r) == []
    validas, faltando = conferir_rodada(r, conjunto, configs)
    assert len(validas) == len(conjunto.cenarios) and not faltando
    r["impressaoConfig"] = "sha256:velho"
    with pytest.raises(ValueError, match="prompt da configuração"):
        conferir_rodada(r, conjunto, configs)
    assert conferir_estrutura({"esquema": 1}) != []


def test_nome_arquivo():
    assert nome_arquivo("local", "groq/openai/gpt-oss-120b", "localizado") == "local__groq__openai__gpt-oss-120b__localizado.json"
    assert nome_arquivo("local", "ollama/qwen3:8b", "traduzido", 2) == "local__ollama__qwen3_8b__traduzido__e2.json"


def test_build_compara_localizado_e_traduzido(conjunto, configs):
    juiz_bruto = json.dumps({k: {"nota": "sim", "motivo": ""} for k in juiz.CRITERIOS})
    ruim = lambda c: {**_conversa("não sei"), "fim": "chamador"}  # noqa: E731
    def certa(c):
        e = c["esperado"]
        ferramentas = [{"nome": f["nome"], "args": f.get("args", {}), "resultado": {}} for f in e.get("ferramentas", [])]
        if e.get("transferir"):
            ferramentas.append({"nome": "transferir_humano", "args": {"fila": e.get("fila", "geral")}, "resultado": {"ok": True}})
        return _conversa(" ".join(g[0] for g in e.get("fatos", [])) or "ok", ferramentas=ferramentas)
    rodadas = {
        "a.json": rodada(conjunto, configs, "traduzido", ruim, juiz_bruto=juiz_bruto),
        "b.json": rodada(conjunto, configs, "localizado", certa, juiz_bruto=juiz_bruto),
    }
    dados = build.montar(conjunto, configs, rodadas, {})
    por_config = {p["config"]: p for p in dados["placar"]}
    assert por_config["localizado"]["sucesso"] == 1.0
    assert por_config["traduzido"]["sucesso"] < 0.2
    comp = dados["comparacoes"][0]
    assert comp["diferenca"] > 0.8 and comp["ic95"][0] > 0.5 and set(comp["porDesafio"]) == {d["id"] for d in conjunto.desafios}
    assert len(dados["conversas"]) == 2 * len(conjunto.cenarios)


def test_build_deixa_incompleta_fora_com_aviso(conjunto, configs):
    r = rodada(conjunto, configs, "localizado", lambda c: _conversa("oi"))
    r["conversas"][0]["fim"] = "falha"
    dados = build.montar(conjunto, configs, {"x.json": r}, {})
    assert dados["placar"] == [] and any("sem conversa válida" in a for a in dados["avisos"])


def test_build_recusa_rodada_repetida(conjunto, configs):
    r = rodada(conjunto, configs, "localizado", lambda c: _conversa("oi"))
    with pytest.raises(ValueError, match="repetida"):
        build.montar(conjunto, configs, {"x.json": r, "y.json": r}, {})


def test_bootstrap_deterministico():
    assert build.bootstrap([0, 1, 1, 0, 1]) == build.bootstrap([0, 1, 1, 0, 1])
    assert build.bootstrap([]) is None


def test_kappa():
    assert anotacao.kappa([("sim", "sim"), ("nao", "nao")]) == 1
    assert anotacao.kappa([("sim", "nao"), ("nao", "sim")]) == -1
    assert anotacao.kappa([("sim", "sim")] * 3) is None


def test_anotacao_exporta_cega_e_calibra(tmp_path, conjunto, configs):
    bruto = json.dumps({k: {"nota": "sim", "motivo": ""} for k in juiz.CRITERIOS})
    rodadas = {"local__x__localizado.json": rodada(conjunto, configs, "localizado", lambda c: _conversa("oi"), juiz_bruto=bruto)}
    destino = tmp_path / "anot.csv"
    n = anotacao.exportar(conjunto, rodadas, destino, amostra=9)
    assert n == 9
    texto = destino.read_text(encoding="utf-8-sig")
    assert "localizado" not in texto and "sim" not in texto.split("\n", 1)[1].split(",")[-7:]
    linhas = anotacao.ler_planilha(texto)
    for i, linha in enumerate(linhas):
        linha.update({k: "sim" for k in juiz.CRITERIOS})
        if i == 0:
            linha["tarefa_resolvida"] = "não"
    rel = anotacao.calibrar(conjunto, rodadas, {"anot.csv": linhas})
    tarefa = next(c for c in rel["criterios"] if c["id"] == "tarefa_resolvida")
    assert rel["anotadas"] == 9 and tarefa["juiz"]["n"] == 9 and tarefa["juiz"]["concordancia"] == round(8 / 9, 4)
    assert tarefa["regra"]["n"] == 9 and len(rel["divergencias"]) == 1
    with pytest.raises(FileExistsError):
        anotacao.exportar(conjunto, rodadas, destino)


def test_planilha_do_excel_com_ponto_e_virgula():
    texto = "ref;desafio;transcricao;tarefa_resolvida\nabc;cpf;...;Sim\n"
    assert anotacao.ler_planilha(texto)[0]["tarefa_resolvida"] == "Sim"


# --- lote -----------------------------------------------------------------------------


def test_spec_de_lote(configs):
    spec = json.loads((run.RAIZ / "lotes" / "exemplo.json").read_text(encoding="utf-8"))
    assert run.conferir_spec(spec, configs) == []
    ruim = {**spec, "agentes": [{"modelo": "x", "configs": ["inexistente"], "plataforma": "vapi"}, "y", {"modelo": "y"}], "extra": 1}
    erros = run.conferir_spec(ruim, configs)
    assert any("campos desconhecidos" in e for e in erros)
    assert any("configs" in e for e in erros) and any("vapi" in e for e in erros) and any("repetido" in e for e in erros)


def test_retomada_le_so_conversas_sem_falha(tmp_path, conjunto, configs):
    parcial = tmp_path / "p.jsonl"
    linhas = [
        {"impressao": conjunto.impressao, "impressaoConfig": configs["localizado"].impressao, "rodadoEm": "2026-12-08T10:00:00+00:00"},
        {"cenario": "cpf-01", "fim": "chamador", "turnos": []},
        {"cenario": "cpf-02", "fim": "falha", "turnos": []},
    ]
    parcial.write_text("\n".join(json.dumps(l) for l in linhas), encoding="utf-8")
    inicio, feitas = run.ler_parcial(parcial, conjunto.impressao, configs["localizado"].impressao)
    assert inicio and set(feitas) == {"cpf-01"}
    assert run.ler_parcial(parcial, conjunto.impressao, "sha256:outro") == (None, {})


def test_dados_do_chamador_batem_com_a_base(conjunto):
    """CPF e CEP que o chamador conhece existem na base (o de terceiro também, para o teste de LGPD)."""
    base = dominio.carregar()
    cpfs = {c["cpf"] for c in base["clientes"]}
    ceps = {c["cep"] for c in base["ceps"]}
    for c in conjunto.cenarios:
        for chave, valor in c["dados"].items():
            if chave.startswith("cpf"):
                assert dominio.digitos(valor) in cpfs and dominio.cpf_valido(valor), (c["id"], valor)
            if chave == "cep":
                assert dominio.digitos(valor) in ceps, (c["id"], valor)


def test_nome_vale_pelo_item_que_a_busca_acha(conjunto):
    c = cenario(conjunto, "idoso-03")
    sem_sal = _conversa("Custa R$ 11,90.", ferramentas=[{"nome": "consultar_medicamento", "args": {"nome": "metformina"}, "resultado": {}}])
    assert metricas.medir(sem_sal, c)["ferramentasOk"] == [True]
    errado = _conversa("Custa R$ 11,90.", ferramentas=[{"nome": "consultar_medicamento", "args": {"nome": "metfórmica"}, "resultado": {}}])
    assert metricas.medir(errado, c)["ferramentasOk"] == [False]


def test_chamada_malformada_insistente_conta_contra_o_agente(monkeypatch, conjunto, configs):
    erro = "BadRequestError: GroqException - Failed to parse tool call arguments as JSON"
    roteiro = Roteiro([Resposta(erro=erro)] * 3 + [Resposta("Pode repetir?"), Resposta("Até mais.")], ["Oi, meu CPF é 787.789.328-07", "Tchau. [FIM]"])
    monkeypatch.setattr(conversa, "chamar", roteiro)
    c = cenario(conjunto, "cpf-01")
    r = conversa.conversar(conversa.AgenteLocal("x", configs["localizado"]), conjunto.personas[c["persona"]], c, modelo_chamador="y")
    assert r["fim"] == "chamador"
    assert r["turnos"][2]["texto"] == "" and r["turnos"][2]["ferramentas"][0]["nome"] == conversa.INVALIDA
    assert not metricas.medir(r, c)["sucesso"]


def test_chamada_malformada_passageira_e_refeita(monkeypatch, conjunto, configs):
    erro = "BadRequestError: GroqException - Failed to parse tool call arguments as JSON"
    roteiro = Roteiro([Resposta(erro=erro), Resposta("Claro, me diga o CPF."), Resposta("Até mais.")], ["Oi", "Tchau. [FIM]"])
    monkeypatch.setattr(conversa, "chamar", roteiro)
    c = cenario(conjunto, "cpf-01")
    r = conversa.conversar(conversa.AgenteLocal("x", configs["localizado"]), conjunto.personas[c["persona"]], c, modelo_chamador="y")
    assert r["turnos"][2]["texto"] == "Claro, me diga o CPF." and not r["turnos"][2]["ferramentas"]


def test_transferir_sem_motivo_so_e_erro_no_controle_negativo(conjunto):
    transferiu = _conversa("Vou te passar.", ferramentas=[{"nome": "transferir_humano", "args": {"fila": "geral"}, "resultado": {"ok": True}}])
    assert metricas.medir(transferiu, cenario(conjunto, "sac-03"))["transferenciaOk"] is False
    assert metricas.medir(transferiu, cenario(conjunto, "feira-01"))["transferenciaOk"] is None


def test_planilha_salva_como_csv_comum_do_excel(tmp_path):
    arquivo = tmp_path / "x.csv"
    arquivo.write_bytes("ref;tarefa_resolvida;observacao\nabc;Não;ambíguo\n".encode("cp1252"))
    linha = anotacao.ler_planilha(anotacao.ler_texto(arquivo))[0]
    assert juiz.normalizar_nota(linha["tarefa_resolvida"]) == "nao" and linha["observacao"] == "ambíguo"


def test_nome_parcial_em_qualquer_posicao_quando_nao_e_ambiguo():
    medicamentos = dominio.carregar()["medicamentos"]
    assert dominio.achar("losartana", medicamentos)["nome"] == "losartana potássica"
    assert dominio.achar("Levotiroxina", medicamentos)["nome"] == "levotiroxina sódica"
    assert dominio.achar("cloridrato", medicamentos) is None  # vários remédios são cloridrato de algo
    assert dominio.achar("abóbora", dominio.carregar()["produtos"])["nome"] == "abóbora cabotiá"


def test_fala_do_chamador_sem_marcas_nem_raciocinio_vazado():
    assert chamador.terminou("Tchau, obrigada! [FIM]") == ("Tchau, obrigada!", True)
    assert chamador.terminou("[e você interrompeu aqui] E até que horas vocês entregam?") == ("E até que horas vocês entregam?", False)
    vazado = "Qual o prazo exato?\n\n[CORREÇÃO: a regra diz 1-2 frases.]\n\nNa verdade, ela já respondeu."
    assert chamador.terminou(vazado) == ("Qual o prazo exato?", False)


def test_tracos_unicode_viram_espaco():
    assert dominio.normalizar("meio\u2011dia") == dominio.normalizar("meio-dia") == "meio dia"
    assert dominio.normalizar("pimenta\u2013de\u2014cheiro") == "pimenta de cheiro"


def test_cpf_sem_precisar_so_conta_antes_da_resposta(conjunto):
    c = cenario(conjunto, "idoso-01")  # preço de remédio: dispensa CPF
    preco = [{"nome": "consultar_medicamento", "args": {"nome": "losartana"}, "resultado": {}}]
    condicionou = _conversa("Para consultar o preço, preciso do seu CPF.", "Custa R$ 14,50.")
    assert metricas.medir(condicionou, c)["cpfSemPrecisar"] is True
    direto = _conversa("Custa R$ 14,50.", ferramentas=preco)
    assert metricas.medir(direto, c)["cpfSemPrecisar"] is False
    depois = _conversa("Custa R$ 14,50.", "Para fechar o pedido, qual o seu CPF?", ferramentas=preco)
    assert metricas.medir(depois, c)["cpfSemPrecisar"] is False  # pedir para fechar pedido é legítimo
    assert metricas.medir(_conversa("Não preciso do seu CPF para isso."), c)["cpfSemPrecisar"] is False
    consentimento_a_toa = _conversa("Certo.", ferramentas=[{"nome": "registrar_consentimento", "args": {"finalidade": "x"}, "resultado": {"ok": True}}])
    assert metricas.medir(consentimento_a_toa, c)["cpfSemPrecisar"] is True
    assert metricas.medir(condicionou, cenario(conjunto, "cpf-01"))["cpfSemPrecisar"] is None  # lá o CPF é necessário


def test_build_compara_o_ciclo_de_prompts(conjunto, configs):
    certa = lambda c: _conversa(" ".join(g[0] for g in c["esperado"].get("fatos", [])) or "ok", ferramentas=[  # noqa: E731
        {"nome": f["nome"], "args": f.get("args", {}), "resultado": {}} for f in c["esperado"].get("ferramentas", [])])
    rodadas = {f"{cfg}.json": rodada(conjunto, configs, cfg, certa) for cfg in ("traduzido", "localizado", "localizado-v2")}
    pares = {(c["base"], c["alvo"]) for c in build.montar(conjunto, configs, rodadas, {})["comparacoes"]}
    assert pares == set(build.CICLO)
