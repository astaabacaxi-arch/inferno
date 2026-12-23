"""Roda o bot com objetos reais do discord.py sobre uma API falsa em memória."""
import asyncio
import datetime
import re
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord

import automod
import bot

GUILD, EU, CAT, CALLS = 1, 2, 3, 4
AGORA = discord.utils.utcnow()
VELHO = AGORA - datetime.timedelta(minutes=59, seconds=41)  # já na hora do aviso
TROCA = [("avisar", "confessionário"), ("esperar", 20.0), ("criar", "confessionário"), ("mover",), ("apagar", "confessionário")]
NOVO = AGORA - datetime.timedelta(minutes=5)


def snow(quando, extra=0):
    return discord.utils.time_snowflake(quando) + extra


def dados_canal(id, nome, pos, tipo=0, pai=CAT, **extra):
    return {"id": str(id), "name": nome, "type": tipo, "position": pos, "parent_id": pai and str(pai),
            "permission_overwrites": [], "guild_id": str(GUILD), **extra}


class BotTests(unittest.IsolatedAsyncioTestCase):
    def montar(self, *canais, nome="inferno"):
        self.satan = satan = bot.Satan()
        estado = satan._connection
        estado.user = discord.ClientUser(state=estado, data={
            "id": str(EU), "username": "Satan", "discriminator": "0", "avatar": None, "bot": True})
        base = [dados_canal(CAT, "submundo", 0, 4, None), dados_canal(CALLS, "Sangria", 0, 2, None, bitrate=64000, user_limit=2)]
        self.guild = discord.Guild(state=estado, data={
            "id": str(GUILD), "name": nome, "owner_id": "9", "member_count": 1,
            "roles": [{"id": str(GUILD), "name": "@everyone", "permissions": "3136", "position": 0,
                       "color": 0, "colors": {"primary_color": 0}, "hoist": False, "managed": False, "mentionable": False}],
            "channels": base + list(canais),
            "members": [{"user": {"id": str(EU), "username": "Satan", "discriminator": "0", "avatar": None, "bot": True},
                         "roles": [], "joined_at": None, "flags": 0}]})
        estado._guilds[GUILD] = self.guild
        self.chamadas = []
        http = satan.http
        http.create_channel = AsyncMock(side_effect=self._criar)
        http.delete_channel = AsyncMock(side_effect=self._apagar)
        http.bulk_channel_update = AsyncMock(side_effect=self._mover)
        http.logs_from = AsyncMock(side_effect=self._historico)
        http.send_message = AsyncMock(side_effect=self._enviar)
        espera = patch.object(asyncio, "sleep", AsyncMock(side_effect=lambda s: self.chamadas.append(("esperar", s))))
        espera.start()
        self.addCleanup(espera.stop)
        self.antigas = 0
        self.publicar = satan.publicar_painel = AsyncMock()

    async def _criar(self, guild_id, tipo, *, reason=None, **o):
        self.chamadas.append(("criar", o["name"]))
        self.criado = o
        return dados_canal(snow(AGORA, len(self.chamadas)), o["name"], 99, tipo, o.get("parent_id"),
                           **{k: v for k, v in o.items() if k in ("topic", "permission_overwrites")})

    async def _apagar(self, id, *, reason=None):
        self.chamadas.append(("apagar", self.guild.get_channel(id).name))
        del self.guild._channels[id]

    async def _mover(self, guild_id, payload, *, reason=None):
        self.chamadas.append(("mover",))
        for p in payload:
            canal = self.guild.get_channel(p["id"])
            canal.position = p["position"]
            canal.category_id = p.get("parent_id", canal.category_id)

    async def _enviar(self, canal_id, *, params):
        self.chamadas.append(("avisar", self.guild.get_channel(canal_id).name))
        self.enviado = params.payload
        return self._mensagem(canal_id, 999)

    def _mensagem(self, canal_id, id):
        autor = {"id": "50", "username": "x", "discriminator": "0", "avatar": None}
        return {"id": str(id), "channel_id": str(canal_id), "author": autor, "content": "oi", "type": 0,
                "timestamp": "2026-12-23T17:00:00+00:00", "edited_timestamp": None, "tts": False, "pinned": False,
                "mention_everyone": False, "mentions": [], "mention_roles": [], "attachments": [], "embeds": [],
                "components": []}

    async def _historico(self, canal_id, limit, **_):
        return [self._mensagem(canal_id, 1000 + i) for i in range(min(limit, self.antigas))]

    def ordem(self):
        return [c.name for c in self.guild.text_channels if c.category_id == CAT]

    async def tick(self):
        await self.satan.manter_canais.coro(self.satan)

    async def test_servidor_atual_ganha_inferno_no_topo(self):
        self.montar(dados_canal(snow(NOVO), "confessionário", 0), dados_canal(11, "sentença", 1),
                    dados_canal(12, "matadouro", 2))
        for _ in range(3):
            await self.tick()
        self.assertEqual(self.ordem(), ["inferno", "confessionário", "sentença", "matadouro"])
        self.assertNotIn(("apagar", "confessionário"), self.chamadas)
        self.publicar.assert_awaited_once()

        inferno = self.guild.text_channels[0]
        pessoa = inferno.permissions_for(self.guild.default_role)
        self.assertTrue(pessoa.view_channel)
        self.assertFalse(pessoa.send_messages or pessoa.add_reactions)
        self.assertTrue(inferno.permissions_for(self.guild.me).send_messages)

    async def test_recria_o_confessionario_velho_no_mesmo_lugar(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(VELHO), "confessionário", 1, topic="Confesse."),
                    dados_canal(12, "matadouro", 2))
        await self.tick()
        self.assertEqual(self.chamadas, TROCA)
        self.assertEqual(self.ordem(), ["inferno", "confessionário", "matadouro"])
        self.assertEqual(self.criado["topic"], "Confesse.")
        self.chamadas.clear()
        await self.tick()
        self.assertEqual(self.chamadas, [])

    async def test_falha_ao_mover_nao_multiplica_canais(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(VELHO), "confessionário", 1))
        erro = discord.Forbidden(SimpleNamespace(status=403, reason="x"), "sem permissão")
        self.satan.http.bulk_channel_update.side_effect = erro
        for _ in range(5):
            await self.tick()
        self.assertEqual(self.chamadas.count(("criar", "confessionário")), 1)
        self.assertEqual(self.ordem().count("confessionário"), 1)

    async def test_aviso_antes_de_recriar(self):
        self.montar(dados_canal(10, "inferno", 0),
                    dados_canal(snow(AGORA - datetime.timedelta(minutes=59, seconds=30)), "confessionário", 1))
        await self.tick()  # faltam 30 segundos
        self.assertEqual(self.chamadas, [])

        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(VELHO), "confessionário", 1))
        await self.tick()
        self.assertEqual(self.chamadas, TROCA)
        self.assertEqual(self.enviado["flags"], discord.MessageFlags(components_v2=True).value)
        [caixa] = self.enviado["components"]
        self.assertEqual([c["content"] for c in caixa["components"]], ["O confessionário será recriado em 20 segundos."])

    async def test_recria_mesmo_sem_conseguir_avisar_ou_se_a_troca_falhar(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(VELHO), "confessionário", 1))
        erro = discord.Forbidden(SimpleNamespace(status=403, reason="x"), "sem permissão")
        self.satan.http.send_message.side_effect = erro
        await self.tick()
        self.assertEqual(self.chamadas, TROCA[2:])

        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(VELHO), "confessionário", 1))
        self.satan.http.create_channel.side_effect = erro
        await self.tick()
        self.satan.http.create_channel.side_effect = self._criar
        await self.tick()  # tenta de novo sem repetir o aviso
        self.assertEqual(self.chamadas, TROCA)

    def confessionario(self):
        return next(c for c in self.guild.text_channels if c.name == "confessionário")

    async def falar(self, vezes, texto="oi"):
        """Cada fala vem de alguém diferente e sem repetir, pra só o contador agir."""
        canal = self.confessionario().id
        with patch.object(self.satan.antiflood, "avaliar", return_value=""):
            await asyncio.gather(*(self.satan.on_message(self.msg(texto, canal=canal)) for _ in range(vezes)))

    async def test_recria_na_centesima_mensagem_uma_vez_so(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(NOVO), "confessionário", 1))
        await self.tick()
        await self.falar(50, "https://link.com")  # apagada não conta
        await self.falar(99)
        self.assertEqual(self.chamadas, [])
        await self.falar(8)  # chegam juntas: só a 100ª dispara
        await self.tick()
        self.assertEqual(self.chamadas, TROCA)
        self.assertEqual(self.ordem(), ["inferno", "confessionário"])

        self.chamadas.clear()  # o canal novo começa do zero
        await self.falar(99)
        self.assertEqual(self.chamadas, [])
        await self.falar(1)
        self.assertEqual(self.chamadas.count(("criar", "confessionário")), 1)

    async def test_reiniciar_o_bot_nao_zera_o_total(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(NOVO), "confessionário", 1))
        self.antigas = 97
        await self.tick()
        await self.falar(2)
        self.assertEqual(self.chamadas, [])
        await self.falar(1)
        self.assertIn(("criar", "confessionário"), self.chamadas)

    async def test_nao_age_em_outro_servidor(self):
        self.montar(dados_canal(snow(VELHO), "confessionário", 0), nome="outro")
        await self.tick()
        self.assertEqual(self.chamadas, [])

    async def test_automod_cria_so_o_que_falta_quando_ganha_permissao(self):
        self.montar()
        listas = list(automod.listas().values())
        http = self.satan.http
        # a primeira lista já foi colada à mão, com outro nome e uma palavra a menos
        regra = {"id": "70", "guild_id": str(GUILD), "name": "minha", "creator_id": "9", "event_type": 1,
                 "trigger_type": 1, "trigger_metadata": {"keyword_filter": listas[0]["keyword_filter"][1:]}, "actions": [{"type": 1}],
                 "enabled": False, "exempt_roles": [], "exempt_channels": []}
        http.get_auto_moderation_rules = AsyncMock(return_value=[regra])
        http.create_auto_moderation_rule = AsyncMock(
            side_effect=[discord.Forbidden(SimpleNamespace(status=403, reason="x"), "x")] + [regra] * 5)
        await self.tick()
        http.get_auto_moderation_rules.assert_not_awaited()

        self.guild.default_role._permissions |= discord.Permissions(manage_guild=True).value
        await self.tick()
        await self.tick()
        enviadas = [c.kwargs for c in http.create_auto_moderation_rule.await_args_list]
        *palavras, spam = enviadas
        self.assertEqual([{c: e["trigger_metadata"][c] for c in listas[0]} for e in palavras], listas[1:])
        self.assertEqual([e["trigger_type"] for e in enviadas], [1] * len(palavras) + [3])
        self.assertFalse(spam.get("trigger_metadata"))
        for e in enviadas:
            self.assertEqual((e["event_type"], e["enabled"]), (1, True))
            self.assertEqual([a["type"] for a in e["actions"]], [1])

    async def test_automod_nao_repete_o_filtro_de_spam(self):
        self.montar()
        http = self.satan.http
        base = {"guild_id": str(GUILD), "creator_id": "9", "event_type": 1, "actions": [{"type": 1}],
                "exempt_roles": [], "exempt_channels": []}
        regras = [{**base, "id": str(i), "name": nome, "trigger_type": 1, "trigger_metadata": filtro, "enabled": True}
                  for i, (nome, filtro) in enumerate(automod.listas().items(), 70)]
        regras.append({**base, "id": "80", "name": "Block Spam", "trigger_type": 3, "trigger_metadata": {}, "enabled": False})
        http.get_auto_moderation_rules = AsyncMock(return_value=regras)
        http.create_auto_moderation_rule = AsyncMock()
        self.guild.default_role._permissions |= discord.Permissions(manage_guild=True).value
        await self.tick()
        http.get_auto_moderation_rules.assert_awaited_once()
        http.create_auto_moderation_rule.assert_not_awaited()

    def test_listas_cabem_no_automod(self):
        listas = automod.listas()
        self.assertLessEqual(len(listas), automod.MAX_REGRAS)
        for nome, filtro in listas.items():
            palavras, regex = filtro["keyword_filter"], filtro["regex_patterns"]
            self.assertLessEqual(len(regex), automod.MAX_REGEX, nome)
            self.assertLessEqual(max(map(len, regex)), automod.MAX_LETRAS_REGEX, nome)
            self.assertLessEqual(len(palavras), automod.MAX_PALAVRAS, nome)
            self.assertEqual(len(palavras), len(set(palavras)), nome)
            for p in palavras:
                self.assertTrue(p.strip("* ") and p == p.strip() and len(p) <= automod.MAX_LETRAS, p)

    def test_enxugar_so_tira_o_que_ja_esta_coberto(self):
        self.assertEqual(automod.enxugar(["negr*", "*negro de merda*", "*seu negro*", "*alvinegro*", "negro"]),
                         ["negr*", "*alvinegro*"])
        self.assertEqual(automod.enxugar(["cu", "*seu cu*", "*seu cunhado*", "cuzão*"]), ["cu", "*seu cunhado*", "cuzão*"])
        self.assertEqual(automod.enxugar(["*nude*", "nudes", "*manda nude*", "nu"]), ["*nude*", "nu"])
        self.assertEqual(automod.enxugar(["pro ana", "*pro ana*"]), ["*pro ana*"])

    def test_palavra_inteira_vira_regex(self):
        filtro = automod.montar(["osso", "se mata", "dc++", "negr*"])
        self.assertEqual(filtro["keyword_filter"], ["dc++", "negr*"])
        self.assertEqual(filtro["regex_patterns"], [r"(?i)\b(?:osso|se mata)\b"])
        self.assertIsNone(re.search(filtro["regex_patterns"][0], "posso"))

    def test_negro_e_preto_de_qualquer_jeito(self):
        filtro = automod.listas()["racismo, nazismo e religião"]
        regexes = [re.compile(r) for r in filtro["regex_patterns"]]
        for t in filtro["keyword_filter"]:
            inicio, fim = "" if t[0] == "*" else r"(?<!\w)", "" if t[-1] == "*" else r"(?!\w)"
            regexes.append(re.compile(inicio + re.escape(t.strip("*")) + fim, re.IGNORECASE))
        for texto in ("eu sou negro", "NEGRA!", "negrinho", "negão", "neguinha", "nego", "alvinegro", "denegrir", "n3gro",
                      "neeegroo", "n e g r o", "n.e.g.r.a", "eu sou preto", "PRETAS", "pretinho", "pretão", "pretíssima",
                      "pr3to", "pretooo", "pret@", "p r e t o", "p-r-e-t-a", "_preto_"):
            self.assertTrue(any(r.search(texto) for r in regexes), texto)
        for texto in ("negócio", "negar", "negativo", "integrar", "pretendo", "pretexto", "interpreto", "perto", "pretty",
                      "cinegrafista", "telefone grande"):
            self.assertFalse(any(r.search(texto) for r in regexes), texto)

    def msg(self, texto, *, encaminhada=(), bot_=False, guild=None, canal=10):
        m = Mock(spec=discord.Message, content=texto, stickers=[], guild=guild or self.guild)
        m.message_snapshots = [SimpleNamespace(content=t) for t in encaminhada]
        m.author = Mock(spec=discord.Member, id=50, bot=bot_)
        m.channel.id = canal
        m.is_system.return_value = False
        return m

    async def test_mensagens(self):
        self.montar()
        casos = [("oi", {}, False), ("https://a.com", {}, True), ("", {"encaminhada": ["discord.gg/x"]}, True),
                 ("https://a.com", {"bot_": True}, False), ("https://a.com", {"guild": Mock()}, False)]
        for texto, extra, apaga in casos:
            m = self.msg(texto, **extra)
            await self.satan.on_message(m)
            self.assertEqual(m.delete.await_count, int(apaga), (texto, extra))

        editada = self.msg("agora com www.link")
        await self.satan.on_raw_message_edit(SimpleNamespace(message=editada))
        editada.delete.assert_awaited_once()

    async def test_flood_so_apaga(self):
        self.montar()
        msgs = [self.msg(t) for t in ("bom dia", "gente", "alguém viu", "aquele filme", "ontem", "na tv")]
        for m in msgs:
            await self.satan.on_message(m)
        self.assertEqual([m.delete.await_count for m in msgs], [0, 0, 0, 0, 1, 1])
        msgs[-1].author.timeout.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
