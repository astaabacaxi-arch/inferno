#!/usr/bin/env python3
"""Descobre o servidor do bot novo e aplica o modelo sem expor tokens."""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from .restaurar_servidor import DiscordREST, ErroAPI, Restaurador, carregar_backup, data_uri
except ImportError:
    from restaurar_servidor import DiscordREST, ErroAPI, Restaurador, carregar_backup, data_uri

CDN = "https://cdn.discordapp.com"


def guilds(api):
    itens, depois = [], None
    while True:
        params = {"limit": 200}
        if depois:
            params["after"] = depois
        pagina = api.get("/users/@me/guilds?" + urllib.parse.urlencode(params))
        if not isinstance(pagina, list):
            raise ValueError("não foi possível listar os servidores do bot novo")
        itens.extend(pagina)
        if len(pagina) < 200:
            break
        ultimo = pagina[-1].get("id")
        if not ultimo or ultimo == depois:
            break
        depois = ultimo
    return itens


def escolher(guilds_disponiveis):
    if len(guilds_disponiveis) == 1:
        return guilds_disponiveis[0]
    exatos = [g for g in guilds_disponiveis if g.get("name", "").casefold() == "inferno"]
    candidatos = exatos or [g for g in guilds_disponiveis if "inferno" in g.get("name", "").casefold()]
    if len(candidatos) == 1:
        return candidatos[0]
    raise ValueError(f"não foi possível escolher o destino: {len(guilds_disponiveis)} servidores acessíveis, "
                     f"{len(candidatos)} com nome Inferno")


def descobrir(api):
    disponiveis = guilds(api)
    alvo = escolher(disponiveis)
    bot = api.get("/users/@me")
    try:
        app = api.get("/applications/@me")
    except ErroAPI:
        app = {}
    flags = int(app.get("flags", 0)) if isinstance(app, dict) else 0
    permissoes = int(alvo.get("permissions", "0"))
    base = f"/guilds/{alvo['id']}"
    guild = api.get(base)
    canais = api.get(base + "/channels")
    cargos = api.get(base + "/roles")
    try:
        regras = api.get(base + "/auto-moderation/rules")
    except ErroAPI:
        regras = []
    return {"guild": {k: alvo.get(k) for k in ("id", "name", "permissions")},
            "bot": {k: bot.get(k) for k in ("id", "username", "global_name", "avatar") if isinstance(bot, dict)},
            "message_content_intent": bool(flags & ((1 << 18) | (1 << 19))),
            "total_guilds": len(disponiveis), "administrator": bool(permissoes & 8),
            "missing": [nome for nome, bit in (("manage_channels", 1 << 4), ("manage_guild", 1 << 5),
                                                ("manage_roles", 1 << 28)) if not permissoes & 8 and not permissoes & bit],
            "state": {"icon": guild.get("icon") if isinstance(guild, dict) else None,
                      "system_channel_id": guild.get("system_channel_id") if isinstance(guild, dict) else None,
                      "channels": [{k: c.get(k) for k in ("id", "name", "type", "parent_id")} for c in canais or []],
                      "roles": [{k: r.get(k) for k in ("id", "name", "managed")} for r in cargos or []],
                      "automod": [{k: r.get(k) for k in ("id", "name", "trigger_type")} for r in regras or []]}}


def ativar_intents(api):
    app = api.get("/applications/@me")
    if not isinstance(app, dict):
        raise ValueError("não foi possível consultar a aplicação do bot novo")
    flags = int(app.get("flags", 0))
    if flags & ((1 << 18) | (1 << 19)):
        return False
    api.patch("/applications/@me", {"flags": flags | (1 << 19)})
    return True


def baixar(url):
    req = urllib.request.Request(url, headers={"User-Agent": "DiscordBot (https://github.com/astaabacaxi-arch/inferno, 1.0)"})
    with urllib.request.urlopen(req, timeout=45) as resposta:
        return resposta.read(), resposta.headers.get("Content-Type", "")


def avatar_antigo(api_antigo, api_novo, baixar_asset=baixar):
    antigo = api_antigo.get("/users/@me")
    if not isinstance(antigo, dict):
        return "avatar antigo indisponível"
    avatar = antigo.get("avatar")
    if avatar:
        ext = "gif" if avatar.startswith("a_") else "png"
        url = f"{CDN}/avatars/{antigo['id']}/{avatar}.{ext}?size=1024"
    else:
        app = api_antigo.get("/applications/@me")
        icone = app.get("icon") if isinstance(app, dict) else None
        if not icone:
            return "avatar antigo indisponível"
        ext = "gif" if icone.startswith("a_") else "png"
        url = f"{CDN}/app-icons/{app['id']}/{icone}.{ext}?size=1024"
    conteudo, tipo = baixar_asset(url)
    if not conteudo:
        return "avatar antigo indisponível"
    api_novo.patch("/users/@me", {"avatar": data_uri({"bytes": conteudo, "content_type": tipo})})
    return "avatar do bot atualizado"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--descobrir", action="store_true")
    parser.add_argument("--ativar-intents", action="store_true")
    parser.add_argument("--aplicar", action="store_true")
    parser.add_argument("--saida", help="arquivo temporário para o destino descoberto")
    parser.add_argument("--backup")
    parser.add_argument("--guild-id")
    opcoes = parser.parse_args()
    token = os.getenv("DISCORD_RESTORE_TOKEN", "").strip()
    if not token:
        sys.exit("::error::secret DISCORD_RESTORE_TOKEN não configurado; não envie token no chat")
    novo = DiscordREST(token)
    try:
        if opcoes.ativar_intents:
            mudou = ativar_intents(novo)
            print("::notice::Message Content Intent " + ("ativado" if mudou else "já estava ativado"))
            return
        if opcoes.descobrir:
            dados = descobrir(novo)
            antigo_token = os.getenv("DISCORD_TOKEN", "").strip()
            if antigo_token:
                try:
                    antigo = DiscordREST(antigo_token).get("/users/@me")
                    dados["avatar_matches_old"] = bool(isinstance(antigo, dict) and dados["bot"].get("avatar")
                                                       and antigo.get("avatar") and dados["bot"]["avatar"] == antigo["avatar"])
                except ErroAPI:
                    dados["avatar_matches_old"] = None
            if not opcoes.saida:
                raise ValueError("informe --saida para o diagnóstico")
            Path(opcoes.saida).write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"::notice::destino encontrado; {dados['total_guilds']} servidor(es) acessível(is)")
            estado = dados.get("state", {})
            print(f"::notice::verificação: {len(estado.get('channels', []))} canais, "
                  f"{len(estado.get('automod', []))} regras AutoMod, "
                  f"ícone {'presente' if estado.get('icon') else 'ausente'}, "
                  f"avatar {'igual ao antigo' if dados.get('avatar_matches_old') else 'não confirmado'}, "
                  f"Message Content Intent {'ligado' if dados.get('message_content_intent') else 'desligado'}")
            return
        if not opcoes.aplicar or not opcoes.backup or not opcoes.guild_id:
            raise ValueError("informe --aplicar, --backup e --guild-id")
        backup = carregar_backup(opcoes.backup)
        relatorio = Restaurador(novo, backup, opcoes.guild_id, aplicar=True).executar()
        print(json.dumps(relatorio, ensure_ascii=False, indent=2))
        antigo_token = os.getenv("DISCORD_TOKEN", "").strip()
        if antigo_token:
            try:
                print("::notice::" + avatar_antigo(DiscordREST(antigo_token), novo))
            except (ErroAPI, OSError) as erro:
                print(f"::warning::não consegui copiar o avatar antigo: {erro}")
        else:
            print("::warning::avatar antigo não consultado: secret DISCORD_TOKEN indisponível")
    except (ErroAPI, ValueError, OSError) as erro:
        sys.exit(f"::error::restauração: {erro}")


if __name__ == "__main__":
    main()
