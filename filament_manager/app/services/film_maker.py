"""Fabrique une vidéo à partir des photos d'un dossier : `python -m app.services.film_maker <dossier> <vidéo>`.

Un programme à part, en priorité basse : l'application répond pendant ce temps, et sa mémoire est rendue à la fin."""
import os
import sys
from pathlib import Path

import av
from PIL import Image, ImageOps

SECONDS = 10  # durée visée ; une grande impression dure plus longtemps, à MOST_FPS images par seconde
LEAST_FPS, MOST_FPS = 5, 30
HOLD_S = 2  # la dernière image reste, pour voir la pièce


def _whole(path: Path) -> bool:
    """Faux pour une photo coupée par une panne de courant."""
    try:
        with Image.open(path) as img:
            img.load()
    except OSError:
        return False
    return True


def make(source: Path, target: Path) -> None:
    photos = [f for f in sorted(source.glob("*.jpg")) if _whole(f)]
    fps = max(LEAST_FPS, min(MOST_FPS, round(len(photos) / SECONDS)))
    with Image.open(photos[0]) as first:
        size = tuple(n // 2 * 2 for n in first.size)  # H.264 : nombres pairs
    with av.open(str(target), "w", format="mp4", options={"movflags": "+faststart"}) as video:  # lisible avant d'être toute chargée
        stream = video.add_stream("libx264", rate=fps, options={"crf": "24", "preset": "veryfast"})
        codec = stream.codec_context
        codec.width, codec.height = size
        codec.pix_fmt = "yuv420p"
        codec.thread_count = max(1, (os.cpu_count() or 2) // 2)
        for i, path in enumerate(photos):
            with Image.open(path) as img:
                img = img.convert("RGB")
            if img.size != size:
                img = ImageOps.pad(img, size)
            for _ in range(1 + (HOLD_S * fps if i == len(photos) - 1 else 0)):
                video.mux(stream.encode(av.VideoFrame.from_image(img)))
        video.mux(stream.encode())


if __name__ == "__main__":
    os.nice(10)
    make(Path(sys.argv[1]), Path(sys.argv[2]))
