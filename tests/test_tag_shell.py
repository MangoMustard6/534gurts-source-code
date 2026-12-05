import sys
import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import bot.tags.cog as tag_cog
from bot.tags.engines.bash_engine import BashEngine
from bot.tags.parser import parse


class ShellTagParsingTests(unittest.TestCase):
    def test_sh_block_resolves_tag_vars_and_preserves_bash_vars(self):
        text, blocks = parse(
            r"{sh:printf '%s' \"${FILE_1##*.}\"; echo {username}}",
            {"username": "Ada"},
        )

        self.assertEqual(text, "")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["engine"], "bash")
        self.assertIn("${FILE_1##*.}", blocks[0]["content"])
        self.assertIn("Ada", blocks[0]["content"])


class ShellTagExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_cannot_run_shell_from_non_owner_authored_tag(self):
        ctx = SimpleNamespace(author=SimpleNamespace(id=42))
        fake_bot = SimpleNamespace(owner_ids={42})

        with patch.dict(sys.modules, {"bot.ihtx_bot": fake_bot}):
            result = await BashEngine().execute(
                "echo should-not-run",
                ctx,
                {"tag_owner_id": 99},
            )

        self.assertEqual(
            result.error,
            "bash: only bot-owner-authored tags may run shell code",
        )

    async def test_non_owner_cannot_run_shell_from_owner_authored_tag(self):
        ctx = SimpleNamespace(author=SimpleNamespace(id=99))
        fake_bot = SimpleNamespace(owner_ids={42})

        with patch.dict(sys.modules, {"bot.ihtx_bot": fake_bot}):
            result = await BashEngine().execute(
                "echo should-not-run",
                ctx,
                {"tag_owner_id": 42},
            )

        self.assertEqual(result.error, "bash: restricted to bot owners")

    async def test_owner_tag_can_run_shell_and_find_installed_binaries(self):
        ctx = SimpleNamespace(author=SimpleNamespace(id=42))
        fake_bot = SimpleNamespace(owner_ids={42})

        with patch.dict(sys.modules, {"bot.ihtx_bot": fake_bot}):
            result = await BashEngine().execute(
                "type -P ffmpeg",
                ctx,
                {"tag_owner_id": 42},
            )

        self.assertFalse(result.error)
        self.assertIn("/ffmpeg", result.text)


class ParallelTagExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_independent_engines_execute_concurrently(self):
        class SlowEngine:
            async def execute(self, content, ctx, tag_ctx):
                await asyncio.sleep(0.05)
                return SimpleNamespace(
                    error=None,
                    files=[],
                    text=content,
                    embed=None,
                )

        fake_engines = {
            "bash": SlowEngine(),
            "ffmpeg": SlowEngine(),
        }
        old_engines = tag_cog.engines
        tag_cog.engines = SimpleNamespace(
            get=lambda name: fake_engines.get(name)
        )
        try:
            started = time.monotonic()
            files, embeds, texts, errors = await tag_cog._execute_engine_blocks(
                [
                    {"engine": "bash", "content": "one"},
                    {"engine": "ffmpeg", "content": "two"},
                ],
                SimpleNamespace(),
                {},
            )
            elapsed = time.monotonic() - started
        finally:
            tag_cog.engines = old_engines

        self.assertEqual(files, [])
        self.assertEqual(embeds, [])
        self.assertEqual(texts, ["one", "two"])
        self.assertEqual(errors, [])
        self.assertLess(elapsed, 0.09)


if __name__ == "__main__":
    unittest.main()
