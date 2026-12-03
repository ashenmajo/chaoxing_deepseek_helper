import time
import threading
from config import AppConfig
from core.browser_manager import BrowserManager
from core.chaoxing_controller import ChaoxingController
from core.deepseek_controller import DeepSeekController
from core.event_bus import manager
from core.connection_recovery import BrowserDisconnected, is_connection_error
from core.font_decoder import CxSecretFontDecodeError
from playwright.sync_api import sync_playwright, Browser, BrowserContext


class AutomationWorker(threading.Thread):
    """
    Background worker thread running Xuexitong and DeepSeek automation loop.
    Broadcasts real-time events to the web frontend via event_bus.
    """

    def __init__(self, config: AppConfig):
        super().__init__(daemon=True)
        self.config = config
        self._is_running = True
        self._is_paused = False
        self.is_active = True
        self.reconnecting = False
        self._stop_event = threading.Event()
        self._browser = None
        self._recovering = False
        self._section_identity = None
        self._visited_cards = set()
        self._pending_submission = None
        self._page_url = None
        self._session_recovered = False

    def stop(self):
        self._is_running = False
        self._is_paused = False
        self.is_active = False
        self._stop_event.set()

    def pause(self):
        self._is_paused = True

    def resume(self):
        self._is_paused = False

    def log(self, message: str, level: str = "info"):
        manager.broadcast("log", {"message": message, "level": level})

    def _publish_video_progress(self, progress, last_pct):
        """Publish once whenever the integer video percentage changes."""
        if progress and isinstance(progress.get('playbackRate'), (int, float)):
            speed_state = (progress['playbackRate'], progress.get('requestedSpeed', self.config.video_speed),
                           progress.get('speedReason', ''))
            if speed_state != getattr(self, '_last_video_speed_state', None):
                self._last_video_speed_state = speed_state
                actual, requested, reason = speed_state
                manager.broadcast('video_speed', {'actual': actual, 'requested': requested, 'reason': reason})
                self.log(f"视频实际倍速: {actual:g}x（设置: {requested:g}x）" + (f"，{reason}" if reason else ''))
        if not progress or progress.get("duration", 0) <= 0:
            return last_pct

        current = max(0.0, float(progress.get("currentTime", 0) or 0))
        duration = float(progress["duration"])
        pct = min(100, max(0, int((current / duration) * 100)))
        if pct == last_pct:
            return last_pct

        current_sec = int(current)
        duration_sec = int(duration)
        manager.broadcast(
            "progress",
            {
                "type": "video",
                "current": current_sec,
                "duration": duration_sec,
                "pct": pct,
            },
        )
        self.log(
            f"视频播放中: {current_sec}s / {duration_sec}s ({pct}%)",
            "info",
        )
        return pct

    RECONNECT_TIMEOUT = 120.0

    def _check_connection(self):
        if self._browser is not None and not self._browser.is_connected():
            raise BrowserDisconnected("浏览器控制连接已断开")

    def run(self):
        """Reattach to existing pages after transport loss without restarting Chrome."""
        recovery_started = None
        retry_delay = 1.0
        try:
            while self._is_running:
                try:
                    self._browser = None
                    self._run_session()
                    break
                except Exception as exc:
                    if not is_connection_error(exc):
                        raise
                    if not self._is_running:
                        break
                    if getattr(self, '_session_recovered', False):
                        recovery_started = None
                        retry_delay = 1.0
                        self._session_recovered = False
                    if recovery_started is None:
                        recovery_started = time.monotonic()
                        self.log("浏览器连接中断，正在自动重连；将保留当前章节与标签进度。", "warning")
                    if time.monotonic() - recovery_started >= self.RECONNECT_TIMEOUT:
                        manager.broadcast("finished", {"success": False,
                            "message": "自动重连超时，请确认调试浏览器仍然打开，然后重新开始。"})
                        break
                    self._recovering = self.reconnecting = True
                    manager.broadcast("status", {"status": "浏览器连接中断，正在自动重连..."})
                    if self._stop_event.wait(retry_delay):
                        break
                    retry_delay = min(retry_delay * 2, 5.0)
        except Exception as exc:
            message = f"运行时发生异常: {exc}"
            self.log(message, "error")
            manager.broadcast("finished", {"success": False, "message": message})
        finally:
            self.reconnecting = False
            self.is_active = False

    def _run_session(self):

        self.log("启动自动化任务引擎...", "info")
        manager.broadcast("status", {"status": "正在连接浏览器调试端口..."})
        port = self.config.cdp_port

        # 1. Check if browser CDP port is alive
        if not BrowserManager.is_cdp_alive(port):
            raise BrowserDisconnected(f"调试端口 {port} 暂不可用")

        self.log(
            f"🔌 成功检测到 CDP 端口 {port}，正在建立 Playwright 控制连接...", "info"
        )

        try:
            with sync_playwright() as p:
                try:
                    browser: Browser = p.chromium.connect_over_cdp(
                        BrowserManager.get_cdp_endpoint(port), timeout=10000
                    )
                except Exception as exc:
                    raise BrowserDisconnected(f"连接调试浏览器失败: {exc}") from exc
                self._browser = browser
                if not browser.contexts:
                    self.log("❌ 未检测到活跃的浏览器上下文！", "error")
                    manager.broadcast(
                        "finished",
                        {"success": False, "message": "未检测到活跃的浏览器上下文"},
                    )
                    self.is_active = False
                    return

                context: BrowserContext = browser.contexts[0]
                chaoxing_ctrl = ChaoxingController(context)
                deepseek_ctrl = DeepSeekController(context)

                # Locate Chaoxing page
                cx_page = chaoxing_ctrl.find_page(preferred_url=self._page_url)
                self._check_connection()
                if not cx_page and self._recovering:
                    raise BrowserDisconnected("正在等待原课程页面恢复")
                if not cx_page and not self._recovering:
                    self.log(
                        "⚠️ 未在已连接的浏览器中检测到学习通页面，尝试为你自动打开学习通首页...",
                        "warning",
                    )
                    try:
                        new_p = context.new_page()
                        new_p.goto("https://i.chaoxing.com")
                        self.log(
                            "ℹ已为你打开学习通页面，正在等待页面进入课程章节...",
                            "info",
                        )
                        for _ in range(8):
                            time.sleep(1)
                            cx_page = chaoxing_ctrl.find_page()
                            if cx_page:
                                break
                    except Exception:
                        pass

                if not cx_page:
                    self.log(
                        "❌ 未在浏览器中检测到【超星学习通】课程章节页，请在调试浏览器中打开课程章节学习页面后再试！",
                        "error",
                    )
                    manager.broadcast(
                        "finished", {"success": False, "message": "未找到学习通页面"}
                    )
                    self.is_active = False
                    return

                course_name = chaoxing_ctrl.get_course_title()
                self.log(f"🎓 成功绑定学习通页面: 《{course_name}》", "success")
                chaoxing_ctrl.inject_anti_pause_shield(
                    logger=lambda m: self.log(m, "info")
                )

                # Verify DeepSeek tab if in web mode
                if self.config.deepseek_mode == "web":
                    self.log("正在定位已打开的 DeepSeek 网页端...", "info")
                    try:
                        ds_page = deepseek_ctrl.find_or_open_page()
                        self.log(f"成功绑定 DeepSeek 页面: {ds_page.url}", "success")
                    except Exception as e:
                        self.log(
                            f"⚠️ 定位 DeepSeek 页面异常: {e}，将在答题时自动重试打开。",
                            "warning",
                        )

                # Auto-navigate to the earliest unfinished chapter to prevent repeating completed chapters
                if not self._recovering or self._section_identity is None:
                    try:
                        chaoxing_ctrl.navigate_to_first_unfinished_chapter(
                            logger=lambda m: self.log(m, "info")
                        )
                    except Exception as e:
                        self._check_connection()
                        self.log(f"⚠️ 定位未完成章节异常: {e}", "warning")
                else:
                    self.log("浏览器已重新连接，继续检查当前章节任务。", "success")
                    chaoxing_ctrl.set_allow_pause(self._is_paused)
                self._session_recovered = self._recovering
                self.reconnecting = False

                # Main automation loop
                chapter_count = 0
                completed_successfully = True
                completion_message = "自动化任务执行完成"
                while self._is_running:
                    self._check_connection()
                    # Check pause state
                    if self._is_paused:
                        chaoxing_ctrl.set_allow_pause(True)
                        while self._is_paused and self._is_running:
                            cx_page.wait_for_timeout(250)
                            self._check_connection()
                            manager.broadcast("status", {"status": "任务已暂停"})
                            time.sleep(0.5)
                        if self._is_running:
                            chaoxing_ctrl.set_allow_pause(False)

                    if not self._is_running:
                        break

                    # Ensure active page is strictly on studentstudy page
                    if (
                        not cx_page
                        or cx_page.is_closed()
                        or "studentstudy" not in (cx_page.url or "")
                    ):
                        cx_page = chaoxing_ctrl.find_page()
                        if not cx_page:
                            self.log("⚠️ 正在重新定位学习通课程学习页面...", "info")
                            time.sleep(2)
                            cx_page = chaoxing_ctrl.find_page()

                    chapter_count += 1
                    cur_chapter = chaoxing_ctrl.get_current_chapter_title()
                    if not cur_chapter:
                        cur_chapter = f"第 {chapter_count} 个任务节点"

                    manager.broadcast("chapter", {"title": cur_chapter})
                   # manager.broadcast("status", {"status": f"正在学习: {cur_chapter}"})
                    self.log(f"开始学习章节: {cur_chapter}", "info")
                    self._page_url = cx_page.url
                    identity = (cx_page.url, cur_chapter)
                    if identity != self._section_identity:
                        if self._pending_submission is not None:
                            manager.broadcast("finished", {"success": False,
                                "message": "提交时连接中断且页面章节已变化，请人工确认提交结果。"})
                            return
                        self._section_identity = identity
                        self._visited_cards.clear()

                    # Every content tab belongs to this section, regardless of its label.
                    # Allow the tab strip itself to load before choosing the legacy path.
                    for _ in range(20):
                        if not self._is_running or chaoxing_ctrl.get_task_cards():
                            break
                        cx_page.wait_for_timeout(250)
                    visited_cards = self._visited_cards
                    while self._is_running:
                        self._check_connection()
                        if self._is_paused:
                            chaoxing_ctrl.set_allow_pause(True)
                            while self._is_paused and self._is_running:
                                cx_page.wait_for_timeout(250)
                                self._check_connection()
                                time.sleep(0.5)
                            if self._is_running:
                                chaoxing_ctrl.set_allow_pause(False)
                        if not self._is_running:
                            break
                        cards = chaoxing_ctrl.get_task_cards()
                        current_card = None
                        if cards:
                            current_card = next((card for card in cards
                                                 if card["key"] not in visited_cards), None)
                            if current_card is None:
                                break
                            self.log(
                                f"正在处理本节第 {current_card['index'] + 1}/{len(cards)} 个标签：【{current_card['title']}】",
                                "info",
                            )
                            if not chaoxing_ctrl.select_task_card(
                                current_card, logger=lambda m: self.log(m, "info")
                            ):
                                self._check_connection()
                                completed_successfully = False
                                completion_message = "本节任务标签内容未加载完成，已停止切章，请检查当前页面。"
                                self.log(completion_message, "warning")
                                break
                        elif visited_cards:
                            self._check_connection()
                            completed_successfully = False
                            completion_message = "本节任务标签列表暂不可用，已停止切章，请检查当前页面。"
                            self.log(completion_message, "warning")
                            break

                        # Step A: Check and watch videos
                        video_frames = chaoxing_ctrl.find_video_frames()
                        self._check_connection()
                        if video_frames:
                            self.log(
                                f"检测到 {len(video_frames)} 个视频任务点，开始自动播放...",
                                "info",
                            )
                            for idx, v_frame in enumerate(video_frames):
                                if chaoxing_ctrl.is_video_task_completed(v_frame):
                                    self.log(
                                        f"✅ 第 {idx + 1} 个视频任务点已由平台标记为【已完成】，跳过播放。",
                                        "success",
                                    )
                                    continue

                                self.log(
                                    f"▶ 正在播放第 {idx + 1}/{len(video_frames)} 个视频 (倍速: {self.config.video_speed}x, 静音: {self.config.video_mute})",
                                    "info",
                                )
                                last_progress_pct = None
                                self._last_video_speed_state = None
                                while self._is_running:
                                    self._check_connection()
                                    if self._is_paused:
                                        chaoxing_ctrl.set_allow_pause(True)
                                        while self._is_paused and self._is_running:
                                            cx_page.wait_for_timeout(250)
                                            self._check_connection()
                                            time.sleep(0.5)
                                        if self._is_running:
                                            chaoxing_ctrl.set_allow_pause(False)

                                    if not self._is_running:
                                        break

                                    # Active check if platform has marked task point finished
                                    if chaoxing_ctrl.is_video_task_completed(v_frame):
                                        self.log(
                                            f"✅ 第 {idx + 1} 个视频任务点已由平台标记为【已完成】！",
                                            "success",
                                        )
                                        time.sleep(1.0)
                                        break

                                    try:
                                        if v_frame.is_detached():
                                            new_v_frames = chaoxing_ctrl.find_video_frames()
                                            if new_v_frames:
                                                v_frame = new_v_frames[0]
                                            elif chaoxing_ctrl.is_video_task_completed(
                                                v_frame
                                            ):
                                                self.log(
                                                    f"✅ 第 {idx + 1} 个视频任务点已完成！",
                                                    "success",
                                                )
                                                break

                                        is_done = chaoxing_ctrl.handle_video(
                                            v_frame,
                                            speed=self.config.video_speed,
                                            mute=self.config.video_mute,
                                            logger=lambda m: self.log(m, "info"),
                                        )
                                        if is_done:
                                            self.log(
                                                f"✅ 第 {idx + 1} 个视频播放完成！",
                                                "success",
                                            )
                                            time.sleep(1.5)
                                            break

                                        progress = chaoxing_ctrl.get_video_progress(v_frame)
                                        last_progress_pct = self._publish_video_progress(
                                            progress, last_progress_pct
                                        )
                                    except Exception as e:
                                        self._check_connection()
                                        if is_connection_error(e):
                                            raise
                                        err_str = str(e).lower()
                                        if "detached" in err_str or "closed" in err_str:
                                            new_v_frames = chaoxing_ctrl.find_video_frames()
                                            if new_v_frames:
                                                v_frame = new_v_frames[0]
                                                continue
                                            if chaoxing_ctrl.is_video_task_completed(
                                                v_frame
                                            ):
                                                self.log(
                                                    f"✅ 第 {idx + 1} 个视频任务点已完成！",
                                                    "success",
                                                )
                                                break
                                        self.log(f"⚠️ 视频循环异常: {e}", "warning")

                                    time.sleep(1.0)
                        else:
                            self.log(
                                "ℹ本小节未检测到视频任务点，或视频已在其它选项卡中。",
                                "info",
                            )

                        if not self._is_running:
                            break

                        # Step B: Check and handle chapter test / quiz
                        quiz_pending = False
                        # Cards are traversed explicitly; do not jump to the first quiz tab.
                        switched_tab = bool(current_card and current_card.get("is_quiz"))
                        if current_card is None:
                            switched_tab = chaoxing_ctrl.switch_to_quiz_tab(
                                logger=lambda m: self.log(m, "info")
                            )
                            if switched_tab:
                                time.sleep(2.0)

                        # Poll for quiz frames to load
                        quiz_frames = chaoxing_ctrl.find_quiz_frames()
                        if not quiz_frames:
                            for _ in range(6):
                                time.sleep(0.8)
                                quiz_frames = chaoxing_ctrl.find_quiz_frames()
                                if quiz_frames:
                                    break

                        if quiz_frames:
                            self.log(
                                f"检测到 {len(quiz_frames)} 个章节测验任务点！", "info"
                            )
                            for q_idx, q_frame in enumerate(quiz_frames):
                                if chaoxing_ctrl.is_quiz_completed(q_frame):
                                    if self._pending_submission == q_frame.url:
                                        self._pending_submission = None
                                    self.log(
                                        f"✅ 章节测验 {q_idx + 1} 已有成绩得分或已提交完成，跳过。",
                                        "success",
                                    )
                                    continue

                                if self._pending_submission is not None:
                                    self.log("提交时连接中断，尚未核实平台回执；请人工确认，避免重复提交。", "warning")
                                    quiz_pending = True
                                    break

                                self.log(
                                    f"正在提取测验 {q_idx + 1} 的题目与选项...", "info"
                                )
                                try:
                                    q_text, q_data = chaoxing_ctrl.extract_quiz_questions(
                                        q_frame
                                    )
                                except CxSecretFontDecodeError as exc:
                                    quiz_pending = True
                                    self.log(
                                        f"⚠️ 加密字体解码失败，已停止答题和提交: {exc}",
                                        "warning",
                                    )
                                    break
                                if not q_text.strip() or len(q_data) == 0:
                                    quiz_pending = True
                                    self.log(
                                        "⚠️ 测验中未解析到有效题目，可能无需作答。",
                                        "warning",
                                    )
                                    continue

                                self.log(
                                    f"成功提取到 {len(q_data)} 道题目，准备获取 DeepSeek 答案...",
                                    "info",
                                )

                                # Get answers from DeepSeek
                                answers = {}
                                if (
                                    self.config.deepseek_mode == "api"
                                    and self.config.deepseek_api_key
                                ):
                                    self.log("正在通过 DeepSeek API 获取答案...", "info")
                                    try:
                                        answers = DeepSeekController.query_via_api(
                                            api_key=self.config.deepseek_api_key,
                                            api_url=self.config.deepseek_api_url,
                                            questions_text=q_text,
                                        )
                                    except Exception as e:
                                        self.log(
                                            f"API 请求失败: {e}，尝试切换为网页端获取...",
                                            "warning",
                                        )

                                if not answers:
                                    self.log(
                                        f"正在将题目自动输入打开的 DeepSeek 网页端并获取答案（共 {len(q_data)} 题）...",
                                        "info",
                                    )
                                    answers = deepseek_ctrl.send_prompt_and_get_answer(
                                        q_text,
                                        expected_count=len(q_data),
                                        timeout_seconds=90,
                                        logger=lambda m: self.log(m, "info"),
                                    )

                                if not answers:
                                    self.log(
                                        "⚠️ 未能从 DeepSeek 获取到有效题目答案，跳过自动填入以防止误交空白卷。",
                                        "warning",
                                    )
                                    quiz_pending = True
                                    continue

                                self.log(
                                    f"🎉 成功获取到 DeepSeek 答案: {answers}", "success"
                                )
                                manager.broadcast(
                                    "quiz_answers",
                                    {"answers": answers, "questions": q_data},
                                )
                                manager.broadcast(
                                    "progress",
                                    {
                                        "type": "quiz",
                                        "total": len(q_data),
                                        "current": len(answers),
                                        "pct": int((len(answers) / len(q_data)) * 100),
                                    },
                                )

                                # Determine whether safe to auto-submit
                                auto_submit_now = self.config.auto_submit_test
                                if len(answers) < len(q_data):
                                    self.log(
                                        f"⚠️ DeepSeek 仅解析出 {len(answers)} 道题答案，题目共有 {len(q_data)} 道！为防止误交，已关闭本次自动提交，仅勾选已匹配题目。",
                                        "warning",
                                    )
                                    auto_submit_now = False

                                # Fill into Xuexitong test and submit
                                if not self._is_running:
                                    break
                                try:
                                    if auto_submit_now:
                                        self._pending_submission = q_frame.url
                                    is_submitted = chaoxing_ctrl.fill_and_submit_quiz(
                                        q_frame,
                                        answers,
                                        auto_submit=auto_submit_now,
                                        answer_delay=self.config.answer_delay,
                                        logger=lambda m: self.log(m, "info"),
                                    )
                                    self._check_connection()
                                    self._pending_submission = None
                                    if is_submitted:
                                        self.log("✅ 章节测验已成功提交！", "success")
                                    else:
                                        quiz_pending = True
                                except Exception as e:
                                    self._check_connection()
                                    if is_connection_error(e):
                                        raise
                                    quiz_pending = True
                                    self.log(f"⚠️ 测验填入/提交过程异常: {e}", "warning")
                            quiz_pending = quiz_pending or self._pending_submission is not None
                        else:
                            quiz_pending = switched_tab or self._pending_submission is not None
                            self.log("ℹ️ 本小节未检测到章节测验任务点。", "info")

                        if quiz_pending:
                            self._check_connection()
                            completed_successfully = False
                            completion_message = "测验尚未确认提交，已保留当前页面。请检查页面后重新开始。"
                            self.log(completion_message, "warning")
                            manager.broadcast("status", {"status": "等待测验提交确认"})
                            break

                        self._check_connection()
                        if current_card is None:
                            break
                        visited_cards.add(current_card["key"])
                        # Re-enumerate after each card to include lazily exposed tabs.

                    if not self._is_running or not completed_successfully:
                        break

                    # Step C: Chapter switching
                    self._check_connection()
                    if self.config.auto_next_chapter:
                        self.log("本节所有内容标签处理完毕，准备切换到下一章节...", "info")
                        time.sleep(2)
                        has_next = chaoxing_ctrl.switch_to_next_chapter(
                            logger=lambda m: self.log(m, "info")
                        )
                        if not has_next:
                            self._check_connection()
                            if chaoxing_ctrl.check_all_chapters_completed():
                                self.log("课程全部章节已完成！", "success")
                                manager.broadcast(
                                    "status", {"status": "全课程学习完成！"}
                                )
                            else:
                                completed_successfully = False
                                completion_message = "未确认切换到下一节，请检查当前页面或平台提示。"
                                self.log(
                                    completion_message,
                                    "warning",
                                )
                                manager.broadcast(
                                    "status", {"status": "切换下一节未完成"}
                                )
                            break
                        time.sleep(3)
                    else:
                        self.log(
                            "⏹ 当前小节已完成（按设置未启用自动切章），任务结束。",
                            "success",
                        )
                        break

                manager.broadcast(
                    "finished", {"success": completed_successfully and self._is_running,
                                 "message": completion_message if self._is_running else "任务已停止"}
                )
        except Exception:
            raise
