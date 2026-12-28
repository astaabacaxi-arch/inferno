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
    def __init__(self, canais, sem_permissao=()):
        self.canais = copy.deepcopy(canais)
        self.chamadas = []
        self.proximo = 100
        self.sem_permissao = set(sem_permissao)
        self.nome_servidor = "inferno"
        self.canal_sistema = "11"
        self.permissoes_everyone = str((1 << 10) | (1 << 11) | (1 << 20) | (1 << 21))

    def __call__(self, metodo, rota, corpo=None, ignorar_erro=False):
        self.chamadas.append((metodo, rota, copy.deepcopy(corpo)))
        if rota == "/users/@me/guilds":
            return [{"id": "1", "name": self.nome_servidor, "permissions": "0"}]
        if rota == "/users/@me":
            return {"id": "99"}
        if metodo == "GET" and rota == "/guilds/1":
            return {"system_channel_id": self.canal_sistema,
                    "roles": [{"id": "1", "name": "@everyone", "permissions": self.permissoes_everyone}]}
        if metodo == "PATCH" and rota == "/guilds/1":
            self.nome_servidor = corpo.get("name", self.nome_servidor)
            self.canal_sistema = corpo.get("system_channel_id", self.canal_sistema)
            return {}
        if metodo == "DELETE" and rota.startswith("/channels/"):
            alvo = rota.rsplit("/", 1)[1]
            if alvo in self.sem_permissao:
                return None if ignorar_erro else (_ for _ in ()).throw(AssertionError("403"))
            self.canais = [c for c in self.canais if c["id"] != alvo]
            return {}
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


class ApiMultiFalsa:
    """Dois servidores com o mesmo nome, para testar a seleção pelo ID."""

    def __init__(self):
        self.chamadas = []
        self.guilds = [{"id": "1", "name": "inferno"}, {"id": "2", "name": "inferno"}]
        self.canais = {"1": [canal(10, "inferno", 0, 0)], "2": []}
        self.saiu = None

    def __call__(self, metodo, rota, corpo=None, ignorar_erro=False):
        self.chamadas.append((metodo, rota, copy.deepcopy(corpo)))
        if rota == "/users/@me/guilds":
            return copy.deepcopy(self.guilds)
        if metodo == "DELETE" and rota.startswith("/users/@me/guilds/"):
            self.saiu = rota.rsplit("/", 1)[1]
            return {}
        if metodo == "GET" and rota.startswith("/guilds/"):
            partes = rota.split("/")
            guild_id = partes[2]
            if len(partes) == 3:
                return {
                    "id": guild_id,
                    "member_count": 50 if guild_id == "1" else 2,
                    "roles": [{"id": guild_id, "permissions": "0"}],
                }
            if len(partes) == 4 and partes[3] == "channels":
                return copy.deepcopy(self.canais[guild_id])
        raise AssertionError((metodo, rota))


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

    def test_api_envia_json_vazio_quando_pedido(self):
        with patch.object(setup.urllib.request, "urlopen", return_value=RespostaFalsa(b"")) as urlopen, \
                patch.dict(os.environ, {"DISCORD_TOKEN": "x"}):
            setup.api("DELETE", "/users/@me/guilds/1", {})
        self.assertEqual(urlopen.call_args.args[0].data, b"{}")

    def test_api_ignora_erro_quando_pedido(self):
        erro = urllib.error.HTTPError("https://x", 403, "sem permissão", {}, io.BytesIO(b"{}"))
        with patch.object(setup.urllib.request, "urlopen", side_effect=erro), \
                patch.dict(os.environ, {"DISCORD_TOKEN": "x"}):
            self.assertIsNone(setup.api("DELETE", "/channels/1", ignorar_erro=True))
            with self.assertRaises(SystemExit):
                setup.api("DELETE", "/channels/1")

    def test_verificar_confere_painel_automod_e_calls_sem_ler_conteudo(self):
        painel = canal(20, "inferno", 0, 0, 10)
        call = canal(21, "001", 2, 0, 11, user_limit=0,
                     permission_overwrites=[{"id": "2", "type": 0, "allow": 0, "deny": 1 << 11}])
        respostas = {
            ("GET", "/users/@me"): {"id": "99"},
            ("GET", "/users/@me/guilds"): [{"id": "2", "permissions": str((1 << 40) | (1 << 3))}],
            ("GET", "/guilds/2/auto-moderation/rules"): [
                {"id": "1", "name": "spam", "trigger_type": 3, "enabled": True, "actions": [{"type": 1}]},
            ],
            ("GET", "/channels/20/messages?limit=20"): [
                {"author": {"id": "99"}, "components": [{}], "content": "não deve aparecer"},
                {"author": {"id": "50"}, "components": [], "content": "mensagem de outro"},
            ],
        }
        chamadas = []

        def api(metodo, rota, corpo=None, ignorar_erro=False):
            chamadas.append((metodo, rota))
            return respostas[(metodo, rota)]

        saida = io.StringIO()
        with patch.object(setup, "api", api), patch("builtins.print", saida.write):
            setup.verificar_servidor("2", [painel, call])
        texto = saida.getvalue()
        self.assertIn("AutoMod (1)", texto)
        self.assertIn("moderate_members=sim", texto)
        self.assertIn("Painel: 1 mensagem(ns) do bot e 1 componente(s)", texto)
        self.assertIn("Calls: 1/1 com texto negado para @everyone", texto)
        self.assertNotIn("não deve aparecer", texto)
        self.assertTrue(all(m == "GET" for m, _ in chamadas))

    def test_listar_nao_mexe_em_nada(self):
        antes = antigas()
        api = ApiFalsa(antes)
        self.rodar(api, "--listar")
        self.assertEqual(api.canais, antes)
        self.assertTrue(all(m == "GET" for m, _, _ in api.chamadas))

    def test_listar_servidores_identifica_os_dois_sem_alterar_nada(self):
        api = ApiMultiFalsa()
        saida = io.StringIO()
        with patch("builtins.print", saida.write):
            self.rodar(api, "--listar-servidores")
        texto = saida.getvalue()
        self.assertIn("servidor: inferno (id 1); membros: 50; canais: 1", texto)
        self.assertIn("servidor: inferno (id 2); membros: 2; canais: 0 [nenhum]", texto)
        self.assertTrue(all(m == "GET" for m, _, _ in api.chamadas))

    def test_sair_do_servidor_usa_o_id_exato(self):
        api = ApiMultiFalsa()
        self.rodar(api, "--sair-do-servidor", "1")
        self.assertEqual(api.saiu, "1")
        self.assertEqual(api.chamadas[-1], ("DELETE", "/users/@me/guilds/1", {}))

    def test_guild_id_escolhe_o_servidor_correto_quando_os_nomes_se_repetem(self):
        api = ApiMultiFalsa()
        saida = io.StringIO()
        with patch("builtins.print", saida.write):
            self.rodar(api, "--guild-id", "2", "--listar")
        texto = saida.getvalue()
        self.assertIn("servidor: inferno (id 2)", texto)
        self.assertIn(("GET", "/guilds/2/channels", None), api.chamadas)
        self.assertNotIn(("GET", "/guilds/1/channels", None), api.chamadas)
        self.assertTrue(all(m == "GET" for m, _, _ in api.chamadas))

    def test_listar_mostra_limite_e_permissoes_das_calls(self):
        canais = antigas()
        canais[0]["permission_overwrites"] = [{"id": "1", "type": 0, "allow": 0, "deny": 1 << 20}]
        next(c for c in canais if c["id"] == "20")["permission_overwrites"] = \
            [{"id": "1", "type": 0, "allow": 0, "deny": 1 << 11}]
        api = ApiFalsa(canais)
        api.permissoes_everyone = str((1 << 10) | (1 << 11) | (1 << 21))  # sem conectar na base
        saida = io.StringIO()
        with patch("builtins.print", saida.write):
            self.rodar(api, "--listar")
        texto = saida.getvalue()
        self.assertIn("servidor: inferno (id 1)", texto)
        self.assertIn("categoria:sepulcro[@everyone:-conectar]#10", texto)
        self.assertIn("call:sangria(abatedouro)[limite=99,@everyone:-chat]#20", texto)
        self.assertIn("cargo @everyone: +ver -conectar +falar +chat", texto)

    def test_apagar_tambem_apaga_call_pelo_nome(self):
        api = ApiFalsa(antigas())
        self.rodar(api, "--apagar=sangria,confessionário")
        nomes = {c["name"] for c in api.canais}
        self.assertNotIn("sangria", nomes)  # call antiga apagada pelo nome, como canal de texto
        self.assertNotIn("confessionário", nomes)
        self.assertIn("profanação", nomes)  # as outras calls ficam

    def test_apagar_remove_categoria_depois_do_canal(self):
        api = ApiFalsa([
            canal(10, "Canais de Texto", 4, 0),
            canal(11, "geral", 0, 0, 10),
        ])
        self.rodar(api, "--apagar=Canais de Texto,geral")
        self.assertEqual(api.canais, [])
        deletes = [r for m, r, _ in api.chamadas if m == "DELETE"]
        self.assertEqual(deletes, ["/channels/11", "/channels/10"])

    def test_limpar_deixa_so_o_que_foi_pedido(self):
        canais = antigas() + [
            canal(15, "inferno", 0, 3, 12),            # painel: fica, e volta pra primeira categoria
            canal(50, "anúncios", 0, 4, 10),            # extra
            canal(51, "salaavulsa", 2, 0, 12, user_limit=0),  # call extra
            canal(13, "conclave", 4, 2),                # categoria extra
            canal(14, "submundo", 4, 3),                # duplicada
            canal(53, "confessionário", 0, 5, 10),      # duplicado
        ]
        api = ApiFalsa(canais)
        self.rodar(api, "--limpar")
        nomes = sorted(c["name"] for c in api.canais)
        # sepulcro vira submundo em letras normais (renomeação histórica); abatedouro fica como está no servidor
        self.assertEqual(nomes, sorted(["submundo", "abatedouro", "inferno",
                                        fonte.NOME_CONFESSIONARIO, "bump"]
                                       + [n for n, _ in fonte.CALLS]))
        inferno = next(c for c in api.canais if c["name"] == "inferno")
        self.assertEqual(inferno["id"], "15")  # o mesmo canal, não um recriado
        self.assertEqual(inferno["parent_id"], "10")  # primeira categoria
        self.assertEqual({c["name"] for c in api.vozes()}, {n for n, _ in fonte.CALLS})

    def test_bump_eh_recriado_e_nunca_apagado(self):
        # antigas() não tem bump: a run normal recria em letras normais, na categoria do confessionário
        api = ApiFalsa(antigas())
        self.rodar(api)
        bump = next(c for c in api.canais if fonte.chave(c["name"]) == "bump")
        self.assertEqual(bump["name"], "bump")
        self.assertEqual(bump["parent_id"], "10")
        self.assertNotIn("topic", bump)  # sem tópico forçado: o que o dono botar lá fica
        # e o --limpar mantém o bump que já existe, onde ele estiver
        api2 = ApiFalsa(antigas() + [canal(60, "bump", 0, 1, 10)])
        self.rodar(api2, "--limpar")
        self.assertIn("60", {c["id"] for c in api2.canais})

    def test_inferno_eh_recriado_so_leitura_no_topo_da_primeira_categoria(self):
        api = ApiFalsa(antigas())  # sem #inferno
        self.rodar(api)
        inferno = next(c for c in api.canais if fonte.chave(c["name"]) == "inferno")
        self.assertEqual(inferno["name"], "inferno")
        self.assertEqual(inferno["parent_id"], "10")  # primeira categoria (a antiga sepulcro)
        self.assertEqual(inferno["position"], 0)
        todos = next(o for o in inferno["permission_overwrites"] if o["id"] == "1" and o["type"] == 0)
        self.assertEqual(int(todos["deny"]) & setup.NAO_ESCREVE, setup.NAO_ESCREVE)  # membro só lê
        self.assertEqual(int(todos["allow"]) & setup.NAO_ESCREVE, 0)
        eu = next(o for o in inferno["permission_overwrites"] if o["id"] == "99" and o["type"] == 1)
        self.assertTrue(int(eu["allow"]) & (1 << 11))  # o bot publica o painel
        conf = next(c for c in api.canais if c["id"] == "11")
        bump = next(c for c in api.canais if c["name"] == "bump")
        self.assertEqual((conf["position"], bump["position"]), (1, 2))

    def test_inferno_existente_aberto_eh_fechado_no_mesmo_canal(self):
        overwrites = [
            {"id": "1", "type": 0, "allow": 1 << 11, "deny": 0},  # @everyone podia escrever
            {"id": "99", "type": 1, "allow": 0, "deny": 1 << 11},  # bot não podia publicar
        ]
        api = ApiFalsa(antigas() + [canal(60, "inferno", 0, 0, 12, permission_overwrites=overwrites)])
        self.rodar(api)
        inferno = next(c for c in api.canais if c["id"] == "60")  # reaproveitado, não recriado
        self.assertEqual(inferno["parent_id"], "10")  # saiu da categoria das calls pra primeira
        self.assertEqual(inferno["position"], 0)
        todos = next(o for o in inferno["permission_overwrites"] if o["id"] == "1" and o["type"] == 0)
        self.assertEqual(int(todos["deny"]) & setup.NAO_ESCREVE, setup.NAO_ESCREVE)
        eu = next(o for o in inferno["permission_overwrites"] if o["id"] == "99" and o["type"] == 1)
        self.assertTrue(int(eu["allow"]) & (1 << 11))
        self.assertFalse(int(eu["deny"]) & (1 << 11))

    def test_letras_voltam_pro_normal_sem_trocar_as_palavras(self):
        canais = antigas()
        for canal_ in canais:
            if canal_["id"] == "12":
                canal_["name"] = "𝖺𝖻𝗂𝗌𝗆𝗈"  # categoria que o dono renomeou, em letra estilizada
            if canal_["id"] == "11":
                canal_["name"] = "𝖼𝗈𝗇𝖿𝖾𝗌𝗌𝗂𝗈𝗇𝖺́𝗋𝗂𝗈"
        canais += [
            canal(60, "𝖻𝗎𝗆𝗉", 0, 1, 10),
            canal(61, "𝗂𝗇𝖿𝖾𝗋𝗇𝗈", 0, 2, 10),
            canal(62, "𝟢𝟢𝟣", 2, 0, 12, user_limit=0),  # call com dígito estilizado
        ]
        api = ApiFalsa(canais)
        api.nome_servidor = "𝗂𝗇𝖿𝖾𝗋𝗇𝗈"
        self.rodar(api)
        por_id = {c["id"]: c for c in api.canais}
        self.assertEqual(api.nome_servidor, "inferno")
        self.assertEqual(por_id["12"]["name"], "abismo")  # palavra do dono fica; a fonte volta
        self.assertEqual(por_id["11"]["name"], "confessionário")
        self.assertEqual(por_id["60"]["name"], "bump")
        self.assertEqual(por_id["61"]["name"], "inferno")
        self.assertEqual(por_id["62"]["name"], "001")  # número volta pro normal, sem duplicar a call
        self.assertEqual({c["name"] for c in api.vozes()}, {n for n, _ in fonte.CALLS})  # números normais, dígitos estilizados fora
        self.assertTrue(all(c["parent_id"] == "12" for c in api.vozes()))

    def test_limpar_respeita_categoria_trocada_pelo_dono(self):
        canais = antigas()
        for canal in canais:
            if canal["id"] == "12":
                canal["name"] = "conclave"  # o dono trocou o nome da categoria das calls
        api = ApiFalsa(canais)
        self.rodar(api, "--limpar")
        por_id = {c["id"]: c for c in api.canais}
        self.assertEqual(por_id["12"]["name"], "conclave")  # não renomeia de volta
        self.assertEqual({c["name"] for c in api.vozes()}, {n for n, _ in fonte.CALLS})
        self.assertTrue(all(c["parent_id"] == "12" for c in api.vozes()))  # calls não mudam de categoria
        self.assertFalse(any(fonte.chave(c["name"]) == "abatedouro" for c in api.canais))

    def test_limpar_tolera_canal_irremovivel_e_mantem_inferno(self):
        api = ApiFalsa(antigas() + [canal(50, "trancado", 0, 0, 10),
                                    canal(60, "inferno", 0, 1, 10)], sem_permissao={"50"})
        self.rodar(api, "--limpar")
        nomes = {c["name"] for c in api.canais}
        self.assertIn("inferno", nomes)  # painel é canal pedido: o --limpar nunca apaga
        self.assertIn("trancado", nomes)  # o Discord recusou, o resto foi limpo mesmo assim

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
        for c in vozes:  # ninguém escreve texto nas calls
            todos = next(o for o in c["permission_overwrites"] if o["id"] == "1" and o["type"] == 0)
            self.assertTrue(int(todos["deny"]) & (1 << 11), c["name"])

    def test_antigas_viram_001_a_010_na_hora(self):
        api = ApiFalsa(antigas())
        self.rodar(api)
        self.conferir_calls(api)
        # reaproveitou: a sangria (id 20) virou a 002, a matadouro (id 26) a 009
        por_id = {c["id"]: c for c in api.canais}
        self.assertEqual(por_id["20"]["name"], "002")
        self.assertEqual(por_id["26"]["name"], "009")
        self.assertEqual(por_id["10"]["name"], "submundo")  # RENOMEAR histórica, em letras normais
        self.assertEqual(por_id["11"]["name"], fonte.NOME_CONFESSIONARIO)
        self.assertEqual(api.nome_servidor, "inferno")
        self.assertTrue(any(m == "PATCH" and r == "/guilds/1/channels" for m, r, _ in api.chamadas))

    def test_rodar_de_novo_nao_mexe_em_nada(self):
        api = ApiFalsa(antigas())
        self.rodar(api)
        api.chamadas.clear()
        self.rodar(api)
        self.assertEqual([c for c in api.chamadas if c[0] != "GET"], [])

    def test_simular_nao_existe_mais(self):
        api = ApiFalsa(antigas())
        with self.assertRaises(SystemExit):
            self.rodar(api, "--simular")
        self.assertEqual(api.chamadas, [])

    def test_do_zero_cria_as_10(self):
        api = ApiFalsa([canal(10, "submundo", 4, 0), canal(12, "abismo", 4, 1)])
        self.rodar(api)
        self.conferir_calls(api)


if __name__ == "__main__":
    unittest.main()
