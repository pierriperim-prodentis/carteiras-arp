"""
Minha carteira — app das assessoras da ARP.

Cada assessora entra com e-mail e senha (login do Supabase) e vê SÓ os
números dela: a trava fica no próprio banco (Row Level Security), não aqui.
Este código pode ser público: não tem nenhuma chave secreta.

Gestores (tabela carteira_gestores: Pi e André) entram com o próprio login e
veem a visão geral das 7 carteiras, sem a aba Registrar.

Formulário "Registrar atendimento" (pensado para o celular): grava em
carteira_registros e o robô da Base copia para a aba INTERACOES da assessora.
No link de teste (…streamlit.app/?teste=1) grava com teste = true: não vai
para a planilha nem para o placar oficial.

"Lembrar neste aparelho": guarda no navegador só a chave de acesso do login
(refresh token, que muda a cada uso), nunca a senha. "Sair" apaga a chave.

Secrets (Streamlit Cloud > Settings > Secrets):
    SUPABASE_URL = "https://xxxx.supabase.co"
    SUPABASE_ANON_KEY = "sb_publishable_..."     # chave PÚBLICA (nunca a secreta)
"""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import unicodedata

import requests
import streamlit as st
import streamlit.components.v1 as components

import carteiras_dados as cd

_ICONE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "icon-192.png")  # símbolo da Pródentis
st.set_page_config(page_title="Minha carteira — ARP", page_icon=_ICONE if os.path.exists(_ICONE) else "🦷",
                   layout="wide", initial_sidebar_state="expanded")

# Tela de abertura com a logo da Pródentis (splash.py): fica até a carteira (ou o login) aparecer.
try:
    import splash
    _tela = splash.abrir()
except Exception:
    splash, _tela = None, None


def _fim_splash():
    if _tela is not None:
        splash.fechar(_tela)

st.markdown("""<style>
#MainMenu, footer, [data-testid="stHeader"], [data-testid="stToolbar"]{visibility:hidden;height:0}
section[data-testid="stMain"], [data-testid="stAppViewContainer"]{background:#F5F3FA !important}
[data-testid="stMainBlockContainer"]{padding:0 !important;max-width:100% !important;width:100% !important}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"]{gap:0 !important}
/* menu lateral fixo e estreito: sem botão de encolher (o de reabrir ficava no cabeçalho escondido) */
section[data-testid="stSidebar"], section[data-testid="stSidebar"][aria-expanded="false"]{
  width:210px !important;min-width:210px !important;max-width:210px !important;
  transform:none !important;margin-left:0 !important;visibility:visible !important;display:flex !important}
[data-testid="stSidebarContent"]{width:210px !important;min-width:210px !important;transform:none !important;opacity:1 !important;visibility:visible !important}
[data-testid="stSidebarUserContent"]{width:100% !important}
[data-testid="stSidebarResizeHandle"]{display:none !important}
[data-testid="stSidebarCollapseButton"], [data-testid="stSidebarCollapsedControl"],
[data-testid="stExpandSidebarButton"], [data-testid="stSidebarHeader"]{display:none !important}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"]{padding:24px 12px !important;box-sizing:border-box}
[data-testid="stSidebarContent"]{padding:0 !important;overflow-x:hidden !important}
section[data-testid="stSidebar"] a{font-size:11.5px;overflow-wrap:anywhere}
section[data-testid="stSidebar"] p, section[data-testid="stSidebar"] button{font-size:13px !important}
/* abas e "Minha conta" do celular */
.st-key-abas, .st-key-conta_cel{padding:10px 14px !important}
.st-key-conta_cel{display:none !important}
iframe[title*="lembrar"]{display:block}
@media (max-width: 700px){
  section[data-testid="stSidebar"]{display:none !important}
  .st-key-conta_cel{display:block !important}
  .st-key-login{padding:20px 16px !important}
}
.st-key-login{padding:28px 32px;max-width:460px}
</style>""", unsafe_allow_html=True)

URL = str(st.secrets.get("SUPABASE_URL", "")).rstrip("/")
CHAVE = str(st.secrets.get("SUPABASE_ANON_KEY", "")).strip()
TIMEOUT = 20


def _h(token=None):
    h = {"apikey": CHAVE, "Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def entrar(email, senha):
    r = requests.post(f"{URL}/auth/v1/token", params={"grant_type": "password"}, headers=_h(),
                      json={"email": email.strip().lower(), "password": senha}, timeout=TIMEOUT)
    return r.json() if r.status_code == 200 else None


def renovar(refresh):
    r = requests.post(f"{URL}/auth/v1/token", params={"grant_type": "refresh_token"}, headers=_h(),
                      json={"refresh_token": refresh}, timeout=TIMEOUT)
    return r.json() if r.status_code == 200 else None


def ler(tabela, token, filtros=None):
    """Lê a tabela em páginas de 1000 (o banco devolve no máximo 1000 linhas por vez)."""
    linhas, inicio = [], 0
    while True:
        p = {"select": "*", **(filtros or {}), "limit": 1000, "offset": inicio}
        r = requests.get(f"{URL}/rest/v1/{tabela}", headers=_h(token), params=p, timeout=TIMEOUT)
        if r.status_code == 401:
            raise PermissionError
        r.raise_for_status()
        pagina = r.json()
        linhas.extend(pagina)
        if len(pagina) < 1000:
            return linhas
        inicio += 1000


def trocar_senha(token, nova):
    r = requests.put(f"{URL}/auth/v1/user", headers=_h(token), json={"password": nova}, timeout=TIMEOUT)
    return r.status_code == 200




def gravar_registro(token, dados):
    r = requests.post(f"{URL}/rest/v1/carteira_registros", headers={**_h(token), "Prefer": "return=representation"},
                      json=dados, timeout=TIMEOUT)
    if r.status_code == 401:
        raise PermissionError
    if r.status_code >= 300:
        raise RuntimeError(r.text[:300])
    return r.json()[0]


def agora_utc():
    return datetime.now(timezone.utc).isoformat()


def gravar_lote(token, linhas):
    r = requests.post(f"{URL}/rest/v1/carteira_registros", headers={**_h(token), "Prefer": "return=minimal"},
                      json=linhas, timeout=TIMEOUT)
    if r.status_code == 401:
        raise PermissionError
    if r.status_code >= 300:
        raise RuntimeError(r.text[:300])
    return len(linhas)


def corrigir_registro(token, rid, dados):
    """Corrige/apaga um registro do próprio dia (o banco recusa outros). O robô ajusta a planilha."""
    r = requests.patch(f"{URL}/rest/v1/carteira_registros", params={"id": f"eq.{int(rid)}"},
                       headers={**_h(token), "Prefer": "return=representation"}, json=dados, timeout=TIMEOUT)
    if r.status_code == 401:
        raise PermissionError
    if r.status_code >= 300:
        raise RuntimeError(r.text[:300])
    linhas = r.json()
    if not linhas:
        raise LookupError("só dá para corrigir registros de hoje")
    return linhas[0]


PASTA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "componentes")
_lembrar = components.declare_component("lembrar", path=os.path.join(PASTA, "lembrar"))
_registrar = components.declare_component("registrar", path=os.path.join(PASTA, "registrar"))
_lote = components.declare_component("lote", path=os.path.join(PASTA, "lote"))


def chave(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(s.split())


TESTE = st.query_params.get("teste") == "1"

if not URL or not CHAVE:
    st.error("App sem configuração (SUPABASE_URL / SUPABASE_ANON_KEY nos Secrets).")
    _fim_splash()
    st.stop()

sessao = st.session_state.get("sessao")

if not sessao:
    # 1) aparelho lembrado? entra direto com a chave guardada no navegador
    if st.session_state.get("saiu"):
        _lembrar(modo="apagar", valor="", key="lembrar", default=None)
        guardado = ""
    else:
        guardado = _lembrar(modo="ler", valor="", key="lembrar", default=None)
        if guardado is None:          # o navegador ainda não respondeu
            st.stop()
    if guardado:
        s = renovar(guardado)
        if s:
            st.session_state["sessao"] = s
            st.session_state["lembrar_ok"] = True
            st.rerun()
        st.session_state["saiu"] = True      # chave vencida: apaga e pede login
        st.rerun()
    # 2) login normal
    with st.container(key="login"):
        _logo = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "logo_prodentis.png")
        if os.path.exists(_logo):
            st.image(_logo, width=230)
        st.markdown("## Minha carteira")
        st.caption("Entre com o seu e-mail da Pródentis e a senha que você recebeu.")
        with st.form("login_form"):
            email = st.text_input("E-mail")
            senha = st.text_input("Senha", type="password")
            lembrar = st.checkbox("Lembrar neste aparelho", value=True,
                                  help="Não pede a senha de novo neste celular/computador até você tocar em Sair. Não use em aparelho de outra pessoa.")
            ok = st.form_submit_button("Entrar", type="primary", use_container_width=True)
        if ok:
            s = entrar(email, senha)
            if s:
                st.session_state["sessao"] = s
                st.session_state["lembrar_ok"] = lembrar
                st.session_state.pop("saiu", None)
                st.rerun()
            st.error("E-mail ou senha incorretos.")
    _fim_splash()
    st.stop()


def token_atual():
    return st.session_state["sessao"]["access_token"]


def renovar_ou_sair():
    novo = renovar(st.session_state["sessao"].get("refresh_token", ""))
    if not novo:
        st.session_state.pop("sessao", None)
        st.session_state["saiu"] = True
        st.rerun()
    st.session_state["sessao"] = novo
    return novo["access_token"]


# Os dados da carteira ficam guardados por 5 minutos para cada usuário (o robô só atualiza o banco de
# hora em hora). Assim trocar de aba, abrir um cliente ou voltar não busca tudo de novo no banco.
# Os registros do dia (Registrar / Fim do dia) continuam sendo lidos na hora, sem guardar.
CACHE_SEG = 300


@st.cache_data(ttl=CACHE_SEG, show_spinner=False)
def _perfil(uid, _tok):
    """(tem acesso, é gestor). Pi e André não têm carteira, mas leem as 7 (permissão no banco)."""
    if ler("carteira_usuarios", _tok):
        return True, False
    g = bool(ler("carteira_gestores", _tok))
    return g, g


@st.cache_data(ttl=CACHE_SEG, show_spinner="Carregando a carteira…")
def _dados(uid, _tok, dia):
    """As 5 tabelas buscadas ao mesmo tempo (antes era uma depois da outra)."""
    consultas = {
        "carteira_resumo": {},
        "carteira_placar_dia": {"data": f"gte.{cd.desde(45)}", "order": "data"},
        "carteira_agenda_dia": {"data": f"eq.{dia}"},
        "carteira_clientes": dict([cd.FILTRO_CLIENTES]),
        "carteira_interacoes": {"valido": "eq.true"},
    }
    with ThreadPoolExecutor(max_workers=len(consultas)) as ex:
        fut = {t: ex.submit(ler, t, _tok, f) for t, f in consultas.items()}
        return {t: f.result() for t, f in fut.items()}


def carregar():
    tok = token_atual()
    uid = st.session_state["sessao"].get("user", {}).get("id") or st.session_state["sessao"].get("user", {}).get("email", "")
    for tentativa in (1, 2):
        try:
            ok, gestor = _perfil(uid, tok)
            if not ok:
                return None, tok
            st.session_state["gestor"] = gestor
            return _dados(uid, tok, str(cd.hoje())), tok
        except PermissionError:                          # chave vencida: renova e tenta de novo
            if tentativa == 2:
                raise
            tok = renovar_ou_sair()


tab, token = carregar()

# mantém a chave guardada no aparelho sempre atualizada (ela muda a cada renovação)
_lembrar(modo="gravar" if st.session_state.get("lembrar_ok") else "apagar",
         valor=st.session_state["sessao"].get("refresh_token", "") if st.session_state.get("lembrar_ok") else "",
         key="lembrar", default=None)


def sair():
    st.session_state.pop("sessao", None)
    st.session_state["saiu"] = True
    st.rerun()


def painel_conta(sufixo):
    if st.button("🔄 Atualizar", key="atu" + sufixo):
        st.rerun()
    with st.expander("🔑 Trocar minha senha"):
        n1 = st.text_input("Nova senha (mínimo 8 caracteres)", type="password", key="n1" + sufixo)
        n2 = st.text_input("Repita a nova senha", type="password", key="n2" + sufixo)
        if st.button("Salvar nova senha", key="sv" + sufixo):
            if len(n1) < 8 or n1 != n2:
                st.error("As senhas precisam ser iguais e ter 8 caracteres ou mais.")
            elif trocar_senha(token_atual(), n1):
                st.success("Senha trocada.")
            else:
                st.error("Não consegui trocar agora. Tente de novo.")
    if st.button("Sair", key="sair" + sufixo):
        sair()


email_eu = st.session_state["sessao"].get("user", {}).get("email", "")
with st.sidebar:
    st.caption(f"{'Conectado' if st.session_state.get('gestor') else 'Conectada'} como  \n**{email_eu}**")
    painel_conta("_lat")

if tab is None:
    st.warning("Seu login ainda não está ligado a uma carteira. Fale com o Pi.")
    _fim_splash()
    st.stop()

if st.session_state.get("gestor"):
    # visão geral (a mesma página Carteiras do menuarp); gestor não registra atendimentos
    cd.mostrar(cd.montar(tab, "gestor"))
    with st.container(key="conta_cel"):
        with st.expander(f"👤 Minha conta · {email_eu}"):
            painel_conta("_cel")
    _fim_splash()
    st.stop()

dados = cd.montar(tab, "assessora")
a = dados["assessores"][0] if dados["assessores"] else None

aba = "carteira"
if a:
    with st.container(key="abas"):
        # celular abre no Registrar; computador abre na carteira
        ua = str(st.context.headers.get("User-Agent", "")).lower()
        celular = any(x in ua for x in ("iphone", "android", "mobile", "ipad"))
        # no celular: até 16h abre no Registrar; depois das 16h, no Fim do dia
        hora = datetime.now(cd.TZ).hour
        padrao = ("✅ Fim do dia" if hora >= 16 else "📝 Registrar") if celular else "📊 Carteira"
        esc = st.segmented_control("Tela", ["📝 Registrar", "✅ Fim do dia", "📊 Carteira"], default=padrao,
                                   key="aba", label_visibility="collapsed")
    aba = {"📝 Registrar": "registrar", "✅ Fim do dia": "lote"}.get(esc or padrao, "carteira")

if aba in ("registrar", "lote"):
    hoje = cd.hoje()
    try:
        regs = ler("carteira_registros", token_atual(), {"data": f"eq.{hoje}"})
    except PermissionError:
        renovar_ou_sair()
        regs = ler("carteira_registros", token_atual(), {"data": f"eq.{hoje}"})
    clientes = [{"n": c["cliente"], "st": c.get("status"),
                 "ult": (c["ultima_compra"][5:7] + "/" + c["ultima_compra"][:4]) if c.get("ultima_compra") else None,
                 "sist": c.get("sist_implantes")} for c in a.get("clientes", [])]
    atendidos = {chave(r["cliente"]) for r in regs} | {chave(x["cliente"]) for x in a.get("agenda_hoje", []) if x.get("atendido")}
    agenda = [x["cliente"] for x in sorted(a.get("agenda_hoje", []), key=lambda x: x.get("posicao", 99))
              if chave(x["cliente"]) not in atendidos]
    na_agenda = {chave(x["cliente"]) for x in a.get("agenda_hoje", [])}
    for c in clientes:
        c["agenda"] = chave(c["n"]) in na_agenda
    ph = next((p for p in a.get("placar", []) if p.get("data") == hoje), {})
    pendentes = [r for r in regs if not r.get("copiado_em") and not r.get("apagado") and (TESTE or not r.get("teste"))]
    meus = []
    for r in sorted(regs, key=lambda x: x.get("criado_em") or "", reverse=True):
        if r.get("apagado") or bool(r.get("teste")) != TESTE:
            continue
        try:
            hora = datetime.fromisoformat(str(r["criado_em"]).replace("Z", "+00:00")).astimezone(cd.TZ).strftime("%Hh%M")
        except Exception:
            hora = ""
        meus.append({**{k: v for k, v in r.items() if v is not None}, "hora": hora})
    feitos = int(ph.get("atendimentos") or 0) + len(pendentes)

    if aba == "lote":
        def _d_cli(c):
            u = c.get("ultima_compra")
            return " · ".join(x for x in [c.get("status"), ("última compra " + u[5:7] + "/" + u[:4]) if u else None] if x)
        por_nome = {c["cliente"]: c for c in a.get("clientes", [])}
        ag_l = [{"n": x["cliente"], "d": " · ".join(v for v in [x.get("status"), x.get("motivo"),
                 ("risco " + "R$ {:,.0f}".format(x["valor_risco"]).replace(",", ".") + "/mês") if x.get("valor_risco") else None] if v)}
                for x in sorted(a.get("agenda_hoje", []), key=lambda x: x.get("posicao", 99)) if chave(x["cliente"]) not in atendidos]
        limite = (datetime.now(cd.TZ).date() - timedelta(days=10)).isoformat()
        rec, vistos_rec = [], {chave(x["n"]) for x in ag_l} | atendidos
        for it in a.get("interacoes", []):                    # já vêm do mais novo para o mais antigo
            k = chave(it.get("cliente"))
            if not it.get("cliente") or k in vistos_rec or (it.get("data") or "") < limite:
                continue
            pc = it.get("proximo_contato")
            if it.get("resultado") == "Orçamento enviado":
                d = "Orçamento enviado em " + str(it["data"])[8:10] + "/" + str(it["data"])[5:7]
            elif it.get("resultado") == "Vai retornar" or (pc and pc <= hoje):
                d = ("Combinou retorno para " + pc[8:10] + "/" + pc[5:7]) if pc else "Ficou de retornar"
            else:
                continue
            vistos_rec.add(k)
            rec.append({"n": it["cliente"], "d": d})
        todos = [{"n": c["cliente"], "d": _d_cli(c)} for c in a.get("clientes", [])]
        resp_l = st.session_state.get("resposta_lote")
        v = _lote(dados={"nome": f"Minha carteira — {a['nome']}", "feitos": feitos, "meta": int(ph.get("meta") or 20),
                         "teste": TESTE, "agenda": ag_l, "recentes": rec[:15], "clientes": todos, "resposta": resp_l},
                  key="lote", default=None)
        ja_l = st.session_state.setdefault("nonces_lote", set())
        if v and v.get("nonce") and v["nonce"] not in ja_l:
            ja_l.add(v["nonce"])
            oficiais = {chave(c["cliente"]): c["cliente"] for c in a.get("clientes", [])}
            linhas = []
            for it in v.get("itens") or []:
                nome = oficiais.get(chave(it.get("cliente")))
                if not nome or it.get("resultado") not in {"Pedido fechado", "Orçamento enviado", "Vai retornar", "Sem resposta",
                                                         "Sem interesse no momento", "Só relacionamento", "Troca"}:
                    continue
                linhas.append({"cliente": nome, "cliente_novo": False, "resultado": it["resultado"],
                               "origem": it.get("origem") if it.get("origem") in ("Ativo (eu procurei)", "Receptivo (cliente procurou)") else "Ativo (eu procurei)",
                               "tipo": it.get("tipo") if it.get("tipo") in ("Whatsapp", "Telefone", "Loja", "Visita", "E-mail") else "Whatsapp",
                               "teste": TESTE})
            try:
                if not linhas:
                    raise ValueError
                try:
                    n = gravar_lote(token_atual(), linhas)
                except PermissionError:
                    renovar_ou_sair()
                    n = gravar_lote(token_atual(), linhas)
                st.session_state["resposta_lote"] = {"nonce": v["nonce"], "ok": True, "n": n}
            except Exception:
                st.session_state["resposta_lote"] = {"nonce": v["nonce"], "ok": False,
                                                     "erro": "Não consegui registrar agora. Confira a internet e tente de novo."}
            st.rerun()
    else:

        resp = st.session_state.get("resposta")
        valor = _registrar(dados={"nome": f"Minha carteira — {a['nome']}", "clientes": clientes, "agenda": agenda,
                                  "feitos": feitos, "meta": int(ph.get("meta") or 20), "teste": TESTE, "resposta": resp,
                                  "meus": meus},
                           key="registrar", default=None)
        feitos_nonces = st.session_state.setdefault("nonces", set())
        if valor and valor.get("nonce") and valor["nonce"] not in feitos_nonces:
            feitos_nonces.add(valor["nonce"])
            acao = valor.get("acao")
            if acao == "apagar":
                try:
                    try:
                        novo = corrigir_registro(token_atual(), valor["id"], {"apagado": True, "editado_em": agora_utc(), "sync_pendente": True})
                    except PermissionError:
                        renovar_ou_sair()
                        novo = corrigir_registro(token_atual(), valor["id"], {"apagado": True, "editado_em": agora_utc(), "sync_pendente": True})
                    st.session_state["resposta"] = {"nonce": valor["nonce"], "ok": True, "registro": novo, "acao": "apagar"}
                except LookupError:
                    st.session_state["resposta"] = {"nonce": valor["nonce"], "ok": False, "erro": "Só dá para apagar registros de hoje."}
                except Exception:
                    st.session_state["resposta"] = {"nonce": valor["nonce"], "ok": False, "erro": "Não consegui apagar agora. Tente de novo."}
                st.rerun()
            r = dict(valor.get("registro") or {})
            oficiais = {chave(c["n"]): c["n"] for c in clientes}
            nome = " ".join(str(r.get("cliente", "")).split())
            if chave(nome) in oficiais:                     # digitou diferente, mas é cliente da carteira
                nome, r["cliente_novo"] = oficiais[chave(nome)], False
            campos = ("cliente_novo", "origem", "tipo", "resultado", "proximo_contato", "sist_implantes",
                      "concorrente", "motivo", "nivel_risco", "observacoes",
                      "op_classificacao", "op_oportunidade", "op_potencial", "op_valor", "op_proxima_acao", "op_data_proxima",
                      "mig_loja", "mig_codigo")
            linha = {k: r.get(k) for k in campos}
            if linha.get("op_classificacao"):          # região da oportunidade = loja principal do cliente
                lojas = next((c.get("lojas") or "" for c in a.get("clientes", []) if c.get("cliente") == nome), "")
                linha["op_regiao"] = {"PMW": "Palmas", "ITZ": "Imperatriz", "SLZ": "São Luís"}.get(lojas.strip()[:3].upper())
            linha.update(cliente=nome, teste=TESTE)
            if acao == "editar":                       # correção: não muda o novo cadastro nem o modo de teste
                for k in ("mig_loja", "mig_codigo", "teste"):
                    linha.pop(k, None)
                linha.update(editado_em=agora_utc(), sync_pendente=True)
                if not linha.get("op_classificacao"):
                    linha["op_regiao"] = None
            try:
                try:
                    novo = (corrigir_registro(token_atual(), valor["id"], linha) if acao == "editar"
                            else gravar_registro(token_atual(), linha))
                except PermissionError:
                    renovar_ou_sair()
                    novo = (corrigir_registro(token_atual(), valor["id"], linha) if acao == "editar"
                            else gravar_registro(token_atual(), linha))
                st.session_state["resposta"] = {"nonce": valor["nonce"], "ok": True, "registro": novo, "acao": acao}
            except LookupError:
                st.session_state["resposta"] = {"nonce": valor["nonce"], "ok": False, "erro": "Só dá para corrigir registros de hoje."}
            except Exception:
                st.session_state["resposta"] = {"nonce": valor["nonce"], "ok": False,
                                                "erro": "Não consegui salvar agora. Confira a internet e tente de novo."}
            st.rerun()
else:
    cd.mostrar(dados)

with st.container(key="conta_cel"):
    with st.expander(f"👤 Minha conta · {email_eu}"):
        painel_conta("_cel")

_fim_splash()
