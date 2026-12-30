"""Figurinhas quadradas do comando .fig.

Todo anexo de imagem (PNG, JPEG, WebP, GIF) vira uma imagem quadrada de
LADO x LADO — GIF animado continua animado, como APNG. Vídeo vira MP4
quadrado (corte central 1:1), com o áudio de volta quando houver.

O nome de cada figurinha é sempre NOME_FIGURINHA, o convite do servidor.
Este módulo não conversa com o Discord: quem baixa o anexo, checa permissão
e envia o resultado é o bot.py.
"""
import io
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageSequence

LADO = 512
NOME_FIGURINHA = "discord.gg/inferninho"

EXTENSOES_IMAGEM = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
EXTENSOES_VIDEO = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}


def eh_imagem(anexo):
    """Anexo de imagem, pelo content_type ou, se faltar, pelo nome do arquivo."""
    tipo = (getattr(anexo, "content_type", None) or "").lower()
    if tipo.startswith("image/"):
        return True
    return Path(getattr(anexo, "filename", "") or "").suffix.lower() in EXTENSOES_IMAGEM


def eh_video(anexo):
    """Anexo de vídeo, pelo content_type ou, se faltar, pelo nome do arquivo."""
    tipo = (getattr(anexo, "content_type", None) or "").lower()
    if tipo.startswith("video/"):
        return True
    return Path(getattr(anexo, "filename", "") or "").suffix.lower() in EXTENSOES_VIDEO


def _recortar(im):
    """Corta o centro num quadrado (o que sobrar nas bordas sai) e redimensiona."""
    largura, altura = im.size
    lado = min(largura, altura)
    esquerda = (largura - lado) // 2
    topo = (altura - lado) // 2
    return im.crop((esquerda, topo, esquerda + lado, topo + lado)).resize(
        (LADO, LADO), Image.Resampling.LANCZOS)


def imagem_quadrado(dados):
    """Bytes de um PNG/APNG quadrado; GIF animado vira APNG animado."""
    imaginha = Image.open(io.BytesIO(dados))
    saida = io.BytesIO()
    if getattr(imaginha, "is_animated", False):
        frames, duracoes = [], []
        for quadro in ImageSequence.Iterator(imaginha):
            frames.append(_recortar(quadro.convert("RGBA")))
            duracoes.append(int(quadro.info.get("duration", 100)))
        # o Pillow escreve APNG pelo formato PNG quando há vários quadros
        frames[0].save(
            saida, format="PNG", save_all=True, append_images=frames[1:],
            duration=duracoes, loop=int(imaginha.info.get("loop", 0)),
        )
    else:
        _recortar(imaginha.convert("RGBA")).save(saida, format="PNG")
    return saida.getvalue()


def video_quadrado(dados):
    """Bytes de um MP4 quadrado (corte central 1:1), com o áudio de volta se houver."""
    import imageio_ffmpeg

    with tempfile.TemporaryDirectory() as pasta:
        entrada = Path(pasta) / "entrada"
        saida = Path(pasta) / "saida.mp4"
        entrada.write_bytes(dados)
        comando = [
            imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-i", str(entrada),
            # corta o maior quadrado central e escala; a vírgula de min() vai escapada
            "-vf", "crop=min(iw\\,ih):min(iw\\,ih),scale=512:512",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-movflags", "+faststart", str(saida),
        ]
        subprocess.run(comando, capture_output=True, check=True, timeout=300)
        return saida.read_bytes()
