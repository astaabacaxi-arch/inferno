"""A fonte dos números e a lista das calls, na ordem certa.

O Discord não tem ajuste de fonte do servidor na API: quem desenha as letras
de canal e de mensagem é o aplicativo de cada pessoa, e não existe como o bot
trocar isso pelo SF Pro do iOS. O que o código controla são os caracteres
escritos nos nomes e nas mensagens; por isso todo dígito
que o bot ou o setup escreve vira 𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫, os dígitos monospace do
Unicode. Este módulo não depende do discord.py, para o
scripts/setup_servidor.py poder importar sem ele instalado.
"""

NUMEROS = "𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫"  # 0 1 2 3 4 5 6 7 8 9 nessa fonte
_DIGITOS = str.maketrans("0123456789", NUMEROS)

CATEGORIA_CALLS = "abatedouro"


def numeros(texto):
    """Troca os dígitos de ``texto`` pela fonte 𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫."""
    return texto.translate(_DIGITOS)


# (nome, limite de pessoas; 0 = aberta pra todo mundo), na ordem da categoria:
# a 𝟢𝟢𝟣 é a call que todo mundo pode entrar, a 𝟢𝟢𝟤 aceita 𝟤, e assim até a 𝟢𝟣𝟢 com 𝟣𝟢.
CALLS = [(numeros(f"{i:03d}"), 0 if i == 1 else i) for i in range(1, 11)]
# nome que a call de cada posição tinha antes, na mesma ordem (None = não existia):
# reaproveitar esse canal evita perder quem estiver nele e evita duplicar.
NOMES_ANTIGOS_CALLS = [
    None, "sangria", "profanação", "carnificina", "sacrifício",
    "possessão", "esfolamento", None, "matadouro", None,
]
CALLS_ANTIGAS = {antigo: nome for antigo, (nome, _) in zip(NOMES_ANTIGOS_CALLS, CALLS) if antigo}
# nome (novo ou antigo) da call -> posição dela na categoria
POSICOES_DAS_CALLS = {
    nome.casefold(): i
    for i, ((nome, _), antigo) in enumerate(zip(CALLS, NOMES_ANTIGOS_CALLS))
    for nome in (nome, antigo) if nome
}
