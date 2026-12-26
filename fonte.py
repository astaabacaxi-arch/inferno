"""Aproximação Unicode da tipografia sans-serif pedida para mensagens no Discord."""
import unicodedata

DIGITOS = "𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫"


def sf_pro(texto):
    """Estiliza letras e números; preserva pontuação e os acentos portugueses.

    O Discord não aceita escolher SF Pro por API. Os glifos matemáticos sans-serif
    são Unicode e mantêm o texto selecionável, inclusive os números fornecidos.
    """
    saida = []
    for caractere in texto:
        for parte in unicodedata.normalize("NFD", caractere):
            if "A" <= parte <= "Z":
                saida.append(chr(0x1D5A0 + ord(parte) - ord("A")))
            elif "a" <= parte <= "z":
                saida.append(chr(0x1D5BA + ord(parte) - ord("a")))
            elif "0" <= parte <= "9":
                saida.append(DIGITOS[ord(parte) - ord("0")])
            else:
                saida.append(parte)
    return "".join(saida)
