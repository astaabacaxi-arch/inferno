"""Regras de texto: link, linhas, caracteres e menções em massa."""
import re
import unicodedata

MAX_LINHAS = 5
MAX_CARACTERES = 200
MAX_MENCOES = 5
_MENCAO = re.compile(r"<@(?:!?(?P<usuario>[0-9]{15,20})|&(?P<cargo>[0-9]{15,20}))>")

_TLDS = (
    "com|net|org|br|pt|gg|io|ly|app|dev|xyz|link|site|online|store|shop|tv|info|"
    "club|live|fun|pro|vip|top|ru|gl|cc|ws|to"
)
_LINK = re.compile(
    rf"""
    [a-z][a-z0-9+.-]*://\S                   # qualquer esquema: https://, discord://
    | \bwww\.\S
    | \bdiscord\s*\.\s*gg\b
    | \b(?:t|wa)\.me/
    | \b[a-z0-9-]+\.[a-z]{{2,}}/\S           # dominio com caminho
    | \b[a-z0-9-]+\.(?:{_TLDS})\b            # dominio solto
    """,
    re.VERBOSE | re.IGNORECASE,
)


def tem_link(texto):
    # NFKC desfaz letras "estilizadas"; Cf são caracteres invisíveis usados pra furar filtro
    limpo = "".join(
        ch for ch in unicodedata.normalize("NFKC", texto) if unicodedata.category(ch) != "Cf"
    )
    return bool(_LINK.search(limpo))


def violacoes(texto):
    motivos = []
    if tem_link(texto):
        motivos.append("link")
    if len(texto.splitlines()) > MAX_LINHAS:
        motivos.append("linhas")
    if len(texto) > MAX_CARACTERES:
        motivos.append("caracteres")
    mencoes = {(m.lastgroup, m.group(m.lastgroup)) for m in _MENCAO.finditer(texto)}
    if len(mencoes) > MAX_MENCOES:
        motivos.append("menções em massa")
    return motivos
