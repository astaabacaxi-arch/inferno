import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts import modelo_servidor as modelo
from scripts import restaurar_servidor as restore


class ModeloTests(unittest.TestCase):
    def test_modelo_reconstroi_o_que_esta_no_repositorio(self):
        dados = modelo.modelo()
        nomes = {c["name"] for c in dados["channels"]}
        self.assertTrue({"submundo", "abatedouro", "confessionário", "001", "010"}.issubset(nomes))
        self.assertNotIn("inferno", nomes)
        self.assertEqual(len(dados["channels"]), 13)
        self.assertEqual({c["name"] for c in dados["channels"] if c["type"] == 2}, {f"{i:03d}" for i in range(1, 11)})
        self.assertTrue(all(c["permission_overwrites"][0]["deny"] != "0" for c in dados["channels"] if c["type"] == 2))
        self.assertEqual(len(dados["auto_moderation_rules"]), 9)
        self.assertEqual(dados["guild"]["system_channel_id"], next(c["id"] for c in dados["channels"] if c["name"] == "confessionário"))
        self.assertEqual(dados["roles"], [{"id": "0", "name": "@everyone", "position": 0}])

    def test_extras_e_icone_sao_incluidos(self):
        dados = modelo.modelo({"guild": {"afk_timeout": 300}, "channels": [{"name": "bump", "type": 0}]})
        self.assertEqual(dados["guild"]["afk_timeout"], 300)
        self.assertIn("bump", {c["name"] for c in dados["channels"]})
        with tempfile.TemporaryDirectory() as temp:
            icone = Path(temp) / "icone.png"
            icone.write_bytes(b"icone")
            saida = Path(temp) / "modelo.zip"
            modelo.salvar(dados, saida, icone)
            carregado = restore.carregar_backup(saida)
            with zipfile.ZipFile(saida) as zipf:
                self.assertEqual(json.loads(zipf.read("backup.json"))["counts"]["channels"], 14)
        self.assertEqual(carregado["_assets_bytes"]["guild_icon"]["bytes"], b"icone")

    def test_extras_nao_reutilizam_ids_dos_canais_novos(self):
        dados = modelo.modelo({"channels": [{"id": "12", "name": "bump", "type": 0}]})
        ids = [c["id"] for c in dados["channels"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("bump", {c["name"] for c in dados["channels"]})

    def test_modelo_nao_inventa_cargos(self):
        dados = modelo.modelo()
        self.assertEqual(len(dados["roles"]), 1)
        self.assertTrue(any("cargos personalizados" in nota for nota in dados["notes"]))


if __name__ == "__main__":
    unittest.main()
