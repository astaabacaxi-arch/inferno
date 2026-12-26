"""O setup_servidor.py contra uma API falsa em memória: calls numeradas na hora."""
import copy
import importlib.util
import io
import urllib.error
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import fonte

PASTA = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("setup_servidor", PASTA / "scripts" / "setup_servidor.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def canal(id, nome, tipo, posicao, pai=None, **extra):
    return {"id": str(id), "name": nome, "type": tipo, "position": posicao,
            "parent_id": str(pai) if pai else None, **extra}


def antigas():
    """O servidor como estava: temáticas, fora de ordem, um limite errado e categoria velha."""
    canais = [
        canal(10, "sepulcro", 4, 0),
        canal(11, "confessionário", 0, 0, 10, topic="Confesse seus pecados."),
        canal(12, "abatedouro", 4, 1),
    ]
    velhas = [("sangria", 99), ("profanação", 3), ("carnificina", 4), ("sacrifício", 5),
              ("possessão", 6), ("esfolamento", 7), ("matadouro", 9)]
    canais += [canal(20 + i, nome, 2, len(velhas) - i, 12, user_limit=limite)
               for i, (nome, limite) in enumerate(velhas)]
    return canais


class ApiFalsa:
    def __init__(self, canais):
        self.canais = copy.deepcopy(canais)
        self.chamadas = []
        self.proximo = 100

    def __call__(self, metodo, rota, corpo=None):
        self.chamadas.append((metodo, rota, copy.deepcopy(corpo)))
        if rota == "/users/@me/guilds":
            return [{"id": "1", "name": "inferno", "permissions": "0"}]
        if metodo == "GET" and rota == "/guilds/1/channels":
            return copy.deepcopy(self.canais)
        if metodo == "POST" and rota == "/guilds/1/channels":
            novo = {"id": str(self.proximo), **copy.deepcopy(corpo)}
            self.proximo += 1
            self.canais.append(novo)
            return copy.deepcopy(novo)
        if metodo == "PATCH" and rota == "/guilds/1/channels":  # posições em bloco
            for item in corpo:
                next(c for c in self.canais if c["id"] == item["id"]).update(item)
            return {}
        if metodo == "PATCH" and rota.startswith("/channels/"):
            alvo = next(c for c in self.canais if c["id"] == rota.rsplit("/", 1)[1])
            alvo.update(corpo)
            return copy.deepcopy(alvo)
        raise AssertionError((metodo, rota))

    def vozes(self):
        em_ordem = sorted((c for c in self.canais if c["type"] == 2), key=lambda c: c.get("position", 99))
        return em_ordem


class RespostaFalsa:
    def __init__(self, corpo):
        self.corpo = corpo

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.corpo


class SetupServidorTests(unittest.TestCase):
    def test_api_aceita_resposta_vazia_204(self):
        for corpo, esperado in ((b"", {}), (b'{"ok": true}', {"ok": True})):
            with patch.object(setup.urllib.request, "urlopen", return_value=RespostaFalsa(corpo)), \
                    patch.dict(os.environ, {"DISCORD_TOKEN": "x"}):
                self.assertEqual(setup.api("PATCH", "/guilds/1/channels", [{"id": "1", "position": 0}]), esperado)


    def test_api_ignora_erro_quando_pedido(self):
        erro = urllib.error.HTTPError("https://x", 403, "sem permissão", {}, io.BytesIO(b"{}"))
        with patch.object(setup.urllib.request, "urlopen", side_effect=erro), \
                patch.dict(os.environ, {"DISCORD_TOKEN": "x"}):
            self.assertIsNone(setup.api("DELETE", "/channels/1", ignorar_erro=True))
            with self.assertRaises(SystemExit):
                setup.api("DELETE", "/channels/1")

    def test_listar_nao_mexe_em_nada(self):
        antes = antigas()
        api = ApiFalsa(antes)
        self.rodar(api, "--listar")
        self.assertEqual(api.canais, antes)
        self.assertTrue(all(m == "GET" for m, _, _ in api.chamadas))

    def rodar(self, api, *args):
        with patch.object(setup, "api", api), patch.dict(os.environ, {"DISCORD_TOKEN": "x"}), \
                patch.object(sys, "argv", ["setup_servidor.py", *args]):
            setup.main()

    def conferir_calls(self, api):
        vozes = api.vozes()
        self.assertEqual([c["name"] for c in vozes], [n for n, _ in fonte.CALLS])
        self.assertEqual({c["name"]: c["user_limit"] for c in vozes}, dict(fonte.CALLS))
        self.assertEqual([c["position"] for c in vozes], list(range(10)))
        self.assertTrue(all(c.get("parent_id") == "12" for c in vozes))

    def test_antigas_viram_001_a_010_na_hora(self):
        api = ApiFalsa(antigas())
        self.rodar(api)
        self.conferir_calls(api)
        # reaproveitou: a sangria (id 20) virou a 𝟢𝟢𝟤, a matadouro (id 26) a 𝟢𝟢𝟫
        por_id = {c["id"]: c for c in api.canais}
        self.assertEqual(por_id["20"]["name"], "𝟢𝟢𝟤")
        self.assertEqual(por_id["26"]["name"], "𝟢𝟢𝟫")
        self.assertEqual(por_id["10"]["name"], "submundo")  # RENOMEAR continua valendo
        self.assertTrue(any(m == "PATCH" and r == "/guilds/1/channels" for m, r, _ in api.chamadas))

    def test_rodar_de_novo_nao_mexe_em_nada(self):
        api = ApiFalsa(antigas())
        self.rodar(api)
        api.chamadas.clear()
        self.rodar(api)
        self.assertEqual([c for c in api.chamadas if c[0] != "GET"], [])

    def test_simular_nao_segura_os_canais(self):
        api = ApiFalsa(antigas())
        self.rodar(api, "--simular")
        self.conferir_calls(api)

    def test_do_zero_cria_as_10(self):
        api = ApiFalsa([canal(10, "submundo", 4, 0), canal(12, "abatedouro", 4, 1)])
        self.rodar(api)
        self.conferir_calls(api)


if __name__ == "__main__":
    unittest.main()
