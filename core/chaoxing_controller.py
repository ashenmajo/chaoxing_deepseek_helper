import time
import re
from typing import Optional, List, Dict, Tuple
from playwright.sync_api import Page, Frame, BrowserContext
from core.chaoxing_dom import (QUIZ_DOM, QUIZ_COMPLETED, FILL_ANSWER, SUBMIT_QUIZ,
                               CONFIRM_QUIZ, CHAPTER_STATE, CHAPTER_CLICK,
                               CARD_STATE, CARD_CLICK, TASK_CONTENT_STATE)
from core.font_decoder import CxSecretFontDecoder

ANTI_PAUSE_SCRIPT = """
(function() {
    if (window.__autocourse_shield_version__ === 2) return;
    window.__anti_pause_shield_injected__ = true;
    window.__autocourse_shield_version__ = 2;

    // 1. Lock visibilityState & hidden properties so tab switching/minimizing never reports hidden
    try {
        Object.defineProperty(document, 'hidden', { get: () => false, configurable: true });
        Object.defineProperty(document, 'visibilityState', { get: () => 'visible', configurable: true });
        Object.defineProperty(document, 'webkitHidden', { get: () => false, configurable: true });
        Object.defineProperty(document, 'webkitVisibilityState', { get: () => 'visible', configurable: true });
    } catch(e) {}

    // 2. Intercept addEventListener to block pause-inducing anti-cheat events (blur, mouseleave, mouseout, visibilitychange)
    try {
        const blockEvents = [
            'visibilitychange', 'webkitvisibilitychange', 
            'blur', 'focusout', 
            'mouseleave', 'mouseout', 'pagehide'
        ];
        const origAdd = EventTarget.prototype.addEventListener;
        EventTarget.prototype.addEventListener = function(type, listener, options) {
            if (blockEvents.includes(type)) {
                // Silently block mouse leave and focus loss listeners
                return;
            }
            return origAdd.call(this, type, listener, options);
        };
    } catch(e) {}

    // 3. Nullify standard window and document event properties
    try {
        window.onblur = null;
        window.onmouseleave = null;
        window.onmouseout = null;
        document.onblur = null;
        document.onmouseleave = null;
        document.onmouseout = null;
    } catch(e) {}

    // 4. Hook HTMLVideoElement.prototype.pause to intercept unauthorized pauses
    try {
        if (!window.__orig_video_pause__) {
            window.__orig_video_pause__ = HTMLVideoElement.prototype.pause;
            HTMLVideoElement.prototype.pause = function() {
                // If paused due to software manual pause control, allow it
                if (window.__allow_pause__ || !this.getClientRects().length) {
                    return window.__orig_video_pause__.apply(this, arguments);
                }
                // If video naturally reached the end, allow it
                if (this.ended || (!isNaN(this.duration) && this.duration > 0 && this.currentTime >= this.duration - 0.5)) {
                    return window.__orig_video_pause__.apply(this, arguments);
                }
                // If in-video question popup is visible, allow pause so it can be answered
                const quiz = document.querySelector('.ans-videoquiz, .vjs-question-dialog, div[class*="ans-videoquiz"]');
                if (quiz && quiz.offsetParent !== null) {
                    return window.__orig_video_pause__.apply(this, arguments);
                }
                // Block unauthorized pause (e.g. mouseleave / blur / window minimize)
                return Promise.resolve();
            };
        }
    } catch(e) {}

    // 5. Keep media preferences on player-managed and replacement video nodes.
    try {
        const applyVideoPreferences = () => {
            const shouldMute = window.__autocourse_mute__;
            const speed = window.__autocourse_speed__;
            for (const media of document.querySelectorAll('video, audio')) {
                if (media.tagName === 'VIDEO' && Number.isFinite(speed) && speed >= 1 && speed <= 16) {
                    try {
                        if (media.defaultPlaybackRate !== speed) media.defaultPlaybackRate = speed;
                        if (media.playbackRate !== speed) media.playbackRate = speed;
                    } catch(e) {}
                }
                if (shouldMute === true) {
                    if (!media.muted) media.muted = true;
                    if (!media.defaultMuted) media.defaultMuted = true;
                    if (!media.hasAttribute('muted')) media.setAttribute('muted', '');
                } else if (shouldMute === false) {
                    if (media.muted) media.muted = false;
                    if (media.defaultMuted) media.defaultMuted = false;
                    if (media.hasAttribute('muted')) media.removeAttribute('muted');
                }
                if (!media.__autocourse_preferences_bound_v2__) {
                    media.__autocourse_preferences_bound_v2__ = true;
                    media.addEventListener('volumechange', applyVideoPreferences);
                    media.addEventListener('loadedmetadata', applyVideoPreferences);
                    media.addEventListener('play', applyVideoPreferences);
                    media.addEventListener('ratechange', applyVideoPreferences);
                }
            }
        };
        window.__apply_autocourse_video_preferences__ = applyVideoPreferences;
        applyVideoPreferences();
        if (!window.__autocourse_media_observer__) {
            window.__autocourse_media_observer__ = new MutationObserver(applyVideoPreferences);
            window.__autocourse_media_observer__.observe(document.documentElement, {childList: true, subtree: true});
        }
    } catch(e) {}

    // 6. In-browser active keeper daemon (runs every 200ms directly inside the page)
    try {
        if (!window.__keep_playing_timer__) {
            window.__keep_playing_timer__ = setInterval(() => {
                if (window.__apply_autocourse_video_preferences__) {
                    window.__apply_autocourse_video_preferences__();
                }
                if (window.__allow_pause__) return;
                const v = Array.from(document.querySelectorAll('video')).find(v => v.getClientRects().length && getComputedStyle(v).visibility !== 'hidden');
                if (v && v.paused) {
                    const quiz = document.querySelector('.ans-videoquiz, .vjs-question-dialog, div[class*="ans-videoquiz"]');
                    const hasQuiz = quiz && quiz.offsetParent !== null;
                    const isFinished = v.ended || (!isNaN(v.duration) && v.duration > 0 && v.currentTime >= v.duration - 0.5);
                    if (!hasQuiz && !isFinished) {
                        v.play().catch(() => {});
                    }
                }
            }, 200);
        }
    } catch(e) {}

    // 7. Bind capture-phase pause listener to immediately resume if paused
    try {
        const setupVideoListener = () => {
            const v = Array.from(document.querySelectorAll('video')).find(v => v.getClientRects().length && getComputedStyle(v).visibility !== 'hidden');
            if (v && !v.__anti_pause_bound__) {
                v.__anti_pause_bound__ = true;
                v.addEventListener('pause', (e) => {
                    const isFinished = v.ended || (!isNaN(v.duration) && v.duration > 0 && v.currentTime >= v.duration - 0.5);
                    if (!window.__allow_pause__ && v.getClientRects().length && !isFinished) {
                        const quiz = document.querySelector('.ans-videoquiz, .vjs-question-dialog, div[class*="ans-videoquiz"]');
                        if (!quiz || quiz.offsetParent === null) {
                            v.play().catch(() => {});
                        }
                    }
                }, true);
            }
        };
        setupVideoListener();
        setInterval(setupVideoListener, 500);
    } catch(e) {}
})();
"""

class ChaoxingController:
    """
    Automates video playback, pop-up quiz bypassing, chapter quiz extraction,
    answer filling, submission, chapter switching, and anti-pause/anti-mouseleave shield.
    """

    def __init__(self, context: Optional[BrowserContext] = None):
        self.context = context
        self.page: Optional[Page] = None
        self._shield_initialized = False
        self.font_decoder = CxSecretFontDecoder()

    def find_page(self, preferred_url: Optional[str] = None) -> Optional[Page]:
        """Find the active Xuexitong course study page, strictly targeting studentstudy course pages and ignoring portal tabs."""
        if not self.context:
            return None
        pages = list(self.context.pages)
        if preferred_url:
            pages.sort(key=lambda page: page.url != preferred_url)

        # Priority 1: Page with studentstudy, courseId, chapterId, or coursetree
        for p in pages:
            try:
                u = (p.url or "").lower()
                if any(bad in u for bad in ["i.chaoxing.com", "dayainfo", "passport", "smas", "upload", "dayauser", "login"]):
                    continue
                if "studentstudy" in u or ("courseid" in u and ("chapterid" in u or "clazzid" in u)):
                    self.page = p
                    self.inject_anti_pause_shield()
                    return p
            except Exception:
                pass

        # Priority 2: Scan for DOM presence of #chapterIdid or #coursetree
        for p in pages:
            try:
                u = (p.url or "").lower()
                if any(bad in u for bad in ["i.chaoxing.com", "dayainfo", "passport", "smas", "upload", "dayauser", "login"]):
                    continue
                has_study = p.evaluate("() => document.querySelector('#chapterIdid') !== null || document.querySelector('#coursetree') !== null")
                if has_study:
                    self.page = p
                    self.inject_anti_pause_shield()
                    return p
            except Exception:
                pass

        # Priority 3: Any general mooc1/mooc2 tab that is not a portal
        from core.browser_manager import BrowserManager
        for p in pages:
            try:
                u = (p.url or "").lower()
                if any(bad in u for bad in ["i.chaoxing.com", "dayainfo", "passport", "smas", "upload", "dayauser", "login"]):
                    continue
                title = p.title()
                if BrowserManager.is_chaoxing_tab(u, title):
                    self.page = p
                    self.inject_anti_pause_shield()
                    return p
            except Exception:
                pass
        return None

    def inject_anti_pause_shield(self, logger=None):
        """
        Injects the anti-pause and anti-mouseleave shield into the main page
        and all child frames (including video players).
        """
        if not self.page:
            return

        try:
            if not self._shield_initialized:
                self.page.add_init_script(ANTI_PAUSE_SCRIPT)
                self._shield_initialized = True
        except Exception:
            pass

        # Also inject into current DOM and all frames immediately
        try:
            self.page.evaluate(ANTI_PAUSE_SCRIPT)
        except Exception:
            pass

        for f in self.page.frames:
            try:
                if not self._is_frame_active(f):
                    f.evaluate("window.__allow_pause__ = true")
                f.evaluate(ANTI_PAUSE_SCRIPT)
            except Exception:
                pass

        if logger:
            try:
                logger("已注入防鼠标离开/切屏暂停保护盾。")
            except Exception:
                pass

    def set_allow_pause(self, allow: bool):
        """Allows or disallows video pausing across all frames."""
        if not self.page:
            return
        for f in self.page.frames:
            try:
                f.evaluate("""paused => {
                    window.__allow_pause__ = paused;
                    for (const v of document.querySelectorAll('video')) {
                        if (paused || !v.getClientRects().length) v.pause();
                        else if (!v.ended) v.play().catch(()=>{});
                    }
                }""", allow or not self._is_frame_active(f))
            except Exception:
                pass

    def get_course_title(self) -> str:
        """Get the current course title from page."""
        if not self.page:
            return "未知课程"
        try:
            title = self.page.evaluate("""() => {
                const el = document.querySelector('.course_title, .title, .crumbs, .curChapterTitle, h1, h2');
                return el ? el.innerText.trim() : document.title;
            }""")
            return title or self.page.title()
        except Exception:
            return "学习通课程"

    def get_current_chapter_title(self) -> str:
        """Get the active chapter name."""
        if not self.page:
            return ""
        try:
            _, state, current = self._chapter_catalog(self._chapter_states())
            return next((node["title"] for node in state.get("nodes", [])
                         if node["id"] == current), "")
        except Exception:
            return ""

    def get_video_progress(self, frame: Frame) -> Optional[Dict]:
        """Returns video currentTime and duration if available."""
        if not frame or frame.is_detached():
            return None
        try:
            return frame.evaluate("""() => {
                const v = Array.from(document.querySelectorAll('video')).find(v => v.getClientRects().length && getComputedStyle(v).visibility !== 'hidden');
                if (!v) return null;
                const dur = isNaN(v.duration) ? 0 : v.duration;
                return {
                    currentTime: v.currentTime,
                    duration: dur,
                    paused: v.paused,
                    playbackRate: v.playbackRate,
                    requestedSpeed: window.__autocourse_requested_speed__,
                    speedReason: window.__autocourse_speed_reason__ || ''
                };
            }""")
        except Exception:
            return None

    TASK_CARD_TIMEOUT = 12.0

    @staticmethod
    def _is_frame_active(frame: Frame) -> bool:
        """A retained iframe in a hidden card must not participate in this card."""
        try:
            while frame.parent_frame:
                if frame.is_detached() or not frame.frame_element().is_visible():
                    return False
                frame = frame.parent_frame
            return not frame.is_detached()
        except Exception:
            return False

    def get_task_cards(self) -> List[Dict]:
        """Enumerate the section's content tabs, including ordinary video titles."""
        best = []
        if self.page:
            for frame in list(self.page.frames):
                if not self._is_frame_active(frame):
                    continue
                try:
                    cards = frame.evaluate(CARD_STATE)
                    if len(cards) > len(best):
                        best = [dict(card, _frame=frame) for card in cards]
                except Exception:
                    pass
        return best

    def _task_content_snapshot(self):
        snapshot = {}
        for frame in list(self.page.frames):
            if self._is_frame_active(frame):
                try:
                    snapshot[frame] = frame.evaluate(TASK_CONTENT_STATE)
                except Exception:
                    pass
        return snapshot

    def select_task_card(self, card: Dict, logger=None) -> bool:
        """Click once, then wait for the selected card's content rather than old media."""
        frame = card['_frame']
        before = self._task_content_snapshot()
        cards = frame.evaluate(CARD_STATE)
        selected = next((c for c in cards if c['key'] == card['key'] and
                         c['group'] == card['group'] and c['title'] == card['title']), None)
        if not selected:
            return False
        already_active = selected['active'] or len(cards) == 1
        self.set_allow_pause(True)
        if not already_active:
            try:
                if not frame.evaluate(CARD_CLICK, {k: card[k] for k in ('key', 'group', 'title')}):
                    return False
            except Exception:
                # The click may have navigated its owning frame.
                pass
        deadline = time.monotonic() + self.TASK_CARD_TIMEOUT
        while time.monotonic() < deadline:
            snapshot = self._task_content_snapshot()
            ready = any(state['ready'] for state in snapshot.values())
            changed = (set(snapshot) != set(before) or any(
                state != before.get(f) for f, state in snapshot.items()))
            try:
                current = frame.evaluate(CARD_STATE)
                matching = [c for c in current if c['key'] == card['key'] and
                            c['group'] == card['group'] and c['title'] == card['title']]
                active_matches = bool(matching) and (not any(c['active'] for c in current) or
                                                    matching[0]['active'])
            except Exception:
                active_matches = False
            if ready and active_matches and (already_active or changed):
                self.inject_anti_pause_shield()
                self.set_allow_pause(False)
                return True
            self.page.wait_for_timeout(200)
        if logger:
            logger(f"⚠️ 标签【{card['title']}】内容未确认加载完成，已保留当前页面。")
        return False

    # ==========================================
    # Video Automation
    # ==========================================

    def find_video_frames(self) -> List[Frame]:
        """Find all frames containing an active HTML5 video element."""
        if not self.page:
            return []
        video_frames = []
        for f in self.page.frames:
            try:
                if self._is_frame_active(f) and f.locator("video:visible").count() > 0:
                    video_frames.append(f)
            except Exception:
                pass
        return video_frames

    def is_video_task_completed(self, frame: Frame) -> bool:
        """Use only this video's job/attachment and its ancestor card documents."""
        if not frame or not self._is_frame_active(frame):
            return False
        try:
            if frame.evaluate("""() => {
                return window.attachment?.isPassed === true || window.isPassed === true;
            }"""):
                return True
        except Exception:
            pass

        identities = set()
        try:
            identities.update(frame.evaluate("""() => {
                const a = window.attachment || {};
                return [a.objectid, a.jobid, a.property?.objectid, window.objectid, window.jobid]
                    .filter(value => value !== undefined && value !== null).map(String);
            }"""))
        except Exception:
            pass
        from urllib.parse import urlparse, parse_qsl
        identities.update(value for key, value in parse_qsl(urlparse(frame.url).query)
                          if key.lower() in ('objectid', 'jobid', 'mid'))
        child = frame
        while child.parent_frame:
            try:
                element = child.frame_element()
                job = element.evaluate("""el => {
                    const ct = el.closest('.ans-attach-ct, .videoContainer, .ans-job');
                    const icon = ct?.querySelector('.ans-job-icon');
                    return {completed: !!ct && (ct.classList.contains('ans-job-finished') ||
                        icon?.classList.contains('ans-job-finished') ||
                        icon?.getAttribute('aria-label') === '任务点已完成'),
                        ids: [el.getAttribute('objectid'), el.getAttribute('data-objectid'),
                              ct?.getAttribute('objectid'), ct?.getAttribute('data-jobid')].filter(Boolean)};
                }""")
                if job['completed']:
                    return True
                identities.update(job['ids'])
                parent = child.parent_frame
                passed = parent.evaluate("""ids => {
                    const atts = window.AttachmentSetting?.attachments || [];
                    const videos = atts.filter(a => a.type === 'video' || a.property?.module === 'insertvideo');
                    const matched = videos.filter(a =>
                        [a.objectid, a.jobid, a.property?.objectid].some(value =>
                            value !== undefined && ids.includes(String(value))));
                    // Never let a completed sibling card or another video satisfy this job.
                    if (matched.length) return matched.every(a => a.isPassed === true);
                    return !ids.length && videos.length === 1 && videos[0].isPassed === true;
                }""", list(identities))
                if passed:
                    return True
            except Exception:
                pass
            child = child.parent_frame
        return False

    def _video_speed_limited(self, frame: Frame) -> bool:
        """Read limits from this video and its ancestors, never a sibling card."""
        identities = frame.evaluate("""() => {
            const a = window.attachment || {};
            return [a.objectid, a.jobid, a.property?.objectid, window.objectid, window.jobid]
                .filter(v => v !== undefined && v !== null).map(String);
        }""")
        current = frame
        while current:
            limited = current.evaluate("""ids => {
                const zero = v => v === 0 || v === '0';
                const a = window.attachment;
                if (zero(a?.property?.doublespeed)) return true;
                const s = window.AttachmentSetting;
                if (!s) return false;
                if (zero(s.defaults?.schooldoublespeed)) return true;
                const videos = (s.attachments || []).filter(a => a.type === 'video' || a.property?.module === 'insertvideo');
                const matched = videos.filter(a => [a.objectid, a.jobid, a.property?.objectid]
                    .some(v => v !== undefined && ids.includes(String(v))));
                const relevant = matched.length ? matched : (!ids.length && videos.length === 1 ? videos : []);
                return relevant.some(a => zero(a.property?.doublespeed));
            }""", identities)
            if limited:
                return True
            current = current.parent_frame
        return False

    def handle_video(self, frame: Frame, speed: float = 1.0, mute: bool = True, logger=None) -> bool:
        """
        Plays the video to completion, auto-mutes, sets speed,
        activates anti-pause shield, and auto-handles in-video popup questions.
        Returns True ONLY when Chaoxing's platform officially confirms completion (is_video_task_completed).
        """
        if frame.is_detached():
            return False

        # Step 1: Active check if platform has already marked this video completed
        if self.is_video_task_completed(frame):
            if logger:
                logger("✅ 超星平台官方已标记【任务点已完成】！")
            return True

        # Step 2: Auto-detect if school/course enforces anti-speed limits (schooldoublespeed=0)
        target_speed = speed
        speed_reason = ''
        try:
            if self._video_speed_limited(frame):
                target_speed = 1.0
                speed_reason = '课程限制倍速，使用原速累计有效观看时长'
            elif frame.evaluate('() => window.__autocourse_replay_original__ === true'):
                target_speed = 1.0
                speed_reason = '平台尚未确认完成，使用原速补足观看时长'
        except Exception:
            pass

        # Step 3: Ensure anti-pause shield is active in this frame
        try:
            frame.evaluate(ANTI_PAUSE_SCRIPT)
        except Exception:
            pass

        # Step 4: Ensure video is unpaused and playing with target speed and mute
        try:
            frame.evaluate("""({ speed, mute, requestedSpeed, speedReason }) => {
                window.__allow_pause__ = false;
                window.__autocourse_mute__ = Boolean(mute);
                window.__autocourse_speed__ = speed;
                window.__autocourse_requested_speed__ = requestedSpeed;
                window.__autocourse_speed_reason__ = speedReason;
                if (window.__apply_autocourse_video_preferences__) {
                    window.__apply_autocourse_video_preferences__();
                }
                const v = Array.from(document.querySelectorAll('video')).find(v => v.getClientRects().length && getComputedStyle(v).visibility !== 'hidden');
                if (v) {
                    if (speed && speed > 0 && speed <= 16) {
                        try { v.playbackRate = speed; } catch(e) {}
                    }
                    if (v.paused && !v.ended) {
                        v.play().catch(() => {});
                    }
                }
                const container = document.querySelector('#video, .video-js, .ans-attach-online, .vjs-tech');
                if (container) {
                    container.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true }));
                    container.dispatchEvent(new MouseEvent('mouseover', { bubbles: true }));
                }
            }""", {"speed": target_speed, "mute": mute, "requestedSpeed": speed, "speedReason": speed_reason})
        except Exception:
            pass

        # Step 5: Handle in-video popup quiz if any
        self._handle_in_video_quiz(frame, logger=logger)

        # Step 6: Query video state
        try:
            video_state = frame.evaluate("""() => {
                const v = Array.from(document.querySelectorAll('video')).find(v => v.getClientRects().length && getComputedStyle(v).visibility !== 'hidden');
                if (!v) return null;
                const dur = isNaN(v.duration) ? 0 : v.duration;
                return {
                    currentTime: v.currentTime,
                    duration: dur,
                    paused: v.paused,
                    ended: v.ended
                };
            }""")
        except Exception:
            video_state = None

        if not video_state:
            return False

        curr = video_state.get("currentTime", 0) or 0
        dur = video_state.get("duration", 0) or 0

        # Step 7: Check if video reached the end in the player
        if video_state.get("ended") or (dur > 0 and curr >= dur - 1.5):
            # Video reached the end, wait a moment for the server heartbeat log to register
            for _ in range(5):
                time.sleep(1.0)
                if self.is_video_task_completed(frame):
                    if logger:
                        logger("✅ 超星平台官方确认【任务点已完成】！")
                    return True

            # If still not marked completed, the accumulated watch time is insufficient
            if logger:
                logger("⚠️ 视频画面已播放完毕，但平台尚未标记【任务点已完成】（平台要求有效观看时长需 ≥ 90%）。自动从头播放以补足平台所需时长...")

            # Reset to beginning and play at 1.0x to accumulate required watch time
            try:
                frame.evaluate("""() => {
                    const v = Array.from(document.querySelectorAll('video')).find(v => v.getClientRects().length && getComputedStyle(v).visibility !== 'hidden');
                    if (v) {
                        window.__autocourse_replay_original__ = true;
                        window.__autocourse_speed__ = 1.0;
                        window.__autocourse_speed_reason__ = '平台尚未确认完成，使用原速补足观看时长';
                        v.currentTime = 0;
                        v.defaultPlaybackRate = 1.0;
                        v.playbackRate = 1.0;
                        v.play().catch(() => {});
                    }
                }""")
            except Exception:
                pass
            return False

        # Step 8: If paused, immediately resume
        if video_state.get("paused"):
            try:
                frame.evaluate("""() => {
                    const v = Array.from(document.querySelectorAll('video')).find(v => v.getClientRects().length && getComputedStyle(v).visibility !== 'hidden');
                    if (v && !v.ended) v.play().catch(() => {});
                }""")
            except Exception:
                pass

        return False

    def _handle_in_video_quiz(self, frame: Frame, logger=None):
        """Auto detects and submits in-video popup quiz to resume playback."""
        try:
            popup_detected = frame.evaluate("""() => {
                const quiz = document.querySelector('.ans-videoquiz, .vjs-question-dialog, div[class*="ans-videoquiz"]');
                if (quiz && quiz.offsetParent !== null) {
                    // Click first available option
                    const option = quiz.querySelector('input[type="radio"], input[type="checkbox"], label, .ans-videoquiz-opt');
                    if (option) option.click();
                    
                    // Click submit button
                    const submitBtn = quiz.querySelector('.ans-videoquiz-submit, button, .btn');
                    if (submitBtn) {
                        submitBtn.click();
                        return true;
                    }
                }
                return false;
            }""")
            if popup_detected and logger:
                logger("已自动跳过视频内弹窗测试，恢复视频播放。")
        except Exception:
            pass

    # ==========================================
    # Chapter Test Automation
    # ==========================================

    def find_quiz_frames(self) -> List[Frame]:
        """Find frames that contain chapter test / homework."""
        if not self.page:
            return []
        quiz_frames = []
        for f in self.page.frames:
            try:
                if not self._is_frame_active(f):
                    continue

                url = (f.url or '').lower()
                # Ignore container/loader and video frames
                if 'modules/work/index.html' in url or 'modules/video' in url or 'mindmap' in url or 'reportframe' in url:
                    continue

                # 1. Check if this frame contains actual questions
                has_quiz = f.evaluate("""() => {
                    const selectors = [
                        '.Py-mian1',
                        '.TiMu',
                        '[class*="TiMu"]',
                        '.single_item',
                        '.marBom60',
                        '.questionLi',
                        '#form1',
                        '.Zy_ulTop'
                    ].join(', ');
                    return Array.from(document.querySelectorAll(selectors)).some(el =>
                        el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden');
                }""")
                if has_quiz:
                    quiz_frames.append(f)
                    continue

                # 2. Check by specific quiz URL signatures
                if any(k in url for k in ['work/dohomeworknew', 'work/selectworkquestion', 'api/selectworkquestion']):
                    quiz_frames.append(f)
            except Exception:
                pass
        return quiz_frames

    def is_quiz_completed(self, frame: Frame) -> bool:
        """Require a receipt/review state, giving editable forms priority."""
        if not frame or frame.is_detached():
            return False
        try:
            return bool(frame.evaluate(QUIZ_COMPLETED))
        except Exception:
            return False

    def switch_to_quiz_tab(self, logger=None) -> bool:
        """Use the same verified content strip as the multi-card traversal."""
        for card in self.get_task_cards():
            if card['is_quiz']:
                if self.select_task_card(card, logger=logger):
                    if logger:
                        logger("已切换至本节的测验内容标签。")
                    return True
                return False
        return False

    def extract_quiz_questions(self, frame: Frame) -> Tuple[str, List[Dict]]:
        """
        Extracts questions and options from the quiz frame.
        Returns:
            formatted_text: text formatted for sending to DeepSeek.
            questions_data: structured list of questions for answering.
        """
        # Decode before innerText is read. The decoder is transactional and raises
        # if any glyph is unknown, so encrypted text is never sent downstream.
        self.font_decoder.decode_frame(frame)
        raw_data = frame.evaluate("""() => {""" + QUIZ_DOM + """
            const list = [];
            const qElements = questions();
            
            qElements.forEach((el, index) => {
                const titleEl = el.querySelector('.Zy_TItle .font-cxsecret, .Zy_TItle, .Zy_T_bt, .Py-m1-title, h3, .title, .stem, [class*="title"]') || el;
                let rawTitle = titleEl.innerText.trim();
                
                let qType = '单选题';
                if (rawTitle.includes('多选') || el.querySelectorAll('li[qtype="1"], input[type="checkbox"]').length > 0) {
                    qType = '多选题';
                } else if (rawTitle.includes('判断题') || el.querySelectorAll('li[qtype="3"]').length > 0) {
                    qType = '判断题';
                } else if (rawTitle.includes('填空') || el.querySelectorAll('.blankItemDiv, .tiankong, .blankItemInp').length > 0) {
                    qType = '填空题';
                } else if (rawTitle.includes('简答') || rawTitle.includes('论述') || rawTitle.includes('名词解释') ||
                           rawTitle.includes('问答') || rawTitle.includes('计算') || rawTitle.includes('主观')) {
                    qType = '简答题';
                } else {
                    const optionCheck = optionsFor(el);
                    if (!optionCheck.length) {
                        if (el.querySelectorAll('.blankItemDiv, .tiankong').length > 0) {
                            qType = '填空题';
                        } else if (el.querySelectorAll('.edui-editor, textarea, iframe[id^="ueditor"]').length > 0) {
                            qType = '简答题';
                        }
                    } else {
                        const optionsText = el.innerText;
                        if ((optionsText.includes('对') && optionsText.includes('错')) || (optionsText.includes('正确') && optionsText.includes('错误'))) {
                            if (el.querySelectorAll('li, input[type="radio"]').length === 2) {
                                qType = '判断题';
                            }
                        }
                    }
                }
                
                // Clean title: remove question number or tag prefixes
                rawTitle = rawTitle.replace(/^[\\d\\.\\、\\:\\：\\s]+/, '')
                                   .replace(/^(?:【[^】]+】|\\[[^\\]]+\\])\\s*/, '')
                                   .replace(/\\s+/g, ' ')
                                   .trim();
                
                const options = [];
                const optionLis = optionsFor(el);
                optionLis.forEach((li, optIdx) => {
                    let optText = optionText(li).replace(/\\s+/g, ' ').trim();
                    if (optText) {
                        const expectedLetter = String.fromCharCode(65 + optIdx);
                        if (qType !== '判断题') {
                            let stripped = optText;
                            while (/^[A-Za-z](?:[\\.\\、\\:\\：\\s]+|$)/.test(stripped)) {
                                stripped = stripped.replace(/^[A-Za-z](?:[\\.\\、\\:\\：\\s]+|$)/, '').trim();
                            }
                            optText = expectedLetter + '. ' + (stripped || optText);
                        }
                        if (!options.includes(optText)) {
                            options.push(optText);
                        }
                    }
                });
                
                list.push({
                    index: index + 1,
                    type: qType,
                    title: rawTitle,
                    options: options,
                    blankCount: qType === '填空题' ? textSlotsFor(el).length : 0
                });
            });
            return list;
        }""")

        formatted_lines = []
        for q in raw_data:
            idx = q["index"]
            qtype = q["type"]
            title = q["title"]
            clean_options = q["options"]

            blank_hint = f"（共 {q['blankCount']} 空，答案按空位顺序以分号分隔）" if q.get('blankCount') else ""
            formatted_lines.append(f"{idx}. 【{qtype}】{title}{blank_hint}")
            for opt in clean_options:
                formatted_lines.append(f"   {opt}")
            formatted_lines.append("")

        return "\n".join(formatted_lines), raw_data

    SUBMIT_TIMEOUT = 15.0

    def fill_and_submit_quiz(
        self, frame: Frame, answers: Dict[int, str], auto_submit: bool = True,
        answer_delay: float = 2.0, logger=None
    ) -> bool:
        """Fill answers, verify every control, and require a submission receipt."""
        if self.is_quiz_completed(frame):
            return True
        question_count = frame.evaluate("() => {" + QUIZ_DOM + "return questions().length;}")
        filled = set()
        if logger:
            logger(f"开始填入测验答案（共 {question_count} 道题）...")
        for index, answer in answers.items():
            try:
                idx = int(index) - 1
                result = frame.evaluate(FILL_ANSWER, {"targetIdx": idx, "answerStr": str(answer)})
                if result.get("success"):
                    filled.add(idx)
                    if logger:
                        sel_texts = [str(t).replace('\xa0', ' ') for t in result.get('selectedTexts', [])]
                        action = f"已填写并核验 {result['slotCount']} 个文本输入框" if result.get('kind') == 'text' else "已勾选"
                        logger(f"第 {index} 题: {action} {', '.join(sel_texts)}")
                elif logger:
                    reason = str(result.get('reason', '填写失败')).replace('\xa0', ' ')
                    logger(f"第 {index} 题: [!] {reason}")
                # Let the page process answer persistence and delayed UI handlers.
                frame.page.wait_for_timeout(max(0.0, answer_delay) * 1000)
            except Exception as exc:
                if logger:
                    logger(f"填入第 {index} 题异常: {exc}")

        # Recheck after the site's asynchronous selection/save handlers have run.
        filled.clear()
        for index, answer in answers.items():
            try:
                idx = int(index) - 1
                result = frame.evaluate(FILL_ANSWER, {"targetIdx": idx, "answerStr": str(answer),
                                                     "verifyOnly": True})
                if result.get("success"):
                    filled.add(idx)
                elif logger:
                    logger(f"第 {index} 题: [!] 提交前复核失败：{result.get('reason', '答案状态不一致')}")
            except Exception as exc:
                if logger:
                    logger(f"第 {index} 题: [!] 提交前复核异常：{exc}")
        if not question_count or filled != set(range(question_count)):
            if logger:
                logger(f"⚠️ 仅确认 {len(filled)}/{question_count} 道题答案，当前测验页已保留，请核对未完成题目。")
            return False
        if not auto_submit:
            if logger:
                logger("答案已填入并核验，等待人工核对并提交；当前测验页将保留。")
            return False

        page = frame.page
        def accept_dialog(dialog):
            dialog.accept()

        page.on("dialog", accept_dialog)
        submission_token = str(time.monotonic_ns())
        try:
            if logger:
                logger("测验答案已全部填入并核验，正在提交并等待平台确认...")
            try:
                triggered = frame.evaluate(SUBMIT_QUIZ)
                if not triggered:
                    if logger:
                        logger("⚠️ 未找到可用的提交按钮，已保留当前测验。")
                    return False
            except Exception as exc:
                # A click can destroy its execution context during navigation.
                if logger:
                    logger(f"提交触发后正在核验页面状态: {exc}")

            deadline = time.monotonic() + self.SUBMIT_TIMEOUT
            while time.monotonic() < deadline:
                if self.is_quiz_completed(frame):
                    if logger:
                        logger("✅ 平台已确认测验提交完成。")
                    return True
                # Confirmation dialogs can live in the quiz, its parent, or top page.
                for target in list(page.frames):
                    try:
                        target.evaluate(CONFIRM_QUIZ, submission_token)
                    except Exception:
                        pass
                page.wait_for_timeout(300)
            if logger:
                logger("⚠️ 平台未确认提交成功（可能存在校验提示或网络异常），已保留当前测验，请检查页面。")
            return False
        finally:
            page.remove_listener("dialog", accept_dialog)

    # ==========================================
    # Chapter Switching
    # ==========================================

    CHAPTER_SWITCH_TIMEOUT = 12.0
    CHAPTER_RETRIES = 3

    def _chapter_states(self):
        states = []
        if self.page:
            for frame in list(self.page.frames):
                try:
                    states.append((frame, frame.evaluate(CHAPTER_STATE)))
                except Exception:
                    pass
        return states

    def _chapter_catalog(self, states):
        if not states:
            return None, {}, ""
        frame, state = max(states, key=lambda item: len(item[1]["nodes"]))
        ids = {node["id"] for node in state["nodes"]}
        current = state["id"]
        # Some versions update the URL while leaving the hidden chapter input stale.
        source = getattr(self, "_chapter_identity_source", None)
        if source:
            source_frame, source_key = source
            source_id = next((s["identities"].get(source_key) for f, s in states
                              if f == source_frame), "")
            if source_id in ids:
                current = source_id
        if current not in ids:
            current = next((s["id"] for _, s in states if s["id"] in ids), current)
        return frame, state, current

    def _chapter_changed(self, before, expected_id=""):
        initial = {(frame, key): value for frame, state in before
                   for key, value in state["identities"].items()}
        for frame, state in self._chapter_states():
            for key, value in state["identities"].items():
                if (value and value != initial.get((frame, key), "") and
                        (not expected_id or value == expected_id)):
                    self._chapter_identity_source = (frame, key)
                    return True
        return False

    def _wait_for_chapter_change(self, before, expected_id=""):
        deadline = time.monotonic() + self.CHAPTER_SWITCH_TIMEOUT
        while time.monotonic() < deadline:
            if self._chapter_changed(before, expected_id):
                return True
            self.page.wait_for_timeout(250)
        return False

    def check_all_chapters_completed(self) -> bool:
        _, state, _ = self._chapter_catalog(self._chapter_states())
        nodes = state.get("nodes", [])
        return bool(nodes) and all(node["completed"] for node in nodes)

    def navigate_to_first_unfinished_chapter(self, exclude_chapter_id: str = "", logger=None) -> bool:
        states = self._chapter_states()
        frame, state, current = self._chapter_catalog(states)
        for node in state.get("nodes", []):
            if node["completed"] or node["locked"] or node["id"] == exclude_chapter_id:
                continue
            if node["id"] == current:
                return not bool(exclude_chapter_id)
            try:
                frame.evaluate(CHAPTER_CLICK, {"targetId": node["id"], "nativeNext": False})
                if self._wait_for_chapter_change(states, node["id"]):
                    if logger:
                        logger(f"已定位至未完成章节：【{node['title']}】")
                    self.inject_anti_pause_shield()
                    return True
            except Exception as exc:
                if logger:
                    logger(f"跳转未完成章节异常: {exc}")
            # Preserve the selected lesson when it failed to load.
            return False
        return False

    def switch_to_next_chapter(self, logger=None) -> bool:
        if not self.page or self.page.is_closed():
            self.find_page()
        if not self.page:
            return False
        before = self._chapter_states()
        catalog_frame, state, current = self._chapter_catalog(before)
        nodes = state.get("nodes", [])
        current_index = next((i for i, node in enumerate(nodes) if node["id"] == current), -1)
        target = nodes[current_index + 1] if 0 <= current_index < len(nodes) - 1 else None
        if nodes and current_index == len(nodes) - 1:
            return False
        expected_id = target["id"] if target else ""
        for attempt in range(self.CHAPTER_RETRIES):
            if attempt:
                # A slow prior click must not cause another click to skip a lesson.
                if self._chapter_changed(before, expected_id):
                    self.inject_anti_pause_shield()
                    return True
                if logger:
                    logger(f"正在重试切换下一节（{attempt + 1}/{self.CHAPTER_RETRIES}）...")
            try:
                if target:
                    # Refresh lock state; the platform may unlock a lesson after grading.
                    catalog_frame.evaluate(CHAPTER_CLICK, {"targetId": expected_id, "nativeNext": False})
                else:
                    for frame, _ in self._chapter_states():
                        if frame.evaluate(CHAPTER_CLICK, {"targetId": "", "nativeNext": True}):
                            break
            except Exception as exc:
                if logger:
                    logger(f"切章操作后正在核验页面状态: {exc}")
            if self._wait_for_chapter_change(before, expected_id):
                if logger:
                    logger("✅ 已确认切换至下一节。")
                self.inject_anti_pause_shield()
                return True
        if logger:
            logger("⚠️ 未确认章节变化，已保留当前页面；请检查平台提示或网络状态。")
        return False
