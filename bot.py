"""Bot Satan: painel do #inferno, confessionário recriado sozinho na hora, calls numeradas, filtro de mensagens, AutoMod e o .fig.

Letras e números dos nomes sempre normais (fonte.py só reconhece nome
antigo estilizado pra achar o canal). O #inferno fica na primeira
categoria, no topo dela, só-leitura pros membros: eles leem o painel e
só o bot escreve nele.

O .fig é só do dono do servidor ou de quem tem Administrador: cada foto,
imagem, GIF ou vídeo mandado junto vira uma figurinha quadrada criada no
servidor, sempre com o nome do convite (fig.py). Qualquer outra
pessoa: o bot não responde nem faz nada."""

import asyncio
import datetime
import io
import os
import re
import shutil
import tempfile
from pathlib import Path
import sys

import discord
from discord.ext import tasks

from antiflood import AntiFlood, RepeticoesExatas
from automod import criar_regras
import fig
from filtro import violacoes
from fonte import (
    CALLS, CATEGORIA_CALLS, CONFESSIONARIO, INFERNO, NOMES_ANTIGOS_CALLS,
    POSICOES_DAS_CALLS, SERVIDOR, SUBMUNDO, chave,
)

PAINEL = INFERNO
# recria só pela idade (nada de contar mensagens); um minuto antes avisa no canal, em letras normais
RECRIAR_A_CADA = datetime.timedelta(minutes=60)
AVISAR_ANTES = datetime.timedelta(minutes=1)
AVISO_TEXTO = "O confessionário será recriado em 1 minuto."
TENTAR_AUTOMOD_A_CADA = datetime.timedelta(minutes=5)
MUTE_REPETICAO_EXATA = datetime.timedelta(days=7)
MOTIVO_REPETICAO_EXATA = "5 mensagens idênticas em 30 segundos"
CARMIM = 0x821116
# .fig: quem pode usar (dono/Administrador) e o nome da figurinha são deste servidor; o resto é o fig.py
NOME_FIGURINHA = "discord.gg/inferninho"
TAG_FIGURINHA = "⭐"
FIG_MAX_SEGUNDOS = 10
FIG_MAX_ENTRADA_BYTES = 50 * 1024 * 1024
FIG_MAX_STICKER_BYTES = 512 * 1024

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
    manage_guild=True,  # AutoMod, canal de mensagens do sistema e nome do servidor
    send_messages=True,
    manage_messages=True,
    moderate_members=True,  # timeout de 7 dias para flood de texto exato
    read_message_history=True,
    add_reactions=True,
    create_public_threads=True,
    create_private_threads=True,
    send_messages_in_threads=True,
    create_expressions=True,  # .fig cria figurinhas do servidor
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


def por_chave(guild, nome):
    """Canais de texto com esse nome lógico (em qualquer fonte), do mais antigo para o mais novo."""
    return sorted((c for c in guild.text_channels if chave(c.name) == chave(nome)), key=lambda c: c.id)


class Satan(discord.Client):
    def __init__(self):
        intents = discord.Intents(guilds=True, guild_messages=True, message_content=True)
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.antiflood = AntiFlood()
        self.repeticoes_exatas = RepeticoesExatas()
        self.painel_em = None  # canal onde o painel já foi publicado nesta execução
        self.avisado_em = None  # confessionário que já recebeu o aviso de 1 minuto
        self.canal_sistema_configurado = None  # evita repetir enquanto o Discord atualiza o cache
        self.automod_feito = False
        self.proxima_tentativa_automod = None
        self.trava = asyncio.Lock()  # on_ready e o loop não arrumam os canais ao mesmo tempo
        self.trava_automod = asyncio.Lock()

    def servidor(self):
        # chave() reconhece o nome do servidor em texto normal ou ainda estilizado
        alvos = [g for g in self.guilds if chave(SERVIDOR) in chave(g.name)]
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
        # na hora, sem esperar o primeiro tick do loop: confessionário e calls já saem certos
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
            # por último e sem derrubar o resto: renomear o servidor não pode travar confessionário/calls
            await self.garantir_nome_servidor(guild)

    async def _categoria(self, guild, nome):
        """Categoria de ``nome`` lógico sem mexer no que o dono trocou.

        Categoria que já existe fica com o nome que está — renomear/mover canal
        de categoria é decisão do dono. Só cria (em letras normais) quando não há
        nenhuma categoria com esse nome; quem chama isto decide se pode criar.
        """
        categorias = [c for c in guild.categories if chave(c.name) == chave(nome)]
        if categorias:
            return min(categorias, key=lambda c: (c.position, c.id))
        return await guild.create_category(nome)

    async def garantir_nome_servidor(self, guild):
        """Nome do servidor em letras normais; falha aqui não impede o resto (ver arrumar_canais)."""
        if guild.name == SERVIDOR or not guild.me.guild_permissions.manage_guild:
            return
        try:
            await guild.edit(name=SERVIDOR)
        except discord.HTTPException as erro:
            print(f"::warning::não consegui renomear o servidor: {erro}")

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

    @staticmethod
    def _overwrite(canal, alvo, **mudancas):
        existente = canal.overwrites.get(alvo)
        allow, deny = existente.pair() if existente else \
            (discord.Permissions.none(), discord.Permissions.none())
        perm = discord.PermissionOverwrite.from_pair(allow, deny)
        for nome, valor in mudancas.items():
            setattr(perm, nome, valor)
        return perm

    @staticmethod
    def _overwrite_errado(overwrite, **esperado):
        return overwrite is None or any(getattr(overwrite, nome, None) != valor
                                         for nome, valor in esperado.items())

    async def _garantir_somente_leitura(self, canal, mudancas):
        """Membro só lê o #inferno: sem enviar, reagir ou abrir/Responder em thread; o bot publica."""
        guild = canal.guild
        overwrites = dict(canal.overwrites)
        alterou = False
        if self._overwrite_errado(overwrites.get(guild.default_role), **SO_LEITURA):
            overwrites[guild.default_role] = self._overwrite(canal, guild.default_role, **SO_LEITURA)
            alterou = True
        if self._overwrite_errado(overwrites.get(guild.me), send_messages=True):
            overwrites[guild.me] = self._overwrite(canal, guild.me, send_messages=True)
            alterou = True
        if alterou:
            mudancas["overwrites"] = overwrites

    async def _primeira_categoria(self, guild):
        """A categoria que está primeiro no servidor; só cria submundo se não houver nenhuma."""
        if guild.categories:
            return min(guild.categories, key=lambda c: (c.position, c.id))
        return await self._categoria(guild, SUBMUNDO)

    async def garantir_inferno(self, guild):
        """#inferno em letras normais, na primeira categoria e no topo dela, só-leitura pros membros."""
        primeira = await self._primeira_categoria(guild)
        existentes = por_chave(guild, PAINEL)
        if existentes:
            canal = existentes[0]
            mudancas = {}
            if canal.name != PAINEL:
                mudancas["name"] = PAINEL
            await self._garantir_somente_leitura(canal, mudancas)
            if mudancas:
                await canal.edit(**mudancas)
        else:
            canal = await guild.create_text_channel(
                PAINEL,
                category=primeira,
                overwrites={
                    guild.default_role: discord.PermissionOverwrite(**SO_LEITURA),
                    guild.me: discord.PermissionOverwrite(send_messages=True),
                },
            )

        if canal.category_id != primeira.id:
            await canal.move(beginning=True, category=primeira)
        else:
            vizinhos = [c for c in guild.text_channels if c.category_id == primeira.id]
            if vizinhos and vizinhos[0].id != canal.id:
                await canal.move(beginning=True)

        if self.painel_em != canal.id:
            await self.publicar_painel(canal)
            self.painel_em = canal.id
        return canal

    async def publicar_painel(self, canal):
        async for msg in canal.history(limit=20):
            if msg.author == self.user:
                await msg.edit(view=painel())
                return
        await canal.send(view=painel())

    async def garantir_confessionario(self, guild, inferno):
        confs = por_chave(guild, CONFESSIONARIO)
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

        # nome sempre em letras normais: o clone da recriação herda o nome daqui.
        # categoria não: onde o dono deixou, fica (o clone também nasce lá)
        if atual.name != CONFESSIONARIO:
            await atual.edit(name=CONFESSIONARIO)

        # só a idade manda, e ela vem do canal: reiniciar o bot não adia a recriação.
        # um minuto antes, um aviso só por ciclo, já em letras normais
        idade = discord.utils.utcnow() - atual.created_at
        if idade >= RECRIAR_A_CADA:
            novo = await atual.clone()  # mantém nome (já normal), tópico, categoria e permissões
            self.avisado_em = None
            await self.garantir_canal_sistema(guild, novo)  # antes de apagar o canal antigo
            if novo.category_id == inferno.category_id:
                await novo.move(after=inferno)
            else:
                await novo.move(beginning=True)  # topo da categoria que ele já está (clone mantém a categoria)
            await atual.delete()
            print("confessionário recriado")
            return
        if idade >= RECRIAR_A_CADA - AVISAR_ANTES and self.avisado_em != atual.id:
            try:
                await atual.send(AVISO_TEXTO)
                self.avisado_em = atual.id
            except discord.HTTPException as erro:
                print(f"::warning::não consegui avisar no confessionário: {erro}")

        await self.garantir_canal_sistema(guild, atual)
        vizinhos = [c for c in guild.text_channels if c.category_id == atual.category_id]
        if atual.category_id == inferno.category_id:
            # #inferno primeiro, confessionário logo depois, na mesma categoria
            if [c.id for c in vizinhos[:2]] != [inferno.id, atual.id]:
                await atual.move(after=inferno)
        elif vizinhos and vizinhos[0].id != atual.id:
            await atual.move(beginning=True)

    # ---------- calls ----------

    @staticmethod
    def _call_livre(guild, nome, usadas):
        """Primeira call sem dono com esse nome (o nome novo ou o antigo da posição, em qualquer fonte)."""
        if not nome:
            return None
        return next(
            (c for c in guild.voice_channels if c.id not in usadas and chave(c.name) == chave(nome)),
            None,
        )

    async def garantir_calls(self, guild):
        """001 aberta pra todo mundo, 002 com 2 pessoas, … até a 010 com 10, nessa ordem.

        Reaproveita a call antiga de cada posição (renomeia e acerta o limite) em vez de
        criar outra; o que sobrar com nome de call é duplicada de uma posição já ocupada.
        """
        # categoria das calls é a que o dono deixou: vale a categoria da primeira
        # call que já existe (ela pode estar sem categoria); só cria se não existir call nenhuma
        existente = next(
            (c for nome, _ in CALLS if (c := self._call_livre(guild, nome, set())) is not None),
            None,
        ) or next(
            (c for antigo in NOMES_ANTIGOS_CALLS if antigo and (c := self._call_livre(guild, antigo, set()))),
            None,
        )
        if existente is not None:
            categoria = guild.get_channel(existente.category_id) if existente.category_id else None
        else:
            categoria = await self._categoria(guild, CATEGORIA_CALLS)

        usadas, atuais = set(), []
        for i, (nome, limite) in enumerate(CALLS):
            canal = self._call_livre(guild, nome, usadas) or self._call_livre(guild, NOMES_ANTIGOS_CALLS[i], usadas)
            if canal is None:
                # call sem escrita de texto: ninguém manda mensagem no chat de voz
                canal = await guild.create_voice_channel(
                    nome, category=categoria, user_limit=limite,
                    overwrites={guild.default_role: discord.PermissionOverwrite(send_messages=False)})
            else:
                mudancas = {}
                if canal.name != nome or canal.user_limit != limite:
                    mudancas.update(name=nome, user_limit=limite)
                if canal.permissions_for(guild.default_role).send_messages:
                    existente = canal.overwrites.get(guild.default_role)
                    allow, deny = existente.pair() if existente else \
                        (discord.Permissions.none(), discord.Permissions.none())
                    perm = discord.PermissionOverwrite.from_pair(
                        allow, deny | discord.Permissions(send_messages=True))
                    mudancas["overwrites"] = {**canal.overwrites, guild.default_role: perm}
                if mudancas:
                    await canal.edit(**mudancas)
            usadas.add(canal.id)
            atuais.append(canal)

        for canal in list(guild.voice_channels):
            if canal.id not in usadas and chave(canal.name) in POSICOES_DAS_CALLS:
                await canal.delete()

        # ordem na categoria atual das calls, num pedido só: mover uma a uma leria o
        # cache ainda não atualizado da jogada anterior e desfaria a ordem; as outras
        # calls dessa categoria vão pro fim. Call em outra categoria fica onde está.
        da_categoria = [c for c in atuais if c.category_id == (categoria.id if categoria else None)]
        extras = [c for c in guild.voice_channels
                  if c.category_id == (categoria.id if categoria else None) and c.id not in usadas]
        extras.sort(key=lambda c: (c.position, c.id))
        ordem = [*da_categoria, *extras]
        atual_ordem = [c.id for c in sorted(
            (c for c in guild.voice_channels if c.category_id == (categoria.id if categoria else None)),
            key=lambda c: (c.position, c.id))]
        if atual_ordem != [c.id for c in ordem]:
            payload = [{"id": c.id, "position": i} for i, c in enumerate(ordem)]
            await self.http.bulk_channel_update(guild.id, payload)

    # ---------- mensagens ----------

    async def on_message(self, msg):
        if fig.eh_comando_fig(msg.content or ""):
            # .fig de quem não é dono/administrador: bot não responde nem faz nada
            if self._fig_permitido(msg):
                await self.tratar_fig(msg)
            return
        await self.filtrar(msg, nova=True)

    async def on_raw_message_edit(self, evento):
        await self.filtrar(evento.message, nova=False)

    @staticmethod
    def _isento(msg):
        """Dono do servidor e quem tem o cargo Administrador ficam fora das regras do bot."""
        if msg.author.id == msg.guild.owner_id:
            return True
        permissoes = getattr(msg.author, "guild_permissions", None)
        return permissoes is not None and permissoes.administrator is True

    # ---------- figurinhas (.fig) ----------

    def _fig_permitido(self, msg):
        """Só o dono do servidor ou quem tem o cargo Administrador usa o .fig."""
        if msg.guild is None or msg.guild != self.servidor() or getattr(msg.author, "bot", False):
            return False
        return self._isento(msg)

    async def _anexos_do_fig(self, msg):
        """Mídias do .fig, na ordem do lindobut: anexos da mensagem, da respondida, das encaminhadas."""
        def suportados(lista):
            return [a for a in (lista or [])
                    if fig.eh_midia_suportada(getattr(a, "filename", ""), getattr(a, "content_type", None))]

        anexos = suportados(msg.attachments)
        if not anexos:
            ref = getattr(msg, "reference", None)
            respondida = getattr(ref, "resolved", None) if ref is not None else None
            if not isinstance(respondida, discord.Message):
                respondida = getattr(ref, "cached_message", None) if ref is not None else None
            if not isinstance(respondida, discord.Message) and ref is not None \
                    and isinstance(getattr(ref, "message_id", None), int):
                try:
                    respondida = await msg.channel.fetch_message(ref.message_id)
                except Exception:
                    respondida = None
            if isinstance(respondida, discord.Message):
                anexos = suportados(respondida.attachments)
        vistos = {getattr(a, "id", None) or getattr(a, "url", None) for a in anexos}
        for snap in list(getattr(msg, "message_snapshots", None) or []):
            for att in suportados(getattr(snap, "attachments", None)):
                chave = getattr(att, "id", None) or getattr(att, "url", None)
                if chave not in vistos:
                    vistos.add(chave)
                    anexos.append(att)
        return anexos

    @staticmethod
    async def _fig_reagir(msg, emoji):
        try:
            await msg.add_reaction(emoji)
        except Exception:
            pass

    async def _fig_trocar_reacao(self, msg, emoji):
        try:
            if self.user is not None:
                await msg.remove_reaction("⏳", self.user)
        except Exception:
            pass
        await self._fig_reagir(msg, emoji)

    async def tratar_fig(self, msg):
        """Cada mídia vira figurinha do servidor (plano B: arquivo no canal); reações ⏳/✅/⚠️/❌."""
        pasta = tempfile.mkdtemp(prefix="fig_")
        try:
            anexos = await self._anexos_do_fig(msg)
            if not anexos:
                await self._fig_reagir(msg, "❌")
                return
            await self._fig_reagir(msg, "⏳")
            criadas = fallback = problemas = 0
            for i, anexo in enumerate(anexos):
                tamanho = getattr(anexo, "size", 0) or 0
                if tamanho and tamanho > FIG_MAX_ENTRADA_BYTES:
                    problemas += 1
                    print(f"[fig] anexo grande demais ({tamanho} bytes)", flush=True)
                    continue
                sufixo = Path(getattr(anexo, "filename", "") or "").suffix.lower()
                if sufixo not in fig.EXTENSOES_SUPORTADAS:
                    sufixo = ".bin"
                entrada = Path(pasta) / f"entrada_{i}{sufixo}"
                try:
                    entrada.write_bytes(await anexo.read())
                except Exception as erro:
                    problemas += 1
                    print(f"[fig] erro ao baixar anexo ({type(erro).__name__}): {erro}", flush=True)
                    continue
                try:
                    # conversão é CPU (ffmpeg/Pillow): fora do event loop pro bot não travar
                    convertido = await asyncio.to_thread(
                        fig.converter, entrada, Path(pasta) / f"saida_{i}",
                        max_segundos=FIG_MAX_SEGUNDOS, max_bytes=FIG_MAX_STICKER_BYTES,
                    )
                except Exception as erro:
                    problemas += 1
                    print(f"[fig] erro ao converter ({type(erro).__name__}): {erro}", flush=True)
                    continue
                nome_arquivo = fig.nome_arquivo_fallback(NOME_FIGURINHA, convertido.suffix)
                feita = False
                try:
                    await msg.guild.create_sticker(
                        name=NOME_FIGURINHA,
                        description=NOME_FIGURINHA,
                        emoji=TAG_FIGURINHA,
                        file=discord.File(str(convertido), filename=nome_arquivo),
                        reason="figurinha (.fig)",
                    )
                    feita = True
                    criadas += 1
                except Exception as erro:
                    print(f"[fig] sticker não criado no servidor ({type(erro).__name__}: {erro}); "
                          "enviando arquivo no canal", flush=True)
                if not feita:
                    try:
                        await msg.channel.send(
                            file=discord.File(str(convertido), filename=nome_arquivo))
                        fallback += 1
                    except Exception as erro:
                        problemas += 1
                        print(f"[fig] erro ao enviar arquivo ({type(erro).__name__}): {erro}", flush=True)
            print(f"[fig] {criadas} figurinha(s), {fallback} arquivo(s), {problemas} problema(s)", flush=True)
            if criadas and not fallback and not problemas:
                await self._fig_trocar_reacao(msg, "✅")
            elif criadas or fallback:
                await self._fig_trocar_reacao(msg, "⚠️")
            else:
                await self._fig_trocar_reacao(msg, "❌")
        except Exception as erro:
            print(f"[fig] erro inesperado ({type(erro).__name__}): {erro}", flush=True)
        finally:
            shutil.rmtree(pasta, ignore_errors=True)

    async def _punir_repeticao_exata(self, msg, mensagens):
        """Aplica o mute de uma semana e apaga todo o flood registrado."""
        print("mute de 7 dias e limpeza de flood de texto exato")
        try:
            await msg.author.timeout(MUTE_REPETICAO_EXATA, reason=MOTIVO_REPETICAO_EXATA)
        except discord.HTTPException as erro:
            # A limpeza ainda acontece se o Discord recusar o timeout (ex.: permissão ausente).
            print(f"::warning::não consegui aplicar o mute de 7 dias: {erro}")
        for anterior in mensagens:
            try:
                await anterior.delete()
            except discord.NotFound:
                pass  # alguma mensagem já foi apagada por outra regra
            except discord.HTTPException as erro:
                print(f"::warning::não consegui apagar mensagem do flood: {erro}")

    async def filtrar(self, msg, *, nova):
        """Apaga a mensagem se ela fura alguma regra; devolve se furou."""
        if msg.author.bot or msg.guild is None or msg.guild != self.servidor() or msg.is_system():
            return False
        if self._isento(msg):  # regra do bot é pra membro normal; admin/dono falam livre
            return False
        if nova:
            flood_exato = self.repeticoes_exatas.registrar(
                msg.guild.id, msg.author.id, msg.content, msg,
            )
            if flood_exato is not None:
                await self._punir_repeticao_exata(msg, flood_exato)
                return True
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
