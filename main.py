from __future__ import annotations

import asyncio
import base64
import os
import re
import time
from dataclasses import replace
from pathlib import Path

import astrbot.api.message_components as Comp
from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools, register

PLUGIN_ROOT = Path(__file__).resolve().parent

# Keep dependencies under the plugin package so AstrBot clears them on reload.
from .service.service_beatmap_preview import (
    PYTHON_RENDER_TIMEOUT_SECONDS,
    BeatmapPreviewService,
)
from .service.preview_request import CUSTOM_REQUEST_RE, parse_custom_request, parse_request
from .service.errors import ManiaMapAnalyserError
from .service.image_bid_recognizer import ImageBidRecognizer, FAILURE_TEXT

V_REQUEST_RE = re.compile(
    r"^\s*/(?P<command>预览|vgcl|vgc|vv|vp|vg|v)(?P<tail>.*)\s*$",
    re.IGNORECASE,
)

HELP_IMG = PLUGIN_ROOT / "help.png"


@register(
    "astrbot_plugin_osu_beatmap_preview",
    "xuan_yuan",
    "Generate osu! beatmap preview images and videos from beatmap id via osu-beatmap-preview Rust core.",
    "0.6.1",
)
class BeatmapPreviewPlugin(Star):
    """AstrBot 插件入口"""

    def __init__(self, context: Context, config: AstrBotConfig) -> None:
        super().__init__(context)
        self.config = config
        self.preview_service = BeatmapPreviewService(
            plugin_root=PLUGIN_ROOT,
            config=config,
            data_dir=StarTools.get_data_dir("astrbot_plugin_osu_beatmap_preview"),
        )
        self.max_image_queue_length = max(
            1, int(config.get("max_image_queue_length", 10))
        )
        self.max_video_queue_length = max(
            1, int(config.get("max_video_queue_length", 3))
        )
        self._image_render_semaphore = asyncio.Semaphore(1)
        self._video_render_semaphore = asyncio.Semaphore(1)
        self._image_queue_lock = asyncio.Lock()
        self._image_queue_size = 0
        self._video_queue_lock = asyncio.Lock()
        self._video_queue_size = 0
        self._core_download_task: asyncio.Task | None = None
        self.image_recognition_enabled = config.get("image_recognition_enabled", True)
        self.ocr_timeout_seconds = max(1, int(config.get("ocr_timeout_seconds", 20)))
        self.image_recognizer = ImageBidRecognizer(
            config.get("ocr_confidence_threshold", 0.9), config.get("ocr_debug", False)
        )
        self._ocr_task = None

    async def initialize(self) -> None:
        """AstrBot calls this after installation, load and reload; don't block it."""
        self._start_core_download(force=True)

    async def _download_core(self, *, force: bool) -> Path:
        start = time.monotonic()
        path = await asyncio.to_thread(self.preview_service.ensure_core, force=force)
        version = self.preview_service.core.version
        logger.info(f"核心检查/下载完成：{version}，耗时 {time.monotonic() - start:.1f} s")
        return path

    def _start_core_download(self, *, force: bool = False) -> asyncio.Task:
        if self._core_download_task is None or self._core_download_task.done():
            self._core_download_task = asyncio.create_task(
                self._download_core(force=force)
            )
            self._core_download_task.add_done_callback(self._log_core_download)
        return self._core_download_task

    @staticmethod
    def _log_core_download(task: asyncio.Task) -> None:
        if not task.cancelled() and (error := task.exception()) is not None:
            logger.error(f"核心下载/更新失败：{error}")

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def preview_beatmap(self, event: AstrMessageEvent):
        """统一处理 /v 系列谱面与回放预览，以及 /v-custom 指令。"""

        raw_text = event.message_obj.message_str
        custom_matched = CUSTOM_REQUEST_RE.match(raw_text)
        matched = custom_matched or V_REQUEST_RE.match(raw_text)
        if not matched:
            return

        if not custom_matched and matched.group("command").lower() == "v" and matched.group("tail").strip().lower() == "update":
            allowed_users = self.config.get("core_update_users", [])
            if allowed_users and str(event.get_sender_id()) not in {
                str(user).strip() for user in allowed_users
            }:
                yield self._reply_text(event, "你没有权限更新核心，请联系配置中允许的人员")
                return
            task = self._start_core_download(force=True)
            yield self._reply_text(event, "正在检查核心版本，完成前仍可使用旧核心" if self.preview_service.has_core() else "核心正在下载")
            try:
                await asyncio.shield(task)
            except Exception as exc:
                yield self._reply_text(event, f"核心更新失败：{exc}")
            else:
                version = self.preview_service.core.version
                yield self._reply_text(event, f"核心检查完成，当前版本 {version}")
            return

        core_missing = not self.preview_service.has_core()
        if core_missing:
            self._start_core_download()

        try:
            if custom_matched:
                request = parse_custom_request(custom_matched.group("tail") or "")
            else:
                request = parse_request(
                    command=matched.group("command"),
                    raw_tail=matched.group("tail"),
                    allow_missing_bid=any(
                        isinstance(part, Comp.Reply) for part in event.message_obj.message
                    ),
                )
        except ValueError as exc:
            yield self._reply_text(event, str(exc) + ("\n核心正在下载" if core_missing else ""))
            return

        if request.cli_args is None and (request.bid is None or request.is_replay):
            try:
                input_file = await asyncio.wait_for(
                    self._file_from_reply(event), timeout=60,
                )
                if input_file is not None:
                    request = replace(request, input_file=input_file)
                elif request.bid is None and request.score_id is None and (
                    request.user is None or any(
                        isinstance(part, Comp.Image)
                        for reply in event.message_obj.message if isinstance(reply, Comp.Reply)
                        for part in (reply.chain or [])
                    )
                ):
                    bid = await self._bid_from_reply(event)
                    if bid is not None:
                        request = replace(request, bid=bid)
            except asyncio.TimeoutError:
                yield self._reply_text(event, "引用文件获取超时，请稍后再试")
                return
            except ManiaMapAnalyserError as exc:
                yield self._reply_text(event, str(exc))
                return
            except Exception as exc:
                logger.warning("Reply input extraction failed (%s)", type(exc).__name__)
                yield self._reply_text(event, "引用内容获取失败：" + str(exc))
                return

        if (
            request.bid is None and request.input_file is None
            and not request.is_replay and request.cli_args is None
        ):
            yield event.chain_result([
                Comp.Reply(id=event.message_obj.message_id),
                Comp.Image.fromFileSystem(str(HELP_IMG)),
                *([Comp.Plain(text="核心正在下载")] if core_missing else []),
            ])
            return

        if core_missing:
            yield self._reply_text(event, "暂时无法渲染谱面，核心正在下载，请稍后重新发送命令")
            return

        is_video = request.fmt == "mp4"
        request_label = (
            "v-custom" if request.cli_args is not None
            else request.input_file or request.score_id or request.user or request.bid
        )
        queue_position = None
        if is_video:
            async with self._video_queue_lock:
                if self._video_queue_size < self.max_video_queue_length:
                    self._video_queue_size += 1
                    queue_position = self._video_queue_size

            if queue_position is None:
                yield self._reply_text(event, "视频渲染队列已满，请稍后再试")
                return
        else:
            async with self._image_queue_lock:
                if self._image_queue_size < self.max_image_queue_length:
                    self._image_queue_size += 1
                    queue_position = self._image_queue_size

            if queue_position is None:
                yield self._reply_text(event, "图片渲染队列已满，请稍后再试")
                return

        try:
            if is_video and request.full_video:
                yield self._reply_text(
                    event,
                    f"已加入视频渲染队列（{queue_position}/{self.max_video_queue_length}）",
                )

            t0 = time.monotonic()
            render_semaphore = (
                self._video_render_semaphore if is_video else self._image_render_semaphore
            )
            timeout_seconds = PYTHON_RENDER_TIMEOUT_SECONDS
            try:
                async with render_semaphore:
                    if request.cli_args is not None:
                        render_task = asyncio.to_thread(
                            self.preview_service.generate_custom,
                            request.cli_args,
                            timeout=timeout_seconds,
                        )
                    else:
                        render_task = asyncio.to_thread(
                            self.preview_service.generate_from_bid,
                            request.bid,
                            input_file=request.input_file,
                            score_id=request.score_id,
                            user=request.user,
                            score_select=request.score_select,
                            replay_mode=request.replay_mode,
                            include_fails=request.include_fails,
                            fmt=request.fmt,
                            convert=request.convert,
                            mods=request.mods,
                            time_points=request.time_points,
                            duration_time=request.duration_time,
                            no_cache=request.no_cache,
                            bg=request.bg,
                            config_profile=request.config_profile,
                            taiko_gap=request.taiko_gap,
                            gif_duration_ms=request.gif_duration_ms,
                            timeout=timeout_seconds,
                        )
                    result = await asyncio.wait_for(
                        render_task,
                        timeout=timeout_seconds,
                    )
                preview_path = result["preview-img"]
                if not preview_path or not Path(preview_path).exists():
                    raise FileNotFoundError("生成的预览文件不存在")
            except asyncio.TimeoutError:
                logger.warning(f"[{request_label}] 生成失败：超时（>{timeout_seconds}s）")
                yield self._reply_text(event, "谱面预览生成超时，请稍后再试")
                return
            except TimeoutError:
                logger.warning(f"[{request_label}] 生成失败：超时（>{timeout_seconds}s）")
                yield self._reply_text(event, "谱面预览生成超时，请稍后再试")
                return
            except Exception as exc:
                logger.error(f"[{request_label}] 生成失败：{exc}", exc_info=True)
                yield self._reply_text(event, "谱面预览生成失败：" + str(exc))
                return

            elapsed = time.monotonic() - t0
            size_kb = os.path.getsize(preview_path) / 1024
            logger.info(f"[{request_label}] 生成成功，耗时 {elapsed:.1f} s，文件：{Path(preview_path).name}（{size_kb:.1f} KB）")

            send_as_video = (
                Path(preview_path).suffix.lower() == ".mp4"
                if request.cli_args is not None else is_video
            )
            if send_as_video:
                video_data = await asyncio.to_thread(
                    self._encode_video_base64,
                    preview_path,
                )
                preview_component = Comp.Video(file=f"base64://{video_data}")
            else:
                preview_component = Comp.Image.fromFileSystem(preview_path)

            if send_as_video:
                yield event.chain_result([preview_component])
            else:
                yield event.chain_result([
                    Comp.Reply(id=event.message_obj.message_id),
                    preview_component,
                ])
        finally:
            if queue_position is not None and is_video:
                async with self._video_queue_lock:
                    self._video_queue_size -= 1
            elif queue_position is not None:
                async with self._image_queue_lock:
                    self._image_queue_size -= 1

    async def _file_from_reply(self, event):
        replies = [part for part in event.message_obj.message if isinstance(part, Comp.Reply)]
        if not replies:
            return None
        chain = await self._reply_chain(event, replies[0])
        files = [part for part in chain if isinstance(part, Comp.File)]
        if not files:
            return None
        if len(files) != 1:
            raise ValueError("请只引用一个谱面或回放文件")
        path = await files[0].get_file()
        if not path:
            raise ValueError("无法获取引用的文件，请重新上传后引用")
        return path

    async def _reply_chain(self, event, reply):
        if reply.chain:
            return reply.chain
        bot = getattr(event, "bot", None)
        if bot is None or not hasattr(bot, "call_action"):
            raise ManiaMapAnalyserError(FAILURE_TEXT)
        data = await bot.call_action(action="get_msg", message_id=reply.id)
        segments = data.get("message", [])
        if not isinstance(segments, list):
            raise ManiaMapAnalyserError(FAILURE_TEXT)
        chain = []
        for part in segments:
            fields = part.get("data", {})
            if part.get("type") == "image":
                chain.append(Comp.Image(file=fields.get("file"), url=fields.get("url", "")))
            elif part.get("type") == "file":
                name = fields.get("file_name") or fields.get("name") or fields.get("file") or ""
                url = fields.get("url") or ""
                path = fields.get("file") or ""
                if not url and path.startswith(("http://", "https://")):
                    url, path = path, ""
                if not url and fields.get("file_id"):
                    group_id = data.get("group_id") or event.get_group_id()
                    if group_id:
                        result = await bot.call_action(
                            action="get_group_file_url", group_id=int(group_id),
                            file_id=fields["file_id"],
                        )
                    else:
                        result = await bot.call_action(
                            action="get_private_file_url", file_id=fields["file_id"],
                        )
                    url = result.get("url") or ""
                    name = result.get("file_name") or result.get("name") or name
                chain.append(Comp.File(name=name, file=path, url=url))
        reply.chain = chain
        return chain

    async def _bid_from_reply(self, event):
        replies = [part for part in event.message_obj.message if isinstance(part, Comp.Reply)]
        if not replies:
            return None
        if not self.image_recognition_enabled:
            raise ManiaMapAnalyserError("图片识别未启用，请手动发送 /v <bid>。")
        if self._ocr_task is not None and not self._ocr_task.done():
            raise ManiaMapAnalyserError("图片识别任务正在进行，请稍后再试")
        self._ocr_task = asyncio.create_task(self._recognize_reply(event, replies[0]))
        # Shield keeps the task alive after timeout, so the busy guard remains valid.
        self._ocr_task.add_done_callback(lambda task: task.exception() if not task.cancelled() else None)
        try:
            return await asyncio.wait_for(asyncio.shield(self._ocr_task), self.ocr_timeout_seconds)
        except asyncio.TimeoutError as exc:
            raise ManiaMapAnalyserError("图片识别超时，请手动发送 /v <bid>。") from exc
        except ManiaMapAnalyserError:
            raise
        except Exception as exc:
            logger.warning("Yumu reply extraction failed (%s)", type(exc).__name__)
            raise ManiaMapAnalyserError(FAILURE_TEXT) from exc

    async def _recognize_reply(self, event, reply):
        chain = await self._reply_chain(event, reply)
        images = [part for part in chain if isinstance(part, Comp.Image)]
        if not images:
            return None
        if len(images) != 1:
            raise ManiaMapAnalyserError("请只引用一张 Yumu 成绩图")
        path = await images[0].convert_to_file_path()
        return await asyncio.to_thread(self.image_recognizer.recognize, path)

    @staticmethod
    def _reply_text(event: AstrMessageEvent, text: str):
        return event.chain_result(
            [
                Comp.Reply(id=event.message_obj.message_id),
                Comp.Plain(text=text),
            ]
        )

    @staticmethod
    def _encode_video_base64(path: str) -> str:
        return base64.b64encode(Path(path).read_bytes()).decode("ascii")
