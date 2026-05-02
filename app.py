"""
Flask: генерация видео через ProxyAPI.
Видео: generated/video_<task_id>.mp4. Словарь tasks — только в памяти;
при перезапуске сервера статус восстанавливается по файлу на диске (GET /status, /download).

В debug-режиме reloader поднимает два процесса — in-memory tasks не общий;
для проверки потоков отключите reloader: app.run(..., use_reloader=False).
"""
from flask import Flask, render_template, request, jsonify, send_file
import threading
import os
import time
import uuid
from dotenv import load_dotenv

from request import create_video_task, get_video_status, download_video_to_path

load_dotenv()

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(_BASE_DIR, "generated")
os.makedirs(OUTPUT_DIR, exist_ok=True)

app = Flask(__name__)

tasks = {}
tasks_lock = threading.Lock()


def video_path_for_task(task_id: str) -> str:
    return os.path.join(OUTPUT_DIR, f"video_{task_id}.mp4")


def _parse_uuid(task_id: str) -> bool:
    try:
        uuid.UUID(task_id)
        return True
    except (ValueError, TypeError):
        return False


def generate_video_with_progress(prompt, task_id):
    """Генерация видео с отслеживанием прогресса (ProxyAPI через HTTP)."""
    try:
        video = create_video_task(prompt)
        video_id = video["id"]

        with tasks_lock:
            tasks[task_id] = {
                "status": "started",
                "progress": 0,
                "message": "Генерация видео началась",
                "video_id": video_id,
            }

        while video.get("status") in ("in_progress", "queued"):
            video = get_video_status(video_id)
            progress = float(video.get("progress") or 0)
            status_text = (
                "В очереди" if video.get("status") == "queued" else "Обработка"
            )

            with tasks_lock:
                tasks[task_id] = {
                    "status": video.get("status"),
                    "progress": progress,
                    "message": status_text,
                    "video_id": video_id,
                }

            time.sleep(5)

        if video.get("status") == "failed":
            err = video.get("error") or {}
            message = err.get("message", "Генерация видео не удалась")
            with tasks_lock:
                tasks[task_id] = {
                    "status": "failed",
                    "progress": 100,
                    "message": message,
                    "video_id": video_id,
                }
        else:
            with tasks_lock:
                tasks[task_id] = {
                    "status": "downloading",
                    "progress": 95,
                    "message": "Скачивание видео...",
                    "video_id": video_id,
                }

            try:
                out_path = video_path_for_task(task_id)
                download_video_to_path(video_id, out_path)

                if not os.path.exists(out_path):
                    raise OSError("Файл не был создан после сохранения")

                with tasks_lock:
                    tasks[task_id] = {
                        "status": "completed",
                        "progress": 100,
                        "message": "Генерация завершена",
                        "video_id": video_id,
                        "video_path": out_path,
                    }
            except Exception as download_error:
                with tasks_lock:
                    tasks[task_id] = {
                        "status": "error",
                        "progress": 95,
                        "message": f"Ошибка при скачивании: {str(download_error)}",
                        "video_id": video_id,
                    }
                raise
    except Exception as e:
        with tasks_lock:
            tasks[task_id] = {
                "status": "error",
                "progress": 0,
                "message": f"Ошибка: {str(e)}",
                "video_id": None,
            }


def _status_from_disk(task_id: str) -> dict | None:
    """Если задачи нет в памяти, но файл уже есть — синтетический completed."""
    if not _parse_uuid(task_id):
        return None
    path = video_path_for_task(task_id)
    if not os.path.exists(path):
        return None
    return {
        "status": "completed",
        "progress": 100,
        "message": "Генерация завершена (файл на сервере)",
        "video_id": None,
        "video_path": path,
    }


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/generate", methods=["POST"])
def generate():
    prompt = request.json.get("prompt", "")
    if not prompt:
        return jsonify({"error": "Промпт не может быть пустым"}), 400

    task_id = str(uuid.uuid4())

    with tasks_lock:
        tasks[task_id] = {
            "status": "queued",
            "progress": 0,
            "message": "Задача поставлена в очередь",
            "video_id": None,
        }

    thread = threading.Thread(
        target=generate_video_with_progress, args=(prompt, task_id)
    )
    thread.daemon = True
    thread.start()

    return jsonify({"task_id": task_id})


@app.route("/status/<task_id>")
def status(task_id):
    with tasks_lock:
        if task_id in tasks:
            return jsonify(tasks[task_id])

    recovered = _status_from_disk(task_id)
    if recovered:
        return jsonify(recovered)

    return jsonify({"error": "Задача не найдена"}), 404


@app.route("/download/<task_id>")
def download(task_id):
    if not _parse_uuid(task_id):
        return jsonify({"error": "Некорректный идентификатор"}), 400

    with tasks_lock:
        task = dict(tasks[task_id]) if task_id in tasks else None

    video_path = None
    if task and task.get("video_path") and os.path.exists(task["video_path"]):
        video_path = task["video_path"]
    if not video_path:
        canonical = video_path_for_task(task_id)
        if os.path.exists(canonical):
            video_path = canonical

    if video_path and os.path.exists(video_path):
        try:
            return send_file(
                video_path, as_attachment=True, download_name="video.mp4"
            )
        except Exception as e:
            return jsonify({"error": f"Ошибка при отправке файла: {str(e)}"}), 500

    if task and task.get("status") not in ("completed", "downloading"):
        return (
            jsonify(
                {
                    "error": "Видео ещё не готово",
                    "status": task["status"],
                    "message": task.get("message", "Ожидание..."),
                }
            ),
            400,
        )

    return (
        jsonify(
            {
                "error": "Файл не найден",
                "status": task.get("status") if task else None,
                "message": (task or {}).get("message", "Ожидание..."),
            }
        ),
        404,
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)
