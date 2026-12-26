#!/usr/bin/env python3
"""Atualiza apenas o servidor do bot novo, sem consultar mensagens ou alterar cargos."""
import argparse
import json
import os
import sys
from pathlib import Path

try:
    from .restaurar_remoto import escolher, guilds
    from .restaurar_servidor import DiscordREST, ErroAPI, data_uri
except ImportError:
    from restaurar_remoto import escolher, guilds
    from restaurar_servidor import DiscordREST, ErroAPI, data_uri

RAIZ = Path(__file__).resolve().parent.parent
NOMES = tuple(f"{i:03d}" for i in range(1, 11))
ANTIGOS = ("sangria", "profanação", "carnificina", "sacrifício", "possessão", "esfolamento", "matadouro")
# Enviar mensagens, TTS e mensagens/tópicos em canais de voz; não altera conectar ou falar.
SEM_ESCRITA = (1 << 9) | (1 << 11) | (1 << 35) | (1 << 36) | (1 << 38)


def nome(canal):
    return canal.get("name", "").casefold()


def ordem(canal, categoria):
    antigo = nome(canal)
    if antigo in ANTIGOS:
        return (0, ANTIGOS.index(antigo), 0, int(canal.get("id", "0")))
    return (1 if canal.get("parent_id") == categoria else 2, canal.get("position", 0), 0,
            int(canal.get("id", "0")))


def permissoes(canal, guild_id):
    """Nega escrita ao @everyone sem apagar outras permissões nem editar cargos."""
    saida = []
    everyone = False
    for item in canal.get("permission_overwrites") or []:
        copia = dict(item)
        allow = int(copia.get("allow") or 0)
        deny = int(copia.get("deny") or 0)
        if str(copia.get("id")) == str(guild_id) and copia.get("type", 0) == 0:
            everyone = True
            allow &= ~SEM_ESCRITA
            deny |= SEM_ESCRITA
        else:
            # Um allow explícito de cargo/membro no canal poderia vencer o deny do @everyone.
            allow &= ~SEM_ESCRITA
        copia["allow"], copia["deny"] = str(allow), str(deny)
        saida.append(copia)
    if not everyone:
        saida.append({"id": str(guild_id), "type": 0, "allow": "0", "deny": str(SEM_ESCRITA)})
    return saida


def escrita_negada(canal, guild_id):
    todos = [o for o in canal.get("permission_overwrites") or []
             if str(o.get("id")) == str(guild_id) and o.get("type", 0) == 0]
    if not todos:
        return False
    return (int(todos[0].get("deny") or 0) & SEM_ESCRITA == SEM_ESCRITA
            and int(todos[0].get("allow") or 0) & SEM_ESCRITA == 0
            and all(not int(o.get("allow") or 0) & SEM_ESCRITA for o in canal.get("permission_overwrites", [])
                    if o is not todos[0]))


def planejar(canais, guild_id):
    apagar = [c for c in canais if c.get("type") in (0, 5) and nome(c) == "inferno"]
    vozes = [c for c in canais if c.get("type") == 2]
    if len(vozes) > len(NOMES):
        raise ValueError(f"há {len(vozes)} canais de voz; nenhum foi apagado (o pedido prevê 10)")
    categoria = next((c for c in canais if c.get("type") == 4 and nome(c) == "abatedouro"), None)
    parent = categoria.get("id") if categoria else None
    usados = set()
    mapa = {}
    for canal in sorted(vozes, key=lambda c: ordem(c, parent)):
        if canal.get("name") in NOMES and canal["name"] not in usados:
            mapa[canal["id"]] = canal["name"]
            usados.add(canal["name"])
    for canal in sorted(vozes, key=lambda c: ordem(c, parent)):
        if canal["id"] in mapa:
            continue
        novo = next(n for n in NOMES if n not in usados)
        mapa[canal["id"]] = novo
        usados.add(novo)
    criar = [n for n in NOMES if n not in usados]
    if not parent and vozes:
        parent = sorted(vozes, key=lambda c: ordem(c, None))[0].get("parent_id")
    return apagar, vozes, mapa, criar, parent


def atualizar(api, guild_id, icone=None, aplicar=False):
    guild_id = str(guild_id)
    base = f"/guilds/{guild_id}"
    guild = api.get(base)
    if not isinstance(guild, dict) or guild.get("unavailable"):
        raise ValueError("o bot novo não conseguiu acessar o servidor")
    canais = api.get(base + "/channels")
    if not isinstance(canais, list):
        raise ValueError("não foi possível listar os canais do servidor")
    apagar, vozes, mapa, criar, parent = planejar(canais, guild_id)
    relatorio = {"dry_run": not aplicar, "inferno": len(apagar), "renomeados": 0, "criados": len(criar),
                 "permissoes": 0, "icone": bool(icone), "vozes": list(NOMES)}
    guild_payload = {}
    if apagar and guild.get("system_channel_id") in {c["id"] for c in apagar}:
        confessionario = next((c for c in canais if c.get("type") == 0 and nome(c) == "confessionário"), None)
        guild_payload["system_channel_id"] = confessionario["id"] if confessionario else None
    if icone:
        conteudo = Path(icone).read_bytes()
        if not conteudo:
            raise ValueError("o ícone do servidor está vazio")
        guild_payload["icon"] = data_uri({"bytes": conteudo, "content_type": "image/png"})
    if aplicar and guild_payload:
        api.patch(base, guild_payload)

    for canal in apagar:
        if aplicar:
            api.delete(f"/channels/{canal['id']}")

    posicoes = []
    for canal in vozes:
        novo = mapa[canal["id"]]
        corpo = {}
        if canal.get("name") != novo:
            corpo["name"] = novo
            relatorio["renomeados"] += 1
        novas = permissoes(canal, guild_id)
        if not escrita_negada(canal, guild_id):
            corpo["permission_overwrites"] = novas
            relatorio["permissoes"] += 1
        if aplicar and corpo:
            api.patch(f"/channels/{canal['id']}", corpo)
        posicao = NOMES.index(novo)
        if canal.get("position", 0) != posicao:
            posicoes.append({"id": canal["id"], "position": posicao})

    for novo in criar:
        relatorio["permissoes"] += 1
        corpo = {"name": novo, "type": 2, "permission_overwrites": permissoes({}, guild_id)}
        if parent:
            corpo["parent_id"] = parent
        if aplicar:
            criado = api.post(base + "/channels", corpo)
            posicoes.append({"id": criado["id"], "position": NOMES.index(novo)})
    if aplicar and posicoes:
        api.patch(base + "/channels", posicoes)

    if aplicar:
        atuais = api.get(base + "/channels")
        if not isinstance(atuais, list):
            raise ValueError("não foi possível verificar os canais após a atualização")
        restantes = [c for c in atuais if c.get("type") == 2]
        if any(c.get("type") in (0, 5) and nome(c) == "inferno" for c in atuais):
            raise ValueError("o canal inferno ainda existe")
        if sorted(c.get("name", "") for c in restantes) != list(NOMES):
            raise ValueError("os dez canais de voz não foram confirmados")
        if not all(escrita_negada(c, guild_id) for c in restantes):
            raise ValueError("a escrita não foi removida de todos os canais de voz")
        if icone and not api.get(base).get("icon"):
            raise ValueError("o ícone do servidor não foi confirmado")
    return relatorio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aplicar", action="store_true", help="aplicar; sem isso, apenas simula")
    parser.add_argument("--guild-id", help="ID do servidor; por padrão descobre o único Inferno")
    parser.add_argument("--icone", type=Path, default=RAIZ / "assets" / "icone-servidor.png")
    opcoes = parser.parse_args()
    token = os.getenv("DISCORD_RESTORE_TOKEN", "").strip()
    if not token:
        sys.exit("::error::secret DISCORD_RESTORE_TOKEN não configurado; não envie token no chat")
    api = DiscordREST(token)
    try:
        guild_id = opcoes.guild_id or escolher(guilds(api))["id"]
        if not str(guild_id).isdigit():
            raise ValueError("o ID do servidor precisa conter apenas números")
        relatorio = atualizar(api, guild_id, opcoes.icone, opcoes.aplicar)
    except (ErroAPI, ValueError, OSError) as erro:
        sys.exit(f"::error::atualização: {erro}")
    print(json.dumps(relatorio, ensure_ascii=False))
    if opcoes.aplicar:
        print("::notice::verificado: canal inferno removido; 001 a 010 sem escrita; ícone atualizado; cargos e avatar não alterados")
    else:
        print("::notice::simulação: nenhum canal, cargo ou avatar foi alterado")


if __name__ == "__main__":
    main()
