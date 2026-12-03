import unittest
from unittest.mock import MagicMock

from playwright.sync_api import sync_playwright

from core.browser_manager import BrowserManager
from core.ulearning_controller import (
    UlearningController,
    build_question_api_url,
    extract_quiz_params_from_url,
    find_best_answer,
    normalize_question_bank,
    option_matches,
)


class UlearningParsingTests(unittest.TestCase):
    def test_extracts_quiz_parameters_from_hash_and_query(self):
        url = 'https://umooc.ulearning.cn/pc.html#/quiz?homeworkId=12345&ocId=67890'
        self.assertEqual(extract_quiz_params_from_url(url), ('12345', '67890'))
        self.assertIn('showAnswer=true', build_question_api_url('12345', '67890'))

    def test_normalizes_nested_question_payload(self):
        payload = {'result': {'questions': [
            {'questionContent': '<p>中国的首都是？</p>', 'correctAnswer': ['A'],
             'choiceItemList': [{'title': 'A', 'content': '北京'}, {'title': 'B', 'content': '上海'}]},
            {'question': '地球是圆的', 'answers': ['正确'], 'questionType': 'judge',
             'choiceItemList': None},
        ]}}
        bank = normalize_question_bank(payload)
        self.assertEqual(bank[0]['question'], '<p>中国的首都是？</p>')
        self.assertEqual(bank[0]['answers'], ['北京'])
        self.assertEqual(bank[1]['answers'], ['正确'])

    def test_normalizes_fill_blank_answer_shapes(self):
        payload = {'data': {'questions': [
            {'question': '两个空', 'blankAnswers': [
                {'answerContent': '第一空'}, {'blankAnswer': '第二空'}]},
            {'question': '分隔答案', 'standardAnswer': '甲#@#乙'},
        ]}}
        bank = normalize_question_bank(payload)
        self.assertEqual(bank[0]['answers'], ['第一空', '第二空'])
        self.assertEqual(bank[1]['answers'], ['甲', '乙'])

    def test_matches_similar_questions_and_option_letters(self):
        bank = [{'question': '<p>中国特色社会主义制度的最大优势是（ ）。</p>',
                 'answers': ['中国共产党领导'], 'multiple': False}]
        self.assertIs(find_best_answer('中国特色社会主义制度的最大优势是( )。', bank), bank[0])
        self.assertTrue(option_matches('A. 中国共产党领导', ['A']))
        self.assertTrue(option_matches('正确', ['对']))

    def test_browser_manager_recognizes_ulearning(self):
        self.assertTrue(BrowserManager.is_ulearning_tab(
            'https://umooc.ulearning.cn/pc.html#/home', '课程中心'))
        self.assertFalse(BrowserManager.is_ulearning_tab(
            'https://i.chaoxing.com', '学习通'))

    def test_reads_authorization_from_ulearning_cookies(self):
        context = MagicMock()
        context.cookies.return_value = [
            {'name': 'AUTHORIZATION', 'value': 'valid-auth', 'domain': '.ulearning.cn'},
            {'name': 'token', 'value': 'valid-token', 'domain': '.ulearning.cn'},
            {'name': 'token', 'value': 'unrelated', 'domain': '.example.com'},
        ]
        controller = UlearningController(context)
        self.assertEqual(
            controller._cookie_authorization_candidates(),
            ['valid-auth', 'valid-token'],
        )


class UlearningDomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(channel='msedge')

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.context = self.browser.new_context()
        self.page = self.context.new_page()

    def tearDown(self):
        self.context.close()

    def test_fills_single_multiple_and_judgment_questions(self):
        self.page.set_content('''
          <div class="question-choice"><div class="question-title">中国的首都是？</div>
            <label><input type="radio" name="q1">A. 北京</label>
            <label><input type="radio" name="q1">B. 上海</label></div>
          <div class="question-choice"><div class="question-title">请选择两项</div>
            <label><input type="checkbox">A. 甲</label><label><input type="checkbox">B. 乙</label>
            <label><input type="checkbox">C. 丙</label></div>
          <div class="question-choice"><div class="question-title">地球是圆的</div>
            <label><input type="radio" name="q3">正确</label><label><input type="radio" name="q3">错误</label></div>
        ''')
        controller = UlearningController(self.context)
        controller.page = self.page
        frame, selector = controller.find_question_context()
        results = controller.answer_current_page(frame, selector, [
            {'question': '中国的首都是？', 'answers': ['北京'], 'multiple': False},
            {'question': '请选择两项', 'answers': ['甲', '丙'], 'multiple': True},
            {'question': '地球是圆的', 'answers': ['正确'], 'multiple': False},
        ])
        self.assertTrue(all(item['answered'] for item in results))
        self.assertEqual(self.page.locator('input:checked').count(), 4)

    def test_waits_for_each_async_multiple_choice_update(self):
        self.page.set_content('''
          <div class="question-choice"><div class="question-title">异步多选题</div>
            <label class="el-checkbox" role="checkbox" aria-checked="false" data-value="A">A. 选项一</label>
            <label class="el-checkbox" role="checkbox" aria-checked="false" data-value="B">B. 选项二</label>
            <label class="el-checkbox" role="checkbox" aria-checked="false" data-value="C">C. 选项三</label>
            <label class="el-checkbox" role="checkbox" aria-checked="false" data-value="D">D. 选项四</label>
          </div>
          <script>
            const boxes = [...document.querySelectorAll('.el-checkbox')];
            const render = selected => boxes.forEach(box => {
              const checked = selected.has(box.dataset.value);
              box.classList.toggle('is-checked', checked);
              box.setAttribute('aria-checked', String(checked));
            });
            boxes.forEach(box => box.addEventListener('click', () => {
              const selected = new Set(boxes
                .filter(item => item.getAttribute('aria-checked') === 'true')
                .map(item => item.dataset.value));
              selected.has(box.dataset.value)
                ? selected.delete(box.dataset.value)
                : selected.add(box.dataset.value);
              queueMicrotask(() => render(selected));
            }));
          </script>
        ''')
        controller = UlearningController(self.context)
        controller.page = self.page
        frame, selector = controller.find_question_context()
        result = controller.answer_current_page(frame, selector, [
            {'question': '异步多选题', 'answers': ['A', 'B', 'C', 'D'], 'multiple': True},
        ])[0]

        self.assertTrue(result['answered'])
        self.assertEqual(result['clicked'], 4)
        self.assertEqual(
            self.page.locator('.el-checkbox[aria-checked="true"]').count(),
            4,
        )

    def test_detects_questions_inside_iframe(self):
        self.page.set_content('''<iframe srcdoc="
          <div class='question-choice'><div class='question-title'>iframe 题目</div>
          <label><input type='radio'>A. 答案</label><label><input type='radio'>B. 其他</label></div>
        "></iframe>''')
        self.page.wait_for_timeout(100)
        controller = UlearningController(self.context)
        controller.page = self.page
        frame, selector = controller.find_question_context()
        self.assertIsNot(frame, self.page.main_frame)
        results = controller.answer_current_page(frame, selector, [
            {'question': 'iframe 题目', 'answers': ['答案'], 'multiple': False},
        ])
        self.assertTrue(results[0]['answered'])

    def test_prefers_quiz_tab_over_newer_homework_list(self):
        quiz = self.page
        quiz_url = 'https://www.ulearning.cn/quiz/pc.html#/stuAnswer?ocId=2&homeworkId=1'
        list_url = 'https://courseweb.ulearning.cn/ulearning/index.html#/course/homework?courseId=2'
        self.context.route('**/quiz/pc.html', lambda route: route.fulfill(body='<html></html>'))
        self.context.route('**/ulearning/index.html', lambda route: route.fulfill(body='<html></html>'))
        quiz.goto(quiz_url)
        quiz.set_content('''
          <div class="question-choice"><div class="question-title">测验题目</div>
            <label><input type="radio">A. 答案</label></div>
        ''')
        homework_list = self.context.new_page()
        homework_list.goto(list_url)
        homework_list.set_content('<div>课程作业列表</div>')

        controller = UlearningController(self.context)
        self.assertIs(controller.find_page(), quiz)
        frame, selector = controller.find_question_context()
        self.assertEqual(frame.locator(selector).count(), 1)

    def test_nested_question_wrappers_are_not_counted_twice(self):
        self.page.set_content('''
          <ul class="questions"><li class="question-item">
            <div class="question-choice"><div class="question-title">唯一题目</div>
              <label><input type="radio">A. 答案</label></div>
          </li></ul>
        ''')
        controller = UlearningController(self.context)
        controller.page = self.page
        frame, selector = controller.find_question_context()
        self.assertEqual(len(controller._visible_cards(frame, selector)), 1)

    def test_fills_single_multi_textarea_and_rich_text_blanks(self):
        self.page.set_content('''
          <div class="question-choice"><div class="question-title">选择题</div>
            <label><input type="radio" name="choice">A. 正确选项</label>
            <label><input type="radio" name="choice">B. 错误选项</label></div>
          <div class="question-fill"><div class="question-title">两个空</div>
            <input type="text" data-blank="1"><input type="text" data-blank="2"></div>
          <div class="question-blank"><div class="question-title">文本域题</div>
            <textarea></textarea></div>
          <div class="question-short-answer"><div class="question-title">简答题</div>
            <div class="ql-editor" contenteditable="true"></div></div>
          <div class="question-input"><div class="question-title">已有答案</div>
            <input type="text" value="用户已填写"></div>
        ''')
        controller = UlearningController(self.context)
        controller.page = self.page
        frame, selector = controller.find_question_context()
        results = controller.answer_current_page(frame, selector, [
            {'question': '选择题', 'answers': ['正确选项'], 'multiple': False},
            {'question': '两个空', 'answers': ['第一空', '第二空'], 'multiple': True},
            {'question': '文本域题', 'answers': ['文本域答案'], 'multiple': False},
            {'question': '简答题', 'answers': ['要点一', '要点二'], 'multiple': True},
            {'question': '已有答案', 'answers': ['标准答案'], 'multiple': False},
        ])
        self.assertTrue(all(item['answered'] for item in results))
        self.assertEqual(self.page.locator('[data-blank="1"]').input_value(), '第一空')
        self.assertEqual(self.page.locator('[data-blank="2"]').input_value(), '第二空')
        self.assertEqual(self.page.locator('textarea').input_value(), '文本域答案')
        self.assertEqual(self.page.locator('.ql-editor').inner_text(), '要点一；要点二')
        self.assertEqual(self.page.locator('.question-input input').input_value(), '用户已填写')

    def test_reports_incomplete_when_answers_do_not_cover_all_blanks(self):
        self.page.set_content('''
          <div class="question-fill"><div class="question-title">缺少一个答案</div>
            <input type="text"><input type="text"></div>
        ''')
        controller = UlearningController(self.context)
        controller.page = self.page
        frame, selector = controller.find_question_context()
        result = controller.answer_current_page(frame, selector, [
            {'question': '缺少一个答案', 'answers': ['仅一个'], 'multiple': True},
        ])[0]
        self.assertFalse(result['answered'])
        self.assertEqual(self.page.locator('input').first.input_value(), '仅一个')
        self.assertEqual(self.page.locator('input').nth(1).input_value(), '')


if __name__ == '__main__':
    unittest.main()
