"""Transport recovery tests use loopback fixtures and mocks, never live courses."""
import asyncio
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import queue
import socket
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

from playwright.sync_api import sync_playwright

from config import AppConfig
from core.browser_manager import BrowserManager
from core.connection_recovery import (
    BrowserDisconnected, install_loop_exception_handler, is_connection_error,
)
from core.task_worker import AutomationWorker


class _ProactorBasePipeTransport:
    def _call_connection_lost(self, error):
        pass


class LoopHandlerTests(unittest.TestCase):
    def test_only_windows_cleanup_reset_is_handled_and_install_is_idempotent(self):
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        previous = MagicMock()
        loop.set_exception_handler(previous)
        install_loop_exception_handler(loop)
        installed = loop.get_exception_handler()
        install_loop_exception_handler(loop)
        self.assertIs(installed, loop.get_exception_handler())
        handle = asyncio.Handle(_ProactorBasePipeTransport()._call_connection_lost, (None,), loop)
        loop.call_exception_handler(dict(exception=ConnectionResetError(10054, 'reset'), handle=handle))
        previous.assert_not_called()
        loop.call_exception_handler(dict(exception=ValueError('bug'), handle=handle))
        previous.assert_called_once()

    def test_unrelated_connection_reset_is_forwarded(self):
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        default = MagicMock()
        loop.default_exception_handler = default
        install_loop_exception_handler(loop)
        context = dict(exception=ConnectionResetError(10054, 'reset'))
        loop.call_exception_handler(context)
        default.assert_called_once_with(context)

    def test_error_classification_does_not_retry_programming_errors(self):
        self.assertTrue(is_connection_error(ConnectionResetError(10054, 'reset')))
        self.assertTrue(is_connection_error(RuntimeError('WebSocket error: ECONNRESET')))
        self.assertFalse(is_connection_error(ValueError('invalid question index')))


class LocalCDPTests(unittest.TestCase):
    def setUp(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                data = {'Browser': 'fixture', 'webSocketDebuggerUrl':
                        'ws://localhost:123/devtools/browser/fixture'} if self.path == '/json/version' else [
                            dict(type='page', id='course', url='https://mooc1.chaoxing.com/studentstudy', title='课程学习'),
                            dict(type='page', id='ds', url='https://chat.deepseek.com', title='DeepSeek')]
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps(data).encode())

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.cleanup_server)

    def cleanup_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_cdp_scan_and_endpoint_bypass_broken_system_proxy(self):
        with patch('urllib.request.getproxies', return_value={'http': 'http://127.0.0.1:1'}):
            port = self.server.server_port
            self.assertTrue(BrowserManager.is_cdp_alive(port))
            self.assertEqual(BrowserManager.get_cdp_endpoint(port),
                             f'ws://127.0.0.1:{port}/devtools/browser/fixture')
            state = BrowserManager.scan_tabs(port)
            self.assertTrue(state['alive'])
            self.assertEqual(len(state['chaoxing_tabs']), 1)
            self.assertEqual(len(state['deepseek_tabs']), 1)


class BrowserAttachTests(unittest.TestCase):
    def test_new_driver_can_reattach_without_losing_existing_page(self):
        # The owner thread keeps an isolated browser alive while each client driver exits.
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        ready = queue.Queue()
        done = threading.Event()
        with tempfile.TemporaryDirectory(prefix='cdp-recovery-') as profile:
            def own_browser():
                try:
                    with sync_playwright() as playwright:
                        context = playwright.chromium.launch_persistent_context(
                            profile, channel=os.environ.get('UI_TEST_CHANNEL', 'msedge'),
                            args=[f'--remote-debugging-port={port}'])
                        try:
                            page = context.pages[0]
                            page.goto('data:text/html,<title>Recovery fixture</title>')
                            page.evaluate('window.savedProgress = 42')
                            ready.put(None)
                            done.wait(30)
                        finally:
                            context.close()
                except Exception as error:
                    ready.put(error)

            owner = threading.Thread(target=own_browser, daemon=True)
            owner.start()
            try:
                error = ready.get(timeout=20)
                if error:
                    raise error
                for _ in range(2):
                    with sync_playwright() as playwright:
                        browser = playwright.chromium.connect_over_cdp(
                            BrowserManager.get_cdp_endpoint(port), timeout=5000)
                        page = next(page for context in browser.contexts for page in context.pages
                                    if page.url.startswith('data:text/html'))
                        self.assertEqual(page.evaluate('window.savedProgress'), 42)
                    self.assertTrue(BrowserManager.is_cdp_alive(port))
            finally:
                done.set()
                owner.join(timeout=15)


class RecoveryWorkerTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch('core.task_worker.time.sleep'))
        self.alive = self.stack.enter_context(patch('core.task_worker.BrowserManager.is_cdp_alive', return_value=True))
        self.stack.enter_context(patch('core.task_worker.BrowserManager.get_cdp_endpoint', return_value='ws://127.0.0.1:9222/devtools/browser/fixture'))
        self.events = self.stack.enter_context(patch('core.task_worker.manager.broadcast'))
        playwright = self.stack.enter_context(patch('core.task_worker.sync_playwright'))
        self.attach = playwright.return_value.__enter__.return_value.chromium.connect_over_cdp
        self.browser = self.attach.return_value
        self.browser.is_connected.return_value = True
        self.browser.contexts = [MagicMock()]
        self.ctrl = self.stack.enter_context(patch('core.task_worker.ChaoxingController')).return_value
        self.page = self.ctrl.find_page.return_value
        self.page.url = 'https://fixture.test/studentstudy?chapterId=1'
        self.page.is_closed.return_value = False
        self.ctrl.get_current_chapter_title.return_value = '第一节'
        self.cards = [dict(key=str(i), index=i, title=f'视频 {i}', is_quiz=False) for i in range(3)]
        self.ctrl.get_task_cards.return_value = self.cards
        self.ctrl.select_task_card.return_value = True
        self.ctrl.find_video_frames.return_value = []
        self.ctrl.find_quiz_frames.return_value = []
        self.ctrl.switch_to_next_chapter.return_value = False
        self.ctrl.check_all_chapters_completed.return_value = True
        self.ds = self.stack.enter_context(patch('core.task_worker.DeepSeekController'))
        self.ds.query_via_api.return_value = {1: 'A'}
        self.worker = AutomationWorker(AppConfig(deepseek_mode='api', deepseek_api_key='fixture'))
        self.wait = MagicMock(return_value=False)
        self.worker._stop_event.wait = self.wait

    def finished(self):
        return [c.args[1] for c in self.events.call_args_list if c.args[0] == 'finished']

    def test_reconnect_continues_second_card_and_does_not_restart_or_revisit_first(self):
        failed = False

        def choose(card, **_):
            nonlocal failed
            if card['key'] == '1' and not failed:
                failed = True
                self.browser.is_connected.return_value = False
                return False  # Simulate a controller swallowing a transport exception.
            return True

        self.ctrl.select_task_card.side_effect = choose
        self.wait.side_effect = lambda _: self.browser.is_connected.__setattr__('return_value', True) or False
        self.worker.run()
        keys = [c.args[0]['key'] for c in self.ctrl.select_task_card.call_args_list]
        self.assertEqual(keys, ['0', '1', '1', '2'])
        self.assertEqual(self.attach.call_count, 2)
        self.ctrl.navigate_to_first_unfinished_chapter.assert_called_once()
        self.browser.close.assert_not_called()
        self.assertEqual(len(self.finished()), 1)
        self.assertTrue(self.finished()[0]['success'])
        self.assertFalse(self.worker.is_active)

    def test_connection_reset_exception_is_retried(self):
        self.ctrl.select_task_card.side_effect = [ConnectionResetError(10054, 'reset'), True, True, True]
        self.worker.run()
        self.assertEqual(self.attach.call_count, 2)
        self.assertEqual(len(self.finished()), 1)
        self.assertTrue(self.finished()[0]['success'])

    def test_initial_port_temporarily_unavailable_recovers(self):
        self.alive.side_effect = [False, False, True]
        self.worker.run()
        self.assertEqual(self.alive.call_count, 3)
        self.assertTrue(self.finished()[0]['success'])

    def test_stop_interrupts_reconnect_without_starting_another_session(self):
        self.alive.return_value = False
        self.wait.side_effect = lambda _: self.worker.stop() or True
        self.worker.run()
        self.attach.assert_not_called()
        self.assertEqual(self.alive.call_count, 1)
        self.assertFalse(self.worker.is_active)
        self.assertFalse(self.worker.reconnecting)

    def test_reconnect_deadline_emits_one_failure(self):
        self.alive.return_value = False
        self.worker.RECONNECT_TIMEOUT = 0
        self.worker.run()
        self.assertEqual(len(self.finished()), 1)
        self.assertFalse(self.finished()[0]['success'])
        self.assertIn('重连超时', self.finished()[0]['message'])

    def test_programming_error_is_not_hidden_by_reconnect(self):
        self.ctrl.select_task_card.side_effect = ValueError('fixture implementation bug')
        self.worker.run()
        self.attach.assert_called_once()
        self.wait.assert_not_called()
        self.assertFalse(self.finished()[0]['success'])
        self.assertIn('implementation bug', self.finished()[0]['message'])

    def test_disconnected_empty_scan_does_not_mark_card_as_visited(self):
        disconnected = False

        def scan():
            nonlocal disconnected
            if not disconnected:
                disconnected = True
                self.browser.is_connected.return_value = False
            return []

        self.ctrl.find_quiz_frames.side_effect = scan
        self.wait.side_effect = lambda _: self.browser.is_connected.__setattr__('return_value', True) or False
        self.worker.run()
        keys = [c.args[0]['key'] for c in self.ctrl.select_task_card.call_args_list]
        self.assertEqual(keys, ['0', '0', '1', '2'])
        self.assertTrue(self.finished()[0]['success'])

    def test_reconnect_preserves_manual_pause(self):
        def first_failure():
            self.worker.pause()
            raise BrowserDisconnected('fixture')

        def recovered_session():
            self.assertTrue(self.worker._is_paused)
            self.worker.stop()

        with patch.object(self.worker, '_run_session', side_effect=[first_failure, recovered_session]) as session:
            # Mock side_effect lists return callables rather than invoking them.
            actions = iter([first_failure, recovered_session])
            session.side_effect = lambda: next(actions)()
            self.worker.run()
        self.assertEqual(session.call_count, 2)

    def test_submit_during_disconnect_is_not_replayed_if_no_receipt(self):
        self.ctrl.get_task_cards.return_value = []
        self.ctrl.switch_to_quiz_tab.return_value = True
        frame = MagicMock(url='https://fixture.test/work/dohomework?workId=1')
        self.ctrl.find_quiz_frames.return_value = [frame]
        self.ctrl.is_quiz_completed.return_value = False
        self.ctrl.extract_quiz_questions.return_value = ('1. 示例', [{'index': 1}])
        self.ctrl.fill_and_submit_quiz.side_effect = ConnectionResetError(10054, 'reset')
        self.worker.run()
        self.assertEqual(self.attach.call_count, 2)
        self.ctrl.fill_and_submit_quiz.assert_called_once()
        self.ctrl.switch_to_next_chapter.assert_not_called()
        self.assertFalse(self.finished()[0]['success'])

    def test_submit_disconnect_then_receipt_continues_without_replaying_submission(self):
        self.ctrl.get_task_cards.return_value = []
        self.ctrl.switch_to_quiz_tab.return_value = True
        frame = MagicMock(url='https://fixture.test/work/dohomework?workId=1')
        self.ctrl.find_quiz_frames.return_value = [frame]
        self.ctrl.is_quiz_completed.side_effect = [False, True]
        self.ctrl.extract_quiz_questions.return_value = ('1. 示例', [{'index': 1}])
        self.ctrl.fill_and_submit_quiz.side_effect = ConnectionResetError(10054, 'reset')
        self.worker.run()
        self.ctrl.fill_and_submit_quiz.assert_called_once()
        self.ctrl.switch_to_next_chapter.assert_called_once()
        self.assertTrue(self.finished()[0]['success'])

    def test_receipt_for_another_quiz_does_not_clear_pending_submission(self):
        self.ctrl.get_task_cards.return_value = []
        self.ctrl.switch_to_quiz_tab.return_value = True
        frame = MagicMock(url='https://fixture.test/work/dohomework?workId=2')
        self.ctrl.find_quiz_frames.return_value = [frame]
        self.ctrl.is_quiz_completed.return_value = True
        self.worker._section_identity = (self.page.url, '第一节')
        self.worker._pending_submission = 'https://fixture.test/work/dohomework?workId=1'
        self.worker._recovering = True
        self.worker.run()
        self.ctrl.fill_and_submit_quiz.assert_not_called()
        self.ctrl.switch_to_next_chapter.assert_not_called()
        self.assertFalse(self.finished()[0]['success'])


if __name__ == '__main__':
    unittest.main()
