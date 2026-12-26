"""Letras normais, dígitos 𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫 só nas calls, e a ordem/limite delas."""
import unittest

import fonte


class FonteTests(unittest.TestCase):
    def test_numeros_trocam_os_digitos_pela_fonte_nova(self):
        self.assertEqual(fonte.numeros("0123456789"), "𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫")
        self.assertEqual(fonte.numeros("sem digito"), "sem digito")
        self.assertEqual(fonte.numeros("𝟢𝟢𝟣 e 𝟣𝟢"), "𝟢𝟢𝟣 e 𝟣𝟢")  # já trocado, não mexe

    def test_calls_comecam_pela_aberta_e_vao_ate_10(self):
        self.assertEqual(
            [nome for nome, _ in fonte.CALLS],
            ["𝟢𝟢𝟣", "𝟢𝟢𝟤", "𝟢𝟢𝟥", "𝟢𝟢𝟦", "𝟢𝟢𝟧", "𝟢𝟢𝟨", "𝟢𝟢𝟩", "𝟢𝟢𝟪", "𝟢𝟢𝟫", "𝟢𝟣𝟢"],
        )
        self.assertEqual([limite for _, limite in fonte.CALLS], [0, 2, 3, 4, 5, 6, 7, 8, 9, 10])

    def test_nomes_em_letras_normais(self):
        self.assertEqual(fonte.NOME_SERVIDOR, "inferno")
        self.assertEqual(fonte.NOME_INFERNO, "inferno")
        self.assertEqual(fonte.NOME_SUBMUNDO, "submundo")
        self.assertEqual(fonte.NOME_ABATEDOURO, "abatedouro")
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

    def test_call_antiga_vira_a_numerada_da_propria_posicao(self):
        self.assertEqual(fonte.CALLS_ANTIGAS, {
            fonte.chave(nome): fonte.numeros(f"{i:03d}")
            for i, nome in [(2, "sangria"), (3, "profanação"), (4, "carnificina"), (5, "sacrifício"),
                            (6, "possessão"), (7, "esfolamento"), (9, "matadouro")]
        })
        self.assertEqual(fonte.POSICOES_DAS_CALLS[fonte.chave("matadouro")],
                         fonte.POSICOES_DAS_CALLS[fonte.chave("𝟢𝟢𝟫")])


if __name__ == "__main__":
    unittest.main()
