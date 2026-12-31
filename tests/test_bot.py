"""Roda o bot com objetos reais do discord.py sobre uma API falsa em memória."""
import datetime
import io
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord
from PIL import Image, ImageSequence

import automod
import bot
import fig
import fonte

GUILD, EU, CAT, CALLS, CAT_CALLS = 1, 2, 3, 4, 13
AGORA = discord.utils.utcnow()
VELHO = AGORA - datetime.timedelta(minutes=60)  # já bateu a hora: recria na hora, sem aviso
TROCA = [("criar", fonte.NOME_CONFESSIONARIO), ("mover",), ("apagar", fonte.NOME_CONFESSIONARIO)]
NOVO = AGORA - datetime.timedelta(minutes=5)


def snow(quando, extra=0):
    return discord.utils.time_snowflake(quando) + extra


def dados_canal(id, nome, pos, tipo=0, pai=CAT, **extra):
    return {"id": str(id), "name": nome, "type": tipo, "position": pos, "parent_id": pai and str(pai),
            "permission_overwrites": [], "guild_id": str(GUILD), **extra}


class BotTests(unittest.IsolatedAsyncioTestCase):
    def montar(self, *canais, nome=None, sistema=None, calls="prontas", painel_real=False):
        self.satan = satan = bot.Satan()
        estado = satan._connection
        estado.user = discord.ClientUser(state=estado, data={
            "id": str(EU), "username": "Satan", "discriminator": "0", "avatar": None, "bot": True})
        base = [dados_canal(CAT, "submundo", 0, 4, None)]
        afk = CALLS
        if calls == "prontas":  # categoria e calls 001..010 já certas: arrumar_canais não toca nelas
            base.append(dados_canal(CAT_CALLS, "abatedouro", 1, 4, None))
            base += [dados_canal(20 + i, nome_call, i, 2, CAT_CALLS, bitrate=64000, user_limit=limite)
                     for i, (nome_call, limite) in enumerate(fonte.CALLS)]
            afk = 20
        elif calls == "antigas":  # as temáticas, fora de ordem, pra virar 001..010
            antigas = [("sangria", 2), ("profanação", 3), ("carnificina", 4), ("sacrifício", 5),
                       ("possessão", 6), ("esfolamento", 7), ("matadouro", 9)]
            base.append(dados_canal(CAT_CALLS, "abatedouro", 1, 4, None))
            base += [dados_canal(30 + i, nome_call, len(antigas) - i, 2, CAT_CALLS,
                                 bitrate=64000, user_limit=limite)
                     for i, (nome_call, limite) in enumerate(antigas)]
        self.dados_servidor = {
            "id": str(GUILD), "name": nome or fonte.NOME_SERVIDOR, "owner_id": "9", "member_count": 1,
            "system_channel_id": str(sistema) if sistema is not None else None, "system_channel_flags": 3,
            "afk_channel_id": str(afk), "afk_timeout": 300,
            "roles": [{"id": str(GUILD), "name": "@everyone", "permissions": "3136", "position": 0,
                       "color": 0, "colors": {"primary_color": 0}, "hoist": False, "managed": False, "mentionable": False}],
            "channels": base + list(canais),
            "members": [{"user": {"id": str(EU), "username": "Satan", "discriminator": "0", "avatar": None, "bot": True},
                         "roles": [], "joined_at": None, "flags": 0}]}
        self.guild = discord.Guild(state=estado, data=self.dados_servidor)
        estado._guilds[GUILD] = self.guild
        self.chamadas = []
        http = satan.http
        http.create_channel = AsyncMock(side_effect=self._criar)
        http.delete_channel = AsyncMock(side_effect=self._apagar)
        http.bulk_channel_update = AsyncMock(side_effect=self._mover)
        http.edit_channel = AsyncMock(side_effect=self._editar_canal)
        http.send_message = AsyncMock(side_effect=self._enviar)
        http.edit_guild = AsyncMock(side_effect=self._editar_servidor)
        http.logs_from = AsyncMock(side_effect=self._historico)
        http.edit_message = AsyncMock(side_effect=self._editar_mensagem)
        self.mensagens_painel = []  # mensagens "já no canal" pros testes do painel real
        if not painel_real:  # nos outros testes o painel não polui as chamadas registradas
            self.publicar = satan.publicar_painel = AsyncMock()

    async def _criar(self, guild_id, tipo, *, reason=None, **o):
        self.chamadas.append(("criar", o["name"]))
        self.criado = o
        extra = {k: v for k, v in o.items() if k in ("topic", "permission_overwrites", "user_limit")}
        if tipo == 2:  # o VoiceChannel precisa de bitrate/user_limit na resposta
            extra.setdefault("bitrate", 64000)
            extra.setdefault("user_limit", 0)
        return dados_canal(snow(AGORA, len(self.chamadas)), o["name"], 99, tipo, o.get("parent_id"), **extra)

    async def _editar_canal(self, canal_id, *, reason=None, **o):
        # o edit() do discord.py devolve um objeto novo feito deste payload
        canal = self.guild.get_channel(canal_id)
        for campo, valor in o.items():
            if campo in ("name", "user_limit"):
                setattr(canal, campo, valor)
            elif campo == "parent_id":  # o edit(category=...) do discord.py vira isto
                canal.category_id = valor
            elif campo == "permission_overwrites":
                pass  # aplicado abaixo, deixando o discord.py montar a lista interna do canal
        tipo = 4 if isinstance(canal, discord.CategoryChannel) else \
            2 if isinstance(canal, discord.VoiceChannel) else 0
        extra = {"bitrate": 64000, "user_limit": canal.user_limit} if tipo == 2 else {}
        if "permission_overwrites" in o:
            extra["permission_overwrites"] = o["permission_overwrites"]
        dados = dados_canal(canal.id, canal.name, canal.position, tipo, canal.category_id, **extra)
        if "permission_overwrites" in o:  # _overwrites é lista interna (everyone primeiro); quem monta é o canal
            classe = {0: discord.TextChannel, 2: discord.VoiceChannel, 4: discord.CategoryChannel}[tipo]
            canal._overwrites = classe(state=canal._state, guild=self.guild, data=dados)._overwrites
        return dados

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

    async def _historico(self, canal_id, limit, **_):
        return [m for m in self.mensagens_painel if m["channel_id"] == str(canal_id)][:limit]

    async def _editar_mensagem(self, canal_id, mensagem_id, *, params=None, **o):
        self.painel_editado = (params.payload if params is not None else o)
        return self._mensagem(canal_id, mensagem_id, autor=str(EU))

    async def _editar_servidor(self, guild_id, *, reason=None, **campos):
        if "system_channel_id" in campos:
            canal = campos["system_channel_id"]
            self.chamadas.append(("sistema", canal))
            self.guild._system_channel_id = canal
        if "name" in campos:  # o nome do servidor se atualiza pelo evento, como o canal de sistema
            self.guild.name = campos["name"]
        self.dados_servidor.update({k: str(v) if k.endswith("_id") and v is not None else v for k, v in campos.items()})
        return self.dados_servidor.copy()

    def _mensagem(self, canal_id, id, autor="50"):
        autor = {"id": autor, "username": "x", "discriminator": "0", "avatar": None}
        return {"id": str(id), "channel_id": str(canal_id), "author": autor, "content": "oi", "type": 0,
                "timestamp": "2026-12-23T17:00:00+00:00", "edited_timestamp": None, "tts": False, "pinned": False,
                "mention_everyone": False, "mentions": [], "mention_roles": [], "attachments": [], "embeds": [],
                "components": []}

    def ordem(self):
        return [c.name for c in self.guild.text_channels if c.category_id == CAT]

    async def tick(self):
        await self.satan.manter_canais.coro(self.satan)

    def permitir_sistema(self):
        self.guild.default_role._permissions |= discord.Permissions(manage_guild=True).value
        self.satan.automod_feito = True  # estes testes só precisam da configuração do canal

    async def test_servidor_atual_ganha_inferno_no_topo_so_leitura(self):
        self.montar(dados_canal(snow(NOVO), "confessionário", 0), dados_canal(11, "sentença", 1),
                    dados_canal(12, "matadouro", 2))
        for _ in range(3):
            await self.tick()
        # #inferno criado em letras normais, primeiro da primeira categoria, confessionário depois dele
        self.assertEqual(self.ordem(), ["inferno", "confessionário", "sentença", "matadouro"])
        self.assertNotIn(("apagar", "confessionário"), self.chamadas)
        self.publicar.assert_awaited_once()

        inferno = self.guild.text_channels[0]
        pessoa = inferno.permissions_for(self.guild.default_role)
        self.assertTrue(pessoa.view_channel)  # membro enxerga e lê o painel
        self.assertFalse(pessoa.send_messages or pessoa.add_reactions
                         or pessoa.create_public_threads or pessoa.create_private_threads
                         or pessoa.send_messages_in_threads)
        self.assertTrue(inferno.permissions_for(self.guild.me).send_messages)  # só o bot escreve

    async def test_inferno_existente_aberto_e_fora_da_primeira_categoria_eh_corrigido(self):
        overwrites = [
            {"id": str(GUILD), "type": 0, "allow": 1 << 11, "deny": 0},       # @everyone podia escrever
            {"id": str(EU), "type": 1, "allow": 0, "deny": 1 << 11},          # bot não podia publicar
        ]
        self.montar(dados_canal(10, "𝗂𝗇𝖿𝖾𝗋𝗇𝗈", 0, 0, CAT_CALLS, permission_overwrites=overwrites),
                    dados_canal(snow(NOVO), "confessionário", 0))
        await self.tick()
        inferno = self.guild.get_channel(10)
        self.assertEqual(inferno.name, "inferno")  # letra volta pro normal
        self.assertEqual(inferno.category_id, CAT)  # primeira categoria, não a das calls
        self.assertEqual(self.ordem()[0], "inferno")
        self.assertFalse(inferno.permissions_for(self.guild.default_role).send_messages)
        self.assertTrue(inferno.permissions_for(self.guild.me).send_messages)

    @staticmethod
    def textos_do_payload(payload):
        textos = []
        def varrer(item):
            if isinstance(item, dict):
                for chave_, valor in item.items():
                    if chave_ == "content" and isinstance(valor, str):
                        textos.append(valor)
                    else:
                        varrer(valor)
            elif isinstance(item, list):
                for filho in item:
                    varrer(filho)
        varrer(payload)
        return "\n".join(textos)

    async def test_painel_publica_o_texto_antigo_no_inferno(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(NOVO), "confessionário", 1),
                    painel_real=True)
        await self.tick()
        self.assertEqual(self.satan.http.send_message.await_count, 1)
        texto = self.textos_do_payload(self.enviado)
        for esperado in (bot.TITULO_PAINEL, bot.TEXTO_PAINEL, bot.FINAL_PAINEL):
            self.assertIn(esperado, texto)

        # com o painel já publicado, a próxima vez edita a mensagem do bot em vez de duplicar
        self.mensagens_painel = [self._mensagem(10, 999, autor=str(EU))]
        self.satan.painel_em = None
        self.satan.http.send_message.reset_mock()
        await self.tick()
        self.satan.http.send_message.assert_not_awaited()
        self.satan.http.edit_message.assert_awaited_once()
        texto = self.textos_do_payload(self.painel_editado)
        for esperado in (bot.TITULO_PAINEL, bot.TEXTO_PAINEL, bot.FINAL_PAINEL):
            self.assertIn(esperado, texto)

    async def test_nome_do_servidor_volta_pro_normal_mas_categorias_ficam_como_estao(self):
        self.montar(dados_canal(snow(NOVO), "confessionário", 0), nome="𝗂𝗇𝖿𝖾𝗋𝗇𝗈")
        self.permitir_sistema()  # manage_guild liga o renomear o servidor
        await self.tick()
        self.assertEqual(self.guild.name, "inferno")
        # categoria existente não é renomeada nem movida: o que o dono trocou, fica
        self.assertEqual(self.guild.get_channel(CAT).name, "submundo")
        self.assertEqual(self.guild.get_channel(CAT_CALLS).name, "abatedouro")

    async def test_recria_o_confessionario_velho_no_mesmo_lugar(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(VELHO), "confessionário", 1, topic="Confesse."),
                    dados_canal(12, "matadouro", 2))
        await self.tick()
        self.assertEqual(self.chamadas, TROCA)
        self.assertEqual(self.ordem(), ["inferno", fonte.NOME_CONFESSIONARIO, "matadouro"])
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
        self.assertEqual(self.chamadas.count(("criar", fonte.NOME_CONFESSIONARIO)), 1)
        self.assertEqual(self.ordem().count(fonte.NOME_CONFESSIONARIO), 1)

    async def test_confessionario_existente_vira_canal_de_mensagens_do_sistema(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(NOVO), "confessionário", 1),
                    dados_canal(12, "bump", 2), sistema=12)
        self.permitir_sistema()
        await self.tick()
        canal = self.confessionario()
        self.satan.http.edit_guild.assert_awaited_once()
        chamada = self.satan.http.edit_guild.await_args
        self.assertEqual(chamada.args, (GUILD,))
        self.assertEqual(chamada.kwargs["system_channel_id"], canal.id)
        self.assertEqual(set(chamada.kwargs), {"reason", "system_channel_id"})
        self.assertEqual(self.guild.system_channel, canal)
        self.assertEqual(self.guild.system_channel_flags.value, 3)
        self.assertEqual(self.guild.afk_channel.id, 20)  # a call 001, no cenário padrão
        await self.tick()
        self.satan.http.edit_guild.assert_awaited_once()

    async def test_confessionario_criado_vira_canal_de_mensagens_do_sistema(self):
        self.montar(dados_canal(10, "inferno", 0))
        self.permitir_sistema()
        await self.tick()
        canal = self.confessionario()
        self.assertEqual(self.guild.system_channel, canal)
        self.assertEqual(self.chamadas, [("criar", fonte.NOME_CONFESSIONARIO), ("sistema", canal.id), ("mover",)])

    async def test_recriacao_define_novo_canal_de_sistema_antes_de_apagar_o_antigo(self):
        antigo = snow(VELHO)
        self.montar(dados_canal(10, "inferno", 0), dados_canal(antigo, "confessionário", 1), sistema=antigo)
        self.permitir_sistema()
        await self.tick()
        novo = self.confessionario()
        self.assertNotEqual(novo.id, antigo)
        self.assertEqual(self.guild.system_channel, novo)
        self.assertEqual(self.chamadas, [*TROCA[:1], ("sistema", novo.id), *TROCA[1:]])
        await self.tick()
        self.satan.http.edit_guild.assert_awaited_once()

    async def test_retomada_define_novo_canal_antes_de_apagar_sobra(self):
        antigo, novo = snow(AGORA - datetime.timedelta(minutes=10)), snow(NOVO)
        self.montar(dados_canal(10, "inferno", 0), dados_canal(antigo, "confessionário", 1),
                    dados_canal(novo, "confessionário", 2), sistema=antigo)
        self.permitir_sistema()
        await self.tick()
        self.assertEqual(self.guild.system_channel.id, novo)
        # #inferno já é o primeiro e o confessionário o segundo: apagar a sobra basta, sem mover
        self.assertEqual(self.chamadas, [("sistema", novo), ("apagar", "confessionário")])
        self.satan.http.edit_guild.assert_awaited_once()

    async def test_falha_ao_definir_canal_de_sistema_nao_impede_recriacao_e_tenta_de_novo(self):
        antigo = snow(VELHO)
        self.montar(dados_canal(10, "inferno", 0), dados_canal(antigo, "confessionário", 1), sistema=antigo)
        self.permitir_sistema()
        erro = discord.Forbidden(SimpleNamespace(status=403, reason="x"), "sem permissão")
        self.satan.http.edit_guild.side_effect = erro
        await self.tick()
        novo = self.confessionario()
        self.assertNotEqual(novo.id, antigo)
        self.assertIsNone(self.satan.canal_sistema_configurado)
        self.assertEqual(self.chamadas, TROCA)
        self.satan.http.edit_guild.side_effect = self._editar_servidor
        await self.tick()
        self.assertEqual(self.satan.http.edit_guild.await_count, 2)
        self.assertEqual(self.satan.http.edit_guild.await_args.kwargs["system_channel_id"], novo.id)
        self.assertEqual(self.guild.system_channel, novo)

    async def test_nao_repete_edicao_enquanto_o_discord_atualiza_o_cache(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(NOVO), "confessionário", 1))
        self.permitir_sistema()
        self.satan.http.edit_guild.side_effect = None
        self.satan.http.edit_guild.return_value = self.dados_servidor.copy()
        await self.tick()
        await self.tick()
        self.satan.http.edit_guild.assert_awaited_once()

    async def test_sem_permissao_nao_tenta_editar_o_servidor(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(NOVO), "confessionário", 1))
        await self.tick()
        self.satan.http.edit_guild.assert_not_awaited()

    async def test_avisa_um_minuto_antes_em_letras_normais_e_recria_as_1h(self):
        self.montar(dados_canal(10, "inferno", 0),
                    dados_canal(snow(AGORA - datetime.timedelta(minutes=57)), "confessionário", 1))
        await self.tick()  # faltam mais de 1 minuto: nada de aviso nem recriação
        self.satan.http.send_message.assert_not_awaited()
        self.assertNotIn(("criar", fonte.NOME_CONFESSIONARIO), self.chamadas)

        self.montar(dados_canal(10, "inferno", 0),
                    dados_canal(snow(AGORA - datetime.timedelta(minutes=59, seconds=30)), "confessionário", 1))
        await self.tick()
        await self.tick()  # o aviso sai uma vez só, mesmo com o relógio andando
        self.assertEqual(self.satan.http.send_message.await_count, 1)
        self.assertEqual(self.enviado["content"], "O confessionário será recriado em 1 minuto.")
        self.assertNotIn(("criar", fonte.NOME_CONFESSIONARIO), self.chamadas)

        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(VELHO), "confessionário", 1))
        await self.tick()
        self.assertEqual(self.chamadas, TROCA)
        self.satan.http.send_message.assert_not_awaited()  # aos 60 minutos recria direto, sem novo aviso

    async def test_se_a_troca_falhar_tenta_de_novo_no_proximo_tick(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(VELHO), "confessionário", 1))
        erro = discord.Forbidden(SimpleNamespace(status=403, reason="x"), "sem permissão")
        self.satan.http.create_channel.side_effect = erro
        await self.tick()
        self.satan.http.create_channel.side_effect = self._criar
        await self.tick()
        self.assertEqual(self.chamadas, TROCA)

    def calls_da_categoria(self):
        # a categoria das calls é a que as calls estão (o nome pode ser o que o dono deu)
        categoria = next(c for c in self.guild.categories if c.voice_channels)
        return categoria, categoria.voice_channels

    async def test_on_ready_arruma_os_canais_na_hora(self):
        self.montar()
        self.satan.arrumar_canais = AsyncMock()
        with patch.object(self.satan.manter_canais, "is_running", return_value=True):
            await self.satan.on_ready()
        self.satan.arrumar_canais.assert_awaited_once()

    async def test_calls_antigas_viram_001_a_010_em_ordem(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(NOVO), "confessionário", 1),
                    calls="antigas")
        for _ in range(3):
            await self.tick()
        categoria, vozes = self.calls_da_categoria()
        self.assertEqual([c.name for c in vozes], [n for n, _ in fonte.CALLS])
        self.assertEqual([c.user_limit for c in vozes], [0, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        self.assertTrue(all(c.category_id == categoria.id for c in vozes))
        # e nenhuma call aceita mensagem de texto
        self.assertTrue(all(not c.permissions_for(self.guild.default_role).send_messages for c in vozes))
        self.chamadas.clear()
        await self.tick()
        self.assertEqual(self.chamadas, [])  # depois de arrumar, não mexe mais

    async def test_calls_criadas_do_zero_comecam_pela_aberta(self):
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(NOVO), "confessionário", 1),
                    calls="nenhuma")
        for _ in range(2):
            await self.tick()
        categoria, vozes = self.calls_da_categoria()
        self.assertEqual([c.name for c in vozes], [n for n, _ in fonte.CALLS])
        self.assertEqual([c.user_limit for c in vozes], [0, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        self.assertTrue(all(not c.permissions_for(self.guild.default_role).send_messages for c in vozes))
        self.assertIn(("criar", fonte.CATEGORIA_CALLS), self.chamadas)
        self.assertIn(("criar", fonte.CALLS[0][0]), self.chamadas)

    async def test_call_antiga_sem_categoria_fica_sem_categoria(self):
        solta = dados_canal(35, "sangria", 0, 2, None, bitrate=64000, user_limit=2)
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(NOVO), "confessionário", 1),
                    solta, calls="nenhuma")
        for _ in range(3):
            await self.tick()
        # sem categoria é onde o dono deixou: nada é criado nem movido pra abatedouro
        self.assertFalse(any(fonte.chave(c.name) == fonte.chave(fonte.CATEGORIA_CALLS) for c in self.guild.categories))
        vozes = self.guild.voice_channels
        self.assertEqual({c.name for c in vozes}, {n for n, _ in fonte.CALLS})
        self.assertTrue(all(c.category_id is None for c in vozes))
        self.assertEqual(self.guild.get_channel(35).name, fonte.CALLS[1][0])  # sangria reaproveitada no lugar

    async def test_categoria_trocada_pelo_dono_fica_como_esta(self):
        conclave = dados_canal(14, "conclave", 2, 4, None)
        conf = dados_canal(snow(NOVO), "confessionário", 0, 0, 14)
        solta = dados_canal(35, "sangria", 0, 2, 14, bitrate=64000, user_limit=2)
        self.montar(conclave, conf, solta, calls="nenhuma")
        for _ in range(3):
            await self.tick()
        self.assertEqual(self.guild.get_channel(14).name, "conclave")  # nome que o dono deu, intocado
        self.assertEqual(self.confessionario().category_id, 14)  # confessionário não volta pra submundo
        vozes = self.guild.get_channel(14).voice_channels
        self.assertEqual(sorted(c.name for c in vozes), sorted(n for n, _ in fonte.CALLS))
        self.assertFalse(any(fonte.chave(c.name) == fonte.chave(fonte.CATEGORIA_CALLS) for c in self.guild.categories))

    async def test_call_antiga_duplicada_sai_quando_a_numerada_existe(self):
        duplicada = dados_canal(40, fonte.CALLS[1][0], 0, 2, CAT_CALLS, bitrate=64000, user_limit=2)
        self.montar(dados_canal(10, "inferno", 0), dados_canal(snow(NOVO), "confessionário", 1),
                    duplicada, calls="antigas")
        for _ in range(3):
            await self.tick()
        _, vozes = self.calls_da_categoria()
        self.assertEqual([c.name for c in vozes], [n for n, _ in fonte.CALLS])
        self.assertIn(("apagar", "sangria"), self.chamadas)

    def confessionario(self):
        return next(c for c in self.guild.text_channels if fonte.chave(c.name) == fonte.chave("confessionário"))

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
            side_effect=[discord.Forbidden(SimpleNamespace(status=403, reason="x"), "x")] + [regra] * 7)
        await self.tick()
        http.get_auto_moderation_rules.assert_not_awaited()

        self.guild.default_role._permissions |= discord.Permissions(manage_guild=True).value
        await self.tick()
        await self.tick()  # a falha tem intervalo antes de tentar de novo
        self.assertEqual(http.get_auto_moderation_rules.await_count, 1)
        enviadas = [c.kwargs for c in http.create_auto_moderation_rule.await_args_list]
        *palavras, spam, preset, mencoes = enviadas
        self.assertEqual([{c: e["trigger_metadata"][c] for c in listas[0]} for e in palavras], listas[1:])
        self.assertEqual([e["trigger_type"] for e in enviadas], [1] * len(palavras) + [3, 4, 5])
        self.assertIsNone(spam.get("trigger_metadata"))
        self.assertEqual(preset["trigger_metadata"], {"presets": [2, 3], "allow_list": []})
        self.assertEqual(mencoes["trigger_metadata"], {"mention_total_limit": 5, "mention_raid_protection_enabled": True})
        for e in enviadas:
            self.assertEqual((e["event_type"], e["enabled"]), (1, True))
            self.assertEqual([a["type"] for a in e["actions"]], [1])

    def regra(self, id=70, nome="minha", tipo=1, filtro=None, **extra):
        return {"id": str(id), "guild_id": str(GUILD), "name": nome, "creator_id": "9", "event_type": 1,
                "trigger_type": tipo, "trigger_metadata": filtro or {}, "actions": [{"type": 1}],
                "enabled": True, "exempt_roles": [], "exempt_channels": [], **extra}

    async def test_automod_nao_repete_os_filtros_nativos(self):
        self.montar()
        http = self.satan.http
        regras = [self.regra(i, nome, filtro=filtro) for i, (nome, filtro) in enumerate(automod.listas().items(), 70)]
        regras.extend([
            self.regra(80, "Block Spam", 3, enabled=False),
            self.regra(81, "preset manual", 4, {"presets": [1]}),
            self.regra(82, "menções manual", 5, {"mention_total_limit": 12}),
        ])
        http.get_auto_moderation_rules = AsyncMock(return_value=regras)
        http.create_auto_moderation_rule = AsyncMock()
        self.guild.default_role._permissions |= discord.Permissions(manage_guild=True).value
        await self.tick()
        http.get_auto_moderation_rules.assert_awaited_once()
        http.create_auto_moderation_rule.assert_not_awaited()

    async def test_automod_nao_tenta_ultrapassar_seis_regras_de_palavras(self):
        self.montar()
        regras = [self.regra(70 + i, f"manual {i}", filtro={"keyword_filter": [f"manual{i}"]}) for i in range(6)]
        self.satan.http.get_auto_moderation_rules = AsyncMock(return_value=regras)
        self.satan.http.create_auto_moderation_rule = AsyncMock(return_value=self.regra())
        with patch("builtins.print") as log:
            self.assertTrue(await automod.criar_regras(self.guild))
        criadas = [c.kwargs["trigger_type"] for c in self.satan.http.create_auto_moderation_rule.await_args_list]
        self.assertEqual(criadas, [3, 4, 5])
        self.assertTrue(any("limite de 6" in str(c) for c in log.call_args_list))

    async def test_automod_reconhece_regex_manual_e_perfil_nao_substitui_regra_de_mensagem(self):
        self.montar()
        filtros = {"regex": {"keyword_filter": [], "regex_patterns": ["(?i)abc"]},
                   "outra": {"keyword_filter": ["qualquer"], "regex_patterns": []}}
        regras = [self.regra(70, "regex manual", filtro={"regex_patterns": ["(?i)abc"]}),
                  self.regra(71, "regra de perfil", 6, {"keyword_filter": ["qualquer"]}, event_type=2)]
        self.satan.http.get_auto_moderation_rules = AsyncMock(return_value=regras)
        self.satan.http.create_auto_moderation_rule = AsyncMock(return_value=self.regra())
        with patch.object(automod, "listas", return_value=filtros):
            await automod.criar_regras(self.guild)
        nomes = [c.kwargs["name"] for c in self.satan.http.create_auto_moderation_rule.await_args_list]
        self.assertEqual(nomes, ["outra", "spam", "conteúdo sexual e ofensas de ódio", "menções em massa"])

    async def test_automod_regex_isolada_nao_substitui_lista_de_palavras(self):
        self.montar()
        filtros = {"lista": {"keyword_filter": ["uma", "duas"], "regex_patterns": ["(?i)abc"]}}
        self.satan.http.get_auto_moderation_rules = AsyncMock(return_value=[
            self.regra(70, "regex manual", filtro={"regex_patterns": ["(?i)abc"]}),
        ])
        self.satan.http.create_auto_moderation_rule = AsyncMock(return_value=self.regra())
        with patch.object(automod, "listas", return_value=filtros):
            await automod.criar_regras(self.guild)
        nomes = [c.kwargs["name"] for c in self.satan.http.create_auto_moderation_rule.await_args_list]
        self.assertIn("lista", nomes)

    async def test_automod_avisa_sobre_regras_desligadas_isentas_ou_sem_bloqueio(self):
        self.montar()
        regras = [self.regra(70, "privado", 3, enabled=False, exempt_roles=[str(GUILD)],
                             actions=[{"type": 2, "metadata": {"channel_id": "123"}}])]
        self.satan.http.get_auto_moderation_rules = AsyncMock(return_value=regras)
        with patch.object(automod, "listas", return_value={}), patch("builtins.print") as log:
            self.satan.http.create_auto_moderation_rule = AsyncMock(return_value=self.regra())
            await automod.criar_regras(self.guild)
        avisos = "\n".join(str(c) for c in log.call_args_list)
        self.assertIn("desligadas", avisos)
        self.assertIn("isentam @everyone", avisos)
        self.assertIn("sem ação de bloquear", avisos)
        self.assertNotIn("privado", avisos)

    async def test_automod_tenta_de_novo_apos_falha_sem_repetir_sucesso(self):
        self.montar()
        self.guild.default_role._permissions |= discord.Permissions(manage_guild=True).value
        erro = discord.HTTPException(SimpleNamespace(status=500, reason="x"), "x")
        self.satan.http.get_auto_moderation_rules = AsyncMock(return_value=[])
        self.satan.http.create_auto_moderation_rule = AsyncMock(side_effect=[erro] + [self.regra()] * 8)
        with patch.object(automod, "listas", return_value={"lista": {"keyword_filter": ["teste"], "regex_patterns": []}}):
            await self.satan.arrumar_automod()
            self.assertFalse(self.satan.automod_feito)
            self.assertIsNotNone(self.satan.proxima_tentativa_automod)
            await self.satan.arrumar_automod()
            self.assertEqual(self.satan.http.get_auto_moderation_rules.await_count, 1)
            self.satan.proxima_tentativa_automod = discord.utils.utcnow() - datetime.timedelta(seconds=1)
            await self.satan.arrumar_automod()
            self.assertTrue(self.satan.automod_feito)
            await self.satan.arrumar_automod()
            self.assertEqual(self.satan.http.get_auto_moderation_rules.await_count, 2)
        self.assertEqual(self.satan.http.create_auto_moderation_rule.await_count, 8)

    async def test_automod_tenta_de_novo_quando_a_busca_falha(self):
        self.montar()
        self.guild.default_role._permissions |= discord.Permissions(manage_guild=True).value
        erro = discord.HTTPException(SimpleNamespace(status=500, reason="x"), "x")
        with patch.object(bot, "criar_regras", AsyncMock(side_effect=[erro, None])) as criar:
            await self.satan.arrumar_automod()
            await self.satan.arrumar_automod()
            self.assertEqual(criar.await_count, 1)
            self.satan.proxima_tentativa_automod = discord.utils.utcnow() - datetime.timedelta(seconds=1)
            await self.satan.arrumar_automod()
            await self.satan.arrumar_automod()
            self.assertEqual(criar.await_count, 2)
            self.assertTrue(self.satan.automod_feito)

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
        m.reference = None
        return m

    def anexo_fig(self, nome, tipo, dados):
        return SimpleNamespace(filename=nome, content_type=tipo, read=AsyncMock(return_value=dados))

    def permitir_expressoes(self):
        # sem isto o .fig nem tenta: o bot precisa poder criar figurinhas do servidor
        self.guild.default_role._permissions |= discord.Permissions(create_expressions=True).value

    def mockar_criacao_figurinha(self, side_effect=None):
        # Guild do discord.py não deixa trocar create_sticker na instância: mocka a HTTP, como o resto da suíte
        dados = {"id": "999", "name": bot.NOME_FIGURINHA, "description": "",
                 "tags": bot.TAG_FIGURINHA, "type": 2, "format_type": 1,
                 "available": True, "guild_id": str(GUILD)}
        self.satan.http.create_guild_sticker = AsyncMock(return_value=dados, side_effect=side_effect)
        return self.satan.http.create_guild_sticker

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

    async def test_admin_e_dono_ficam_isentos_das_regras(self):
        self.montar()
        # administrador: nem link nem flood dele é apagado pelas regras do bot
        admin = self.msg("https://a.com")
        admin.author.guild_permissions = discord.Permissions(administrator=True)
        await self.satan.on_message(admin)
        admin.delete.assert_not_awaited()
        for _ in range(6):
            repetida = self.msg("lixo " * 40)
            repetida.author.guild_permissions = discord.Permissions(administrator=True)
            await self.satan.on_message(repetida)
            repetida.delete.assert_not_awaited()
        # dono do servidor: isento mesmo sem o cargo de administrador no papel
        dono = self.msg("https://b.com")
        dono.author.id = self.guild.owner_id
        dono.author.guild_permissions = discord.Permissions.none()
        await self.satan.on_message(dono)
        dono.delete.assert_not_awaited()
        # membro normal, na mesma mensagem: continua apagando
        normal = self.msg("https://c.com")
        await self.satan.on_message(normal)
        normal.delete.assert_awaited_once()

    async def test_fig_de_membro_normal_eh_ignorado_em_silencio(self):
        self.montar()
        m = self.msg(".fig")
        m.author.guild_permissions = discord.Permissions.none()
        m.attachments = [self.anexo_fig("foto.png", "image/png", b"x")]
        m.channel.send = AsyncMock()
        m.add_reaction = AsyncMock()
        self.satan.tratar_fig = AsyncMock()
        await self.satan.on_message(m)
        # sem resposta, sem reação, sem ação: o bot nem olha pros anexos de quem não pode usar o .fig
        self.satan.tratar_fig.assert_not_awaited()
        m.channel.send.assert_not_awaited()
        m.add_reaction.assert_not_awaited()
        m.delete.assert_not_awaited()

    def gif_fig(self):
        buf = io.BytesIO()
        quadro1, quadro2 = Image.new("RGB", (120, 80), "red"), Image.new("RGB", (120, 80), "blue")
        quadro1.save(buf, format="GIF", save_all=True, append_images=[quadro2], duration=100, loop=0)
        return buf.getvalue()

    async def test_fig_de_administrador_cria_figurinha_do_servidor(self):
        self.montar()
        criar = self.mockar_criacao_figurinha()
        m = self.msg(".fig")
        m.author.guild_permissions = discord.Permissions(administrator=True)
        m.attachments = [self.anexo_fig("animacao.gif", "image/gif", self.gif_fig())]
        m.channel.send = AsyncMock()
        m.add_reaction = AsyncMock()
        m.remove_reaction = AsyncMock()
        await self.satan.on_message(m)
        # vira figurinha de servidor de verdade, com o nome do convite — nada de reenviar o arquivo
        criar.assert_awaited_once()
        guild_id, payload, arquivo, motivo = criar.await_args.args
        self.assertEqual(guild_id, GUILD)
        self.assertEqual(payload, {"name": bot.NOME_FIGURINHA, "description": bot.NOME_FIGURINHA,
                                   "tags": bot.TAG_FIGURINHA})
        self.assertEqual(motivo, "figurinha (.fig)")
        self.assertEqual(arquivo.filename, "discord.gg_inferninho.png")
        m.channel.send.assert_not_awaited()
        self.assertEqual([c.args[0] for c in m.add_reaction.await_args_list], ["⏳", "✅"])
        m.remove_reaction.assert_awaited_once()
        self.assertEqual(m.remove_reaction.await_args.args[0], "⏳")

    async def test_fig_do_dono_cria_figurinha_de_video_e_pula_o_que_nao_eh_midia(self):
        self.montar()
        criar = self.mockar_criacao_figurinha()
        import imageio_ffmpeg
        with tempfile.TemporaryDirectory() as pasta:
            clip = Path(pasta) / "clip.mp4"
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-f", "lavfi", "-i",
                            "color=c=red:size=320x240:rate=10:duration=0.5",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)],
                           check=True, capture_output=True)
            dados_video = clip.read_bytes()
        m = self.msg(".FIG")
        m.author.id = self.guild.owner_id
        m.author.guild_permissions = discord.Permissions.none()
        m.attachments = [
            self.anexo_fig("notas.txt", "text/plain", b"oi"),
            self.anexo_fig("clip.mp4", "video/mp4", dados_video),
        ]
        m.channel.send = AsyncMock()
        m.add_reaction = AsyncMock()
        m.remove_reaction = AsyncMock()
        await self.satan.on_message(m)
        criar.assert_awaited_once()
        _, payload, arquivo, _ = criar.await_args.args
        self.assertEqual(payload["name"], bot.NOME_FIGURINHA)
        self.assertEqual(arquivo.filename, "discord.gg_inferninho.png")
        self.assertEqual([c.args[0] for c in m.add_reaction.await_args_list], ["⏳", "✅"])

    async def test_fig_sem_midia_so_reage_erro(self):
        self.montar()
        criar = self.mockar_criacao_figurinha()
        m = self.msg(".fig")
        m.author.guild_permissions = discord.Permissions(administrator=True)
        m.attachments = []
        m.channel.send = AsyncMock()
        m.add_reaction = AsyncMock()
        await self.satan.on_message(m)
        criar.assert_not_awaited()
        m.channel.send.assert_not_awaited()
        m.add_reaction.assert_awaited_once_with("❌")

    async def test_fig_com_discord_recusando_cai_pra_arquivo(self):
        self.montar()
        erro = discord.HTTPException(SimpleNamespace(status=400, reason="x"), "slots cheios")
        self.mockar_criacao_figurinha(side_effect=erro)
        m = self.msg(".fig")
        m.author.guild_permissions = discord.Permissions(administrator=True)
        m.attachments = [self.anexo_fig("animacao.gif", "image/gif", self.gif_fig())]
        m.channel.send = AsyncMock()
        m.add_reaction = AsyncMock()
        m.remove_reaction = AsyncMock()
        await self.satan.on_message(m)
        # plano B do lindobut: sem conseguir criar no servidor, manda o arquivo convertido
        m.channel.send.assert_awaited_once()
        self.assertEqual(m.channel.send.await_args.kwargs["file"].filename, "discord.gg_inferninho.png")
        self.assertEqual([c.args[0] for c in m.add_reaction.await_args_list], ["⏳", "⚠️"])

    def test_eh_comando_fig(self):
        self.assertEqual(fig.texto_do_comando(".fig"), "")
        self.assertEqual(fig.texto_do_comando(".fig texto"), "texto")
        for texto in (".fig", ".fig qualquer texto", ".Fig", ".FIG texto"):
            self.assertTrue(fig.eh_comando_fig(texto), texto)
        for texto in (".figurinha", "fig", ".fi", "oi .fig", "", None):
            self.assertFalse(fig.eh_comando_fig(texto), texto)

    def test_eh_midia_suportada(self):
        for nome in ("a.gif", "a.MP4", "a.webm", "a.mov", "a.webp", "a.png"):
            self.assertTrue(fig.eh_midia_suportada(nome), nome)
        self.assertTrue(fig.eh_midia_suportada("sem-extensao", "video/mp4"))
        self.assertTrue(fig.eh_midia_suportada("sem-extensao", "image/gif"))
        for nome, tipo in (("a.txt", "text/plain"), ("a.svg", "image/svg+xml"), (None, None)):
            self.assertFalse(fig.eh_midia_suportada(nome, tipo), (nome, tipo))

    def test_nome_arquivo_fallback(self):
        nome = fig.nome_arquivo_fallback("servidor/abc:def", ".PNG")
        self.assertNotIn("/", nome)
        self.assertNotIn(":", nome)
        self.assertTrue(nome.endswith(".png"))

    def _converter(self, nome, dados, **kwargs):
        pasta = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(pasta, ignore_errors=True))
        origem = Path(pasta) / nome
        origem.write_bytes(dados)
        return fig.converter(origem, Path(pasta) / "saida", **kwargs)

    def test_converter_gif_512_animado(self):
        buf = io.BytesIO()
        vermelho, azul = Image.new("RGB", (120, 80), "red"), Image.new("RGB", (120, 80), "blue")
        vermelho.save(buf, format="GIF", save_all=True,
                      append_images=[azul, vermelho, azul, vermelho, azul], duration=100, loop=0)
        saida = self._converter("a.gif", buf.getvalue())
        devolvida = Image.open(saida)
        self.assertEqual(devolvida.size, (512, 512))
        self.assertTrue(devolvida.is_animated)
        self.assertGreaterEqual(devolvida.n_frames, 3)
        total = sum(q.info.get("duration", 0) for q in ImageSequence.Iterator(devolvida))
        self.assertLessEqual(total, 1000)

    def test_converter_respeita_max_segundos(self):
        buf = io.BytesIO()
        quadro1, quadro2 = Image.new("RGB", (120, 80), "red"), Image.new("RGB", (120, 80), "blue")
        quadro1.save(buf, format="GIF", save_all=True, append_images=[quadro2] * 19, duration=100, loop=0)
        saida = self._converter("longo.gif", buf.getvalue(), max_segundos=1)
        devolvida = Image.open(saida)
        total = sum(q.info.get("duration", 0) for q in ImageSequence.Iterator(devolvida))
        self.assertLessEqual(total, 1500)

    def test_converter_png_estatico_512_quadrado(self):
        buf = io.BytesIO()
        Image.new("RGB", (200, 100), "red").save(buf, format="PNG")
        saida = self._converter("a.png", buf.getvalue())
        devolvida = Image.open(saida).convert("RGBA")
        devolvida.load()
        self.assertEqual(devolvida.size, (512, 512))
        # quadrado preenchido: miolo e cantos são a imagem (nada transparente)
        for x, y in ((256, 256), (0, 0)):
            vermelho = devolvida.getpixel((x, y))
            self.assertGreater(vermelho[0], 200)
            self.assertLess(vermelho[1], 60)
            self.assertLess(vermelho[2], 60)

    def test_converter_preserva_as_bordas_sem_cortar(self):
        # texto/borda nas pontas não pode sumir: a mídia é redimensionada pro quadrado, sem corte
        img = Image.new("RGB", (200, 100), "red")
        for x in range(20):
            for y in range(100):
                img.putpixel((x, y), (0, 0, 255))
                img.putpixel((199 - x, y), (0, 255, 0))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        saida = self._converter("bordas.png", buf.getvalue())
        devolvida = Image.open(saida).convert("RGBA")
        devolvida.load()
        self.assertEqual(devolvida.size, (512, 512))
        esquerda = devolvida.getpixel((2, 256))
        direita = devolvida.getpixel((509, 256))
        self.assertGreater(esquerda[2], 200)
        self.assertLess(esquerda[0], 60)
        self.assertGreater(direita[1], 200)
        self.assertLess(direita[0], 60)

    def test_converter_corrompido_levanta_figerro(self):
        with self.assertRaises(fig.FigErro):
            self._converter("lixo.mp4", b"isso nao e midia")

    def test_converter_mp4_512_animado(self):
        import imageio_ffmpeg
        with tempfile.TemporaryDirectory() as pasta:
            clip = Path(pasta) / "clip.mp4"
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-f", "lavfi", "-i",
                            "testsrc=size=160x120:rate=10:duration=0.5",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)],
                           check=True, capture_output=True)
            saida = self._converter("clip.mp4", clip.read_bytes())
        devolvida = Image.open(saida)
        self.assertEqual(devolvida.size, (512, 512))
        self.assertTrue(devolvida.is_animated)
        self.assertGreaterEqual(devolvida.n_frames, 3)

    async def test_mencoes_em_massa_em_mensagens_edicoes_e_encaminhamentos(self):
        self.montar()
        mencoes = " ".join(f"<@{100000000000000000 + i}>" for i in range(6))
        for m in (self.msg(mencoes), self.msg("", encaminhada=[mencoes])):
            await self.satan.on_message(m)
            m.delete.assert_awaited_once()
        editada = self.msg(mencoes)
        await self.satan.on_raw_message_edit(SimpleNamespace(message=editada))
        editada.delete.assert_awaited_once()

    def preparar_repeticoes_exatas(self):
        self.montar()
        self.relogio = 1000.0
        self.satan.repeticoes_exatas.clock = lambda: self.relogio
        self.satan.antiflood.avaliar = Mock(return_value="")
        autor = Mock(spec=discord.Member, id=50, bot=False)
        autor.guild_permissions = discord.Permissions.none()
        mensagens = []
        for _ in range(5):
            msg = self.msg("mesmo texto", guild=self.guild)
            msg.author = autor
            mensagens.append(msg)
        return mensagens, autor

    async def test_cinco_repeticoes_exatas_aplicam_mute_e_apagam_todas(self):
        mensagens, autor = self.preparar_repeticoes_exatas()
        for i, msg in enumerate(mensagens):
            self.relogio += 5
            resultado = await self.satan.filtrar(msg, nova=True)
            if i < 4:
                self.assertFalse(resultado)
                msg.delete.assert_not_awaited()
        self.assertTrue(resultado)
        autor.timeout.assert_awaited_once_with(
            bot.MUTE_REPETICAO_EXATA, reason=bot.MOTIVO_REPETICAO_EXATA,
        )
        for msg in mensagens:
            msg.delete.assert_awaited_once()

    async def test_repeticao_exata_nao_confunde_maiusculas_ou_espacos(self):
        mensagens, autor = self.preparar_repeticoes_exatas()
        for i, (msg, texto) in enumerate(zip(mensagens, ("Texto", "texto", "Texto ", "Texto!", "Texto"))):
            msg.content = texto
            self.relogio += 1
            await self.satan.filtrar(msg, nova=True)
        autor.timeout.assert_not_awaited()
        for msg in mensagens:
            msg.delete.assert_not_awaited()

    async def test_falha_no_mute_nao_impede_a_limpeza_do_flood(self):
        mensagens, autor = self.preparar_repeticoes_exatas()
        autor.timeout.side_effect = discord.Forbidden(SimpleNamespace(status=403, reason="x"), "x")
        for msg in mensagens:
            self.relogio += 1
            await self.satan.filtrar(msg, nova=True)
        for msg in mensagens:
            msg.delete.assert_awaited_once()

    def test_permissao_de_moderate_members_esta_solicitada(self):
        self.assertTrue(bot.PERMISSOES.moderate_members)
        self.assertTrue(bot.PERMISSOES.create_expressions)  # .fig precisa criar figurinhas

    async def test_flood_so_apaga(self):
        self.montar()
        msgs = [self.msg(t) for t in ("bom dia", "gente", "alguém viu", "aquele filme", "ontem", "na tv")]
        for m in msgs:
            await self.satan.on_message(m)
        self.assertEqual([m.delete.await_count for m in msgs], [0, 0, 0, 0, 1, 1])
        msgs[-1].author.timeout.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
