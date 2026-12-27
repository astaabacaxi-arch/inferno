"""Letras e números normais, e a ordem/limite das calls."""
import unittest

import fonte


class FonteTests(unittest.TestCase):
    def test_nomes_em_letras_normais(self):
        self.assertEqual(fonte.NOME_SERVIDOR, "inferno")
        self.assertEqual(fonte.NOME_INFERNO, "inferno")
        self.assertEqual(fonte.NOME_SUBMUNDO, "submundo")
        self.assertEqual(fonte.NOME_CONFESSIONARIO, "confessionário")

    def test_normalizar_volta_as_letras_ao_normal_sem_trocar_a_palavra(self):
        self.assertEqual(
            fonte.normalizar("\U0001d5c2\U0001d5c7\U0001d5bf\U0001d5be\U0001d5cb\U0001d5c7\U0001d5c8"),
            "inferno")
        self.assertEqual(fonte.normalizar("𝖺𝖻𝗂𝗌𝗆𝗈"), "abismo")  # palavra do dono, só a fonte volta
        self.assertEqual(fonte.normalizar("𝟢𝟣𝟢"), "010")
        # outra família (monospace) volta pro mesmo normal
        self.assertEqual(fonte.normalizar("\U0001d692\U0001d697\U0001d68f\U0001d68e\U0001d69b\U0001d697\U0001d698"),
                         "inferno")

    def test_chave_ignora_fonte_e_acento(self):
        for nome in ("confessionário", "confessionario", "𝖼𝗈𝗇𝖿𝖾𝗌𝗌𝗂𝗈𝗇𝖺́𝗋𝗂𝗈"):
            self.assertEqual(fonte.chave(nome), "confessionario")
        self.assertEqual(fonte.chave("𝟢𝟣𝟢"), fonte.chave("010"))

if __name__ == "__main__":
    unittest.main()
