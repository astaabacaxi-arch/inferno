"""Bot Satan: painel do #inferno, confessionário recriado sozinho, filtro de mensagens e AutoMod."""
import asyncio
import datetime
import os
import sys

import discord
from discord.ext import tasks

from antiflood import AntiFlood
from automod import criar_regras
from filtro import violacoes

SERVIDOR = "inferno"  # o bot só age no servidor com esse nome
PAINEL = "inferno"
CONFESSIONARIO = "confessionário"
# recria no que vier primeiro
RECRIAR_A_CADA = datetime.timedelta(minutes=60)
RECRIAR_COM_MENSAGENS = 100
AVISO = datetime.timedelta(seconds=20)  # quanto antes o bot avisa no canal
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
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(
        discord.ui.Container(
            discord.ui.TextDisplay(TITULO_PAINEL),
            discord.ui.Separator(spacing=discord.SeparatorSpacing.large),
            discord.ui.TextDisplay(TEXTO_PAINEL),
            discord.ui.Separator(spacing=discord.SeparatorSpacing.large),
            discord.ui.TextDisplay(FINAL_PAINEL),
            accent_colour=CARMIM,
        )
    )
    return view


def aviso():
    view = discord.ui.LayoutView(timeout=None)
    texto = f"O confessionário será recriado em {AVISO.seconds} segundos."
    view.add_item(discord.ui.Container(discord.ui.TextDisplay(texto), accent_colour=CARMIM))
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
        self.avisado_em = None  # confessionário que já recebeu o aviso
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
        velho = discord.utils.utcnow() - atual.created_at >= RECRIAR_A_CADA - AVISO
        if velho or self.total >= RECRIAR_COM_MENSAGENS:
            await self.avisar(atual)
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

    async def avisar(self, canal):
        """Avisa e espera. Se não der para avisar, a troca acontece do mesmo jeito."""
        if self.avisado_em == canal.id:  # a troca falhou depois do aviso e está sendo refeita
            return
        self.avisado_em = canal.id
        try:
            await canal.send(view=aviso())
        except discord.HTTPException as erro:
            print(f"::warning::não consegui avisar no #{canal.name}: {erro}")
            return
        await asyncio.sleep(AVISO.total_seconds())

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
