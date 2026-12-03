"""Generate a farm story with the Mac's signed-in Codex CLI."""

import base64
import binascii
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time


DISABLED_FEATURES = (
    "shell_tool", "apps", "plugins", "hooks", "browser_use",
    "computer_use", "multi_agent", "image_generation",
)
ENVIRONMENT_KEYS = ("HOME", "CODEX_HOME", "PATH", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE")


def codex_chat(executable: str, model: str, messages: list[dict], schema: dict, *, deadline: float) -> dict:
    if not Path(executable).is_absolute():
        raise ValueError("Codex CLI must be configured with an absolute path")
    if deadline <= time.monotonic():
        raise TimeoutError("Codex farm story timed out")

    prompt = "\n\n".join(message["content"] for message in messages)
    images = [image for message in messages for image in message.get("images", [])]
    environment = {key: os.environ[key] for key in ENVIRONMENT_KEYS if key in os.environ}

    with TemporaryDirectory(prefix="eggtrace-codex-story-") as directory:
        root = Path(directory)
        schema_path = root / "schema.json"
        schema_path.write_text(json.dumps(schema), encoding="utf-8")
        output_path = root / "story.json"
        command = [
            executable, "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
            "--skip-git-repo-check", "--sandbox", "read-only", "--model", model,
            "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
            "-c", "mcp_servers={}", "-c", "project_doc_max_bytes=0",
            "-c", "analytics.enabled=false", "-c", 'model_reasoning_effort="medium"',
            "-c", f"log_dir={json.dumps(str(root / 'logs'))}",
        ]
        for feature in DISABLED_FEATURES:
            command.extend(("--disable", feature))
        for index, encoded in enumerate(images):
            image_path = root / f"frame-{index + 1}.jpg"
            try:
                image = base64.b64decode(encoded, validate=True)
            except (binascii.Error, ValueError) as error:
                raise ValueError("Invalid farm story image") from error
            image_path.write_bytes(image)
            command.extend(("--image", str(image_path)))
        command.extend(("--output-schema", str(schema_path), "--output-last-message", str(output_path), "-"))

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Codex farm story timed out")
        try:
            process = subprocess.run(
                command, input=prompt, encoding="utf-8", cwd=root, env=environment,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=min(120, remaining),
            )
        except subprocess.TimeoutExpired:
            raise TimeoutError("Codex farm story timed out") from None
        except OSError:
            raise RuntimeError("Could not start Codex CLI for the farm story") from None
        if process.returncode != 0:
            raise RuntimeError("Codex CLI could not complete the farm story")

        try:
            with output_path.open("rb") as output:
                raw = output.read(16_385)
            if len(raw) > 16_384:
                raise ValueError("Codex CLI returned too much farm story JSON")
            value = json.loads(raw)
        except (OSError, ValueError):
            raise ValueError("Codex CLI did not return valid farm story JSON") from None
        if not isinstance(value, dict):
            raise ValueError("Codex CLI did not return a farm story object")
        return value
