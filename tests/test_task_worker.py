"""Check worker decisions without connecting to a real browser or course."""
from contextlib import ExitStack
import unittest
from unittest.mock import MagicMock, patch

from config import AppConfig
from core.font_decoder import CxSecretFontDecodeError
from core.task_worker import AutomationWorker


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch("core.task_worker.time.sleep"))
        self.stack.enter_context(patch("core.task_worker.BrowserManager.is_cdp_alive", return_value=True))
        self.stack.enter_context(patch("core.task_worker.BrowserManager.get_cdp_endpoint", return_value='ws://127.0.0.1:9222/devtools/browser/fixture'))
        self.events = self.stack.enter_context(patch("core.task_worker.manager.broadcast"))
        playwright = self.stack.enter_context(patch("core.task_worker.sync_playwright"))
        playwright.return_value.__enter__.return_value.chromium.connect_over_cdp.return_value.contexts = [MagicMock()]
        self.ctrl = self.stack.enter_context(patch("core.task_worker.ChaoxingController")).return_value
        self.ctrl.find_page.return_value.url = "https://fixture.test/studentstudy"
        self.ctrl.find_page.return_value.is_closed.return_value = False
        self.ctrl.find_video_frames.return_value = []
        self.ctrl.get_task_cards.return_value = []
        self.ctrl.switch_to_quiz_tab.return_value = True
        self.ctrl.find_quiz_frames.return_value = [MagicMock()]
        self.ctrl.is_quiz_completed.return_value = False
        self.ctrl.extract_quiz_questions.return_value = ("1. 示例", [{"index": 1}])
        self.ctrl.fill_and_submit_quiz.return_value = False
        self.ctrl.switch_to_next_chapter.return_value = False
        self.ctrl.check_all_chapters_completed.return_value = True
        self.ds = self.stack.enter_context(patch("core.task_worker.DeepSeekController"))
        self.ds.query_via_api.return_value = {1: "A"}
        self.worker = AutomationWorker(AppConfig(deepseek_mode="api", deepseek_api_key="fixture"))

    def assert_pending(self):
        self.worker.run()
        self.ctrl.switch_to_next_chapter.assert_not_called()
        finished = [call.args[1] for call in self.events.call_args_list if call.args[0] == "finished"]
        self.assertEqual(len(finished), 1)
        self.assertFalse(finished[0]["success"])
        self.assertIn("测验", finished[0]["message"])
        self.assertFalse(self.worker.is_active)

    def test_unconfirmed_submission_prevents_chapter_switch(self):
        self.assert_pending()

    def test_manual_review_preserves_current_quiz(self):
        self.worker.config.auto_submit_test = False
        self.assert_pending()
        self.assertFalse(self.ctrl.fill_and_submit_quiz.call_args.kwargs["auto_submit"])

    def test_fill_exception_prevents_chapter_switch(self):
        self.ctrl.fill_and_submit_quiz.side_effect = RuntimeError("fixture error")
        self.assert_pending()

    def test_unloaded_quiz_prevents_chapter_switch(self):
        self.ctrl.find_quiz_frames.return_value = []
        self.assert_pending()

    def test_unparsed_quiz_prevents_chapter_switch(self):
        self.ctrl.extract_quiz_questions.return_value = ("", [])
        self.assert_pending()

    def test_font_decode_failure_stops_ai_fill_and_submit(self):
        self.ctrl.extract_quiz_questions.side_effect = CxSecretFontDecodeError("fixture glyph")
        self.assert_pending()
        self.ds.query_via_api.assert_not_called()
        self.ds.return_value.send_prompt_and_get_answer.assert_not_called()
        self.ctrl.fill_and_submit_quiz.assert_not_called()
        warnings = [call.args[1]["message"] for call in self.events.call_args_list
                    if call.args[0] == "log" and call.args[1].get("level") == "warning"]
        self.assertTrue(any("加密字体解码失败" in message for message in warnings))

    def test_no_answers_prevents_chapter_switch(self):
        self.ds.query_via_api.return_value = {}
        self.ds.return_value.send_prompt_and_get_answer.return_value = {}
        self.assert_pending()

    def test_confirmed_submission_allows_switch(self):
        self.ctrl.fill_and_submit_quiz.return_value = True
        self.worker.run()
        self.ctrl.switch_to_next_chapter.assert_called_once()

    def test_switch_failure_does_not_navigate_backwards(self):
        self.ctrl.fill_and_submit_quiz.return_value = True
        self.ctrl.check_all_chapters_completed.return_value = False
        self.worker.run()
        # Only startup may seek the first unfinished chapter.
        self.ctrl.navigate_to_first_unfinished_chapter.assert_called_once()
        finished = [call.args[1] for call in self.events.call_args_list if call.args[0] == "finished"]
        self.assertFalse(finished[0]["success"])

    def task_cards(self, count=3, quiz=False):
        cards = [dict(key=str(i), index=i, title='章节测验' if quiz else f'元曲 {i+1}', is_quiz=quiz)
                 for i in range(count)]
        self.ctrl.get_task_cards.return_value = cards
        self.ctrl.select_task_card.return_value = True
        self.ctrl.fill_and_submit_quiz.return_value = True
        return cards

    def test_all_three_video_tabs_are_processed_before_chapter_switch(self):
        self.task_cards()
        self.ctrl.find_quiz_frames.return_value = []
        videos = [MagicMock(name=f'video{i}') for i in range(3)]
        for frame in videos:
            frame.is_detached.return_value = False
        self.ctrl.find_video_frames.side_effect = [[frame] for frame in videos]
        self.ctrl.is_video_task_completed.return_value = False
        self.ctrl.handle_video.return_value = True
        self.worker.run()
        self.assertEqual([c.args[0]['key'] for c in self.ctrl.select_task_card.call_args_list], ['0', '1', '2'])
        self.assertEqual([c.args[0] for c in self.ctrl.handle_video.call_args_list], videos)
        self.ctrl.switch_to_quiz_tab.assert_not_called()
        self.ctrl.switch_to_next_chapter.assert_called_once()
        calls = [c[0] for c in self.ctrl.mock_calls]
        self.assertLess(max(i for i, name in enumerate(calls) if name == 'handle_video'), calls.index('switch_to_next_chapter'))

    def test_all_quiz_tabs_are_submitted_before_chapter_switch(self):
        self.task_cards(quiz=True)
        self.worker.run()
        self.assertEqual(self.ctrl.fill_and_submit_quiz.call_count, 3)
        self.ctrl.switch_to_quiz_tab.assert_not_called()
        self.ctrl.switch_to_next_chapter.assert_called_once()

    def test_failed_second_quiz_preserves_it_without_visiting_third(self):
        self.task_cards(quiz=True)
        self.ctrl.fill_and_submit_quiz.side_effect = [True, False]
        self.assert_pending()
        self.assertEqual([c.args[0]['key'] for c in self.ctrl.select_task_card.call_args_list], ['0', '1'])

    def test_failed_card_load_prevents_chapter_switch(self):
        self.task_cards()
        self.ctrl.select_task_card.side_effect = [True, False]
        self.worker.run()
        self.ctrl.switch_to_next_chapter.assert_not_called()
        self.assertEqual(self.ctrl.select_task_card.call_count, 2)

    def test_reenumeration_includes_lazily_added_card(self):
        cards = self.task_cards()
        self.ctrl.get_task_cards.side_effect = [cards[:1], cards[:1], cards, cards, cards]
        self.worker.run()
        self.assertEqual([c.args[0]['key'] for c in self.ctrl.select_task_card.call_args_list], ['0', '1', '2'])
        self.ctrl.switch_to_next_chapter.assert_called_once()

    def test_video_progress_publishes_and_logs_only_on_integer_percent_change(self):
        last_pct = self.worker._publish_video_progress(
            {"currentTime": 10.1, "duration": 100}, None
        )
        last_pct = self.worker._publish_video_progress(
            {"currentTime": 10.9, "duration": 100}, last_pct
        )
        last_pct = self.worker._publish_video_progress(
            {"currentTime": 11.0, "duration": 100}, last_pct
        )

        progress = [call.args[1] for call in self.events.call_args_list
                    if call.args[0] == "progress"]
        logs = [call.args[1]["message"] for call in self.events.call_args_list
                if call.args[0] == "log"]
        self.assertEqual([event["pct"] for event in progress], [10, 11])
        self.assertEqual(len(logs), 2)
        self.assertIn("(11%)", logs[-1])

    def test_actual_speed_changes_publish_even_before_duration_is_loaded(self):
        progress = dict(currentTime=0, duration=0, playbackRate=1, requestedSpeed=4, speedReason='课程限制倍速')
        self.worker._publish_video_progress(progress, None)
        self.worker._publish_video_progress(progress, None)
        progress.update(playbackRate=4, speedReason='')
        self.worker._publish_video_progress(progress, None)
        states = [call.args[1] for call in self.events.call_args_list if call.args[0] == 'video_speed']
        self.assertEqual(states, [dict(actual=1, requested=4, reason='课程限制倍速'),
                                  dict(actual=4, requested=4, reason='')])


if __name__ == "__main__":
    unittest.main()
