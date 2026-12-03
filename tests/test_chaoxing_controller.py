"""Regression tests on isolated browser fixtures; no live courses are accessed."""
import os
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from core.chaoxing_controller import ChaoxingController
from core.chaoxing_dom import FILL_ANSWER
from core.font_decoder import CxSecretFontDecodeError, CxSecretFontDecoder
from core.task_worker import AutomationWorker
from config import AppConfig


def question(kind="多选题", checked=""):
    options = "".join(
        f'<li><label>{letter}. 选项<input type="{"checkbox" if kind == "多选题" else "radio"}" '
        f'name="answer" value="{letter}" {"checked" if letter in checked else ""}></label></li>'
        for letter in "ABC"
    )
    return f'<div class="marBom60"><div class="TiMu"><h3>{kind} 示例（总分：10）</h3><ul>{options}</ul></div></div>'


class ControllerTests(unittest.TestCase):
    FAKE_FONT_TOOLS = """
var Typr = {
    parse: function() { return [{}]; },
    U: {
        codeToGlyph: function(font, codePoint) { return codePoint === 0x5355 ? 0 : codePoint; },
        glyphToPath: function(font, glyphId) { return {cmds: ['M'], crds: [glyphId]}; }
    }
};
globalThis.md5 = function() { return '000000000000000000000000feedbeef'; };
"""

    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(channel=os.environ.get("UI_TEST_CHANNEL", "msedge"))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.context = self.browser.new_context()
        self.context.route("**/*", lambda route: route.fulfill(content_type="text/html", body="<html><body></body></html>"))
        self.page = self.context.new_page()
        self.page.goto("https://fixture.test/studentstudy?chapterId=1")
        self.ctrl = ChaoxingController(self.context)
        self.ctrl.page = self.page
        self.ctrl.SUBMIT_TIMEOUT = 0.8
        self.ctrl.CHAPTER_SWITCH_TIMEOUT = 0.6
        self.ctrl.CHAPTER_RETRIES = 1
        self.ctrl.TASK_CARD_TIMEOUT = 0.8

    def tearDown(self):
        self.context.close()

    def fill(self, answers, submit=False, frame=None):
        return self.ctrl.fill_and_submit_quiz(frame or self.page.main_frame, answers,
                                             auto_submit=submit, answer_delay=0)

    def selected_values(self):
        return self.page.locator("input:checked").evaluate_all("els => els.map(el => el.value)")

    def test_video_mute_lock_survives_player_override_and_replacement(self):
        self.page.set_content('<video id="current" style="width:320px;height:180px"></video>')

        self.ctrl.handle_video(self.page.main_frame, mute=True)
        self.assertTrue(self.page.locator('#current').evaluate('video => video.muted'))

        self.page.locator('#current').evaluate('video => { video.muted = false; }')
        self.page.wait_for_timeout(300)
        self.assertTrue(self.page.locator('#current').evaluate('video => video.muted'))

        self.page.locator('#current').evaluate(
            'video => { video.outerHTML = `<video id="replacement" style="width:320px;height:180px"></video>`; }'
        )
        self.page.wait_for_timeout(300)
        replacement = self.page.locator('#replacement')
        self.assertTrue(replacement.evaluate('video => video.muted'))
        self.assertTrue(replacement.evaluate('video => video.defaultMuted'))

        self.ctrl.handle_video(self.page.main_frame, mute=False)
        self.assertFalse(replacement.evaluate('video => video.muted'))
        self.assertFalse(replacement.evaluate('video => video.defaultMuted'))
        self.assertFalse(replacement.evaluate('video => video.hasAttribute("muted")'))

    def test_video_speed_survives_player_override_replacement_and_setting_change(self):
        self.page.set_content('<video style="width:320px;height:180px"></video>')
        self.page.evaluate("window.__anti_pause_shield_injected__ = true")
        self.ctrl.handle_video(self.page.main_frame, speed=4)
        self.assertEqual(self.ctrl.get_video_progress(self.page.main_frame)['playbackRate'], 4)
        self.page.locator('video').evaluate('v => { v.playbackRate = 1; }')
        self.page.wait_for_function("document.querySelector('video').playbackRate === 4")
        self.page.locator('video').evaluate('v => { v.outerHTML = `<video style="width:320px;height:180px"></video>`; }')
        self.page.wait_for_function("document.querySelector('video').playbackRate === 4")
        self.ctrl.handle_video(self.page.main_frame, speed=16)
        self.assertEqual(self.ctrl.get_video_progress(self.page.main_frame)['playbackRate'], 16)

    def test_video_speed_limits_use_current_ancestor_not_hidden_sibling(self):
        self.page.set_content('<iframe name="old" style="display:none" src="/cards?old"></iframe><iframe name="current" src="/cards?current"></iframe>')
        self.page.frame(name='old').set_content('<script>window.AttachmentSetting={defaults:{schooldoublespeed:0}}</script>')
        frame = self.page.frame(name='current')
        frame.set_content('<video style="width:320px;height:180px"></video>')
        self.ctrl.handle_video(frame, speed=4)
        self.assertEqual(self.ctrl.get_video_progress(frame)['playbackRate'], 4)
        frame.evaluate("window.AttachmentSetting = {defaults:{schooldoublespeed:'0'}}")
        self.ctrl.handle_video(frame, speed=4)
        progress = self.ctrl.get_video_progress(frame)
        self.assertEqual(progress['playbackRate'], 1)
        self.assertEqual(progress['requestedSpeed'], 4)
        self.assertIn('课程限制', progress['speedReason'])

    def test_video_speed_attachment_limit_does_not_apply_to_other_video(self):
        self.page.set_content('''<iframe name="video" src="/video"></iframe><script>
            window.AttachmentSetting={attachments:[{type:'video',objectid:'a',property:{doublespeed:0}},
            {type:'video',objectid:'b',property:{doublespeed:1}}]};</script>''')
        frame = self.page.frame(name='video')
        frame.set_content('''<video style="width:320px;height:180px"></video><script>window.attachment={objectid:'b'};</script>''')
        self.ctrl.handle_video(frame, speed=4)
        self.assertEqual(self.ctrl.get_video_progress(frame)['playbackRate'], 4)
        frame.evaluate("window.attachment.objectid = 'a'")
        self.ctrl.handle_video(frame, speed=4)
        self.assertEqual(self.ctrl.get_video_progress(frame)['playbackRate'], 1)

    def test_original_speed_replay_remains_original_on_next_poll(self):
        self.page.set_content('<video style="width:320px;height:180px"></video>')
        video = self.page.locator('video')
        video.evaluate("v => Object.defineProperty(v, 'ended', {configurable:true, value:true})")
        with patch('core.chaoxing_controller.time.sleep'):
            self.ctrl.handle_video(self.page.main_frame, speed=4)
        video.evaluate("v => Object.defineProperty(v, 'ended', {configurable:true, value:false})")
        self.ctrl.handle_video(self.page.main_frame, speed=4)
        progress = self.ctrl.get_video_progress(self.page.main_frame)
        self.assertEqual(progress['playbackRate'], 1)
        self.assertIn('补足观看时长', progress['speedReason'])

    def task_tabs(self, titles=None, delayed=False, frame=None):
        titles = titles or ['元曲作家', '元曲《赵氏孤儿》', '元曲《西厢记》']
        tabs = ''.join(f'<li class="{"active" if i == 1 else ""}" onclick="selectCard({i})"><span>{title}</span></li>'
                       for i, title in enumerate(titles))
        (frame or self.page).set_content('<ul class="prev_ul">' + tabs + '</ul><div id="content"><video data-task="1"></video></div>' + '''
            <script>
            window.clicks=0;
            function selectCard(i) {
                clicks++;
                document.querySelectorAll('.prev_ul li').forEach((el,j)=>el.classList.toggle('active',i===j));
                const render=()=>document.querySelector('#content').innerHTML='<video data-task="'+i+'"></video>';
                ''' + ('setTimeout(render, 350);' if delayed else 'render();') + '''
            }
            </script>''')

    def test_enumerate_all_video_tabs_without_quiz_keywords(self):
        self.task_tabs()
        cards = self.ctrl.get_task_cards()
        self.assertEqual(len(cards), 3)
        self.assertEqual([c['key'] for c in cards], ['0', '1', '2'])
        self.assertFalse(any(c['is_quiz'] for c in cards))
        self.assertTrue(self.ctrl.select_task_card(cards[0]))
        self.assertEqual(self.page.locator('video').get_attribute('data-task'), '0')
        self.assertEqual(self.page.evaluate('clicks'), 1)
        self.assertTrue(self.ctrl.select_task_card(self.ctrl.get_task_cards()[2]))
        self.assertEqual(self.page.locator('video').get_attribute('data-task'), '2')

    def add_navigation(self, class_name='tabs', labels=('目录', '讨论', '笔记', '标注')):
        self.page.locator('body').evaluate('''(body, args) => {
            const nav = document.createElement('ul');
            nav.className = args.className;
            nav.setAttribute('role', 'tablist');
            for (const title of args.labels) {
                const li = document.createElement('li');
                li.textContent = title;
                li.onclick = () => window.navigationClicks = (window.navigationClicks || 0) + 1;
                nav.appendChild(li);
            }
            body.prepend(nav);
        }''', dict(className=class_name, labels=list(labels)))

    def test_sidebar_with_more_tabs_never_replaces_three_task_cards(self):
        self.task_tabs()
        self.add_navigation()
        cards = self.ctrl.get_task_cards()
        self.assertEqual([c['title'] for c in cards], ['元曲作家', '元曲《赵氏孤儿》', '元曲《西厢记》'])
        self.assertTrue(self.ctrl.select_task_card(cards[2]))
        self.assertEqual(self.page.locator('video').get_attribute('data-task'), '2')
        self.assertIsNone(self.page.evaluate('window.navigationClicks'))

    def test_navigation_only_page_has_no_task_cards_or_quiz_fallback(self):
        for class_name in ('tabs', 'tab_nav', 'nav_tab', 'prev_ul'):
            with self.subTest(class_name=class_name):
                self.page.set_content('<video></video>')
                self.add_navigation(class_name)
                self.assertEqual(self.ctrl.get_task_cards(), [])
                self.assertFalse(self.ctrl.switch_to_quiz_tab())
                self.assertIsNone(self.page.evaluate('window.navigationClicks'))

    def test_generic_tabs_with_quiz_word_are_not_content_evidence(self):
        self.page.set_content('<video></video>')
        self.add_navigation('tabs', ('讨论', '作业讨论', '笔记', '标注'))
        self.assertEqual(self.ctrl.get_task_cards(), [])
        self.assertFalse(self.ctrl.switch_to_quiz_tab())
        self.assertIsNone(self.page.evaluate('window.navigationClicks'))

    def test_quiz_fallback_uses_content_strip_with_sidebar_present(self):
        self.task_tabs(['第一视频', '第二视频', '章节测试'])
        self.add_navigation()
        self.assertTrue(self.ctrl.switch_to_quiz_tab())
        self.assertEqual(self.page.locator('video').get_attribute('data-task'), '2')
        self.assertEqual(self.page.evaluate('clicks'), 1)
        self.assertIsNone(self.page.evaluate('window.navigationClicks'))

    def test_sidebar_in_another_frame_does_not_win_by_item_count(self):
        self.page.set_content('<iframe name="content"></iframe>')
        self.add_navigation()
        self.task_tabs(frame=self.page.frame(name='content'))
        cards = self.ctrl.get_task_cards()
        self.assertEqual(len(cards), 3)
        self.assertTrue(self.ctrl.select_task_card(cards[2]))
        self.assertIsNone(self.page.evaluate('window.navigationClicks'))

    def test_real_video_titles_may_contain_navigation_words(self):
        self.task_tabs(['元曲讨论专题', '笔记写作方法', '文本标注方法'])
        self.assertEqual(len(self.ctrl.get_task_cards()), 3)

    def test_unclassified_strip_requires_real_content_switch_handler(self):
        self.page.set_content('''<div class="tabs"><button onclick="changeDisplayContent(0)">第一视频</button>
            <button onclick="changeDisplayContent(1)">第二视频</button></div><video data-task="0"></video>
            <script>function changeDisplayContent(i) {document.querySelector('video').dataset.task=i;}</script>''')
        self.add_navigation('tab_nav')
        cards = self.ctrl.get_task_cards()
        self.assertEqual([c['title'] for c in cards], ['第一视频', '第二视频'])
        self.assertTrue(self.ctrl.select_task_card(cards[1]))
        self.assertEqual(self.page.locator('video').get_attribute('data-task'), '1')
        self.assertIsNone(self.page.evaluate('window.navigationClicks'))

    def test_stale_card_cannot_click_replacement_navigation(self):
        self.task_tabs()
        card = self.ctrl.get_task_cards()[2]
        self.page.locator('.prev_ul').evaluate('el=>el.remove()')
        self.add_navigation('prev_ul')
        self.assertFalse(self.ctrl.select_task_card(card))
        self.assertIsNone(self.page.evaluate('window.navigationClicks'))

    def test_stale_card_cannot_click_different_strip_at_same_index(self):
        self.task_tabs()
        card = self.ctrl.get_task_cards()[2]
        self.page.locator('.prev_ul').evaluate('el=>el.replaceWith(el.cloneNode(true))')
        self.assertFalse(self.ctrl.select_task_card(card))
        self.assertEqual(self.page.evaluate('clicks'), 0)

    def test_duplicate_tab_labels_have_distinct_keys(self):
        self.task_tabs(['章节测验', '章节测验', '章节测验'])
        cards = self.ctrl.get_task_cards()
        self.assertEqual(len({c['key'] for c in cards}), 3)
        self.assertTrue(all(c['is_quiz'] for c in cards))

    def test_task_tabs_inside_iframe(self):
        self.page.set_content('<iframe name="cards"></iframe>')
        frame = self.page.frame(name='cards')
        self.task_tabs(frame=frame)
        cards = self.ctrl.get_task_cards()
        self.assertEqual(len(cards), 3)
        self.assertTrue(self.ctrl.select_task_card(cards[2]))
        self.assertEqual(frame.locator('video').get_attribute('data-task'), '2')

    def test_select_waits_for_lazy_content_after_active_marker_changes(self):
        self.task_tabs(delayed=True)
        self.assertTrue(self.ctrl.select_task_card(self.ctrl.get_task_cards()[2]))
        self.assertEqual(self.page.locator('video').get_attribute('data-task'), '2')

    def test_task_tab_click_without_content_change_is_failure(self):
        self.task_tabs()
        self.page.evaluate('''() => window.selectCard=i=>document.querySelectorAll('.prev_ul li').forEach((el,j)=>el.classList.toggle('active',i===j))''')
        self.assertFalse(self.ctrl.select_task_card(self.ctrl.get_task_cards()[2]))

    def test_tab_switch_waits_for_replaced_iframe_document(self):
        self.context.unroute('**/*')
        self.context.route('**/*', lambda route: route.fulfill(
            content_type='text/html', body='<video data-task="' + route.request.url.rsplit('=', 1)[-1] + '"></video>'))
        self.page.set_content('''<ul class="prev_ul">
            <li class="active" onclick="loadCard(0)">第一视频</li>
            <li onclick="loadCard(1)">第二视频</li></ul>
            <iframe name="task" src="https://fixture.test/knowledge/cards?num=0"></iframe>
            <script>function loadCard(i) {
                document.querySelectorAll('li').forEach((el,j)=>el.classList.toggle('active',i===j));
                setTimeout(()=>document.querySelector('iframe').src='https://fixture.test/knowledge/cards?num='+i, 200);
            }</script>''')
        self.page.wait_for_load_state()
        self.assertTrue(self.ctrl.select_task_card(self.ctrl.get_task_cards()[1]))
        self.assertEqual(self.page.frame(name='task').locator('video').get_attribute('data-task'), '1')

    def test_hidden_card_stays_paused_when_active_card_resumes(self):
        self.page.set_content('<iframe name="old" style="display:none"></iframe><iframe name="current"></iframe>')
        for frame in self.page.frames[1:]:
            frame.set_content('<video></video>')
        self.ctrl.set_allow_pause(False)
        self.assertTrue(self.page.frame(name='old').evaluate('window.__allow_pause__'))
        self.assertFalse(self.page.frame(name='current').evaluate('window.__allow_pause__'))

    def test_hidden_card_frames_do_not_participate_in_task_scan(self):
        self.page.set_content('<iframe name="old" style="display:none"></iframe><iframe name="current"></iframe>')
        self.page.frame(name='old').set_content('<video></video>' + question())
        current = self.page.frame(name='current')
        current.set_content('<video></video>' + question())
        self.assertEqual(self.ctrl.find_video_frames(), [current])
        self.assertEqual(self.ctrl.find_quiz_frames(), [current])

    def test_completed_sibling_card_cannot_complete_current_video(self):
        self.page.set_content('<iframe name="old" src="/knowledge/cards?num=0"></iframe><iframe name="current" src="/knowledge/cards?num=1"></iframe>')
        self.page.wait_for_load_state()
        self.page.frame(name='old').set_content('<video></video><script>window.AttachmentSetting={attachments:[{type:"video",isPassed:true}]}</script>')
        current = self.page.frame(name='current')
        current.set_content('<video></video>')
        self.assertFalse(self.ctrl.is_video_task_completed(current))

    def test_attachment_completion_matches_this_video_objectid(self):
        self.page.set_content('''<iframe name="video" src="/modules/video?objectid=b"></iframe><script>
            window.AttachmentSetting={attachments:[{type:'video',objectid:'a',isPassed:true},
            {type:'video',objectid:'b',isPassed:false}]};</script>''')
        self.page.wait_for_load_state()
        frame = self.page.frame(name='video')
        frame.set_content('<video></video>')
        self.assertFalse(self.ctrl.is_video_task_completed(frame))
        self.page.evaluate('AttachmentSetting.attachments[1].isPassed=true')
        self.assertTrue(self.ctrl.is_video_task_completed(frame))

    def test_worker_processes_mixed_real_tabs_before_next_section(self):
        self.page.set_content('''<ul class="prev_ul">
            <li class="active" onclick="showCard(0)">元曲一</li>
            <li onclick="showCard(1)">章节测试</li>
            <li onclick="showCard(2)">元曲二</li>
            <li onclick="showCard(3)">章节测试</li></ul><div id="content"></div>
            <script>
            window.done=[];
            function showCard(i) {
                document.querySelectorAll('.prev_ul li').forEach((el,j)=>el.classList.toggle('active',j===i));
                document.querySelector('#content').innerHTML=i%2 ?
                    '<div class="TiMu"><h3>单选题 '+i+'</h3><ul><li><label>A<input type="radio" name="ans"></label></li></ul></div>'+
                    '<button onclick="submitQuiz('+i+')">提交</button>' :
                    '<video data-task="'+i+'"></video>';
            }
            function submitQuiz(i) {
                done.push(i);
                document.querySelector('#content').innerHTML='已提交，待批阅';
            }
            showCard(0);
            </script>''')
        worker = AutomationWorker(AppConfig(deepseek_mode='api', deepseek_api_key='fixture', answer_delay=0))
        self.add_navigation()

        def video_done(frame, **_):
            frame.evaluate("done.push(Number(document.querySelector('video').dataset.task))")
            return True

        def next_section(**_):
            self.assertEqual(self.page.evaluate('done'), [0, 1, 2, 3])
            return False

        with ExitStack() as stack:
            stack.enter_context(patch('core.task_worker.time.sleep'))
            stack.enter_context(patch('core.task_worker.BrowserManager.is_cdp_alive', return_value=True))
            stack.enter_context(patch('core.task_worker.BrowserManager.get_cdp_endpoint', return_value='ws://127.0.0.1:9222/devtools/browser/fixture'))
            stack.enter_context(patch('core.task_worker.manager.broadcast'))
            playwright = stack.enter_context(patch('core.task_worker.sync_playwright'))
            playwright.return_value.__enter__.return_value.chromium.connect_over_cdp.return_value.contexts = [self.context]
            stack.enter_context(patch('core.task_worker.ChaoxingController', return_value=self.ctrl))
            deepseek = stack.enter_context(patch('core.task_worker.DeepSeekController'))
            deepseek.query_via_api.return_value = {1: 'A'}
            stack.enter_context(patch.object(self.ctrl, 'find_page', return_value=self.page))
            stack.enter_context(patch.object(self.ctrl, 'navigate_to_first_unfinished_chapter', return_value=True))
            stack.enter_context(patch.object(self.ctrl, 'handle_video', side_effect=video_done))
            stack.enter_context(patch.object(self.ctrl, 'check_all_chapters_completed', return_value=True))
            next_mock = stack.enter_context(patch.object(self.ctrl, 'switch_to_next_chapter', side_effect=next_section))
            worker.run()
            next_mock.assert_called_once()
        self.assertEqual(self.page.evaluate('done'), [0, 1, 2, 3])
        self.assertIsNone(self.page.evaluate('window.navigationClicks'))

    def test_nested_question_wrappers_extract_once_and_share_fill_order(self):
        self.page.set_content(question())
        text, data = self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertEqual(len(data), 1)
        self.assertEqual(len(data[0]["options"]), 3)
        self.assertIn("多选题", text)
        self.fill({1: "AC"})
        self.assertEqual(self.selected_values(), ["A", "C"])

    def secret_question(self, include_font=True):
        font = """
            <style>@font-face { font-family: 'cxsecret';
                src: url(data:font/ttf;base64,AA==); }
                .font-cxsecret { font-family: 'cxsecret'; }</style>
        """ if include_font else ""
        self.page.set_content(font + """
            <div class="TiMu"><h3><span class="font-cxsecret">亝</span></h3>
            <ul><li><label>A. 选项<input type="radio" name="answer" value="A"></label></li></ul></div>
        """)

    def test_plain_quiz_does_not_load_font_decoder_resources(self):
        self.page.set_content(question("单选题"))
        with patch.object(CxSecretFontDecoder, "_load_resources",
                          side_effect=AssertionError("plain pages must not load font assets")):
            text, data = self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertIn("单选题 示例", text)
        self.assertEqual(data[0]["title"], "单选题 示例（总分：10）")

    def test_pinned_typr_bundle_loads_in_browser(self):
        bundle, _ = CxSecretFontDecoder._load_resources()
        self.assertTrue(self.page.evaluate(CxSecretFontDecoder._loader_script(bundle)))
        types_and_hash = self.page.evaluate("""() => [
            typeof __cxSecretFontTools.Typr.parse,
            typeof __cxSecretFontTools.Typr.U.glyphToPath,
            typeof __cxSecretFontTools.md5,
            __cxSecretFontTools.md5('test')
        ]""")
        self.assertEqual(types_and_hash, ["function", "function", "function",
                                          "098f6bcd4621d373cade4e832627b4f6"])

    def test_secret_font_is_decoded_before_question_extraction(self):
        self.secret_question()
        with patch.object(CxSecretFontDecoder, "_load_resources",
                          return_value=(self.FAKE_FONT_TOOLS, {"feedbeef": ord("人")})):
            text, data = self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertEqual(data[0]["title"], "人")
        self.assertIn("人", text)
        self.assertEqual(self.page.locator(".font-cxsecret").count(), 0)

    def test_plain_fallback_characters_inside_secret_block_remain_unchanged(self):
        self.secret_question()
        self.page.locator(".font-cxsecret").evaluate("el => el.textContent = '单亝'")
        with patch.object(CxSecretFontDecoder, "_load_resources",
                          return_value=(self.FAKE_FONT_TOOLS, {"feedbeef": ord("人")})):
            _, data = self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertEqual(data[0]["title"], "单人")

    def test_missing_secret_font_raises_without_mutating_dom(self):
        self.secret_question(include_font=False)
        with patch.object(CxSecretFontDecoder, "_load_resources",
                          return_value=(self.FAKE_FONT_TOOLS, {"feedbeef": ord("人")})):
            with self.assertRaisesRegex(CxSecretFontDecodeError, "内嵌 Base64 字体"):
                self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertEqual(self.page.locator(".font-cxsecret").inner_text(), "亝")
        self.assertEqual(self.page.locator(".font-cxsecret").count(), 1)

    def test_unmapped_secret_glyph_raises_without_mutating_dom(self):
        self.secret_question()
        with patch.object(CxSecretFontDecoder, "_load_resources",
                          return_value=(self.FAKE_FONT_TOOLS, {})):
            with self.assertRaisesRegex(CxSecretFontDecodeError, "字形未能匹配"):
                self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertEqual(self.page.locator(".font-cxsecret").inner_text(), "亝")
        self.assertEqual(self.page.locator(".font-cxsecret").count(), 1)

    def test_checkbox_clicks_once_and_removes_stale_choices(self):
        self.page.set_content(question(checked="B") + '<script>window.clicks=0; document.addEventListener("click",e=>{if(e.target.tagName==="INPUT") clicks++})</script>')
        self.fill({1: "AC"})
        self.assertEqual(self.selected_values(), ["A", "C"])
        self.assertEqual(self.page.evaluate("clicks"), 3)
        self.fill({1: "AC"})
        self.assertEqual(self.page.evaluate("clicks"), 3)

    def test_custom_multi_choice_handlers_run_once(self):
        self.page.set_content('''<div class="TiMu"><h3>多选题</h3><ul>
            <li qtype="1"><span class="num_option" data="A" onclick="this.classList.toggle('check_answer')">A</span></li>
            <li qtype="1"><span class="num_option" data="B" onclick="this.classList.toggle('check_answer')">B</span></li>
            </ul></div>''')
        self.fill({1: "AB"})
        self.assertEqual(self.page.locator(".check_answer").count(), 2)

    def test_multi_choice_stem_containing_judgment_is_not_misclassified(self):
        options = "".join(
            f'<li><label>{letter}. 选项<input type="checkbox" name="answer" value="{letter}"></label></li>'
            for letter in "ABCD"
        )
        self.page.set_content(
            '<div class="TiMu"><h3>9. 【多选题】以下选项中，switch语句判断条件可以接收的数据类型有哪些？</h3>'
            f'<ul>{options}</ul></div>'
        )

        _, raw_data = self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertEqual(raw_data[0]["type"], "多选题")
        self.fill({1: "ABCD"})
        self.assertEqual(self.selected_values(), ["A", "B", "C", "D"])

    def test_multi_choice_with_nested_rich_text_list_and_external_link(self):
        self.page.set_content('''
            <div class="TiMu"><h3>3. 【多选题】面向对象语言的特点包括：</h3><ul class="Zy_ulTop">
                <li qtype="1">
                    <span class="num_option" data="A" onclick="this.classList.toggle('check_answer')">A</span>
                    <div style="float:right"><ul><li>继承</li></ul></div>
                </li>
                <li qtype="1">
                    <span class="num_option" data="B" onclick="this.classList.toggle('check_answer')">B</span>
                    <div>难维护</div>
                </li>
                <li qtype="1">
                    <span class="num_option" data="C" onclick="this.classList.toggle('check_answer')">C</span>
                    <div style="float:right">C. 封装</div>
                </li>
                <li qtype="1">
                    <span class="num_option" data="D" onclick="this.classList.toggle('check_answer')">D</span>
                    <div>多态</div>
                </li>
            </ul></div>
            <div class="TiMu"><h3>4. 【多选题】Java相关的网站包括</h3><ul class="Zy_ulTop">
                <li qtype="1">
                    <span class="num_option" data="A" onclick="this.classList.toggle('check_answer')">A</span>
                    <div>A jcp.org</div>
                </li>
                <li qtype="1">
                    <span class="num_option" data="B" onclick="this.classList.toggle('check_answer')">B</span>
                    <div><a href="http://java.com" target="_blank">java.com</a></div>
                </li>
                <li qtype="1">
                    <span class="num_option" data="C" onclick="this.classList.toggle('check_answer')">C</span>
                    <div><a href="https://www.oracle.com/technetwork/java/index.html">https://www.oracle.com/technetwork/java/index.html</a></div>
                </li>
                <li qtype="1">
                    <span class="num_option" data="D" onclick="this.classList.toggle('check_answer')">D</span>
                    <div>D java.sun.com</div>
                </li>
            </ul></div>
        ''')
        prompt, raw_data = self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertEqual(len(raw_data), 2)
        self.assertEqual(raw_data[0]["options"][0], "A. 继承")
        self.assertEqual(raw_data[0]["options"][1], "B. 难维护")
        self.assertEqual(raw_data[0]["options"][2], "C. 封装")
        self.assertEqual(raw_data[0]["options"][3], "D. 多态")
        self.assertEqual(raw_data[1]["options"][0], "A. jcp.org")
        self.assertEqual(raw_data[1]["options"][1], "B. java.com")
        self.assertTrue(raw_data[1]["options"][2].startswith("C. https://"))
        self.assertEqual(raw_data[1]["options"][3], "D. java.sun.com")

        self.fill({1: "ACD", 2: "ABCD"})
        q1_checked = self.page.locator('.TiMu').nth(0).locator('.check_answer').all_inner_texts()
        self.assertEqual(sorted(q1_checked), ["A", "C", "D"])
        q2_checked = self.page.locator('.TiMu').nth(1).locator('.check_answer').all_inner_texts()
        self.assertEqual(sorted(q2_checked), ["A", "B", "C", "D"])

    def test_fill_blank_and_essay_questions(self):
        self.page.set_content('''
            <div class="TiMu"><h3>6. 【填空题】Java三大体系</h3>
                <div class="blankItemDiv">
                    <span class="tiankong">第1空：</span>
                    <textarea id="answerEditor1" name="answerEditor1"></textarea>
                </div>
            </div>
            <div class="TiMu"><h3>7. 【简答题】简述Java特点</h3>
                <textarea id="answerEditor2" name="answerEditor2"></textarea>
            </div>
        ''')
        prompt, raw_data = self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertEqual(len(raw_data), 2)
        self.assertEqual(raw_data[0]["type"], "填空题")
        self.assertEqual(raw_data[1]["type"], "简答题")

        # Fill text answers
        essay_answer = "1. 跨平台\n2. 面向对象\n3. 健壮安全"
        self.fill({1: "JavaSE、JavaEE、JavaME", 2: essay_answer})
        self.assertEqual(self.page.locator('#answerEditor1').input_value(), "JavaSE、JavaEE、JavaME")
        self.assertEqual(self.page.locator('#answerEditor2').input_value(), essay_answer)

    def test_nested_blank_wrappers_serialize_each_answer_once(self):
        answers = ['JavaSE', 'JavaEE', 'JavaME', 'JRE', 'javac', 'bin', 'Path', 'CLASSPATH']
        fields = ''.join(f'''<div class="blankItemDiv"><div class="blankItemInp">
            <input type="text" name="blank{i}" oninput="window.writes.push(this.name)">
            </div></div>''' for i in range(len(answers)))
        self.page.set_content('<form id="answerForm"><div class="TiMu"><h3>填空题</h3>' + fields + '''</div>
            <button type="button" onclick="window.saved=Object.fromEntries(new FormData(answerForm));
                document.body.innerHTML='提交成功'">提交</button></form><script>window.writes=[]</script>''')
        prompt, data = self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertEqual(data[0]['blankCount'], 8)
        self.assertIn('共 8 空', prompt)
        logs = []
        self.assertTrue(self.ctrl.fill_and_submit_quiz(self.page.main_frame, {1: '；'.join(answers)},
                                                      answer_delay=0, logger=logs.append))
        self.assertEqual(self.page.evaluate('saved'), {f'blank{i}': value for i, value in enumerate(answers)})
        self.assertEqual(self.page.evaluate('writes'), [f'blank{i}' for i in range(8)])
        self.assertTrue(any('已填写并核验 8 个文本输入框' in log for log in logs))

    def test_single_blank_with_subquestions_preserves_line_breaks(self):
        self.page.set_content('''<div class="TiMu"><h3>填空题：回答以下四个小题</h3>
            <div class="blankItemDiv"><textarea name="answer"></textarea></div></div>''')
        answer = "1. 编译不通过\n2. 超出作用域\n3. 结果为3\n4. 结果为9、8、7"

        self.fill({1: answer})

        self.assertEqual(self.page.locator('textarea').input_value(), answer)

    def test_multi_blank_separators_and_answer_count(self):
        html = '''<div class="TiMu"><h3>填空题</h3><div class="blankItemDiv">
            <div class="blankItemInp"><textarea name="a"></textarea></div>
            <div class="blankItemInp"><textarea name="b"></textarea></div>
            <div class="blankItemInp"><textarea name="c"></textarea></div></div></div>
            <button onclick="window.submits=1">提交</button>'''
        for separator in ['；', ';', '\n', '、', '，', ' ']:
            with self.subTest(separator=repr(separator)):
                self.page.set_content(html)
                self.fill({1: separator.join(['JavaSE', 'JavaEE', 'JavaME'])})
                self.assertEqual(self.page.locator('textarea').evaluate_all('els=>els.map(el=>el.value)'),
                                 ['JavaSE', 'JavaEE', 'JavaME'])
        for answer in ['JavaSE；JavaEE', 'JavaSE；JavaEE；JavaME；JRE', 'JavaSE；；JavaME']:
            with self.subTest(answer=answer):
                self.page.set_content(html)
                self.assertFalse(self.fill({1: answer}, submit=True))
                self.assertIsNone(self.page.evaluate('window.submits'))
                self.assertEqual(self.page.locator('textarea').evaluate_all('els=>els.map(el=>el.value)'), ['', '', ''])

    def rich_text_fixture(self, registered=False):
        self.page.set_content('''<form id="answerForm"><div class="TiMu"><h3>简答题</h3>
            <div class="edui-editor" id="editorUi"><iframe id="ueditor_0"></iframe></div>
            <textarea id="answerEditor" name="essay" style="display:none"></textarea>
            </div><button type="button" onclick="window.saved=Object.fromEntries(new FormData(answerForm));
                document.body.innerHTML='提交成功，待批阅'">提交</button></form>''')
        if registered:
            self.page.evaluate('''() => {
                window.editorCalls=[];
                const body=document.querySelector('iframe').contentDocument.body;
                window.UE={instants: {existing: {
                    key:'answerEditor', container:document.querySelector('#editorUi'), body, isReady:true,
                    textarea:document.querySelector('#answerEditor'),
                    setContent(html) { editorCalls.push('setContent'); body.innerHTML=html; },
                    getContent() { return body.innerHTML; },
                    fireEvent(type) { editorCalls.push(type); },
                    sync() { editorCalls.push('sync'); this.textarea.value=this.getContent(); }
                }}, getEditor() { throw Error('Must not create a new editor'); }};
            }''')

    def test_ueditor_serializes_sibling_textarea_and_preserves_code(self):
        answer = 'public class HelloWorld {\n  List<String> values;\n  if (1 < 2 && 3 > 2) System.out.println("HelloWorld");\n}'
        for registered in [False, True]:
            with self.subTest(registered=registered):
                self.rich_text_fixture(registered)
                self.assertTrue(self.fill({1: answer}, submit=True))
                saved = self.page.evaluate('''() => {
                    const node=document.createElement('div'); node.innerHTML=saved.essay;
                    return {html:saved.essay, text:node.textContent};
                }''')
                self.assertIn('List&lt;String&gt;', saved['html'])
                self.assertIn('1 &lt; 2 &amp;&amp; 3 &gt; 2', saved['html'])
                self.assertEqual(saved['text'], answer.replace('\n', ''))
                if registered:
                    self.assertIn('sync', self.page.evaluate('editorCalls'))
                    self.assertIn('contentchange', self.page.evaluate('editorCalls'))

    def test_multiple_rich_text_blanks_keep_their_own_serialized_fields(self):
        blanks = ''.join(f'''<div class="blankItemDiv"><div class="blankItemInp">
            <div class="edui-editor"><iframe id="ueditor_{i}"></iframe></div>
            <textarea name="blank{i}" style="display:none"></textarea></div></div>''' for i in range(3))
        self.page.set_content('<form id="answerForm"><div class="TiMu"><h3>填空题</h3>' + blanks + '</div></form>')
        self.fill({1: 'JavaSE；JavaEE；JavaME'})
        self.assertEqual(self.page.evaluate('Object.fromEntries(new FormData(answerForm))'),
                         {f'blank{i}': f'<p>{value}</p>' for i, value in enumerate(['JavaSE', 'JavaEE', 'JavaME'])})

    def test_text_verification_requires_all_fields_to_match_and_does_not_repair(self):
        self.page.set_content('''<div class="TiMu"><h3>填空题</h3>
            <input type="text" value="旧答案"><input type="text" readonly value="其他答案"></div>
            <button onclick="window.submits=1">提交</button>''')
        self.assertFalse(self.fill({1: '甲；乙'}, submit=True))
        self.assertIsNone(self.page.evaluate('window.submits'))
        self.assertEqual(self.page.locator('input').nth(0).input_value(), '甲')
        self.rich_text_fixture(registered=True)
        self.fill({1: 'Java特点'})
        for stale in ['', '<p>旧答案</p>']:
            with self.subTest(stale=stale):
                self.page.locator('#answerEditor').evaluate('(el, value)=>el.value=value', stale)
                result = self.page.main_frame.evaluate(FILL_ANSWER, {'targetIdx': 0, 'answerStr': 'Java特点', 'verifyOnly': True})
                self.assertFalse(result['success'])
                self.assertEqual(self.page.locator('#answerEditor').input_value(), stale)
        self.assertIsNone(self.page.evaluate('window.saved'))

    def test_delayed_editor_field_reset_prevents_submission(self):
        self.rich_text_fixture(registered=True)
        self.page.locator('#answerEditor').evaluate('''el => el.addEventListener('change', () => {
            setTimeout(() => { el.value=''; }, 5);
        })''')
        logs = []
        self.assertFalse(self.ctrl.fill_and_submit_quiz(self.page.main_frame, {1: '完整的简答内容'},
                                                       answer_delay=0.03, logger=logs.append))
        self.assertIsNone(self.page.evaluate('window.saved'))
        self.assertTrue(any('复核失败' in log for log in logs))

    def test_ueditor_can_create_its_submitting_field_on_sync(self):
        self.rich_text_fixture(registered=True)
        self.page.evaluate('''() => {
            document.querySelector('#answerEditor').remove();
            const editor=UE.instants.existing;
            editor.textarea=null;
            editor.sync=function() {
                if (!this.textarea) {
                    this.textarea=document.createElement('textarea');
                    this.textarea.name='essay';
                    this.textarea.hidden=true;
                    this.container.after(this.textarea);
                }
                this.textarea.value=this.getContent();
            };
        }''')
        self.assertTrue(self.fill({1: '完整的简答内容'}, submit=True))
        self.assertEqual(self.page.evaluate('saved.essay'), '<p>完整的简答内容</p>')

    def test_unready_editor_or_missing_submitting_field_prevents_submission(self):
        self.rich_text_fixture(registered=True)
        self.page.evaluate('UE.instants.existing.isReady=false')
        self.assertFalse(self.fill({1: '完整的简答内容'}, submit=True))
        self.assertIsNone(self.page.evaluate('window.saved'))
        self.assertEqual(self.page.locator('#answerEditor').input_value(), '')
        self.rich_text_fixture()
        self.page.locator('#answerEditor').evaluate('el=>el.remove()')
        self.assertFalse(self.fill({1: '完整的简答内容'}, submit=True))
        self.assertIsNone(self.page.evaluate('window.saved'))

    def test_judgment_uses_semantics_before_position(self):
        self.page.set_content('''<div class="TiMu"><h3>判断题</h3><ul>
            <li qtype="3"><span class="num_option" data="false" onclick="this.classList.add('check_answer')">错误</span></li>
            <li qtype="3"><span class="num_option" data="true" onclick="this.classList.add('check_answer')">正确</span></li>
            </ul></div>''')
        self.fill({1: "正确"})
        self.assertEqual(self.page.locator(".check_answer").inner_text(), "正确")

    def test_readonly_checked_attribute_does_not_override_live_state(self):
        self.page.set_content(question(checked="B"))
        self.page.locator('input[value="B"]').uncheck()
        self.fill({1: "B"})
        self.assertEqual(self.selected_values(), ["B"])

    def test_ungraded_select_work_url_and_total_score_are_not_completed(self):
        self.page.goto("https://fixture.test/work/selectWorkQuestion?workId=2")
        self.page.set_content(question("单选题") + '<div class="total_score">总分：100</div><button>提交</button>')
        self.assertFalse(self.ctrl.is_quiz_completed(self.page.main_frame))

    def test_editable_form_wins_over_old_grade_or_review_url(self):
        self.page.goto("https://fixture.test/work/selectWorkQuestionYiPiYue?workId=2")
        self.page.set_content(question() + '<p>本次成绩：60</p><button>提交</button>')
        self.assertFalse(self.ctrl.is_quiz_completed(self.page.main_frame))

    def test_redo_is_not_completed(self):
        self.page.goto("https://fixture.test/work/selectWorkQuestionYiPiYue?workId=2")
        self.page.set_content("本次成绩：40，未达到及格线，请重做")
        self.assertFalse(self.ctrl.is_quiz_completed(self.page.main_frame))

    def test_submit_click_without_receipt_returns_false(self):
        self.page.set_content(question() + '<button onclick="window.submits=(window.submits||0)+1">提交</button>')
        self.assertFalse(self.fill({1: "AC"}, submit=True))
        self.assertEqual(self.page.evaluate("submits"), 1)

    def test_incomplete_answers_never_submit(self):
        self.page.set_content(question() + question() + '<button onclick="window.submits=1">提交</button>')
        self.assertFalse(self.fill({1: "A"}, submit=True))
        self.assertIsNone(self.page.evaluate("window.submits"))

    def test_wrong_selected_set_never_submits(self):
        self.page.set_content(question() + '<button onclick="window.submits=1">提交</button>')
        self.page.evaluate('''() => document.querySelector('input[value="C"]').addEventListener('click', e => e.preventDefault())''')
        self.assertFalse(self.fill({1: "AC"}, submit=True))
        self.assertIsNone(self.page.evaluate("window.submits"))

    def test_unsupported_question_is_not_silently_omitted(self):
        self.page.set_content(question() + '<div class="TiMu"><h3>连线题</h3><div class="line_match"></div></div>' +
                              '<button onclick="window.submits=1">提交</button>')
        _, data = self.ctrl.extract_quiz_questions(self.page.main_frame)
        self.assertEqual(len(data), 2)
        self.assertFalse(self.fill({1: "A", 2: "连线答案"}, submit=True))
        self.assertIsNone(self.page.evaluate("window.submits"))

    def test_missing_submit_button_returns_false(self):
        self.page.set_content(question())
        self.assertFalse(self.fill({1: "A"}, submit=True))

    def test_delayed_receipt_is_required_for_success(self):
        self.page.set_content(question() + '''<button onclick="setTimeout(()=>document.body.innerHTML='提交成功，待批阅', 200)">提交</button>''')
        self.assertTrue(self.fill({1: "AC"}, submit=True))

    def test_confirmation_click_without_receipt_is_not_success(self):
        self.page.set_content(question() + '''<button onclick="document.querySelector('#workpop').style.display='block'">提交</button>
            <div id="workpop" style="display:none"><button id="popok" onclick="window.confirms=(window.confirms||0)+1">确定</button></div>''')
        self.assertFalse(self.fill({1: "A"}, submit=True))
        self.assertEqual(self.page.evaluate("confirms"), 1)

    def test_parent_frame_confirmation(self):
        self.page.set_content('''<iframe name="quiz"></iframe><div id="workpop" style="display:none">
            <button id="popok" onclick="document.querySelector('iframe').contentDocument.body.innerHTML='已提交，待批阅'; this.parentNode.remove()">确定</button></div>''')
        frame = self.page.frame(name="quiz")
        frame.set_content(question() + '''<button onclick="parent.document.querySelector('#workpop').style.display='block'">提交</button>''')
        self.assertTrue(self.fill({1: "AC"}, submit=True, frame=frame))

    def test_native_dialog_listener_is_removed_after_submission(self):
        self.page.set_content(question() + '''<button onclick="if(confirm('确定提交？')) document.body.innerHTML='提交成功'">提交</button>''')
        self.assertTrue(self.fill({1: "A"}, submit=True))
        self.page.once("dialog", lambda dialog: dialog.dismiss())
        self.assertFalse(self.page.evaluate("confirm('after submission')"))

    def catalog(self, click="document.querySelector('#chapterIdid').value='2'", hidden=True):
        self.page.set_content((('<input id="chapterIdid" value="1">') if hidden else '') + f'''
            <div id="coursetree">
              <div class="posCatalog_select firstLayer">章标题</div>
              <div class="posCatalog_select" id="cur1"><span class="posCatalog_name posCatalog_active">第一节</span></div>
              <div class="posCatalog_select firstLayer" id="cur2"><span class="posCatalog_name" onclick="window.clicks=(window.clicks||0)+1; {click}">第二节</span><i class="catalog_points_sa"></i></div>
              <div class="posCatalog_select" id="cur3"><span class="posCatalog_name" onclick="window.thirdClicked=true">第三节</span></div>
            </div>''')

    def test_navigation_with_active_class_on_child_clicks_only_once(self):
        self.catalog()
        self.assertTrue(self.ctrl.switch_to_next_chapter())
        self.assertEqual(self.page.evaluate("clicks"), 1)
        self.assertIsNone(self.page.evaluate("window.thirdClicked"))

    def test_navigation_verifies_url_without_hidden_input(self):
        self.catalog("history.replaceState({},'', '?chapterId=2')", hidden=False)
        self.assertTrue(self.ctrl.switch_to_next_chapter())

    def test_navigation_verifies_url_when_hidden_input_is_stale(self):
        self.catalog("history.replaceState({},'', '?chapterId=2')")
        self.assertTrue(self.ctrl.switch_to_next_chapter())
        self.assertEqual(self.ctrl.get_current_chapter_title(), "第二节")
        self.page.locator('#cur3 .posCatalog_name').evaluate("el=>el.onclick=()=>history.replaceState({},'', '?chapterId=3')")
        self.assertTrue(self.ctrl.switch_to_next_chapter())
        self.assertEqual(self.page.evaluate("clicks"), 1)

    def test_no_change_is_failure_including_unfinished_navigation(self):
        self.catalog("void 0")
        self.assertFalse(self.ctrl.switch_to_next_chapter())
        self.assertFalse(self.ctrl.navigate_to_first_unfinished_chapter(exclude_chapter_id="1"))

    def test_navigation_waits_for_load_longer_than_three_seconds(self):
        self.catalog("setTimeout(()=>document.querySelector('#chapterIdid').value='2', 3300)")
        self.ctrl.CHAPTER_SWITCH_TIMEOUT = 4.2
        self.assertTrue(self.ctrl.switch_to_next_chapter())
        self.assertEqual(self.page.evaluate("clicks"), 1)

    def test_locked_chapter_does_not_click_or_jump_backwards(self):
        self.catalog()
        self.page.locator("#cur2").evaluate("el=>el.insertAdjacentHTML('beforeend','<i class=icon_lock></i>')")
        self.assertFalse(self.ctrl.switch_to_next_chapter())
        self.assertIsNone(self.page.evaluate("window.clicks"))
        self.assertIsNone(self.page.evaluate("window.thirdClicked"))

    def test_catalog_inside_iframe(self):
        self.page.set_content('<iframe name="catalog"></iframe>')
        self.page.frame(name="catalog").set_content('''<input id="chapterIdid" value="1"><div id="coursetree">
            <div class="posCatalog_select" id="cur1">第一节</div>
            <div class="posCatalog_select" id="cur2" onclick="document.querySelector('#chapterIdid').value='2'">第二节</div></div>''')
        self.assertTrue(self.ctrl.switch_to_next_chapter())

    def test_native_next_button_inside_iframe(self):
        self.page.set_content('<iframe name="study"></iframe>')
        self.page.frame(name="study").set_content('''<input id="chapterIdid" value="1"><button id="prevNextFocusNext"
            onclick="document.querySelector('#chapterIdid').value='2'">下一节</button>''')
        self.assertTrue(self.ctrl.switch_to_next_chapter())

    def test_end_of_catalog_does_not_restart_earlier_unfinished_chapter(self):
        self.catalog()
        self.page.locator("#chapterIdid").fill("3")
        self.assertFalse(self.ctrl.switch_to_next_chapter())
        self.assertIsNone(self.page.evaluate("window.clicks"))


if __name__ == "__main__":
    unittest.main()
