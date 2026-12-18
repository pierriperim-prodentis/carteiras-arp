"""
splash.py — tela de abertura com a logo da Pródentis ("Atualizando as bases de dados").

Aparece na primeira abertura do app (Carteiras), enquanto entra e carrega a carteira.
Some com um fade quando a tela termina; se algo travar, some sozinha depois de 25 s.

Uso no app.py:
    tela = splash.abrir()      # antes de nav.run()
    ...
    splash.fechar(tela)        # depois de nav.run() (em finally)
"""
import base64
import os

import streamlit as st

_LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "logo_prodentis.png")
_CHAVE = "_splash_visto"

_CSS = """
<style>
[data-testid="stElementContainer"]:has(.splash-arp){position:absolute !important;height:0;margin:0}
.splash-arp{position:fixed;inset:0;z-index:999999;background:#241522;display:flex;flex-direction:column;
  align-items:center;justify-content:center;gap:26px;animation:spEntra .25s ease-out,spSai .45s ease-in 25s forwards}
.splash-arp img{width:min(340px,70vw);height:auto}
.splash-arp .sp-trilho{width:180px;height:2px;border-radius:2px;background:#4E3249;overflow:hidden;position:relative}
.splash-arp .sp-trilho i{position:absolute;top:0;left:-40%;width:40%;height:100%;border-radius:2px;
  background:linear-gradient(90deg,#C46AB5,#00C4DC);animation:spCorre 1.3s ease-in-out infinite}
.splash-arp .sp-txt{font-family:'Inter','Segoe UI',sans-serif;font-size:15px;color:#E9B8E0;letter-spacing:.2px}
.splash-arp.sai{animation:spSai .45s ease-in forwards;pointer-events:none}
@keyframes spCorre{0%{left:-40%}100%{left:100%}}
@keyframes spEntra{from{opacity:0}to{opacity:1}}
@keyframes spSai{from{opacity:1}to{opacity:0;visibility:hidden}}
</style>
"""


def _html(classe: str) -> str:
    try:
        with open(_LOGO, "rb") as f:
            img = f'<img src="data:image/png;base64,{base64.b64encode(f.read()).decode()}" alt="Pródentis">'
    except OSError:
        img = '<div style="font:700 42px Inter,sans-serif;color:#C46AB5">Pró<span style="color:#00C4DC">dentis</span></div>'
    return (_CSS + f'<div class="splash-arp {classe}">{img}'
            '<div class="sp-trilho"><i></i></div><div class="sp-txt">Atualizando as bases de dados</div></div>')


def abrir():
    """Mostra a tela se ainda não foi vista nesta sessão. Devolve o espaço dela (ou None)."""
    if st.session_state.get(_CHAVE):
        return None
    tela = st.empty()
    tela.markdown(_html(""), unsafe_allow_html=True)
    return tela


def fechar(tela) -> None:
    """Some com a tela (fade) e marca como vista."""
    if tela is None:
        return
    st.session_state[_CHAVE] = True
    try:
        tela.markdown(_html("sai"), unsafe_allow_html=True)
    except Exception:
        tela.empty()


def mostrar_de_novo() -> None:
    """Faz a tela voltar no próximo carregamento (usado no "Recarregar sistema")."""
    st.session_state[_CHAVE] = False
