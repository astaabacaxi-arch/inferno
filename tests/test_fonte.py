"""A fonte 𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫 e a ordem/limite das calls."""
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

    def test_call_antiga_vira_a_numerada_da_propria_posicao(self):
        self.assertEqual(fonte.CALLS_ANTIGAS, {
            "sangria": "𝟢𝟢𝟤", "profanação": "𝟢𝟢𝟥", "carnificina": "𝟢𝟢𝟦", "sacrifício": "𝟢𝟢𝟧",
            "possessão": "𝟢𝟢𝟨", "esfolamento": "𝟢𝟢𝟩", "matadouro": "𝟢𝟢𝟫",
        })
        self.assertEqual(fonte.POSICOES_DAS_CALLS["matadouro"], fonte.POSICOES_DAS_CALLS["𝟢𝟢𝟫"])


if __name__ == "__main__":
    unittest.main()
