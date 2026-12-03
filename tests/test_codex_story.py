import base64
import json
import os
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch

from tools.codex_story import codex_chat


class CodexStoryTests(unittest.TestCase):
    executable = "/fake/path/codex"
    model = "gpt-6.2-astra"
    schema = {"type": "object", "properties": {"issue": {"type": "string"}}}

    def test_uses_isolated_cli_with_ordered_frames_and_a_strict_schema(self):
        images = [b"first JPEG", b"second JPEG"]
        messages = [
            {"role": "system", "content": "촬영된 장면만 설명해요."},
            {"role": "user", "content": "첫 장과 마지막 장", "images": [base64.b64encode(i).decode() for i in images]},
        ]

        def fake_run(command, **options):
            self.assertEqual(command[:2], [self.executable, "exec"])
            self.assertIn("--ephemeral", command)
            self.assertIn("--ignore-user-config", command)
            self.assertEqual(command[command.index("--sandbox") + 1], "read-only")
            self.assertEqual(command[command.index("--model") + 1], self.model)
            self.assertEqual(command[-1], "-")
            self.assertNotIn("촬영된 장면만 설명해요.", command)
            self.assertEqual(options["input"], "촬영된 장면만 설명해요.\n\n첫 장과 마지막 장")
            self.assertEqual(options["env"]["CODEX_HOME"], "/fake/codex-home")
            self.assertNotIn("OPENAI_API_KEY", options["env"])
            self.assertEqual(options["stdout"], subprocess.DEVNULL)
            self.assertEqual(options["stderr"], subprocess.DEVNULL)
            paths = [Path(command[index + 1]) for index, value in enumerate(command) if value == "--image"]
            self.assertEqual([path.read_bytes() for path in paths], images)
            self.assertTrue(all(path.parent == options["cwd"] for path in paths))
            schema_path = Path(command[command.index("--output-schema") + 1])
            self.assertEqual(json.loads(schema_path.read_text()), self.schema)
            output_path = Path(command[command.index("--output-last-message") + 1])
            output_path.write_text('{"issue":""}', encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)

        environment = {"CODEX_HOME": "/fake/codex-home", "OPENAI_API_KEY": "discard-me"}
        with patch.dict(os.environ, environment), patch("tools.codex_story.subprocess.run", side_effect=fake_run) as run:
            result = codex_chat(self.executable, self.model, messages, self.schema, deadline=time.monotonic() + 33)
        self.assertEqual(result, {"issue": ""})
        self.assertLessEqual(run.call_args.kwargs["timeout"], 33)
        self.assertFalse(run.call_args.kwargs["cwd"].exists())

    def test_rejects_malformed_and_nonobject_output(self):
        for value in ("```json\n{}\n```", "[]", '{"issue":"', "{} " + " " * 16_384):
            with self.subTest(value=value[:15]):
                def fake_run(command, **options):
                    Path(command[-2]).write_text(value, encoding="utf-8")
                    return subprocess.CompletedProcess(command, 0)

                with patch("tools.codex_story.subprocess.run", side_effect=fake_run):
                    with self.assertRaises(ValueError):
                        codex_chat(self.executable, self.model, [], self.schema, deadline=time.monotonic() + 2)

    def test_times_out_without_running_when_the_deadline_already_passed(self):
        with patch("tools.codex_story.subprocess.run") as run:
            with self.assertRaises(TimeoutError):
                codex_chat(self.executable, self.model, [], self.schema, deadline=time.monotonic() - 1)
        run.assert_not_called()

    def test_cleans_frames_when_codex_times_out(self):
        with patch("tools.codex_story.subprocess.run", side_effect=subprocess.TimeoutExpired("codex", 1)) as run:
            with self.assertRaises(TimeoutError):
                codex_chat(self.executable, self.model, [], self.schema, deadline=time.monotonic() + 2)
        self.assertFalse(run.call_args.kwargs["cwd"].exists())


if __name__ == "__main__":
    unittest.main()
