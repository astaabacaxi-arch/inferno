import unittest
import unicodedata

from fonte import DIGITOS, sf_pro


class FonteTests(unittest.TestCase):
    def test_numeros_sao_os_glifos_fornecidos(self):
        self.assertEqual(sf_pro("0123456789"), DIGITOS)
        self.assertEqual(sf_pro("20"), "𝟤𝟢")

    def test_estiliza_letras_e_preserva_acentos_e_pontuacao(self):
        texto = sf_pro("O confessionário será recriado em 20 segundos.")
        self.assertTrue(texto.startswith("𝖮 𝖼𝗈𝗇𝖿𝖾𝗌𝗌𝗂𝗈𝗇𝖺́𝗋𝗂𝗈"))
        self.assertIn("𝟤𝟢", texto)
        self.assertTrue(texto.endswith("."))
        self.assertIn("\u0301", texto)
        self.assertEqual(unicodedata.normalize("NFKC", texto), "O confessionário será recriado em 20 segundos.")

    def test_preserva_caracteres_que_nao_tem_equivalente(self):
        self.assertEqual(sf_pro("Olá! 😀"), "𝖮𝗅𝖺́! 😀")


if __name__ == "__main__":
    unittest.main()
