import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts import backup_servidor as backup


class FakeAPI:
    def __init__(self):
        self.chamadas = []
        self.respostas = {
            "/users/@me/guilds": [{"id": "2", "name": "inferno-2"}, {"id": "1", "name": "inferno", "permissions": "32"}],
            "/guilds/1": {"id": "1", "name": "inferno", "icon": "abc", "roles": [{"id": "1", "name": "@everyone"}],
                           "emojis": [], "stickers": [], "features": []},
            "/guilds/1/channels": [{"id": "10", "name": "confessionário", "type": 0, "position": 0,
                                    "last_message_id": "999", "permission_overwrites": [{"id": "1", "allow": "0", "deny": "0"}]}],
            "/guilds/1/roles": [{"id": "1", "name": "@everyone", "position": 0, "permissions": "0"}],
            "/guilds/1/auto-moderation/rules": [{"id": "3", "name": "spam", "actions": [{"type": 1}]}],
            "/guilds/1/emojis": [], "/guilds/1/stickers": [], "/guilds/1/soundboard-sounds": {"items": []},
            "/guilds/1/scheduled-events": [],
            "/guilds/1/webhooks": [{"id": "9", "name": "hook", "token": "segredo",
                                     "url": "https://discord.com/api/webhooks/9/segredo", "avatar": None}],
            "/guilds/1/invites": [], "/guilds/1/integrations": [], "/guilds/1/templates": [],
            "/guilds/1/widget": {"enabled": False}, "/guilds/1/welcome-screen": backup.ErroAPI(404),
            "/guilds/1/onboarding": backup.ErroAPI(404), "/guilds/1/member-verification": backup.ErroAPI(404),
            "/guilds/1/members": [{"user": {"id": "20", "username": "x"}, "roles": ["1"]}],
            "/guilds/1/bans": backup.ErroAPI(403), "/guilds/1/threads/active": {"threads": []},
            "/channels/10/threads/archived/public": {"threads": [], "has_more": False},
            "/channels/10/threads/archived/private": backup.ErroAPI(403),
        }

    def get(self, rota, **params):
        self.chamadas.append((rota, params))
        resposta = self.respostas.get(rota, [])
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    def asset(self, url):
        self.chamadas.append((url, {}))
        return b"asset", "image/png"


class BackupTests(unittest.TestCase):
    def test_backup_sem_mensagens_nem_tokens(self):
        api = FakeAPI()
        with tempfile.TemporaryDirectory() as temp:
            saida = Path(temp) / "backup.zip"
            dados = backup.exportar(api, "1", saida, {"id": "1", "permissions": "32"})
            self.assertEqual(dados["counts"]["channels"], 1)
            self.assertEqual(dados["counts"]["roles"], 1)
            self.assertEqual(dados["counts"]["assets"], 1)
            self.assertEqual(dados["unavailable"]["bans"], {"status": 403})
            self.assertNotIn("last_message_id", dados["channels"][0])
            self.assertNotIn("token", dados["webhooks"][0])
            self.assertNotIn("url", dados["webhooks"][0])
            self.assertFalse(any("/messages" in rota for rota, _ in api.chamadas))
            with zipfile.ZipFile(saida) as zipf:
                self.assertEqual(set(zipf.namelist()), {"backup.json", "LEIA-ME.txt", "assets/guild_icon.png"})
                self.assertEqual(zipf.read("assets/guild_icon.png"), b"asset")
                self.assertEqual(json.loads(zipf.read("backup.json"))["guild"]["id"], "1")

    def test_roles_do_guild_sao_fallback_se_endpoint_falhar(self):
        api = FakeAPI()
        api.respostas["/guilds/1/roles"] = backup.ErroAPI(403)
        with tempfile.TemporaryDirectory() as temp:
            dados = backup.exportar(api, "1", Path(temp) / "backup.zip")
        self.assertEqual(dados["roles"][0]["name"], "@everyone")
        self.assertEqual(dados["unavailable"]["roles"], {"status": 403})

    def test_seleciona_servidor_exato(self):
        api = FakeAPI()
        guild, info = backup.selecionar_guild(api)
        self.assertEqual(guild, "1")
        self.assertEqual(info["permissions"], "32")

    def test_dono_individual_sem_dados_sensiveis(self):
        api = FakeAPI()
        api.respostas["/applications/@me"] = {"id": "123", "name": "Satan", "bot_public": False,
            "owner": {"id": "456", "username": "dono", "global_name": "Dono", "discriminator": "0", "email": "privado"},
            "team": None, "token": "segredo"}
        resultado = backup.dono_aplicacao(api)
        self.assertEqual(resultado, {"application": {"id": "123", "name": "Satan", "bot_public": False},
                                     "owner": {"id": "456", "username": "dono", "global_name": "Dono", "discriminator": "0"},
                                     "team": None})
        self.assertEqual(api.chamadas, [("/applications/@me", {})])

    def test_dono_de_equipe_usa_owner_user_id(self):
        api = FakeAPI()
        api.respostas["/applications/@me"] = {"id": "123", "name": "Satan", "team": {
            "id": "789", "name": "Equipe", "owner_user_id": "456", "members": [
                {"user": {"id": "111", "username": "membro"}},
                {"user": {"id": "456", "username": "dono", "email": "privado"}}]}}
        resultado = backup.dono_aplicacao(api)
        self.assertEqual(resultado["owner"], {"id": "456", "username": "dono"})
        self.assertEqual(resultado["team"], {"id": "789", "name": "Equipe"})

    def test_dono_fallback_e_id_sem_detalhes(self):
        api = FakeAPI()
        api.respostas["/applications/@me"] = backup.ErroAPI(404)
        api.respostas["/oauth2/applications/@me"] = {"id": "123", "team": {"owner_user_id": "456", "members": []}}
        resultado = backup.dono_aplicacao(api)
        self.assertEqual(resultado["owner"], {"id": "456"})
        self.assertEqual(api.chamadas, [("/applications/@me", {}), ("/oauth2/applications/@me", {})])

    def test_diagnostico_informa_total_sem_expor_nomes(self):
        api = FakeAPI()
        api.respostas["/users/@me/guilds"] = [{"id": "2", "name": "outro"}]
        with self.assertRaisesRegex(RuntimeError, "encontrei 0 com esse nome entre 1 servidores acessíveis ao bot"):
            backup.selecionar_guild(api)
        api.respostas["/users/@me/guilds"] = []
        with self.assertRaisesRegex(RuntimeError, "encontrei 0 com esse nome entre 0 servidores acessíveis ao bot"):
            backup.selecionar_guild(api)

    def test_paginacao_de_membros(self):
        api = FakeAPI()
        primeira = [{"user": {"id": str(i)}} for i in range(1000)]
        api.respostas["/guilds/1/members"] = primeira
        original = api.get

        def get(rota, **params):
            if rota == "/guilds/1/members" and params.get("after") == "999":
                return [{"user": {"id": "1000"}}]
            return original(rota, **params)

        api.get = get
        itens = backup.paginar(api, "/guilds/1/members", lambda m: m["user"]["id"])
        self.assertEqual(len(itens), 1001)
        self.assertEqual(itens[-1]["user"]["id"], "1000")

    def test_nao_repete_private_threads_sem_permissao(self):
        api = FakeAPI()
        api.respostas["/guilds/1/channels"].append({"id": "11", "name": "outro", "type": 0})
        api.respostas["/channels/11/threads/archived/public"] = {"threads": [], "has_more": False}
        with tempfile.TemporaryDirectory() as temp:
            backup.exportar(api, "1", Path(temp) / "backup.zip")
        privadas = [rota for rota, _ in api.chamadas if rota.endswith("/archived/private")]
        self.assertEqual(privadas, ["/channels/10/threads/archived/private"])

    def test_limpar_remove_segredos_recursivos(self):
        valor = {"a": [{"token": "x", "last_message_id": "9", "ok": 1}], "url": "https://discord.com/api/webhooks/1/x"}
        self.assertEqual(backup.limpar(valor), {"a": [{"ok": 1}]})


if __name__ == "__main__":
    unittest.main()
