import sys
import time
from dotenv import load_dotenv
import os

import requests

load_dotenv()

BASE_URL = "https://api.proxyapi.ru/openai/v1"


def _auth_headers():
    key = os.getenv("API_KEY")
    if not key:
        raise ValueError("Задайте API_KEY в .env (ключ ProxyAPI).")
    return {"Authorization": f"Bearer {key}"}


def _raise_for_status(resp: requests.Response) -> None:
    if resp.ok:
        return
    try:
        detail = resp.json()
    except ValueError:
        detail = resp.text
    print(f"Ответ сервера ({resp.status_code}): {detail}", file=sys.stderr)
    resp.raise_for_status()


def _normalize_seconds_str(seconds) -> str:
    sec_str = str(seconds).strip() if isinstance(seconds, str) else str(int(seconds))
    if sec_str not in ("4", "8", "12"):
        raise ValueError("seconds должен быть 4, 8 или 12")
    return sec_str


def create_video_task(
    prompt,
    model="sora-2",
    seconds=4,
    size="1280x720",
):
    """
    POST /videos (JSON). Поле seconds — строка '4' | '8' | '12' (требование ProxyAPI).
    https://proxyapi.ru/docs/openai-video-sora
    """
    sec_str = _normalize_seconds_str(seconds)
    create = requests.post(
        f"{BASE_URL}/videos",
        headers=_auth_headers(),
        json={
            "prompt": prompt,
            "model": model,
            "seconds": sec_str,
            "size": size,
        },
        timeout=120,
    )
    _raise_for_status(create)
    return create.json()


def get_video_status(video_id: str) -> dict:
    r = requests.get(
        f"{BASE_URL}/videos/{video_id}",
        headers=_auth_headers(),
        timeout=60,
    )
    _raise_for_status(r)
    return r.json()


def download_video_to_path(video_id: str, output_path: str) -> None:
    dl = requests.get(
        f"{BASE_URL}/videos/{video_id}/content",
        headers=_auth_headers(),
        params={"variant": "video"},
        timeout=600,
        stream=True,
    )
    _raise_for_status(dl)
    with open(output_path, "wb") as f:
        for chunk in dl.iter_content(chunk_size=1024 * 256):
            if chunk:
                f.write(chunk)


def generate_video(
    prompt,
    model="sora-2",
    seconds=4,
    size="1280x720",
    output_path="video.mp4",
):
    """CLI: полный цикл создания и сохранения в файл."""
    video = create_video_task(prompt, model=model, seconds=seconds, size=size)
    video_id = video["id"]

    print("Генерация видео началась:", video)

    bar_length = 30

    while video.get("status") in ("in_progress", "queued"):
        video = get_video_status(video_id)

        progress = float(video.get("progress") or 0)
        filled_length = int((progress / 100) * bar_length)
        bar = "=" * filled_length + "-" * (bar_length - filled_length)
        status_text = "В очереди" if video.get("status") == "queued" else "Обработка"

        sys.stdout.write(f"\r{status_text}: [{bar}] {progress:.1f}%")
        sys.stdout.flush()
        time.sleep(5)

    sys.stdout.write("\n")

    if video.get("status") == "failed":
        err = video.get("error") or {}
        message = err.get("message", "Генерация видео не удалась")
        print(message)
        return

    print("Генерация видео завершена:", video)
    print("Скачивание видео...")

    download_video_to_path(video_id, output_path)

    print(f"Файл {output_path} сохранён")


if __name__ == "__main__":
    generate_video(
        "Train window view, realistic POV shot from inside a moving train, countryside passing by smoothly, natural daylight, slight motion blur, cinematic, stable camera, high detail, 4K, immersive travel atmosphere"
    )
