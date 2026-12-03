"""UI regression checks using an isolated local page and simulated API/WS events.
Run: python -m unittest discover -s tests -v
Requires: playwright and a locally installed Microsoft Edge (or UI_TEST_CHANNEL).
No real browser management, course actions, or settings writes are performed.
"""
import copy
import functools
import json
import os
from pathlib import Path
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import threading
import unittest
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
CONFIG = dict(app_mode='chaoxing', browser_type='edge', cdp_port=9333, video_speed=1.0,
              video_mute=True, auto_next_chapter=True, auto_submit_test=False,
              answer_delay=2.0, deepseek_mode='web', deepseek_api_key='')


class FrontendHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/static/'):
            self.path = self.path[len('/static'):]
        super().do_GET()

    def log_message(self, *_):
        pass


class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(
            FrontendHandler, directory=str(ROOT / 'web')))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f'http://127.0.0.1:{cls.server.server_port}'
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(channel=os.environ.get('UI_TEST_CHANNEL', 'msedge'))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        self.config = copy.deepcopy(CONFIG)
        self.task = dict(running=False, paused=False, mode='chaoxing')
        self.cdp = dict(alive=True, tabs=[{}, {}], chaoxing_tabs=[dict(title='课程：现代设计基础')], deepseek_tabs=[{}], ulearning_tabs=[])
        self.posts = []
        self.sockets = []
        self.errors = []
        self.fail_path = None
        self.fail_status = 200
        self.licensed = True
        self.device_code = 'DEV-ABCD-2345'
        self.context = self.browser.new_context(viewport=dict(width=1280, height=840), reduced_motion='reduce')
        self.context.route('**/api/**', self.api)
        self.context.route_web_socket('**/ws', self.capture_socket)
        self.page = self.context.new_page()
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.goto(self.base_url)
        expect(self.page.locator('#txtCdpShort')).to_contain_text('9333')
        self.assertEqual(len(self.sockets), 1)

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [], 'Uncaught frontend errors')

    def capture_socket(self, ws):
        self.ws = ws
        self.sockets.append(ws)

    def api(self, route):
        req = route.request
        path = urlparse(req.url).path
        if req.method == 'POST':
            data = req.post_data_json
            self.posts.append((path, data))
        if path == self.fail_path:
            if self.fail_status == 0:
                route.abort('failed')
            else:
                route.fulfill(status=self.fail_status, json=dict(success=False, message='模拟操作失败'))
            return
        if path == '/api/config':
            if req.method == 'POST':
                self.config.update(data)
                result = dict(success=True, config=self.config)
            else:
                result = self.config
        elif path == '/api/license/status':
            result = dict(licensed=self.licensed, device_code=self.device_code)
        elif path == '/api/license/activate':
            if data.get('license_key') == 'KEY-ABCD-234':
                self.licensed = True
                result = dict(success=True, message='授权成功')
            else:
                result = dict(success=False, message='授权码无效，请核对设备码和授权码')
        elif path == '/api/mode':
            self.config['app_mode'] = data['mode']
            self.task['mode'] = data['mode']
            result = dict(success=True, mode=data['mode'], message='模式已切换')
        elif path == '/api/status':
            result = dict(cdp=self.cdp, task=self.task, mode=self.config['app_mode'])
        elif path.startswith('/api/task/'):
            action = path.rsplit('/', 1)[1]
            if action == 'start':
                self.task.update(running=True, paused=False)
            elif action == 'pause':
                self.task['paused'] = True
            elif action == 'resume':
                self.task['paused'] = False
            elif action == 'stop':
                self.task.update(running=False, paused=False)
            result = dict(success=True, message=action)
        else:
            result = dict(success=True, message='操作成功')
        route.fulfill(json=result)

    def emit(self, event_type, data):
        self.ws.send(json.dumps(dict(type=event_type, data=data), ensure_ascii=False))

    def test_first_use_requires_activation(self):
        self.licensed = False
        self.posts.clear()
        self.sockets.clear()
        self.page.reload()
        expect(self.page.locator('#licenseGate')).to_be_visible()
        expect(self.page.locator('#deviceCode')).to_have_text(self.device_code)
        expect(self.page.locator('#workbench')).not_to_be_visible()
        expect(self.page.locator('#licenseKey')).to_be_focused()
        self.assertEqual(self.sockets, [])

        self.page.locator('#licenseKey').fill('KEY-AAAA-AAA')
        self.page.locator('#btnActivate').click()
        expect(self.page.locator('#licenseError')).to_contain_text('授权码无效')
        expect(self.page.locator('#workbench')).not_to_be_visible()

        self.page.locator('#licenseKey').fill('key-abcd-234')
        self.page.locator('#btnActivate').click()
        expect(self.page.locator('#licenseGate')).not_to_be_visible()
        expect(self.page.locator('#workbench')).to_be_visible()
        expect(self.page.locator('#txtCdpShort')).to_contain_text('9333')
        self.assertEqual([path for path, _ in self.posts], [
            '/api/license/activate', '/api/license/activate'])

    def test_task_start_pause_resume_stop(self):
        p = self.page
        expect(p.locator('#btnPause')).to_have_count(0)
        expect(p.locator('#btnStart')).to_contain_text('开始刷课')
        expect(p.locator('#btnStart')).to_have_attribute('aria-pressed', 'false')
        expect(p.locator('#btnStop')).to_be_disabled()
        p.locator('#btnStart').click()
        expect(p.locator('#heroBadge')).to_have_text('正在运行')
        expect(p.locator('#btnStart')).to_be_enabled()
        expect(p.locator('#btnStart')).to_contain_text('正在刷课')
        expect(p.locator('#btnStart')).to_have_attribute('aria-pressed', 'true')
        p.locator('#btnStart').click()
        expect(p.locator('#heroBadge')).to_have_text('已暂停')
        expect(p.locator('#btnStart')).to_be_enabled()
        expect(p.locator('#btnStart')).to_contain_text('开始刷课')
        expect(p.locator('#btnStart')).to_have_attribute('title', '继续刷课')
        p.locator('#btnStart').click()
        expect(p.locator('#heroBadge')).to_have_text('正在运行')
        p.locator('#btnStop').click()
        expect(p.locator('#heroBadge')).to_have_text('等待开始')
        expect(p.locator('#btnStart')).to_be_enabled()
        self.assertEqual([path for path, _ in self.posts], [
            '/api/task/start', '/api/task/pause', '/api/task/resume', '/api/task/stop'])

    def test_mode_sidebar_switches_to_ulearning(self):
        p = self.page
        expect(p.locator('[data-mode="chaoxing"]')).to_have_attribute('aria-current', 'page')
        self.cdp['ulearning_tabs'] = [dict(title='优学院章节测试')]
        p.locator('[data-mode="ulearning"]').click()
        expect(p.locator('[data-mode="ulearning"]')).to_have_attribute('aria-current', 'page')
        expect(p.locator('#appTitle')).to_contain_text('优学院刷题')
        expect(p.locator('#platformLinkTitle')).to_have_text('打开优学院')
        expect(p.locator('#txtCxShort')).to_have_text('优学院章节测试')
        expect(p.locator('#txtDsShort')).to_have_text('平台题库')
        expect(p.locator('#btnOpenDs')).not_to_be_visible()
        expect(p.locator('#btnStart')).to_contain_text('开始刷题')
        expect(p.locator('#taskSummaryLabel1')).to_have_text('答题间隔')
        expect(p.locator('#taskSummaryValue2')).to_have_text('手动确认')
        expect(p.locator('#taskSummaryValue3')).to_have_text('平台题库')
        self.assertEqual(self.posts[-1], ('/api/mode', {'mode': 'ulearning'}))

        p.locator('#btnStart').click()
        expect(p.locator('[data-mode="chaoxing"]')).to_be_disabled()
        expect(p.locator('#btnStart')).to_contain_text('正在刷题')

    def test_settings_roundtrip_and_validation(self):
        p = self.page
        p.locator('#btnOpenSettings').click()
        expect(p.locator('#cfgSpeed')).to_have_value('1')
        expect(p.locator('#cfgSubmit')).not_to_be_checked()
        p.locator('#cfgPort').fill('')
        p.locator('#btnSaveConfig').click()
        self.assertFalse(self.posts, 'Invalid settings must not be sent')
        p.locator('#cfgPort').fill('9444')
        p.locator('#cfgBrowser').select_option('edge')
        p.locator('#cfgSpeed').focus()
        p.locator('#cfgSpeed').press('ArrowRight')
        expect(p.locator('#cfgSpeedValue')).to_have_text('1.25×')
        p.locator('#cfgDelay').fill('3.5')
        p.locator('#cfgMute').uncheck()
        p.locator('#cfgNext').uncheck()
        p.locator('#cfgSubmit').check()
        p.locator('#cfgMode').select_option('api')
        expect(p.locator('#apiKeyItem')).to_be_visible()
        self.assertEqual(p.locator('#cfgApiKey').get_attribute('type'), 'password')
        p.locator('#cfgApiKey').fill('sk-example')
        p.locator('#btnSaveConfig').click()
        expect(p.locator('#settingsDrawer')).not_to_be_visible()
        self.assertEqual(self.posts[-1], ('/api/config', dict(
            app_mode='chaoxing', browser_type='edge', cdp_port=9444, video_speed=1.25, video_mute=False,
            auto_next_chapter=False, auto_submit_test=True, answer_delay=3.5,
            deepseek_mode='api', deepseek_api_key='sk-example')))
        expect(p.locator('#aiEngineTag')).to_have_text('DeepSeekAPI')
        expect(p.locator('#txtDsShort')).to_have_text('API 模式')
        expect(p.locator('#txtCdpShort')).to_contain_text('9444')
        expect(p.locator('#taskSummaryValue1')).to_have_text('1.25×')
        expect(p.locator('#taskSummaryValue2')).to_have_text('有声')
        expect(p.locator('#taskSummaryValue3')).to_have_text('手动')
        p.reload()
        expect(p.locator('#aiEngineTag')).to_have_text('DeepSeekAPI')
        p.locator('#btnOpenSettings').click()
        expect(p.locator('#cfgSpeed')).to_have_value('1.25')
        expect(p.locator('#cfgSpeedValue')).to_have_text('1.25×')
        expect(p.locator('#cfgMute')).not_to_be_checked()

        slider = p.locator('#cfgSpeed')
        box = slider.bounding_box()
        p.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
        p.mouse.down()
        p.mouse.move(box['x'] + box['width'] - 1, box['y'] + box['height'] / 2, steps=15)
        p.mouse.up()
        expect(slider).to_have_value('16')
        expect(p.locator('#cfgSpeedValue')).to_have_text('16.0×')
        slider.press('ArrowRight')
        expect(slider).to_have_value('16')
        p.locator('#btnSaveConfig').click()
        expect(p.locator('#settingsDrawer')).not_to_be_visible()
        self.assertEqual(self.posts[-1][1]['video_speed'], 16)
        expect(p.locator('#taskSummaryValue1')).to_have_text('16.0×')
        p.reload()
        p.locator('#btnOpenSettings').click()
        expect(slider).to_have_value('16')
        expect(p.locator('#cfgSpeedValue')).to_have_text('16.0×')
        slider.press('Home')
        slider.press('ArrowLeft')
        expect(slider).to_have_value('1')
        expect(p.locator('#cfgSpeedValue')).to_have_text('1.0×')

    def test_realtime_events_and_safe_rendering(self):
        p = self.page
        self.emit('chapter', dict(title='第二章 · 色彩与构成'))
        self.emit('status', dict(status='正在播放视频'))
        self.emit('progress', dict(type='video', current=60, duration=120, pct=50))
        expect(p.locator('#heroChapter')).to_have_text('第二章 · 色彩与构成')
        expect(p.locator('#heroStatus')).to_have_text('正在播放视频')
        expect(p.locator('#meterVal')).to_have_text('60s / 120s (50%)')
        expect(p.locator('#taskProgress')).to_have_attribute('aria-valuenow', '50')
        expect(p.locator('#meterVal .meter-current')).to_have_text('60s')
        expect(p.locator('#meterVal .meter-total')).to_have_text('120s')
        expect(p.locator('#meterVal .meter-percent')).to_have_text('(50%)')
        self.emit('quiz_answers', dict(answers={'2': 'BD', '1': 'A'}, questions=[
            dict(index=1, type='单选题', title='<img src=x onerror="alert(1)"> 色彩题')]))
        expect(p.locator('.ai-item-card')).to_have_count(2)
        expect(p.locator('.ai-item-card').first).to_contain_text('第 1 题')
        expect(p.locator('.ai-q-stem').first).to_contain_text('<img src=x')
        expect(p.locator('.ai-q-stem img')).to_have_count(0)
        expect(p.locator('#aiMatchRate')).to_have_text('2 题')
        expect(p.locator('#aiEmptyState')).not_to_be_visible()
        self.emit('progress', dict(type='quiz', current=2, total=3, pct=67))
        expect(p.locator('#meterLabel')).to_have_text('测验完成进度')
        expect(p.locator('#meterVal')).to_have_text('2 / 3 (67%)')
        self.emit('quiz_answers', dict(answers={}, questions=[]))
        expect(p.locator('#aiEmptyState')).to_be_visible()
        expect(p.locator('#aiMatchRate')).to_have_text('0 题')
        self.emit('finished', dict(message='任务已结束'))
        expect(p.locator('#toast')).to_have_text('任务已结束')

    def test_actual_video_speed_and_limit_reason_are_visible(self):
        self.task['running'] = True
        self.page.locator('#btnRefresh').click()
        self.emit('video_speed', dict(actual=1, requested=4, reason='课程限制倍速'))
        expect(self.page.locator('#videoSpeedStatus')).to_have_text('实际 1× · 设置 4× · 课程限制倍速')
        expect(self.page.locator('#videoSpeedStatus')).to_be_visible()
        for width in (1280, 980, 390):
            self.page.set_viewport_size(dict(width=width, height=840))
            panel = self.page.locator('.control-zone').bounding_box()
            button = self.page.locator('#btnStart').bounding_box()
            self.assertLessEqual(button['y'] + button['height'], panel['y'] + panel['height'])
        self.emit('video_speed', dict(actual=4, requested=4, reason=''))
        expect(self.page.locator('#videoSpeedStatus')).to_have_text('实际 4× · 设置 4×')
        self.emit('chapter', dict(title='下一章'))
        expect(self.page.locator('#videoSpeedStatus')).not_to_be_visible()

    def test_log_clear_collapse_and_levels(self):
        p = self.page
        for level in ['info', 'success', 'warning', 'error']:
            self.emit('log', dict(level=level, message=f'{level}: <script>test</script>'))
        expect(p.locator('.log-entry-row')).to_have_count(4)
        expect(p.locator('#logCountBadge')).to_have_text('4 条日志')
        expect(p.locator('#consoleLog script')).to_have_count(0)
        expect(p.locator('.entry-tag.error')).to_have_text('ERROR')
        p.locator('#btnToggleExpand').click()
        expect(p.locator('#consoleLog')).not_to_be_visible()
        expect(p.locator('#btnToggleExpand')).to_have_attribute('aria-expanded', 'false')
        self.emit('log', dict(level='info', message='收起期间的日志'))
        p.locator('#btnToggleExpand').click()
        expect(p.locator('.log-entry-row')).to_have_count(5)
        p.locator('#btnClearLog').click()
        expect(p.locator('.log-entry-row')).to_have_count(0)
        expect(p.locator('#logCountBadge')).to_have_text('0 条日志')
        self.emit('log', dict(level='success', message='重新开始记录'))
        expect(p.locator('.log-empty')).to_have_count(0)
        expect(p.locator('#logCountBadge')).to_have_text('1 条日志')

    def test_browser_controls_and_failure_feedback(self):
        p = self.page
        for button in ['btnOpenCx', 'btnOpenDs', 'btnLaunch', 'btnRestart']:
            p.locator('#' + button).click()
            expect(p.locator('#' + button)).to_be_enabled()
        self.assertEqual(self.posts, [
            ('/api/browser/open-tab', {'url': 'https://i.chaoxing.com'}),
            ('/api/browser/open-tab', {'url': 'https://chat.deepseek.com'}),
            ('/api/browser/launch', {'force_restart': False}),
            ('/api/browser/launch', {'force_restart': True})])
        self.fail_path = '/api/browser/open-tab'
        p.locator('#btnOpenCx').click()
        expect(p.locator('#toast')).to_have_text('模拟操作失败')
        self.fail_path = '/api/task/start'
        self.fail_status = 503
        p.locator('#btnStart').click()
        expect(p.locator('#toast')).to_contain_text('503')
        expect(p.locator('#btnStart')).to_be_enabled()
        self.fail_status = 0
        p.locator('#btnStart').click()
        expect(p.locator('#toast')).to_contain_text('Failed to fetch')
        expect(p.locator('#btnStart')).to_be_enabled()

    def test_keyboard_modal_and_failed_save(self):
        p = self.page
        p.locator('#btnOpenSettings').click()
        expect(p.locator('#btnCloseSettings')).to_be_focused()
        p.keyboard.press('Shift+Tab')
        expect(p.locator('#btnSaveConfig')).to_be_focused()
        p.keyboard.press('Tab')
        expect(p.locator('#btnCloseSettings')).to_be_focused()
        self.fail_path = '/api/config'
        self.fail_status = 500
        p.locator('#btnSaveConfig').click()
        expect(p.locator('#toast')).to_contain_text('保存失败')
        expect(p.locator('#settingsDrawer')).to_be_visible()
        expect(p.locator('#btnSaveConfig')).to_be_enabled()
        p.keyboard.press('Escape')
        expect(p.locator('#settingsDrawer')).not_to_be_visible()
        expect(p.locator('#btnOpenSettings')).to_be_focused()
        self.assertFalse(p.locator('#workbench').evaluate('(el) => el.inert'))
        p.locator('#btnOpenSettings').click()
        p.locator('#drawerBackdrop').click(position=dict(x=10, y=100))
        expect(p.locator('#settingsDrawer')).not_to_be_visible()

    def test_connection_states_and_draft_settings(self):
        p = self.page
        self.cdp.update(alive=False)
        p.locator('#btnRefresh').click()
        expect(p.locator('#txtCdpShort')).to_have_text('端口 9333 · 未连接')
        expect(p.locator('#cdpPill')).to_have_class('status-pill offline')
        self.cdp.update(alive=True, chaoxing_tabs=[], deepseek_tabs=[])
        p.locator('#btnRefresh').click()
        expect(p.locator('#txtCxShort')).to_have_text('尚未打开课程')
        expect(p.locator('#txtDsShort')).to_have_text('网页端未连接')
        p.locator('#btnOpenSettings').click()
        p.locator('#cfgPort').fill('9555')
        p.keyboard.press('Escape')
        p.locator('#btnRefresh').click()
        expect(p.locator('#txtCdpShort')).to_contain_text('9333')
        self.fail_path = '/api/status'
        self.fail_status = 503
        p.locator('#btnRefresh').click()
        expect(p.locator('#txtCdpShort')).to_have_text('状态读取失败')
        expect(p.locator('#toast')).to_contain_text('读取失败')

    def test_reconnecting_task_stays_running_and_can_be_stopped(self):
        self.task.update(running=True, paused=False, reconnecting=True)
        self.page.locator('#btnRefresh').click()
        expect(self.page.locator('#heroBadge')).to_have_text('正在重连')
        expect(self.page.locator('#btnStart')).to_contain_text('正在刷课')
        expect(self.page.locator('#btnStop')).to_be_enabled()
        self.page.locator('#btnStart').click()
        expect(self.page.locator('#heroBadge')).to_have_text('已暂停')
        self.page.locator('#btnStop').click()
        expect(self.page.locator('#heroBadge')).to_have_text('等待开始')
        self.assertEqual([path for path, _ in self.posts], ['/api/task/pause', '/api/task/stop'])

    def test_websocket_close_reconnects_and_online_does_not_duplicate_socket(self):
        self.ws.close(code=1001, reason='fixture disconnect')
        self.page.wait_for_timeout(3200)
        self.assertEqual(len(self.sockets), 2)
        self.emit('chapter', dict(title='重连后的章节'))
        expect(self.page.locator('#heroChapter')).to_have_text('重连后的章节')
        self.task.update(running=True, reconnecting=True)
        self.page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(self.page.locator('#heroBadge')).to_have_text('正在重连')
        self.assertEqual(len(self.sockets), 2)

    def test_status_request_timeout_releases_polling_for_recovery(self):
        self.page.clock.install()
        self.page.evaluate("""() => {
            const original = window.fetch;
            window.fetch = (url, options) => {
                if (url !== '/api/status') return original(url, options);
                window.fetch = original;
                return new Promise((resolve, reject) => {
                    options.signal.addEventListener('abort', () => reject(options.signal.reason));
                });
            };
        }""")
        self.page.locator('#btnRefresh').click()
        expect(self.page.locator('#btnRefresh')).to_be_disabled()
        self.page.clock.fast_forward(15001)
        expect(self.page.locator('#txtCdpShort')).to_have_text('状态读取失败')
        expect(self.page.locator('#btnRefresh')).to_be_enabled()
        self.page.locator('#btnRefresh').click()
        expect(self.page.locator('#txtCdpShort')).to_contain_text('9333')

    def test_responsive_layout_and_long_content(self):
        p = self.page
        self.emit('chapter', dict(title='很长的课程章节标题' * 12))
        self.emit('quiz_answers', dict(answers={str(n): 'ABCD' for n in range(1, 21)}))
        expect(p.locator('.ai-item-card')).to_have_count(20)
        for width, height in [(1920, 1080), (1280, 840), (980, 680), (768, 1024), (390, 844), (320, 640)]:
            with self.subTest(width=width):
                p.set_viewport_size(dict(width=width, height=height))
                self.assertFalse(p.evaluate('document.documentElement.scrollWidth > innerWidth'), 'Page overflows horizontally')
                p.locator('#btnOpenSettings').click()
                expect(p.locator('#btnSaveConfig')).to_be_in_viewport()
                expect(p.locator('#btnCloseSettings')).to_be_in_viewport()
                self.assertFalse(p.evaluate('document.documentElement.scrollWidth > innerWidth'))
                p.keyboard.press('Escape')


if __name__ == '__main__':
    unittest.main()
