import copy
import tempfile
import unittest
from pathlib import Path

from scripts import atualizar_servidor as atualizar


class FakeAPI:
    def __init__(self, canais=None, sistema="20"):
        self.canais = copy.deepcopy(canais if canais is not None else self.base())
        self.guild = {"id": "100", "name": "inferno", "icon": "antigo", "system_channel_id": sistema}
        self.chamadas = []
        self.proximo = 1000

    def base(self):
        canais = [{"id": "10", "name": "submundo", "type": 4, "position": 0},
                  {"id": "11", "name": "abatedouro", "type": 4, "position": 1},
                  {"id": "20", "name": "inferno", "type": 0, "position": 0, "parent_id": "10"},
                  {"id": "21", "name": "confessionário", "type": 0, "position": 1, "parent_id": "10"},
                  {"id": "22", "name": "bump", "type": 0, "position": 0}]
        for i, nome in enumerate(atualizar.ANTIGOS):
            canais.append({"id": str(30 + i), "name": nome, "type": 2, "position": i, "parent_id": "11",
                           "user_limit": i + 2, "permission_overwrites": []})
        return canais

    def get(self, rota):
        self.chamadas.append(("GET", rota, None))
        if rota == "/guilds/100":
            return copy.deepcopy(self.guild)
        if rota == "/guilds/100/channels":
            return copy.deepcopy(self.canais)
        raise AssertionError(rota)

    def patch(self, rota, corpo):
        self.chamadas.append(("PATCH", rota, copy.deepcopy(corpo)))
        if rota == "/guilds/100":
            self.guild.update(corpo)
            if "icon" in corpo:
                self.guild["icon"] = "corrigido"
        elif rota == "/guilds/100/channels":
            for pos in corpo:
                next(c for c in self.canais if c["id"] == pos["id"])["position"] = pos["position"]
        else:
            next(c for c in self.canais if rota == f"/channels/{c['id']}").update(corpo)
        return copy.deepcopy(corpo)

    def post(self, rota, corpo):
        self.chamadas.append(("POST", rota, copy.deepcopy(corpo)))
        self.proximo += 1
        criado = {"id": str(self.proximo), **copy.deepcopy(corpo)}
        self.canais.append(criado)
        return criado

    def delete(self, rota):
        self.chamadas.append(("DELETE", rota, None))
        self.canais = [c for c in self.canais if rota != f"/channels/{c['id']}"]


class AtualizarTests(unittest.TestCase):
    def test_simula_sem_escrever(self):
        api = FakeAPI()
        resultado = atualizar.atualizar(api, "100")
        self.assertTrue(resultado["dry_run"])
        self.assertEqual((resultado["inferno"], resultado["renomeados"], resultado["criados"]), (1, 7, 3))
        self.assertTrue(all(m == "GET" for m, _, _ in api.chamadas))

    def test_remove_inferno_e_cria_dez_canais_sem_mexer_nos_cargos(self):
        api = FakeAPI()
        with tempfile.TemporaryDirectory() as temp:
            icone = Path(temp) / "icone.png"
            icone.write_bytes(b"icone")
            resultado = atualizar.atualizar(api, "100", icone, aplicar=True)
        self.assertEqual(resultado["permissoes"], 10)
        self.assertEqual(sorted(c["name"] for c in api.canais if c["type"] == 2), list(atualizar.NOMES))
        self.assertFalse(any(c["name"] == "inferno" for c in api.canais))
        self.assertEqual(api.guild["system_channel_id"], "21")
        self.assertEqual(api.guild["icon"], "corrigido")
        self.assertTrue(all(atualizar.escrita_negada(c, "100") for c in api.canais if c["type"] == 2))
        self.assertFalse(any("/roles" in r or "/messages" in r or r == "/users/@me" for _, r, _ in api.chamadas))
        self.assertEqual(next(c for c in api.canais if c["id"] == "30")["user_limit"], 2)
        self.assertTrue(all(c.get("parent_id") == "11" for c in api.canais if c["type"] == 2))
        self.assertEqual(sorted((c["name"], c["position"]) for c in api.canais if c["type"] == 2),
                         list(zip(atualizar.NOMES, range(10))))
        for metodo, rota, corpo in api.chamadas:
            if metodo == "PATCH" and rota == "/guilds/100/channels":
                self.assertTrue(all("parent_id" not in item for item in corpo))

    def test_preserva_permissoes_e_remove_allow_explicito_de_escrita(self):
        api = FakeAPI()
        voz = next(c for c in api.canais if c["id"] == "30")
        voz["permission_overwrites"] = [
            {"id": "100", "type": 0, "allow": str((1 << 11) | (1 << 20)), "deny": str(1 << 10)},
            {"id": "200", "type": 0, "allow": str((1 << 11) | (1 << 21)), "deny": "0"},
            {"id": "300", "type": 1, "allow": str(1 << 38), "deny": str(1 << 8)},
        ]
        atualizar.atualizar(api, "100", aplicar=True)
        atual = next(c for c in api.canais if c["id"] == "30")
        todos, cargo, membro = atual["permission_overwrites"]
        self.assertEqual(int(todos["allow"]), 1 << 20)
        self.assertEqual(int(todos["deny"]), (1 << 10) | atualizar.SEM_ESCRITA)
        self.assertEqual(int(cargo["allow"]), 1 << 21)
        self.assertEqual(int(membro["allow"]), 0)
        self.assertEqual(int(membro["deny"]), 1 << 8)

    def test_repetir_nao_renomeia_nem_recria(self):
        api = FakeAPI()
        atualizar.atualizar(api, "100", aplicar=True)
        api.chamadas.clear()
        resultado = atualizar.atualizar(api, "100", aplicar=True)
        self.assertEqual((resultado["inferno"], resultado["renomeados"], resultado["criados"], resultado["permissoes"]),
                         (0, 0, 0, 0))
        self.assertTrue(all(m == "GET" for m, _, _ in api.chamadas))

    def test_mais_de_dez_canais_nao_apaga_nada(self):
        api = FakeAPI()
        api.canais.extend({"id": str(i), "name": f"extra{i}", "type": 2} for i in range(200, 204))
        with self.assertRaisesRegex(ValueError, "nenhum foi apagado"):
            atualizar.atualizar(api, "100", aplicar=True)
        self.assertTrue(all(m == "GET" for m, _, _ in api.chamadas))

    def test_nao_toca_avatar_nem_cargos(self):
        api = FakeAPI()
        atualizar.atualizar(api, "100", aplicar=True)
        self.assertFalse(any(r.startswith(("/roles", "/users/@me")) or "/roles" in r for _, r, _ in api.chamadas))


if __name__ == "__main__":
    unittest.main()
