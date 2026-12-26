import unittest

from scripts import restaurar_remoto as remoto


class FakeAPI:
    def __init__(self, respostas=None):
        self.respostas = respostas or {}
        self.chamadas = []

    def get(self, rota):
        self.chamadas.append(("GET", rota))
        return self.respostas.get(rota, [])

    def patch(self, rota, corpo):
        self.chamadas.append(("PATCH", rota, corpo))
        return corpo


class RemotoTests(unittest.TestCase):
    def test_escolhe_unico_servidor(self):
        self.assertEqual(remoto.escolher([{"id": "1", "name": "novo"}])["id"], "1")

    def test_escolhe_inferno_se_houver_varios(self):
        self.assertEqual(remoto.escolher([{"id": "1", "name": "outro"}, {"id": "2", "name": "Inferno"}])["id"], "2")

    def test_rejeita_ambiguidade(self):
        with self.assertRaisesRegex(ValueError, "não foi possível escolher"):
            remoto.escolher([{"id": "1", "name": "outro"}, {"id": "2", "name": "mais outro"}])

    def test_descobrir_nao_expoe_token(self):
        api = FakeAPI({"/users/@me/guilds?limit=200": [{"id": "1", "name": "inferno", "permissions": "8"}],
                       "/users/@me": {"id": "2", "username": "Satan", "token": "segredo"},
                       "/guilds/1": {"icon": "abc"}, "/guilds/1/channels": [{"id": "3", "name": "inferno", "type": 0}]})
        dados = remoto.descobrir(api)
        self.assertEqual(dados["guild"]["id"], "1")
        self.assertTrue(dados["administrator"])
        self.assertNotIn("token", dados["bot"])
        self.assertEqual(dados["state"]["channels"][0]["name"], "inferno")

    def test_ativa_intent_sem_alterar_outras_flags(self):
        api = FakeAPI({"/applications/@me": {"flags": 32}})
        self.assertTrue(remoto.ativar_intents(api))
        self.assertEqual(api.chamadas[-1], ("PATCH", "/applications/@me", {"flags": 32 | (1 << 19)}))

    def test_nao_reaplica_intent_ativa(self):
        for flag in (1 << 18, 1 << 19):
            api = FakeAPI({"/applications/@me": {"flags": flag}})
            self.assertFalse(remoto.ativar_intents(api))
            self.assertEqual(api.chamadas, [("GET", "/applications/@me")])

    def test_copia_avatar_antigo(self):
        antigo = FakeAPI({"/users/@me": {"id": "1", "avatar": "abc"}})
        novo = FakeAPI()
        urls = []

        def baixar(url):
            urls.append(url)
            return b"avatar", "image/png"

        resultado = remoto.avatar_antigo(antigo, novo, baixar)
        self.assertEqual(resultado, "avatar do bot atualizado")
        self.assertEqual(urls, ["https://cdn.discordapp.com/avatars/1/abc.png?size=1024"])
        self.assertEqual(novo.chamadas[-1], ("PATCH", "/users/@me", {"avatar": "data:image/png;base64,YXZhdGFy"}))


if __name__ == "__main__":
    unittest.main()
