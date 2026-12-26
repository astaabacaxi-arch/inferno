#!/usr/bin/env python3
"""Exporta a estrutura/configuração do servidor Inferno, sem mensagens nem segredos."""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

API = os.getenv("DISCORD_API", "https://discord.com/api/v10")
CDN = "https://cdn.discordapp.com"
SERVIDOR = "inferno"
SEGREDOS = {"token", "access_token", "refresh_token", "client_secret", "secret", "webhook_token"}
MENSAGENS = {"last_message_id", "last_pin_timestamp"}
TIPOS_COM_THREADS = {0, 5, 15, 16}  # texto, anúncios, fórum e mídia


class ErroAPI(Exception):
    def __init__(self, status):
        self.status = status
        super().__init__(f"HTTP {status}")


class DiscordAPI:
    def __init__(self, token):
        self.token = token.strip()

    def _request(self, url, *, autenticado=True, binario=False):
        headers = {"User-Agent": "DiscordBot (https://github.com/astaabacaxi-arch/inferno, 1.0)"}
        if autenticado:
            headers["Authorization"] = "Bot " + self.token
        for tentativa in range(5):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=45) as resposta:
                    dados = resposta.read()
                    if binario:
                        return dados, resposta.headers.get("Content-Type", "")
                    return json.loads(dados) if dados else None
            except urllib.error.HTTPError as erro:
                if erro.code == 429 and tentativa < 4:
                    try:
                        espera = float(erro.headers.get("Retry-After", "1"))
                    except ValueError:
                        espera = 1
                    time.sleep(min(espera, 60))
                    continue
                if erro.code >= 500 and tentativa < 4:
                    time.sleep(2 ** tentativa)
                    continue
                raise ErroAPI(erro.code) from None
            except (urllib.error.URLError, TimeoutError):
                if tentativa == 4:
                    raise ErroAPI(0) from None
                time.sleep(2 ** tentativa)

    def get(self, rota, **parametros):
        url = API + rota
        if parametros:
            url += "?" + urllib.parse.urlencode(parametros)
        return self._request(url)

    def asset(self, url):
        return self._request(url, autenticado=False, binario=True)


def limpar(valor):
    """Remove credenciais e metadados de mensagens, sem alterar IDs de estrutura."""
    if isinstance(valor, list):
        return [limpar(v) for v in valor]
    if not isinstance(valor, dict):
        return valor
    resultado = {}
    for chave, item in valor.items():
        if chave in SEGREDOS or chave in MENSAGENS:
            continue
        if chave == "url" and isinstance(item, str) and "/webhooks/" in item:
            continue
        resultado[chave] = limpar(item)
    return resultado


def seguro(valor):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(valor))


def usuario_publico(usuario):
    if not isinstance(usuario, dict):
        return None
    return {campo: usuario[campo] for campo in ("id", "username", "global_name", "discriminator")
            if usuario.get(campo) is not None}


def dono_aplicacao(api):
    try:
        app = api.get("/applications/@me")
    except ErroAPI as erro:
        if erro.status not in (404, 405):
            raise
        app = api.get("/oauth2/applications/@me")
    if not isinstance(app, dict):
        raise RuntimeError("não foi possível consultar a aplicação do bot")

    dono = usuario_publico(app.get("owner"))
    equipe = app.get("team")
    equipe_publica = None
    if isinstance(equipe, dict):
        dono_id = equipe.get("owner_user_id")
        if dono_id:
            membro = next((usuario_publico(m.get("user")) for m in equipe.get("members", []) or []
                           if isinstance(m, dict) and isinstance(m.get("user"), dict)
                           and m["user"].get("id") == dono_id), None)
            if membro:
                dono = membro
            elif not dono or dono.get("id") != dono_id:
                dono = {"id": dono_id}
        equipe_publica = {campo: equipe[campo] for campo in ("id", "name") if equipe.get(campo) is not None}

    return {"application": {campo: app[campo] for campo in ("id", "name", "bot_public")
                             if app.get(campo) is not None},
            "owner": dono, "team": equipe_publica}


def selecionar_guild(api, guild_id=None):
    if guild_id:
        return guild_id, {}
    guilds = []
    depois = None
    while True:
        params = {"limit": 200}
        if depois:
            params["after"] = depois
        pagina = api.get("/users/@me/guilds", **params)
        guilds.extend(pagina)
        if len(pagina) < 200:
            break
        ultimo = pagina[-1]["id"]
        if ultimo == depois:
            break
        depois = ultimo
    exatos = [g for g in guilds if g.get("name", "").casefold() == SERVIDOR]
    alvos = exatos or [g for g in guilds if SERVIDOR in g.get("name", "").casefold()]
    if len(alvos) != 1:
        raise RuntimeError(f"esperava um servidor Inferno; encontrei {len(alvos)} com esse nome "
                           f"entre {len(guilds)} servidores acessíveis ao bot")
    return alvos[0]["id"], alvos[0]


def paginar(api, rota, id_item):
    itens, depois = [], None
    while True:
        params = {"limit": 1000}
        if depois:
            params["after"] = depois
        pagina = api.get(rota, **params)
        if not isinstance(pagina, list):
            break
        itens.extend(pagina)
        if len(pagina) < 1000:
            break
        ultimo = id_item(pagina[-1])
        if not ultimo or ultimo == depois:
            break
        depois = ultimo
    return itens


def threads_arquivadas(api, canal, tipo):
    itens, antes = [], None
    while True:
        params = {"limit": 100}
        if antes:
            params["before"] = antes
        resposta = api.get(f"/channels/{canal}/threads/archived/{tipo}", **params)
        pagina = resposta.get("threads", [])
        itens.extend(pagina)
        if not resposta.get("has_more") or not pagina:
            break
        ultimo = pagina[-1].get("thread_metadata", {}).get("archive_timestamp")
        if not ultimo or ultimo == antes:
            break
        antes = ultimo
    return itens


def extensao_audio(tipo):
    return {"audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/wav": "wav",
            "audio/x-wav": "wav", "audio/webm": "webm", "audio/mp4": "m4a"}.get(tipo.split(";", 1)[0], "bin")


def exportar(api, guild_id, saida, guild_info=None):
    base = f"/guilds/{guild_id}"
    guild = api.get(base, with_counts="true")
    if not isinstance(guild, dict) or guild.get("unavailable"):
        raise RuntimeError("servidor indisponível")
    canais = api.get(base + "/channels")
    if not isinstance(canais, list):
        raise RuntimeError("não foi possível listar os canais")

    dados = {
        "schema_version": 1,
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source": {"guild_id": str(guild_id), "guild_name": guild.get("name"), "bot_guild_info": guild_info or {}},
        "guild": guild,
        "channels": canais,
        "roles": guild.get("roles", []),
        "unavailable": {},
        "assets": {},
        "asset_errors": {},
        "notes": [
            "Nenhum endpoint de mensagens foi consultado; conteúdo e pins de mensagens não estão incluídos.",
            "Tokens de webhooks e outras credenciais foram omitidos; Discord não permite preservar esses tokens.",
            "IDs antigos precisam ser mapeados em um servidor novo; membros não podem ser readicionados automaticamente.",
            "Integrações externas, boosts, recursos exclusivos e códigos de convite podem exigir configuração manual.",
            "Canais ocultos do bot podem não aparecer; confira o acesso Ver Canal antes de considerar o backup completo.",
        ],
    }

    def opcional(nome, obter, padrao=None):
        try:
            valor = obter()
            if valor is not None:
                dados[nome] = valor
            return valor
        except ErroAPI as erro:
            dados["unavailable"][nome] = {"status": erro.status}
            return padrao

    roles = opcional("roles", lambda: api.get(base + "/roles"), dados["roles"])
    if roles is not None:
        dados["roles"] = roles
    if not isinstance(dados["roles"], list):
        raise RuntimeError("não foi possível listar os cargos")

    for nome, rota in (
        ("auto_moderation_rules", "/auto-moderation/rules"),
        ("emojis", "/emojis"), ("stickers", "/stickers"), ("soundboard_sounds", "/soundboard-sounds"),
        ("scheduled_events", "/scheduled-events"), ("webhooks", "/webhooks"), ("invites", "/invites"),
        ("integrations", "/integrations"), ("templates", "/templates"), ("widget", "/widget"),
        ("welcome_screen", "/welcome-screen"), ("onboarding", "/onboarding"),
        ("member_verification", "/member-verification"),
    ):
        if nome == "scheduled_events":
            opcional(nome, lambda rota=rota: api.get(base + rota, with_user_count="true"))
        else:
            opcional(nome, lambda rota=rota: api.get(base + rota))

    if "emojis" not in dados and isinstance(guild.get("emojis"), list):
        dados["emojis"] = guild["emojis"]
    if "stickers" not in dados and isinstance(guild.get("stickers"), list):
        dados["stickers"] = guild["stickers"]
    sons = dados.get("soundboard_sounds")
    if isinstance(sons, dict):
        dados["soundboard_sounds"] = sons.get("items", sons.get("sounds", []))

    if "VANITY_URL" in guild.get("features", []) or guild.get("vanity_url_code"):
        opcional("vanity_url", lambda: api.get(base + "/vanity-url"))
    opcional("members", lambda: paginar(api, base + "/members", lambda m: m.get("user", {}).get("id")))
    opcional("bans", lambda: paginar(api, base + "/bans", lambda b: b.get("user", {}).get("id")))

    ativos = opcional("active_threads", lambda: api.get(base + "/threads/active"))
    if isinstance(ativos, dict):
        dados["active_threads"] = ativos.get("threads", [])
    dados["archived_threads"] = {"public": [], "private": []}
    privado_indisponivel = False
    for canal in canais:
        if canal.get("type") not in TIPOS_COM_THREADS:
            continue
        cid = canal["id"]
        for tipo in ("public", "private"):
            if tipo == "private" and privado_indisponivel:
                continue
            try:
                dados["archived_threads"][tipo].extend(threads_arquivadas(api, cid, tipo))
            except ErroAPI as erro:
                dados["unavailable"].setdefault("archived_threads", {}).setdefault(tipo, {"status": erro.status})
                if tipo == "private" and erro.status == 403:
                    privado_indisponivel = True

    with tempfile.TemporaryDirectory(prefix="inferno-backup-") as temp:
        pasta = Path(temp)

        def asset(nome, url, extensao=None):
            try:
                conteudo, tipo = api.asset(url)
            except ErroAPI as erro:
                dados["asset_errors"][nome] = {"status": erro.status}
                return
            if not conteudo:
                dados["asset_errors"][nome] = {"status": "empty"}
                return
            extensao = extensao or extensao_audio(tipo)
            caminho = f"assets/{seguro(nome)}.{extensao}"
            arquivo = pasta / caminho
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_bytes(conteudo)
            dados["assets"][nome] = {"path": caminho, "url": url, "content_type": tipo,
                                     "size": len(conteudo), "sha256": hashlib.sha256(conteudo).hexdigest()}

        for campo, pasta_cdn in (("icon", "icons"), ("banner", "banners"), ("splash", "splashes"),
                                 ("discovery_splash", "discovery-splashes")):
            valor = guild.get(campo)
            if valor:
                ext = "gif" if valor.startswith("a_") else "png"
                asset(f"guild_{campo}", f"{CDN}/{pasta_cdn}/{guild_id}/{valor}.{ext}?size=4096", ext)

        for emoji in dados.get("emojis", []) or []:
            eid = emoji.get("id")
            if eid:
                ext = "gif" if emoji.get("animated") else "png"
                asset(f"emoji_{eid}", f"{CDN}/emojis/{eid}.{ext}", ext)

        for sticker in dados.get("stickers", []) or []:
            sid = sticker.get("id")
            formato = sticker.get("format_type")
            if sid and formato in (1, 2, 3, 4):
                ext = {1: "png", 2: "png", 3: "json", 4: "gif"}[formato]
                host = "https://media.discordapp.net" if formato == 4 else CDN
                asset(f"sticker_{sid}", f"{host}/stickers/{sid}.{ext}", ext)

        for cargo in dados["roles"]:
            rid, icone = cargo.get("id"), cargo.get("icon")
            if rid and icone:
                asset(f"role_{rid}", f"{CDN}/role-icons/{rid}/{icone}.png?size=1024", "png")

        for evento in dados.get("scheduled_events", []) or []:
            eid, imagem = evento.get("id"), evento.get("image")
            if eid and imagem:
                asset(f"event_{eid}", f"{CDN}/guild-events/{eid}/{imagem}.png?size=4096", "png")

        for som in dados.get("soundboard_sounds", []) or []:
            sid = som.get("sound_id") or som.get("id")
            if sid:
                asset(f"sound_{sid}", f"{CDN}/soundboard-sounds/{sid}")

        for webhook in dados.get("webhooks", []) or []:
            wid, avatar = webhook.get("id"), webhook.get("avatar")
            if wid and avatar:
                ext = "gif" if avatar.startswith("a_") else "png"
                asset(f"webhook_{wid}", f"{CDN}/avatars/{wid}/{avatar}.{ext}?size=1024", ext)

        dados = limpar(dados)
        dados["counts"] = {nome: len(dados.get(nome, []) or []) for nome in (
            "channels", "roles", "auto_moderation_rules", "emojis", "stickers", "soundboard_sounds",
            "scheduled_events", "webhooks", "invites", "integrations", "templates", "members", "bans", "active_threads")}
        dados["counts"]["assets"] = len(dados["assets"])
        dados["counts"]["archived_threads"] = sum(map(len, dados["archived_threads"].values()))
        leia = """BACKUP DO INFERNO

Este arquivo contém configuração e estrutura do servidor, sem mensagens nem pins.
Abra backup.json para ver canais, categorias, permissões, cargos, AutoMod e os demais dados acessíveis ao bot.
Os arquivos de imagem, emoji, figurinha e áudio estão em assets/.

Limitações do Discord:
- IDs antigos precisam ser mapeados ao restaurar em outro servidor.
- Membros não podem ser readicionados automaticamente; IDs e cargos são salvos se a API permitir.
- Tokens de webhooks e outras credenciais foram omitidos por segurança.
- Integrações externas, boosts, recursos exclusivos e códigos de convite podem exigir configuração manual.
- Canais ocultos do bot podem não aparecer; confira a permissão Ver Canal.
- Endpoints indisponíveis e arquivos que falharam estão listados em unavailable e asset_errors no JSON.
"""
        saida = Path(saida)
        saida.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.writestr("backup.json", json.dumps(dados, ensure_ascii=False, indent=2))
            zipf.writestr("LEIA-ME.txt", leia)
            for item in dados["assets"].values():
                zipf.write(pasta / item["path"], item["path"])
    return dados


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--saida", default="backup-inferno.zip")
    parser.add_argument("--guild-id", help="ID do servidor (opcional; por padrão procura Inferno)")
    parser.add_argument("--dono", action="store_true", help="consultar apenas o dono atual da aplicação")
    opcoes = parser.parse_args()
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        sys.exit("::error::secret DISCORD_TOKEN não configurado")
    api = DiscordAPI(token)
    try:
        if opcoes.dono:
            dados = dono_aplicacao(api)
            saida = Path(opcoes.saida)
            saida.parent.mkdir(parents=True, exist_ok=True)
            saida.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
            print("::notice::consulta do dono concluída; resultado salvo para cifragem")
            return
        guild_id, guild_info = selecionar_guild(api, opcoes.guild_id)
        dados = exportar(api, guild_id, opcoes.saida, guild_info)
    except (ErroAPI, RuntimeError) as erro:
        sys.exit(f"::error::backup: {erro}")
    contagem = dados["counts"]
    print(f"::notice::backup: {contagem['channels']} canais, {contagem['roles']} cargos, "
          f"{contagem['assets']} arquivos; {len(dados['unavailable'])} recursos indisponíveis")


if __name__ == "__main__":
    main()
