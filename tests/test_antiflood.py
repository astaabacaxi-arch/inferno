import unittest

from antiflood import AntiFlood, assinatura, em_loop


class AssinaturaTests(unittest.TestCase):
    def test_disfarces_da_mesma_palavra(self):
        for texto in ("lixo", "LIXO!!!", "l i x o", "lixooooo", "lixo lixo lixo", "lixolixo",
                      "li\u200bxo", "líxo", "𝐥𝐢𝐱𝐨", "liхо", "lixo 1", "lixo 27", "l.i.x.o"):
            self.assertEqual(assinatura(texto), "lixo", texto)

    def test_palavras_diferentes_nao_se_misturam(self):
        textos = ["sim", "não", "oi", "kkk", "18", "19", "?", "!", "😂", "❤️", "bom dia"]
        self.assertEqual(len({assinatura(t) for t in textos}), len(textos))

    def test_loop_em_uma_mensagem(self):
        for texto in ("oi " * 8, "lixo" * 10, "spam " * 9 + "ok", "👻 " * 10):
            self.assertTrue(em_loop(texto), texto)
        for texto in ("k" * 80, "kkk " * 12, "haha" * 10, "não não não", "aaaaaaaaaaaaaaaa", "",
                      "oi tudo bem com você? de onde você é, o que você gosta de fazer?"):
            self.assertFalse(em_loop(texto), texto)


class AntiFloodTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.n = 0
        self.filtro = AntiFlood(clock=lambda: self.now)

    def msg(self, texto=None, *, usuario=1, canal=1, passo=0.0, **kw):
        self.now += passo
        self.n += 1
        if texto is None:
            texto = "".join(chr(0x4E00 + self.n * 7 + i * 97) for i in range(8))
        return self.filtro.avaliar(canal, usuario, texto, **kw)

    def motivos(self, *args, vezes, **kw):
        return [self.msg(*args, **kw) for _ in range(vezes)]

    def test_print_do_spam_que_passava(self):
        motivos = [self.msg(t, passo=4) for t in ("aaa", "aaaa", "ass", "aas", "aass", "osisis")]
        self.assertEqual(motivos, ["", ""] + ["repetida"] * 3 + ["curtas em sequência"])

    def test_curtas_diferentes_em_sequencia(self):
        textos = ["bola", "gfd", "tu", "123", "pow", "xim", "fogo"]
        self.assertEqual([self.msg(t, passo=4) for t in textos], [""] * 4 + ["curtas em sequência"] * 3)
        self.assertEqual(self.msg("agora uma frase de verdade", passo=4), "")
        self.assertEqual(self.msg("lua", passo=30), "")

    def test_bater_no_teclado_conta_como_a_mesma_mensagem(self):
        self.assertEqual([self.msg(t, passo=6) for t in ("jdhfkslw", "qwrtpsdf", "zxcvbnmlk")][-1], "repetida")

    def test_ritmo_e_cooldown_que_dobra(self):
        self.assertEqual(self.motivos(vezes=5), [""] * 4 + ["flood"])
        self.assertEqual(self.msg(passo=14), "flood")
        self.assertEqual(self.motivos(vezes=5, passo=1), [""] * 4 + ["flood"])
        self.assertEqual(self.msg(passo=29), "flood")
        self.assertEqual(self.msg(passo=1), "")
        self.assertEqual(self.motivos(vezes=5, passo=0)[-1], "flood")
        self.now += 60 + 301  # ficou quieto: volta ao castigo inicial
        self.assertEqual(self.motivos(vezes=5)[-1], "flood")
        self.assertEqual(self.msg(passo=15), "")

    def test_ritmo_sustentado(self):
        self.assertEqual(self.motivos(vezes=11, passo=2), [""] * 10 + ["flood"])

    def test_ritmo_janela_desliza_e_usuarios_independentes(self):
        self.motivos(vezes=4)
        self.assertEqual(self.msg(usuario=2), "")
        self.assertEqual(self.msg(passo=5), "")

    def test_trocar_de_canal_nao_burla(self):
        self.assertEqual([self.msg(canal=c) for c in range(5)][-1], "flood")

    def test_mesma_palavra_rapido(self):
        self.assertEqual(self.motivos("lixo", vezes=3, passo=10), [""] * 2 + ["repetida"])

    def test_mesma_palavra_devagar(self):
        self.assertEqual(self.motivos("lixo", vezes=5, passo=65)[-1], "repetida")

    def test_insistir_devagar_a_noite_toda_nao_volta_a_passar(self):
        motivos = self.motivos("lixo", vezes=200, passo=90)
        self.assertEqual(motivos, [""] * 4 + ["repetida"] * 196)

    def test_frase_quase_igual(self):
        frases = ["entra no meu servidor", "entra no meu servidorr", "entra no meu servidro", "entre no meu servidor"]
        self.assertEqual([self.msg(f, passo=8) for f in frases][-1], "repetida")

    def test_figurinha_repetida_e_diferente(self):
        self.assertEqual([self.msg("", chave="sticker:9", passo=8) for _ in range(4)][-1], "repetida")
        self.assertEqual([self.msg("", usuario=2, chave=f"sticker:12345678{i}", passo=8) for i in range(4)], [""] * 4)

    def test_risada_tem_folga_mas_tem_limite(self):
        self.assertEqual(self.motivos("kkkkk", vezes=7, passo=6), [""] * 6 + ["repetida"])

    def test_grupo_floodando_a_mesma_palavra(self):
        motivos = [self.msg("lixo", usuario=u, passo=1) for u in range(10, 16)]
        self.assertEqual(motivos, [""] * 4 + ["flood em grupo"] * 2)
        self.assertEqual(self.msg("lixo", usuario=30, canal=2), "")

    def test_conversa_normal_passa(self):
        conversa = ["oi", "tudo bem?", "tudo sim e vc", "kkkkk", "de onde vc é?", "sim", "que legal",
                    "kkkk", "não", "sim", "tenho 18", "gosto de jogar", "kkkkkk", "boa", "sim"]
        self.assertEqual([self.msg(t, passo=5) for t in conversa], [""] * len(conversa))

    def test_varias_pessoas_dando_oi(self):
        self.assertEqual([self.msg("oi", usuario=u, passo=2) for u in range(6)], [""] * 6)

    def test_desabafo_em_pedacos_passa(self):
        desabafo = ["mano", "vc não vai acreditar", "minha mãe leu meu celular", "tipo", "tudo", "eu tô com muita raiva",
                    "ela mostrou pro meu pai", "e agora eles não falam comigo", "sei lá", "queria sumir"]
        self.assertEqual([self.msg(t, passo=4) for t in desabafo], [""] * len(desabafo))

    def test_depois_do_flood_a_pessoa_continua_podendo_falar(self):
        self.assertEqual(self.motivos("lixo", vezes=20, passo=5)[-1], "repetida")
        self.assertEqual(self.msg("foi mal gente", passo=5), "")

    def test_memoria_e_liberada(self):
        self.msg("lixo")
        self.msg(usuario=2, passo=700)
        self.assertNotIn(1, self.filtro._usuarios)
        self.assertNotIn((1, "lixo"), self.filtro._grupos)


if __name__ == "__main__":
    unittest.main()
