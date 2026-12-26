import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts import restaurar_servidor as restore


def backup_base():
    return {
        "schema_version": 1, "source": {"guild_id": "100"},
        "guild": {"id": "100", "name": "Inferno", "verification_level": 2, "system_channel_id": "11",
                  "afk_channel_id": None, "icon": "abc", "features": []},
        "roles": [{"id": "100", "name": "@everyone", "position": 0, "permissions": "0"},
                  {"id": "101", "name": "Membro", "position": 1, "permissions": "1024", "color": 123,
                   "hoist": True, "mentionable": False},
                  {"id": "102", "name": "Integração", "position": 2, "managed": True}],
        "channels": [{"id": "10", "name": "Categoria", "type": 4, "position": 0},
                     {"id": "11", "name": "confessionário", "type": 0, "position": 1, "parent_id": "10",
                      "topic": "teste", "permission_overwrites": [{"id": "101", "type": 0, "allow": "1024", "deny": "0"}]}],
        "auto_moderation_rules": [{"id": "12", "name": "Regra", "event_type": 1, "trigger_type": 1,
                                  "trigger_metadata": {"keyword_filter": ["teste"]}, "enabled": True,
                                  "exempt_roles": ["101"], "exempt_channels": ["11"],
                                  "actions": [{"type": 2, "metadata": {"channel_id": "11"}}]}],
        "assets": {}, "_assets_bytes": {}, "members": [], "integrations": [], "invites": [],
    }


class FakeAPI:
    def __init__(self):
        self.chamadas = []
        self.proximo = 300
        self.respostas = {
            "/guilds/200": {"id": "200", "name": "Novo"},
            "/guilds/200/roles": [{"id": "200", "name": "@everyone", "position": 0, "permissions": "0"}],
            "/guilds/200/channels": [{"id": "201", "name": "geral", "type": 0, "position": 0}],
            "/guilds/200/auto-moderation/rules": [],
        }

    def request(self, metodo, rota, corpo=None):
        self.chamadas.append((metodo, rota, copy.deepcopy(corpo)))
        if metodo == "GET":
            return copy.deepcopy(self.respostas.get(rota, []))
        if metodo == "POST":
            self.proximo += 1
            return {"id": str(self.proximo)}
        return None

    def get(self, rota):
        return self.request("GET", rota)

    def post(self, rota, corpo):
        return self.request("POST", rota, corpo)

    def patch(self, rota, corpo):
        return self.request("PATCH", rota, corpo)

    def delete(self, rota):
        return self.request("DELETE", rota)


class RestaurarTests(unittest.TestCase):
    def test_simulacao_nao_escreve(self):
        api = FakeAPI()
        relatorio = restore.Restaurador(api, backup_base(), "200").executar()
        self.assertTrue(relatorio["dry_run"])
        self.assertTrue(all(m == "GET" for m, _, _ in api.chamadas))
        self.assertEqual(relatorio["criados"]["total"], 4)  # cargo, categoria, canal e regra

    def test_mapeia_ids_e_restaura_core(self):
        api = FakeAPI()
        dados = backup_base()
        dados["_assets_bytes"] = {"guild_icon": {"bytes": b"icone", "content_type": "image/png"}}
        relatorio = restore.Restaurador(api, dados, "200", aplicar=True).executar()
        self.assertFalse(relatorio["dry_run"])
        role = next(c for m, r, c in api.chamadas if m == "POST" and r == "/guilds/200/roles")
        self.assertEqual(role["name"], "Membro")
        canal = next(c for m, r, c in api.chamadas if m == "POST" and r == "/guilds/200/channels" and c["name"] == "confessionário")
        self.assertEqual(canal["parent_id"], "302")
        self.assertEqual(canal["permission_overwrites"][0]["id"], "301")
        guild = next(c for m, r, c in api.chamadas if m == "PATCH" and r == "/guilds/200")
        self.assertEqual(guild["system_channel_id"], "303")
        self.assertEqual(guild["icon"], "data:image/png;base64,aWNvbmU=")
        regra = next(c for m, r, c in api.chamadas if m == "POST" and r == "/guilds/200/auto-moderation/rules")
        self.assertEqual(regra["exempt_roles"], ["301"])
        self.assertEqual(regra["actions"][0]["metadata"]["channel_id"], "303")
        self.assertFalse(any(m == "DELETE" for m, _, _ in api.chamadas))

    def test_limpar_so_com_flag(self):
        api = FakeAPI()
        restore.Restaurador(api, backup_base(), "200", aplicar=True, limpar=True).executar()
        self.assertIn(("DELETE", "/channels/201", None), api.chamadas)

    def test_bloqueia_mesmo_servidor(self):
        api = FakeAPI()
        with self.assertRaisesRegex(ValueError, "mesmo do backup"):
            restore.Restaurador(api, backup_base(), "100").executar()
        self.assertEqual(api.chamadas, [])

    def test_carrega_zip_e_assets(self):
        dados = backup_base()
        dados.pop("_assets_bytes")
        dados["assets"] = {"guild_icon": {"path": "assets/guild_icon.png", "content_type": "image/png"}}
        with tempfile.TemporaryDirectory() as temp:
            arquivo = Path(temp) / "backup.zip"
            with zipfile.ZipFile(arquivo, "w") as zipf:
                zipf.writestr("backup.json", json.dumps(dados))
                zipf.writestr("assets/guild_icon.png", b"icone")
            resultado = restore.carregar_backup(arquivo)
        self.assertEqual(resultado["_assets_bytes"]["guild_icon"]["bytes"], b"icone")

    def test_posicoes_nao_repetem_parent_id(self):
        api = FakeAPI()
        restore.Restaurador(api, backup_base(), "200", aplicar=True).executar()
        posicoes = next(c for m, r, c in api.chamadas if m == "PATCH" and r == "/guilds/200/channels")
        self.assertTrue(all("parent_id" not in item for item in posicoes))

    def test_patch_automod_nao_envia_trigger_type(self):
        api = FakeAPI()
        api.respostas["/guilds/200/auto-moderation/rules"] = [{"id": "99", "name": "Regra", "trigger_type": 1}]
        restore.Restaurador(api, backup_base(), "200", aplicar=True).executar()
        regra = next(c for m, r, c in api.chamadas if m == "PATCH" and r == "/guilds/200/auto-moderation/rules/99")
        self.assertNotIn("trigger_type", regra)

    def test_erro_api_oculta_ids(self):
        erro = restore.ErroAPI(400, 40009, "PATCH", "/guilds/123/channels")
        self.assertEqual(str(erro), "HTTP 400 (código 40009) em PATCH /guilds/:id/channels")

    def test_nao_consulta_mensagens(self):
        api = FakeAPI()
        restore.Restaurador(api, backup_base(), "200", aplicar=True).executar()
        self.assertFalse(any("/messages" in rota for _, rota, _ in api.chamadas))


if __name__ == "__main__":
    unittest.main()
