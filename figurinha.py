"""Figurinhas do servidor feitas pelo comando .fig.

Imagem vira PNG quadrado; GIF/APNG animado continua animado como GIF;
vídeo vira GIF animado quadrado — figurinha de servidor só aceita
PNG/APNG/GIF/Lottie, então nada de MP4 (e figurinha não tem áudio).
Toda saída respeita os limites de upload do Discord para figurinhas de
servidor: no máximo LADO x LADO, MAX_BYTES bytes e MAX_ANIMACAO_MS
millissegundos nas animadas.

O nome de cada figurinha é sempre NOME_FIGURINHA, o convite do servidor.
Este módulo não conversa com o Discord: quem baixa o anexo, checa
permissão e cria a figurinha é o bot.py.
"""
import io
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageSequence

LADO = 320
MAX_BYTES = 512 * 1024
MAX_ANIMACAO_MS = 5000
NOME_FIGURINHA = "discord.gg/inferninho"
TAG_FIGURINHA = "🔥"

EXTENSOES_IMAGEM = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
EXTENSOES_VIDEO = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}
# do maior pro menor: a primeira tentativa que couber em MAX_BYTES vence
TENTATIVAS_ANIMADAS = (LADO, 256, 192, 128)
# 4,5s e não 5s: a duração de cada quadro do GIF é arredondada pra centésimo
# de segundo e a soma pode passar dos 5s que o Discord aceita
TENTATIVAS_VIDEO = ((320, 15, 4.5), (256, 12, 4.5), (192, 10, 4.5), (160, 10, 3))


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


def _corte_central(im):
    """Corta o centro num quadrado (o que sobrar nas bordas sai)."""
    largura, altura = im.size
    lado = min(largura, altura)
    esquerda = (largura - lado) // 2
    topo = (altura - lado) // 2
    return im.crop((esquerda, topo, esquerda + lado, topo + lado))


def _redimensionar(im, lado):
    if im.size == (lado, lado):
        return im
    return im.resize((lado, lado), Image.Resampling.LANCZOS)


def _png(quadro, lado):
    saida = io.BytesIO()
    _redimensionar(quadro, lado).save(saida, format="PNG", optimize=True)
    return saida.getvalue()


def _gif(quadros, duracoes, lado, loop):
    saida = io.BytesIO()
    frames = [_redimensionar(q, lado) for q in quadros]
    frames[0].save(
        saida, format="GIF", save_all=True, append_images=frames[1:],
        duration=duracoes, loop=loop, optimize=True,
    )
    return saida.getvalue()


def imagem_para_figurinha(dados):
    """(bytes, extensão) da figurinha quadrada de uma imagem/GIF; estouro de 512 KiB vira erro."""
    imaginha = Image.open(io.BytesIO(dados))
    quadro = None
    if getattr(imaginha, "is_animated", False):
        quadros, duracoes, total = [], [], 0
        for quadro_animado in ImageSequence.Iterator(imaginha):
            duracao = int(quadro_animado.info.get("duration") or 100)
            if quadros and total + duracao > MAX_ANIMACAO_MS:
                break  # figurinha animada do Discord dura no máximo 5 segundos
            quadros.append(_corte_central(quadro_animado.convert("RGBA")))
            duracoes.append(duracao)
            total += duracao
        if len(quadros) > 1:
            loop = int(imaginha.info.get("loop", 0))
            for lado in TENTATIVAS_ANIMADAS:
                gif = _gif(quadros, duracoes, lado, loop)
                if len(gif) <= MAX_BYTES:
                    return gif, "gif"
            raise ValueError("animação grande demais para figurinha de servidor (512 KiB)")
        quadro = quadros[0] if quadros else None
    if quadro is None:
        quadro = _corte_central(imaginha.convert("RGBA"))
    for lado in TENTATIVAS_ANIMADAS:
        png = _png(quadro, lado)
        if len(png) <= MAX_BYTES:
            return png, "png"
    raise ValueError("imagem grande demais para figurinha de servidor (512 KiB)")


def _gif_do_video(dados, lado, fps, segundos):
    import imageio_ffmpeg

    with tempfile.TemporaryDirectory() as pasta:
        entrada = Path(pasta) / "entrada"
        saida = Path(pasta) / "saida.gif"
        entrada.write_bytes(dados)
        # corte central 1:1 + escala + fps; a vírgula de min() vai escapada.
        # palettegen/paletteuse: paleta gerada do próprio trecho (GIF menor e mais fiel)
        filtro = (
            f"crop=min(iw\\,ih):min(iw\\,ih),scale={lado}:{lado},fps={fps},"
            "split[a][b];[a]palettegen[p];[b][p]paletteuse"
        )
        comando = [
            imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-i", str(entrada),
            "-filter_complex", filtro, "-t", str(segundos), "-loop", "0", str(saida),
        ]
        subprocess.run(comando, capture_output=True, check=True, timeout=300)
        return saida.read_bytes()


def video_para_figurinha(dados):
    """(bytes GIF, "gif") da figurinha animada de um vídeo, quadrada e de no máximo 5 segundos."""
    for lado, fps, segundos in TENTATIVAS_VIDEO:
        gif = _gif_do_video(dados, lado, fps, segundos)
        if len(gif) <= MAX_BYTES:
            return gif, "gif"
    raise ValueError("vídeo grande demais para figurinha de servidor (512 KiB)")
