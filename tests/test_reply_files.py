import asyncio
import importlib
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

from service.preview_request import COMMAND_TO_FMT
from service.service_beatmap_preview import BeatmapPreviewService


class FileArgumentTests(unittest.TestCase):
    def test_local_files_replace_bid_without_changing_options(self):
        service = BeatmapPreviewService(Path(tempfile.gettempdir()))
        for suffix, flag in ((".osu", "--osu-file"), (".osz", "--osz-file"), (".OSZ", "--osz-file")):
            with self.subTest(suffix=suffix):
                path = str(Path(tempfile.gettempdir()) / f"谱面 with spaces{suffix}")
                args = service.build_args(
                    None, input_file=path, fmt="mp4", mods=("dt",),
                    time_points=("30",), duration_time=20,
                )
                self.assertEqual(args[1:3], [flag, path])
                self.assertNotIn("--bid", args)
                self.assertIn("--fmt", args)
                self.assertIn("mp4", args)
                self.assertIn("--mod", args)
                self.assertIn("dt", args)
                self.assertIn("--duration-time", args)

    def test_unknown_file_extension_is_left_to_core(self):
        service = BeatmapPreviewService(Path(tempfile.gettempdir()))
        args = service.build_args(None, input_file="input.zip")
        self.assertEqual(args[1:3], ["--osu-file", "input.zip"])

    def test_online_bid_arguments_are_unchanged(self):
        service = BeatmapPreviewService(Path(tempfile.gettempdir()))
        self.assertEqual(service.build_args(" 5170433 ")[1:3], ["--bid", "5170433"])


class ReplyFileTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if importlib.util.find_spec("astrbot") is None:
            raise unittest.SkipTest("AstrBot is required for message-entry integration tests")
        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root.parent))
        cls.main = importlib.import_module(f"{root.name}.main")

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "谱面 with spaces.osu"
        self.path.write_text("upstream handles the contents", encoding="utf-8")
        self.preview = Path(self.directory.name) / "preview.png"
        self.preview.write_bytes(b"preview")
        self.plugin = object.__new__(self.main.BeatmapPreviewPlugin)
        self.plugin.config = {}
        self.plugin.image_recognition_enabled = False
        self.plugin.max_image_queue_length = self.plugin.max_video_queue_length = 3
        self.plugin._image_queue_size = self.plugin._video_queue_size = 0
        self.plugin._image_queue_lock = asyncio.Lock()
        self.plugin._video_queue_lock = asyncio.Lock()
        self.plugin._image_render_semaphore = asyncio.Semaphore(1)
        self.plugin._video_render_semaphore = asyncio.Semaphore(1)
        self.plugin.preview_service = Mock()
        self.plugin.preview_service.has_core.return_value = True
        self.plugin.preview_service.generate_from_bid.return_value = {"preview-img": str(self.preview)}
        self.plugin.preview_service.generate_custom.return_value = {"preview-img": str(self.preview)}
        self.event = SimpleNamespace(
            message_obj=SimpleNamespace(
                message_str="/v", message_id="new",
                message=[self.main.Comp.Reply(id="old", chain=[
                    self.main.Comp.File(name=self.path.name, file=str(self.path)),
                ])],
            ),
            chain_result=lambda chain: chain,
            get_group_id=lambda: "123",
        )

    async def render(self, command):
        self.event.message_obj.message_str = command
        return [result async for result in self.plugin.preview_beatmap(self.event)]

    async def test_all_commands_forward_file_even_with_ocr_disabled(self):
        for command in COMMAND_TO_FMT:
            with self.subTest(command=command):
                await self.render(f"/{command}")
                args = self.plugin.preview_service.generate_from_bid.call_args
                self.assertIsNone(args.args[0])
                self.assertEqual(args.kwargs["input_file"], str(self.path))
                self.assertEqual(args.kwargs["fmt"], COMMAND_TO_FMT[command])
        self.assertEqual(self.plugin._image_queue_size, 0)
        self.assertEqual(self.plugin._video_queue_size, 0)

    async def test_file_options_preserved_and_core_errors_returned(self):
        await self.render("/vp:3 +4k+dt t=10+30 --no-cache")
        args = self.plugin.preview_service.generate_from_bid.call_args.kwargs
        self.assertEqual(args["convert"], "mania")
        self.assertEqual(args["mods"], ("4k", "dt"))
        self.assertEqual(args["duration_time"], 20)
        self.assertTrue(args["no_cache"])
        self.plugin.preview_service.generate_from_bid.side_effect = RuntimeError("upstream: osu video unavailable")
        results = await self.render("/vv")
        self.assertIn("upstream: osu video unavailable", results[-1][1].text)

    async def test_explicit_bid_and_custom_command_skip_file_download(self):
        with patch.object(self.main.Comp.File, "get_file", new_callable=AsyncMock) as get_file:
            await self.render("/v 5170433")
            args = self.plugin.preview_service.generate_from_bid.call_args
            self.assertEqual(args.args[0], "5170433")
            self.assertIsNone(args.kwargs["input_file"])
            await self.render("/v-custom --bid 5170433")
            self.plugin.preview_service.generate_custom.assert_called_once()
            get_file.assert_not_awaited()

    async def test_raw_reply_resolves_group_and_private_file_urls(self):
        for group_id in ("123", ""):
            with self.subTest(group_id=group_id):
                self.event.get_group_id = lambda: group_id
                self.event.message_obj.message = [self.main.Comp.Reply(id="raw")]
                self.event.bot = SimpleNamespace(call_action=AsyncMock(side_effect=[
                    {"message": [{"type": "file", "data": {"file_id": "remote-id", "file": "map.osz"}}]},
                    {"url": "https://example.invalid/map.osz"},
                ]))
                with patch.object(self.main.Comp.File, "get_file", AsyncMock(return_value=str(self.path))):
                    self.assertEqual(await self.plugin._file_from_reply(self.event), str(self.path))
                calls = self.event.bot.call_action.await_args_list
                self.assertEqual(calls[0], call(action="get_msg", message_id="raw"))
                expected = {"action": "get_group_file_url", "group_id": 123} if group_id else {"action": "get_private_file_url"}
                self.assertEqual(calls[1], call(**expected, file_id="remote-id"))

    async def test_direct_url_and_local_path_reply_segments(self):
        for fields in (
            {"name": "map.osz", "url": "https://example.invalid/map.osz"},
            {"file_name": "map.osz", "file": "https://example.invalid/map.osz"},
            {"name": self.path.name, "file": str(self.path)},
        ):
            with self.subTest(fields=fields):
                reply = self.main.Comp.Reply(id="raw")
                self.event.bot = SimpleNamespace(call_action=AsyncMock(return_value={
                    "message": [{"type": "file", "data": fields}],
                }))
                chain = await self.plugin._reply_chain(self.event, reply)
                self.assertEqual(len(chain), 1)
                self.assertIsInstance(chain[0], self.main.Comp.File)
                await self.plugin._reply_chain(self.event, reply)
                self.event.bot.call_action.assert_awaited_once()

    async def test_multiple_files_and_unavailable_file_report_errors(self):
        reply = self.event.message_obj.message[0]
        reply.chain.append(self.main.Comp.File(name="other.osz", file=str(self.path)))
        results = await self.render("/v")
        self.assertIn("只引用一个", results[-1][1].text)
        self.plugin.preview_service.generate_from_bid.assert_not_called()
        reply.chain = [self.main.Comp.File(name="missing.osu")]
        results = await self.render("/v")
        self.assertIn("无法获取引用的文件", results[-1][1].text)
        self.plugin.preview_service.generate_from_bid.assert_not_called()

    async def test_image_reply_still_uses_ocr_without_fetching_twice(self):
        self.plugin.image_recognition_enabled = True
        self.plugin.ocr_timeout_seconds = 1
        self.plugin._ocr_task = None
        self.plugin.image_recognizer = Mock()
        self.plugin.image_recognizer.recognize.return_value = "5170433"
        self.event.message_obj.message = [self.main.Comp.Reply(id="image")]
        self.event.bot = SimpleNamespace(call_action=AsyncMock(return_value={
            "message": [{"type": "image", "data": {"file": "image", "url": "https://example.invalid/card.png"}}],
        }))
        with patch.object(self.main.Comp.Image, "convert_to_file_path", AsyncMock(return_value=str(self.path))):
            await self.render("/vg +dt")
        self.event.bot.call_action.assert_awaited_once()
        self.assertEqual(self.plugin.preview_service.generate_from_bid.call_args.args[0], "5170433")

    async def test_single_osr_file_works_with_all_commands_and_video_defaults(self):
        path = self.path.with_suffix(".OSR")
        path.write_bytes(b"upstream reads the replay")
        self.event.message_obj.message = [self.main.Comp.Reply(id="osr", chain=[
            self.main.Comp.File(name=path.name, file=str(path)),
        ])]
        for command in COMMAND_TO_FMT:
            with self.subTest(command=command):
                await self.render(f"/{command}")
                args = self.plugin.preview_service.generate_from_bid.call_args
                self.assertIsNone(args.args[0])
                self.assertEqual(args.kwargs["input_file"], str(path))
                self.assertEqual(args.kwargs["fmt"], COMMAND_TO_FMT[command])
                if command == "vv":
                    self.assertEqual(args.kwargs["time_points"], ("preview",))
                    self.assertEqual(args.kwargs["duration_time"], 30.0)

    async def test_online_sources_work_for_all_commands_without_reply(self):
        self.event.message_obj.message = []
        for command in COMMAND_TO_FMT:
            for source, field, value in (
                ("score=6086051920", "score_id", "6086051920"),
                ('user="Player Name"', "user", "Player Name"),
            ):
                with self.subTest(command=command, source=source):
                    await self.render(f"/{command}:3 {source}")
                    args = self.plugin.preview_service.generate_from_bid.call_args
                    self.assertIsNone(args.args[0])
                    self.assertEqual(args.kwargs[field], value)
                    self.assertEqual(args.kwargs["convert"], "mania")
                    self.assertEqual(args.kwargs["fmt"], COMMAND_TO_FMT[command])
                    if command == "vv":
                        self.assertEqual(args.kwargs["time_points"], ("preview",))
                        self.assertEqual(args.kwargs["duration_time"], 30.0)

    async def test_player_query_can_take_bid_from_image_but_score_query_skips_ocr(self):
        self.plugin.image_recognition_enabled = True
        self.plugin.ocr_timeout_seconds = 1
        self.plugin._ocr_task = None
        self.plugin.image_recognizer = Mock()
        self.plugin.image_recognizer.recognize.return_value = "5170433"
        self.event.message_obj.message = [self.main.Comp.Reply(id="image", chain=[
            self.main.Comp.Image.fromFileSystem(str(self.path)),
        ])]
        with patch.object(self.main.Comp.Image, "convert_to_file_path", AsyncMock(return_value=str(self.path))):
            await self.render('/vv:3 user="Player Name" --recent --include-fails')
        args = self.plugin.preview_service.generate_from_bid.call_args
        self.assertEqual(args.args[0], "5170433")
        self.assertEqual(args.kwargs["user"], "Player Name")
        self.assertEqual(args.kwargs["score_select"], "recent")
        self.assertTrue(args.kwargs["include_fails"])
        self.plugin.image_recognizer.recognize.reset_mock()
        await self.render("/vg score=6086051920")
        self.plugin.image_recognizer.recognize.assert_not_called()
        args = self.plugin.preview_service.generate_from_bid.call_args
        self.assertIsNone(args.args[0])
        self.assertEqual(args.kwargs["score_id"], "6086051920")
        await self.render('/vv 4903207 user="Player Name"')
        self.plugin.image_recognizer.recognize.assert_not_called()
        self.assertEqual(self.plugin.preview_service.generate_from_bid.call_args.args[0], "4903207")

    async def test_replay_source_conflicts_and_mods_reach_the_renderer(self):
        path = self.path.with_suffix(".osr")
        path.write_bytes(b"replay")
        self.event.message_obj.message = [self.main.Comp.Reply(id="osr", chain=[
            self.main.Comp.File(name=path.name, file=str(path)),
        ])]
        await self.render('/vg:2 score=6086051920 user="Player Name" +dt')
        args = self.plugin.preview_service.generate_from_bid.call_args.kwargs
        self.assertEqual(args["score_id"], "6086051920")
        self.assertEqual(args["user"], "Player Name")
        self.assertEqual(args["input_file"], str(path))
        self.assertEqual(args["mods"], ("dt",))


if __name__ == "__main__":
    unittest.main()
