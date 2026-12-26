#!/usr/bin/env python3
"""Restaura a estrutura do Inferno a partir de um backup ZIP, sem mensagens."""
import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

API = os.getenv("DISCORD_API", "https://discord.com/api/v10")
CAMPOS_CANAL = (
    "name", "topic", "nsfw", "rate_limit_per_user", "bitrate", "user_limit", "rtc_region",
    "video_quality_mode", "default_auto_archive_duration", "default_thread_rate_limit_per_user",
    "default_sort_order", "default_forum_layout", "available_tags", "default_reaction_emoji",
)
CAMPOS_GUILD = (
    "name", "verification_level", "default_message_notifications", "explicit_content_filter",
    "afk_timeout", "system_channel_flags", "preferred_locale", "description", "premium_progress_bar_enabled",
)
CANAIS_GUILD = ("afk_channel_id", "system_channel_id", "rules_channel_id", "public_updates_channel_id",
                "safety_alerts_channel_id")
TIPOS_CRIAVEIS = {0, 2, 4, 5, 13, 14, 15, 16}


class ErroAPI(Exception):
    def __init__(self, status, codigo=None, metodo=None, rota=None):
        self.status = status
        self.codigo = codigo
        self.metodo = metodo
        self.rota = rota
        detalhes = f"HTTP {status}"
        if codigo is not None:
            detalhes += f" (código {codigo})"
        if metodo and rota:
            partes = [":id" if p.isdigit() else p for p in rota.split("/")]
            detalhes += f" em {metodo} {'/'.join(partes)}"
        super().__init__(detalhes)


class DiscordREST:
    def __init__(self, token):
        self.token = token.strip()

    def request(self, metodo, rota, corpo=None):
        url = API + rota
        headers = {"Authorization": "Bot " + self.token,
                   "User-Agent": "DiscordBot (https://github.com/astaabacaxi-arch/inferno, 1.0)",
                   "Content-Type": "application/json", "X-Audit-Log-Reason": "Restaurar backup do Inferno"}
        data = json.dumps(corpo).encode() if corpo is not None else None
        for tentativa in range(5):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method=metodo),
                                            timeout=45) as resposta:
                    conteudo = resposta.read()
                    return json.loads(conteudo) if conteudo else None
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
                try:
                    corpo = json.loads(erro.read())
                    codigo = corpo.get("code")
                except (ValueError, OSError):
                    codigo = None
                raise ErroAPI(erro.code, codigo, metodo, rota) from None
            except (urllib.error.URLError, TimeoutError):
                if tentativa == 4:
                    raise ErroAPI(0, metodo=metodo, rota=rota) from None
                time.sleep(2 ** tentativa)

    def get(self, rota):
        return self.request("GET", rota)

    def post(self, rota, corpo):
        return self.request("POST", rota, corpo)

    def patch(self, rota, corpo):
        return self.request("PATCH", rota, corpo)

    def delete(self, rota):
        return self.request("DELETE", rota)


def carregar_backup(caminho):
    caminho = Path(caminho)
    assets = {}
    if caminho.suffix.lower() == ".zip":
        with zipfile.ZipFile(caminho) as zipf:
            if zipf.testzip() is not None:
                raise ValueError("o ZIP do backup está corrompido")
            dados = json.loads(zipf.read("backup.json"))
            for nome, info in (dados.get("assets") or {}).items():
                relativo = info.get("path", "")
                partes = PurePosixPath(relativo)
                if not relativo or partes.is_absolute() or ".." in partes.parts or partes.parts[0] != "assets":
                    continue
                if relativo in zipf.namelist():
                    assets[nome] = {"bytes": zipf.read(relativo), "content_type": info.get("content_type", "")}
    else:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    if not isinstance(dados, dict) or dados.get("schema_version") != 1:
        raise ValueError("backup inválido: schema_version 1 esperado")
    if not isinstance(dados.get("guild"), dict) or not isinstance(dados.get("channels"), list) or not isinstance(dados.get("roles"), list):
        raise ValueError("backup incompleto: faltam guild, channels ou roles")
    dados["_assets_bytes"] = assets
    return dados


def data_uri(asset):
    if not asset:
        return None
    tipo = asset.get("content_type", "").split(";", 1)[0]
    if not tipo:
        tipo = "application/octet-stream"
    return f"data:{tipo};base64," + base64.b64encode(asset["bytes"]).decode("ascii")


def campos(obj, nomes):
    return {nome: obj[nome] for nome in nomes if nome in obj}


class Restaurador:
    def __init__(self, api, backup, guild_id, aplicar=False, limpar=False):
        self.api = api
        self.backup = backup
        self.guild_id = str(guild_id)
        self.aplicar = aplicar
        self.limpar = limpar
        self.base = f"/guilds/{self.guild_id}"
        self.roles = {}
        self.canais = {}
        self.emojis = {}
        self.relatorio = {"dry_run": not aplicar, "criados": {}, "atualizados": {}, "avisos": [], "manual": []}

    def contar(self, grupo, quantidade=1):
        self.relatorio[grupo]["total"] = self.relatorio[grupo].get("total", 0) + quantidade

    def aviso(self, texto):
        if texto not in self.relatorio["avisos"]:
            self.relatorio["avisos"].append(texto)

    def manual(self, texto):
        if texto not in self.relatorio["manual"]:
            self.relatorio["manual"].append(texto)

    def executar(self):
        if not self.guild_id.isdigit():
            raise ValueError("o ID do servidor precisa conter apenas números")
        origem = str(self.backup.get("source", {}).get("guild_id", self.backup["guild"].get("id", "")))
        if origem == self.guild_id:
            raise ValueError("o servidor de destino é o mesmo do backup; use um servidor novo")
        alvo = self.api.get(self.base)
        if not isinstance(alvo, dict) or alvo.get("unavailable"):
            raise ValueError("o bot não conseguiu acessar o servidor de destino")
        roles_alvo = self.api.get(self.base + "/roles")
        canais_alvo = self.api.get(self.base + "/channels")
        if not isinstance(roles_alvo, list) or not isinstance(canais_alvo, list):
            raise ValueError("não foi possível listar cargos e canais do destino")
        self._roles(roles_alvo)
        self._emojis()
        self._canais(canais_alvo)
        self._guild(alvo)
        self._automod()
        self._limpar(canais_alvo)
        self._limitacoes()
        return self.relatorio

    def _roles(self, existentes):
        origem = str(self.backup["guild"].get("id", self.backup.get("source", {}).get("guild_id", "")))
        self.roles[origem] = self.guild_id
        usados = {self.guild_id}
        por_nome = {}
        for cargo in existentes:
            por_nome.setdefault(cargo.get("name", "").casefold(), []).append(cargo)
        for cargo in sorted(self.backup["roles"], key=lambda r: r.get("position", 0)):
            antigo = str(cargo.get("id", ""))
            nome = cargo.get("name", "")
            if antigo == origem or nome == "@everyone":
                self.roles[antigo] = self.guild_id
                if "permissions" in cargo:
                    if self.aplicar:
                        self.api.patch(self.base + f"/roles/{self.guild_id}", {"permissions": str(cargo["permissions"])})
                    self.contar("atualizados")
                continue
            candidatos = [r for r in por_nome.get(nome.casefold(), []) if r.get("id") not in usados]
            if cargo.get("managed"):
                gerenciado = next((r for r in candidatos if r.get("managed")), None)
                if gerenciado:
                    self.roles[antigo] = gerenciado["id"]
                    usados.add(gerenciado["id"])
                else:
                    self.manual("cargos gerenciados por integrações/bots precisam ser recriados por suas aplicações")
                continue
            atual = next((r for r in candidatos if not r.get("managed")), None)
            payload = campos(cargo, ("name", "permissions", "color", "hoist", "mentionable", "unicode_emoji"))
            if "permissions" in payload:
                payload["permissions"] = str(payload["permissions"])
            if cargo.get("colors"):
                payload.pop("color", None)
                payload["colors"] = cargo["colors"]
            if cargo.get("icon"):
                uri = data_uri(self.backup["_assets_bytes"].get(f"role_{antigo}"))
                if uri:
                    payload["icon"] = uri
                else:
                    self.aviso("um ícone de cargo não estava no backup")
            if atual:
                novo = atual["id"]
                if self.aplicar:
                    self.api.patch(self.base + f"/roles/{novo}", payload)
                self.contar("atualizados")
            else:
                if self.aplicar:
                    criado = self.api.post(self.base + "/roles", payload)
                    novo = criado["id"]
                else:
                    novo = f"novo-cargo:{antigo}"
                self.contar("criados")
            self.roles[antigo] = novo
            usados.add(novo)
        if self.aplicar:
            posicoes = [{"id": self.roles[str(r["id"])], "position": r.get("position", 0)}
                        for r in self.backup["roles"] if str(r.get("id")) in self.roles
                        and not r.get("managed") and str(r.get("id")) != origem and r.get("name") != "@everyone"]
            if posicoes:
                self.api.patch(self.base + "/roles", posicoes)

    def _overwrites(self, valores):
        saida = []
        for item in valores or []:
            alvo = str(item.get("id", ""))
            if item.get("type") == 0:
                alvo = self.roles.get(alvo)
                if not alvo:
                    self.aviso("uma permissão de cargo foi ignorada porque o cargo não pôde ser mapeado")
                    continue
            if not alvo or (alvo.startswith("novo-") and self.aplicar):
                continue
            saida.append({"id": alvo, "type": item.get("type", 0), "allow": str(item.get("allow", "0")),
                          "deny": str(item.get("deny", "0"))})
        return saida

    def _canal_payload(self, canal, criar):
        payload = campos(canal, CAMPOS_CANAL)
        if criar:
            payload["type"] = canal.get("type", 0)
        if canal.get("parent_id"):
            pai = self.canais.get(str(canal["parent_id"]))
            if pai and not pai.startswith("novo-"):
                payload["parent_id"] = pai
        if "permission_overwrites" in canal:
            payload["permission_overwrites"] = self._overwrites(canal["permission_overwrites"])
        if "available_tags" in payload:
            payload["available_tags"] = [{k: v for k, v in tag.items() if k != "id"} for tag in payload["available_tags"] or []]
        if payload.get("default_reaction_emoji", {}).get("emoji_id"):
            emoji = self.emojis.get(str(payload["default_reaction_emoji"]["emoji_id"]))
            if emoji:
                payload["default_reaction_emoji"]["emoji_id"] = emoji
            else:
                payload.pop("default_reaction_emoji")
        return payload

    def _canais(self, existentes):
        usados = set()
        for categoria in sorted((c for c in self.backup["channels"] if c.get("type") == 4), key=lambda c: c.get("position", 0)):
            self._canal(categoria, existentes, usados)
        for canal in sorted((c for c in self.backup["channels"] if c.get("type") != 4), key=lambda c: c.get("position", 0)):
            if canal.get("type") in (10, 11, 12):
                self.manual("tópicos não são recriados porque dependem de mensagens")
                continue
            if canal.get("type") not in TIPOS_CRIAVEIS:
                self.manual("um tipo de canal não suportado precisa ser recriado manualmente")
                continue
            self._canal(canal, existentes, usados)
        if self.aplicar:
            posicoes = []
            for canal in self.backup["channels"]:
                novo = self.canais.get(str(canal.get("id")))
                if not novo or novo.startswith("novo-"):
                    continue
                # parent_id já foi aplicado na criação/PATCH individual; o Discord só permite
                # mudar um parent_id por requisição de posições.
                posicoes.append({"id": novo, "position": canal.get("position", 0)})
            if posicoes:
                self.api.patch(self.base + "/channels", posicoes)

    def _canal(self, canal, existentes, usados):
        antigo = str(canal.get("id", ""))
        pai = self.canais.get(str(canal.get("parent_id"))) if canal.get("parent_id") else None
        candidatos = [c for c in existentes if c.get("id") not in usados and c.get("type") == canal.get("type")
                      and c.get("name", "").casefold() == canal.get("name", "").casefold()]
        atual = next((c for c in candidatos if (c.get("parent_id") or None) == pai), None)
        if not atual and not canal.get("parent_id"):
            atual = next(iter(candidatos), None)
        if atual:
            novo = atual["id"]
            if self.aplicar:
                self.api.patch(f"/channels/{novo}", self._canal_payload(canal, False))
            self.contar("atualizados")
        else:
            if self.aplicar:
                criado = self.api.post(self.base + "/channels", self._canal_payload(canal, True))
                novo = criado["id"]
            else:
                novo = f"novo-canal:{antigo}"
            self.contar("criados")
        self.canais[antigo] = novo
        usados.add(novo)

    def _guild(self, alvo):
        guild = self.backup["guild"]
        payload = campos(guild, CAMPOS_GUILD)
        for campo in CANAIS_GUILD:
            if campo not in guild:
                continue
            valor = guild[campo]
            if valor is None:
                payload[campo] = None
            elif self.canais.get(str(valor)):
                if not self.canais[str(valor)].startswith("novo-"):
                    payload[campo] = self.canais[str(valor)]
            elif valor:
                self.aviso("um canal de configuração não pôde ser mapeado")
        for campo in ("icon", "banner", "splash", "discovery_splash"):
            if guild.get(campo):
                uri = data_uri(self.backup["_assets_bytes"].get(f"guild_{campo}"))
                if uri:
                    payload[campo] = uri
                else:
                    self.aviso("uma imagem do servidor não estava no backup")
        if payload and self.aplicar:
            self.api.patch(self.base, payload)
        if payload:
            self.contar("atualizados")
        if guild.get("features"):
            self.manual("recursos do servidor, boosts e URL personalizada dependem do Discord e podem exigir configuração manual")
        if guild.get("mfa_level"):
            self.manual("2FA para moderação precisa ser configurado pelo dono do servidor")

    def _automod(self):
        regras = self.backup.get("auto_moderation_rules") or []
        if not regras:
            return
        try:
            existentes = self.api.get(self.base + "/auto-moderation/rules")
        except ErroAPI as erro:
            self.aviso(f"AutoMod indisponível no destino: HTTP {erro.status}")
            return
        por_chave = {(r.get("name"), r.get("trigger_type")): r for r in existentes or []}
        for regra in regras:
            payload = campos(regra, ("name", "event_type", "trigger_type", "trigger_metadata", "enabled"))
            payload["exempt_roles"] = [self.roles[str(r)] for r in regra.get("exempt_roles", []) if str(r) in self.roles
                                       and (not self.aplicar or not self.roles[str(r)].startswith("novo-"))]
            payload["exempt_channels"] = [self.canais[str(c)] for c in regra.get("exempt_channels", []) if str(c) in self.canais
                                          and (not self.aplicar or not self.canais[str(c)].startswith("novo-"))]
            acoes = []
            for acao in regra.get("actions", []):
                copia = dict(acao)
                meta = dict(acao.get("metadata") or {})
                if meta.get("channel_id"):
                    canal = self.canais.get(str(meta["channel_id"]))
                    if not canal or (self.aplicar and canal.startswith("novo-")):
                        self.aviso("uma ação de AutoMod sem canal correspondente foi ignorada")
                        continue
                    meta["channel_id"] = canal
                if meta:
                    copia["metadata"] = meta
                acoes.append(copia)
            if not acoes:
                self.aviso("uma regra de AutoMod sem ações válidas foi ignorada")
                continue
            payload["actions"] = acoes
            atual = por_chave.get((regra.get("name"), regra.get("trigger_type")))
            if atual:
                if self.aplicar:
                    payload.pop("trigger_type", None)  # tipo não pode ser alterado no PATCH
                    self.api.patch(self.base + f"/auto-moderation/rules/{atual['id']}", payload)
                self.contar("atualizados")
            else:
                if self.aplicar:
                    self.api.post(self.base + "/auto-moderation/rules", payload)
                self.contar("criados")

    def _emojis(self):
        emojis = self.backup.get("emojis") or []
        if not emojis:
            return
        try:
            existentes = self.api.get(self.base + "/emojis")
        except ErroAPI as erro:
            self.aviso(f"emojis indisponíveis no destino: HTTP {erro.status}")
            return
        por_nome = {e.get("name"): e for e in existentes or []}
        for emoji in emojis:
            antigo = str(emoji.get("id", ""))
            atual = por_nome.get(emoji.get("name"))
            if atual:
                self.emojis[antigo] = atual["id"]
                continue
            uri = data_uri(self.backup["_assets_bytes"].get(f"emoji_{antigo}"))
            if not uri:
                self.aviso("um emoji não tinha arquivo no backup")
                continue
            payload = {"name": emoji.get("name"), "image": uri,
                       "roles": [self.roles[str(r)] for r in emoji.get("roles", []) if str(r) in self.roles
                                 and not self.roles[str(r)].startswith("novo-")]}
            if self.aplicar:
                criado = self.api.post(self.base + "/emojis", payload)
                self.emojis[antigo] = criado["id"]
            else:
                self.emojis[antigo] = f"novo-emoji:{antigo}"
            self.contar("criados")

    def _limpar(self, existentes):
        if not self.limpar:
            return
        mantidos = set(self.canais.values())
        extras = [c for c in existentes if c.get("id") not in mantidos and c.get("type") in TIPOS_CRIAVEIS]
        if self.aplicar:
            for canal in sorted(extras, key=lambda c: c.get("type") == 4):
                self.api.delete(f"/channels/{canal['id']}")
        self.relatorio["canais_extras"] = len(extras)

    def _limitacoes(self):
        for chave, texto in (
            ("members", "membros não podem ser adicionados automaticamente; só cargos de quem já estiver no destino podem ser reaplicados"),
            ("integrations", "integrações externas precisam ser reconectadas manualmente"),
            ("invites", "convites antigos não podem ser preservados; novos convites precisam ser gerados"),
            ("webhooks", "webhooks precisam de novos tokens e devem ser recriados manualmente"),
            ("stickers", "figurinhas precisam ser reenviadas manualmente"),
            ("soundboard_sounds", "sons do soundboard precisam ser reenviados manualmente"),
            ("scheduled_events", "eventos precisam ser recriados manualmente"),
            ("templates", "templates precisam ser recriados manualmente"),
        ):
            if self.backup.get(chave):
                self.manual(texto)
        self.manual("mensagens e pins não fazem parte do backup e não são restaurados")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", default="backups/inferno-backup.zip")
    parser.add_argument("--guild-id", required=True, help="ID do servidor novo")
    parser.add_argument("--token-env", default="DISCORD_RESTORE_TOKEN", help="variável com o token do bot novo")
    parser.add_argument("--aplicar", action="store_true", help="aplicar alterações; sem isso, apenas simula")
    parser.add_argument("--limpar", action="store_true", help="apagar canais extras do destino (requer --aplicar)")
    opcoes = parser.parse_args()
    token = os.getenv(opcoes.token_env, "").strip()
    if not token:
        sys.exit(f"::error::variável {opcoes.token_env} não configurada; não envie o token no chat")
    try:
        backup = carregar_backup(opcoes.backup)
        relatorio = Restaurador(DiscordREST(token), backup, opcoes.guild_id, opcoes.aplicar, opcoes.limpar).executar()
    except (ErroAPI, ValueError, OSError, zipfile.BadZipFile, KeyError) as erro:
        sys.exit(f"::error::restauração: {erro}")
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
