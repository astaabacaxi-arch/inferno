import unittest

from filtro import violacoes


class FiltroTests(unittest.TestCase):
    def test_links(self):
        for texto in ("https://example.com", "HTTP://x.y", "olha www.site", "discord.gg/abc", "discord . gg / abc",
                      "entra em example.com", "t.me/grupo", "[clica](https://a.b)", "ex\u200bample.com",
                      "ｅｘａｍｐｌｅ.com", "bit.ly/x", "algo.zz/caminho", "discord://-/invite/abc"):
            self.assertIn("link", violacoes(texto), texto)

    def test_conversa_nao_e_link(self):
        for texto in ("oi.tudo bem", "sim...não", "são 10.50 reais", "às 18:30", "e/ou", "kkk.kkk", "acabou.", "1.000/2"):
            self.assertEqual(violacoes(texto), [], texto)

    def test_limites(self):
        self.assertEqual(violacoes("a\n" * 4 + "a"), [])
        self.assertEqual(violacoes("a\n" * 5 + "a"), ["linhas"])
        self.assertEqual(violacoes("a" * 200), [])
        self.assertEqual(violacoes("a" * 201), ["caracteres"])


if __name__ == "__main__":
    unittest.main()
