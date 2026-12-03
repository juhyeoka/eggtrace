"""Write a Korean farm observation from a prepared clip with a local vision model."""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

import cv2


MODEL = "qwen3-vl:8b-instruct"
PROMPT_VERSION = "qwen3-vl-8b-farm-story-1"
FIELD_LENGTHS = {"heading": (10, 45), "body": (70, 235), "watch_for": (30, 130)}
UNSUPPORTED = re.compile(r"\d|건강|스트레스|행복|질병|방역|안전|인증|위험|정상|복지|평소|산란|밀치|몰아|싸우|서로를 밀|줄을 서")
SCHEMA = {
    "type": "object",
    "properties": {
        key: {"type": "string", "minLength": low, "maxLength": high}
        for key, (low, high) in FIELD_LENGTHS.items()
    },
    "required": list(FIELD_LENGTHS),
    "additionalProperties": False,
}
INSTRUCTIONS = """달걀 포장의 QR을 찍은 보호자가 아이와 농장 영상을 함께 봐요. 화면을 보고 한국어로 이야기를 들려줘요.
먼저 사진을 살펴보고 눈으로 확인할 수 있는 닭의 모습과 주변 물건을 골라요. 그다음 글을 써요.
움직임 기록은 어디부터 볼지 알려 주는 단서예요. 기록을 그대로 옮기거나 같은 말을 반복하지 마세요.
사진 속에서 확인한 색, 위치, 주변 물건이나 장면의 변화를 써요. 무엇을 먹었는지, 같은 닭이 어디로 갔는지,
왜 모였는지는 짐작하지 마세요. 닭이 가까이 있어도 서로 밀거나 줄을 섰다고 쓰지 말고 닭이 보이는 자리를 설명해요.
닭의 마음, 건강, 관리 상태, 평소나 지난주와의 비교도 쓰지 않아요.
짧은 문장을 쓰고, 모든 문장을 다정한 ‘~해요’, ‘~보여요’, ‘~볼까요?’로 끝내요. 시간과 숫자는 쓰지 않아요.
heading에는 눈에 띄는 모습 하나, body에는 처음 시선이 가는 곳과 옆에서 따로 보이는 모습 등 구체적인 관찰을 세 문장에 나눠요.
watch_for에서는 본문과 다른 말로 아이가 찾아볼 수 있는 단서를 한두 문장으로 알려 줘요.
아래는 말투 예시예요. 이 예시의 물건이나 행동을 본 사진에 끼워 넣지 마세요.
heading: 울타리 옆으로 닭들이 모였어요
body: 화면 왼쪽의 나무 울타리 곁에 닭들이 모여 있어요. 울타리에서 멀리 떨어진 곳에도 갈색 닭 한 마리가 보여요. 보던 자리를 조금 옮겨 보면 그 뒤쪽에 서 있는 닭들이 보여요.
watch_for: 울타리 가까이 있는 닭과 화면 앞쪽에 있는 닭이 어느 방향을 보고 있는지 같이 찾아볼까요?
제목과 본문과 찾아볼 장면이 서로 다른 내용이 되도록 고쳐 읽은 뒤 JSON의 세 필드만 반환해요."""


@contextmanager
def local_model(settings_path: Path):
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    executable = Path(settings["ollama"])
    models = Path(settings["models"])
    family, tag = MODEL.split(":")
    installed = models / "manifests/registry.ollama.ai/library" / family / tag
    if not executable.is_file() or not installed.is_file():
        raise ValueError("Local farm story model is unavailable")

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    endpoint = f"http://127.0.0.1:{port}"
    opener = build_opener(ProxyHandler({}))
    environment = {
        **os.environ,
        "OLLAMA_HOST": f"127.0.0.1:{port}",
        "OLLAMA_MODELS": str(models),
        "OLLAMA_NO_CLOUD": "1",
    }
    with subprocess.Popen(
        [str(executable), "serve"], env=environment,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ) as server:
        try:
            for _ in range(40):
                if server.poll() is not None:
                    raise RuntimeError("Local model could not start")
                try:
                    with opener.open(f"{endpoint}/api/version", timeout=1) as response:
                        if json.load(response).get("version"):
                            break
                except (URLError, TimeoutError):
                    pass
                time.sleep(0.25)
            else:
                raise TimeoutError("Local model took too long to start")
            yield opener, endpoint
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    server.kill()


def sample_frames(clip: Path, duration: float, peak: float) -> list[str]:
    times = sorted({round(min(max(t, 0), duration - 0.1), 2)
                    for t in (duration * 0.15, peak - 1.25, peak + 1.25, duration * 0.85)})
    images = []
    capture = cv2.VideoCapture(str(clip))
    try:
        for seconds in times:
            capture.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
            ok, frame = capture.read()
            if not ok:
                continue
            height, width = frame.shape[:2]
            scale = min(1, 640 / max(width, height))
            if scale < 1:
                frame = cv2.resize(frame, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
            encoded, image = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 84])
            if encoded:
                images.append(base64.b64encode(image.tobytes()).decode("ascii"))
    finally:
        capture.release()
    if len(images) < 2:
        raise ValueError("Not enough images to describe the clip")
    return images


def validate_story(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or set(value) != set(FIELD_LENGTHS):
        raise ValueError("The model did not return the story fields")
    story = {}
    for key, (low, high) in FIELD_LENGTHS.items():
        if not isinstance(value[key], str):
            raise ValueError("The model returned non-text story content")
        line = " ".join(value[key].split())
        if (not low <= len(line) <= high or not line.rstrip(".!?").endswith("요")
                or UNSUPPORTED.search(line) or any(char in line for char in "<>")):
            raise ValueError(f"The model returned an unsuitable {key}")
        sentences = re.split(r"(?<=[.!?])\s+", line)
        if key == "body" and (len(sentences) < 3 or len(set(sentences)) != len(sentences)):
            raise ValueError("The story body needs distinct observations")
        story[key] = line
    return {"model": MODEL, **story}


def generate_story(clip: Path, analysis: dict, settings: Path) -> dict[str, str]:
    summary = analysis["summary"]
    images = sample_frames(clip, analysis["duration"], summary["peakTime"])
    place = summary["activeZoneLabel"]
    if summary["averageMotionPercent"] > 0:
        evidence = f"닭으로 검출된 영역만 비교했을 때 움직임이 가장 뚜렷했던 구역: {place}."
    else:
        evidence = "움직임 기록에서 두드러진 곳을 확인하기 어려웠다."
    payload = {
        "model": MODEL, "stream": False, "format": SCHEMA, "keep_alive": 0,
        "options": {"temperature": 0.2, "num_ctx": 6144, "num_predict": 720},
        "messages": [
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": f"같은 농장 영상에서 순서대로 뽑은 사진이다. {evidence}\n{json.dumps(SCHEMA, ensure_ascii=False)}",
             "images": images},
        ],
    }
    with local_model(settings) as (opener, endpoint):
        for attempt in range(2):
            request = Request(f"{endpoint}/api/chat", data=json.dumps(payload).encode(),
                              headers={"Content-Type": "application/json"}, method="POST")
            with opener.open(request, timeout=70) as response:
                result = json.load(response)
            try:
                return validate_story(json.loads(result["message"]["content"]))
            except ValueError:
                if attempt:
                    raise
                payload["options"]["temperature"] = 0.35
                payload["messages"][1]["content"] += (
                    "\n사진에서 확실히 보지 못한 행동은 빼고, 닭의 색이나 서 있는 자리처럼 직접 찾을 수 있는 단서를 세 문장에 나눠 써요."
                )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--analysis", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    args = parser.parse_args()
    analysis = json.loads(args.analysis.read_text(encoding="utf-8"))
    print(json.dumps(generate_story(args.video, analysis, args.runtime), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
