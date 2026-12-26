"""Nomes em letras normais, os dígitos das calls e a lista delas na ordem certa.

``normalizar``/``chave`` continuam reconhecendo nome já estilizado em outra
família (ex.: ``𝖺𝖻𝗂𝗌𝗆𝗈`` ou ``𝖼𝗈𝗇𝖿𝖾𝗌𝗌𝗂𝗈𝗇𝖺́𝗋𝗂𝗈``) pra achar canal antigo e
voltar as letras ao normal, sem trocar a palavra que o dono escolheu.
Só os dígitos das calls ficam na fonte pedida: ``𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫``.
Este módulo não depende do discord.py, para o scripts/setup_servidor.py
poder importar sem ele instalado.
"""
import unicodedata

NUMEROS = "𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫"  # 0 1 2 3 4 5 6 7 8 9, como pedido nas calls
_DIGITOS = str.maketrans("0123456789", NUMEROS)
# famílias com (capital, minúscula) só pra reconhecer nome já estilizado em outra fonte
_FAMILIAS = [
    (0x1D400, 0x1D41A),  # bold
    (0x1D434, 0x1D44E),  # italic (h é U+210E, tratado abaixo)
    (0x1D468, 0x1D482),  # bold italic
    (0x1D5A0, 0x1D5BA),  # sans-serif
    (0x1D5D4, 0x1D5EE),  # sans-serif bold
    (0x1D608, 0x1D622),  # sans-serif italic
    (0x1D63C, 0x1D656),  # sans-serif bold italic
    (0x1D670, 0x1D68A),  # monospace
]
_REVERSO = {}
for _capital, _minuscula in _FAMILIAS:
    for _i in range(26):
        _REVERSO[chr(_capital + _i)] = chr(ord("A") + _i)
        _REVERSO[chr(_minuscula + _i)] = chr(ord("a") + _i)
_REVERSO["ℎ"] = "h"
for _ini in (0x1D7CE, 0x1D7D8, 0x1D7E2, 0x1D7EC, 0x1D7F6):  # bold, double-struck, monospace, sans, sans bold
    for _i in range(10):
        _REVERSO[chr(_ini + _i)] = str(_i)

SERVIDOR = "inferno"
INFERNO = "inferno"  # canal #inferno do painel (mesma palavra do servidor)
SUBMUNDO = "submundo"
CATEGORIA_CALLS = "abatedouro"
CONFESSIONARIO = "confessionário"


def numeros(texto):
    """Troca os dígitos de ``texto`` pela fonte 𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫 (só as calls usam isto)."""
    return texto.translate(_DIGITOS)


def normalizar(texto):
    """Volta letra/dígito estilizado pro normal (𝖺->a, 𝟢->0), compondo o acento (NFC)."""
    return unicodedata.normalize("NFC", "".join(_REVERSO.get(c, c) for c in texto))


def chave(texto):
    """Chave de comparação de nomes: sem fonte, sem acento, minúscula.

    ``confessionário``, ``𝖼𝗈𝗇𝖿𝖾𝗌𝗌𝗂𝗈𝗇𝖺𝗋𝗂𝗈`` e ``confessionario`` dão a mesma chave.
    """
    decomposto = unicodedata.normalize("NFD", normalizar(texto))
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn").casefold()


NOME_SERVIDOR = SERVIDOR
NOME_INFERNO = INFERNO
NOME_SUBMUNDO = SUBMUNDO
NOME_ABATEDOURO = CATEGORIA_CALLS
NOME_CONFESSIONARIO = CONFESSIONARIO

# (nome, limite de pessoas; 0 = aberta pra todo mundo), na ordem da categoria:
# a 𝟢𝟢𝟣 é a call que todo mundo pode entrar, a 𝟢𝟢𝟤 aceita 𝟤, e assim até a 𝟢𝟣𝟢 com 𝟣𝟢.
CALLS = [(numeros(f"{i:03d}"), 0 if i == 1 else i) for i in range(1, 11)]
# nome que a call de cada posição tinha antes, na mesma ordem (None = não existia):
# reaproveitar esse canal evita perder quem estiver nele e evita duplicar.
NOMES_ANTIGOS_CALLS = [
    None, "sangria", "profanação", "carnificina", "sacrifício",
    "possessão", "esfolamento", None, "matadouro", None,
]
CALLS_ANTIGAS = {chave(antigo): nome for antigo, (nome, _) in zip(NOMES_ANTIGOS_CALLS, CALLS) if antigo}
# nome (novo ou antigo) da call -> posição dela na categoria
POSICOES_DAS_CALLS = {
    chave(nome): i
    for i, ((nome, _), antigo) in enumerate(zip(CALLS, NOMES_ANTIGOS_CALLS))
    for nome in (nome, antigo) if nome
}
