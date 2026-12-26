"""Bot Satan: painel do #inferno, confessionário recriado sozinho na hora, calls numeradas, filtro de mensagens e AutoMod."""
import asyncio
import datetime
import os
import sys

import discord
from discord.ext import tasks

from antiflood import AntiFlood
from automod import criar_regras
from filtro import violacoes
from fonte import CALLS, CATEGORIA_CALLS, NOMES_ANTIGOS_CALLS, POSICOES_DAS_CALLS, numeros

SERVIDOR = "inferno"  # o bot só age no servidor com esse nome
PAINEL = "inferno"
CONFESSIONARIO = "confessionário"
# recria na hora, no que vier primeiro; sem aviso de 𝟤𝟢 segundos e sem esperar nada
RECRIAR_A_CADA = datetime.timedelta(minutes=60)
RECRIAR_COM_MENSAGENS = 100
TENTAR_AUTOMOD_A_CADA = datetime.timedelta(minutes=5)
CARMIM = 0x821116

TITULO_PAINEL = "## Seja bem-vindo ao inferno."
TEXTO_PAINEL = """\
No inferno você pode falar sobre absolutamente qualquer coisa, expressar suas opiniões livremente e conversar sobre qualquer assunto.

Não tenha medo de ser banido ou silenciado. Não existem cargos, hierarquias ou privilégios. Todos são iguais."""
FINAL_PAINEL = """\
O que acontece quando pessoas com pensamentos, opiniões e personalidades completamente diferentes são reunidas em um mesmo lugar sem regras?

É isso que vamos descobrir."""

PERMISSOES = discord.Permissions(
    view_channel=True,
    manage_channels=True,
    manage_guild=True,  # AutoMod e canal de mensagens do sistema
    send_messages=True,
    manage_messages=True,
    read_message_history=True,
    # só dá pra negar no #inferno o que o próprio bot tem
    add_reactions=True,
    create_public_threads=True,
    create_private_threads=True,
    send_messages_in_threads=True,
)
SO_LEITURA = dict(
    send_messages=False,
    add_reactions=False,
    create_public_threads=False,
    create_private_threads=False,
    send_messages_in_threads=False,
)


def painel():
    # numeros() troca qualquer dígito pelo 𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫; as letras quem desenha é o app de cada um
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(
        discord.ui.Container(
            discord.ui.TextDisplay(numeros(TITULO_PAINEL)),
            discord.ui.Separator(spacing=discord.SeparatorSpacing.large),
            discord.ui.TextDisplay(numeros(TEXTO_PAINEL)),
            discord.ui.Separator(spacing=discord.SeparatorSpacing.large),
            discord.ui.TextDisplay(numeros(FINAL_PAINEL)),
            accent_colour=CARMIM,
        )
    )
    return view


def por_nome(guild, nome):
    """Canais de texto com esse nome, do mais antigo para o mais novo."""
    return sorted((c for c in guild.text_channels if c.name == nome), key=lambda c: c.id)


class Satan(discord.Client):
    def __init__(self):
        intents = discord.Intents(guilds=True, guild_messages=True, message_content=True)
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.antiflood = AntiFlood()
        self.painel_em = None  # canal onde o painel já foi publicado nesta execução
        self.contado_em = None  # confessionário a que o total se refere
        self.total = 0
        self.canal_sistema_configurado = None  # evita repetir enquanto o Discord atualiza o cache
        self.automod_feito = False
        self.proxima_tentativa_automod = None
        self.trava = asyncio.Lock()  # o relógio e a 100ª mensagem não podem recriar juntos
        self.trava_automod = asyncio.Lock()

    def servidor(self):
        alvos = [g for g in self.guilds if SERVIDOR in g.name.casefold()]
        return alvos[0] if len(alvos) == 1 and not alvos[0].unavailable else None

    async def on_ready(self):
        print(f"conectado como {self.user}")
        guild = self.servidor()
        if guild is None:
            print(f'::error::esperava exatamente 1 servidor "{SERVIDOR}"; o bot está em {len(self.guilds)}')
        else:
            faltam = [nome for nome, ok in PERMISSOES if ok and not getattr(guild.me.guild_permissions, nome)]
            if faltam:
                convite = discord.utils.oauth_url(self.user.id, permissions=PERMISSOES, scopes=("bot",))
                print(f"::error::faltam permissões: {', '.join(faltam)}. Reconvide o bot: {convite}")
        # na hora, sem esperar o primeiro tick do loop: painel, confessionário e calls já saem certos
        await self.arrumar_canais()
        if not self.manter_canais.is_running():
            self.manter_canais.start()

    # ---------- canais ----------

    @tasks.loop(seconds=10)
    async def manter_canais(self):
        await self.arrumar_canais()
        await self.arrumar_automod()

    async def arrumar_automod(self):
        """Uma vez por execução, com nova tentativa se a API do Discord falhar."""
        guild = self.servidor()
        if self.automod_feito or guild is None or not guild.me.guild_permissions.manage_guild:
            return
        async with self.trava_automod:
            if (self.automod_feito or (self.proxima_tentativa_automod is not None
                    and discord.utils.utcnow() < self.proxima_tentativa_automod)):
                return
            try:
                self.automod_feito = (await criar_regras(guild)) is not False
            except discord.HTTPException as erro:
                print(f"::warning::automod: {erro}")
            if not self.automod_feito:
                self.proxima_tentativa_automod = discord.utils.utcnow() + TENTAR_AUTOMOD_A_CADA

    async def arrumar_canais(self):
        async with self.trava:
            guild = self.servidor()
            if guild is None:
                return
            try:
                inferno = await self.garantir_inferno(guild)
                await self.garantir_confessionario(guild, inferno)
                await self.garantir_calls(guild)
            except (discord.HTTPException, ValueError) as erro:
                print(f"::warning::não consegui arrumar os canais: {erro}")

    async def garantir_inferno(self, guild):
        existentes = por_nome(guild, PAINEL)
        if existentes:
            canal = existentes[0]
        else:
            confs = por_nome(guild, CONFESSIONARIO)
            canal = await guild.create_text_channel(
                PAINEL,
                category=confs[0].category if confs else None,
                overwrites={
                    guild.default_role: discord.PermissionOverwrite(**SO_LEITURA),
                    guild.me: discord.PermissionOverwrite(send_messages=True),
                },
            )
        if self.painel_em != canal.id:
            await self.publicar_painel(canal)
            self.painel_em = canal.id
        return canal

    async def publicar_painel(self, canal):
        if canal.permissions_for(canal.guild.default_role).send_messages:
            print(f"::warning::#{canal.name} já existia e está aberto: tire Enviar Mensagens do @everyone")
        async for msg in canal.history(limit=20):
            if msg.author == self.user:
                await msg.edit(view=painel())
                return
        await canal.send(view=painel())

    async def garantir_canal_sistema(self, guild, canal):
        """Define o confessionário como destino das mensagens do Discord, sem mudar as opções."""
        if guild.system_channel == canal:
            self.canal_sistema_configurado = None  # o evento do Discord já confirmou a mudança
            return
        if self.canal_sistema_configurado == canal.id or not guild.me.guild_permissions.manage_guild:
            return
        try:
            await guild.edit(system_channel=canal)
        except discord.HTTPException as erro:
            print(f"::warning::não consegui definir o confessionário como canal de mensagens do sistema: {erro}")
            return
        self.canal_sistema_configurado = canal.id

    async def garantir_confessionario(self, guild, inferno):
        confs = por_nome(guild, CONFESSIONARIO)
        if not confs:
            novo = await guild.create_text_channel(CONFESSIONARIO, category=inferno.category)
            await self.garantir_canal_sistema(guild, novo)
            await novo.move(after=inferno, category=inferno.category)
            return

        # o mais novo é o que vale; sobra só existe se uma troca anterior parou no meio
        *sobras, atual = confs
        if sobras:
            await self.garantir_canal_sistema(guild, atual)
            for canal in sobras:
                await canal.delete()

        # idade e total vêm do próprio canal, então reiniciar o bot não zera a contagem
        if self.contado_em != atual.id:
            self.total = len([m async for m in atual.history(limit=RECRIAR_COM_MENSAGENS)])
            self.contado_em = atual.id
        velho = discord.utils.utcnow() - atual.created_at >= RECRIAR_A_CADA
        if velho or self.total >= RECRIAR_COM_MENSAGENS:
            novo = await atual.clone()  # mantém tópico, categoria e permissões
            self.contado_em, self.total = novo.id, 0
            await self.garantir_canal_sistema(guild, novo)  # antes de apagar o canal antigo
            await novo.move(after=inferno, category=inferno.category)
            await atual.delete()
            print("confessionário recriado")
            return

        await self.garantir_canal_sistema(guild, atual)
        vizinhos = [c for c in guild.text_channels if c.category_id == inferno.category_id]
        if vizinhos[0] != inferno:
            await inferno.move(beginning=True)
        elif vizinhos[1:2] != [atual]:
            await atual.move(after=inferno, category=inferno.category)

    # ---------- calls ----------

    @staticmethod
    def _call_livre(guild, nome, usadas):
        """Primeira call sem dono com esse nome (o nome novo ou o antigo da posição)."""
        if not nome:
            return None
        return next(
            (c for c in guild.voice_channels if c.id not in usadas and c.name.casefold() == nome.casefold()),
            None,
        )

    async def garantir_calls(self, guild):
        """𝟢𝟢𝟣 aberta pra todo mundo, 𝟢𝟢𝟤 com 𝟤 pessoas, … até a 𝟢𝟣𝟢 com 𝟣𝟢, nessa ordem.

        Reaproveita a call antiga de cada posição (renomeia e acerta o limite) em vez de
        criar outra; o que sobrar com nome de call é duplicada de uma posição já ocupada.
        """
        categorias = [c for c in guild.categories if c.name.casefold() == CATEGORIA_CALLS.casefold()]
        categoria = (sorted(categorias, key=lambda c: (c.position, c.id))[0] if categorias
                     else await guild.create_category(CATEGORIA_CALLS))

        usadas, atuais = set(), []
        for i, (nome, limite) in enumerate(CALLS):
            canal = self._call_livre(guild, nome, usadas) or self._call_livre(guild, NOMES_ANTIGOS_CALLS[i], usadas)
            if canal is None:
                canal = await guild.create_voice_channel(nome, category=categoria, user_limit=limite)
            elif canal.name != nome or canal.user_limit != limite:
                await canal.edit(name=nome, user_limit=limite)
            usadas.add(canal.id)
            atuais.append(canal)

        for canal in list(guild.voice_channels):
            if canal.id not in usadas and canal.name.casefold() in POSICOES_DAS_CALLS:
                await canal.delete()

        # categoria errada acerta uma call por vez: no pedido em bloco o Discord só aceita
        # uma mudança de parent_id (40009), então o bloco abaixo só carrega posições
        for canal in atuais:
            if canal.category_id != categoria.id:
                await canal.edit(category=categoria)

        # ordem num pedido só: mover uma a uma leria o cache ainda não atualizado
        # da jogada anterior e desfaria a ordem; as outras calls da categoria vão pro fim
        extras = [c for c in categoria.voice_channels if c.id not in usadas]
        ordem = [*atuais, *extras]
        if [c.id for c in categoria.voice_channels] != [c.id for c in ordem] or \
                any(c.category_id != categoria.id for c in atuais):
            payload = [{"id": c.id, "position": i} for i, c in enumerate(ordem)]
            await self.http.bulk_channel_update(guild.id, payload)

    # ---------- mensagens ----------

    async def on_message(self, msg):
        apagada = await self.filtrar(msg, nova=True)
        if msg.channel.id == self.contado_em and not apagada:
            self.total += 1
            if self.total == RECRIAR_COM_MENSAGENS:  # se falhar, o relógio tenta de novo
                await self.arrumar_canais()

    async def on_raw_message_edit(self, evento):
        await self.filtrar(evento.message, nova=False)

    async def filtrar(self, msg, *, nova):
        """Apaga a mensagem se ela fura alguma regra; devolve se furou."""
        if msg.author.bot or msg.guild is None or msg.guild != self.servidor() or msg.is_system():
            return False
        # mensagem encaminhada traz o texto no snapshot, não no content
        texto = "\n".join(filter(None, [msg.content, *(s.content for s in msg.message_snapshots)]))
        motivos = violacoes(texto)
        flood = ""
        if nova:  # editar não conta como mandar mensagem
            chave = f"sticker:{msg.stickers[0].id}" if msg.stickers else None
            flood = self.antiflood.avaliar(msg.channel.id, msg.author.id, texto, chave=chave)
        if not motivos and not flood:
            return False
        # o log do Actions é público: só o motivo, nunca autor ou conteúdo
        print("apagando mensagem:", ", ".join(filter(None, [*motivos, flood])))
        try:
            await msg.delete()
        except discord.NotFound:
            pass
        except discord.HTTPException as erro:
            print(f"::warning::não consegui apagar: {erro}")
        return True


if __name__ == "__main__":
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        sys.exit("::error::secret DISCORD_TOKEN não configurado")
    try:
        Satan().run(token)
    except discord.PrivilegedIntentsRequired:
        sys.exit("::error::ligue o Message Content Intent em discord.com/developers > Bot")
    except discord.LoginFailure:
        sys.exit("::error::token inválido: confira o secret DISCORD_TOKEN")
