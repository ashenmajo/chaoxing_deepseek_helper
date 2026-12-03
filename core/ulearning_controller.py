import html
import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Iterable
from urllib.parse import parse_qs, urlencode, urlparse

from playwright.sync_api import BrowserContext, Frame, Locator, Page

from core.browser_manager import BrowserManager


TARGET_URL = "https://umooc.ulearning.cn/pc.html#/login"
QUESTION_API_BASE_URL = "https://homeworkapi.ulearning.cn/quiz/homework/stu/questions"
QUESTION_API_PATTERN = re.compile(
    r"https://homeworkapi\.ulearning\.cn/quiz/homework/stu/questions\?[^\"'\s<>]+",
    re.IGNORECASE,
)
QUESTION_CARD_SELECTORS = (
    ".question-item",
    ".question-choice",
    ".question-fill",
    ".question-blank",
    ".question-input",
    ".question-short-answer",
    ".topic-item",
    ".subject-item",
    ".exam-question",
)
_QUESTION_CARD_MATCH = ", ".join(QUESTION_CARD_SELECTORS)
QUESTION_CARD_SELECTOR = (
    f":is({_QUESTION_CARD_MATCH})"
    f":not(:is({_QUESTION_CARD_MATCH}) :is({_QUESTION_CARD_MATCH}))"
)
QUESTION_TITLE_SELECTOR = (
    ".richtext-container.question-title, .topic-title, .question-title, "
    ".subject-title, .stem, [class*='question-title']"
)
OPTION_SELECTOR = (
    "label, .el-radio, .el-checkbox, .option-item, .answer-item, "
    "[role='radio'], [role='checkbox']"
)
TEXT_ANSWER_SELECTOR = (
    "input:not([type]), input[type='text'], input[type='search'], "
    "textarea, [contenteditable='true'], .ql-editor[contenteditable='true']"
)
TRUTHY_ALIASES = {"正确", "对", "是", "√", "true", "t", "yes", "y"}
FALSY_ALIASES = {"错误", "错", "否", "×", "false", "f", "no", "n"}
OPTION_LETTERS = {"a", "b", "c", "d", "e", "f", "g", "h"}


@dataclass
class QuizApiContext:
    homework_id: str
    oc_id: str
    source: str
    authorization_candidates: list[str]
    referer: str


def build_question_api_url(homework_id: str, oc_id: str) -> str:
    query = urlencode(
        {"homeworkId": homework_id, "ocId": oc_id, "showAnswer": "true"}
    )
    return f"{QUESTION_API_BASE_URL}?{query}"


def extract_quiz_params_from_url(url: str):
    if not url:
        return None
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    homework_id = (query.get("homeworkId") or query.get("homeworkid") or [""])[0]
    oc_id = (query.get("ocId") or query.get("ocid") or [""])[0]
    if str(homework_id).strip() and str(oc_id).strip():
        return str(homework_id).strip(), str(oc_id).strip()

    matches = {
        key.lower(): value
        for key, value in re.findall(
            r"(homeworkId|ocId)=([0-9]+)", url, flags=re.IGNORECASE
        )
    }
    if matches.get("homeworkid") and matches.get("ocid"):
        return matches["homeworkid"], matches["ocid"]
    return None


def extract_api_url(text: str):
    match = QUESTION_API_PATTERN.search(text or "")
    if match:
        return match.group(0).replace("&amp;", "&")
    params = extract_quiz_params_from_url(text or "")
    return build_question_api_url(*params) if params else None


def _extract_question_text(item: dict) -> str:
    for key in ("question", "title", "stem", "content", "questionContent", "subject", "name"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for key in ("questionVo", "questionDTO", "questionInfo", "questionData"):
        nested = item.get(key)
        if isinstance(nested, dict):
            value = _extract_question_text(nested)
            if value:
                return value
    return ""


def _extract_answers(item: dict) -> list[str]:
    raw = None
    answer_key = ""
    for key in (
        "answers", "answer", "answerList", "correctAnswer", "correctAnswers",
        "rightAnswers", "referenceAnswer", "standardAnswer", "blankAnswers",
        "answerContent", "blankAnswer"
    ):
        if item.get(key) not in (None, "", []):
            raw = item[key]
            answer_key = key
            break
    if raw is None:
        for key in ("questionVo", "questionDTO", "questionInfo", "questionData"):
            nested = item.get(key)
            if isinstance(nested, dict):
                answers = _extract_answers(nested)
                if answers:
                    return answers
        return []
    if isinstance(raw, str):
        separator = next((value for value in ("#@#", "|||", "\n") if value in raw), None)
        if separator:
            return [part.strip() for part in raw.split(separator) if part.strip()]
        return [part.strip() for part in raw.replace("，", ",").split(",") if part.strip()]
    if isinstance(raw, dict):
        return _extract_answers(raw)
    if not isinstance(raw, list):
        return [str(raw).strip()]

    choice_map = {}
    for choice in item.get("choiceItemList") or []:
        if not isinstance(choice, dict):
            continue
        key = str(choice.get("title") or "").strip()
        value = choice.get("content") or choice.get("text") or choice.get("option") or choice.get("value")
        if key and value is not None:
            choice_map[key] = str(value).strip()

    answers = []
    for answer in raw:
        if isinstance(answer, dict):
            value = (
                answer.get("content") or answer.get("answer") or answer.get("text")
                or answer.get("option") or answer.get("value")
                or answer.get("answerContent") or answer.get("blankAnswer")
            )
        else:
            value = answer
        text = str(value or "").strip()
        if answer_key == "correctAnswer" and text in choice_map:
            text = choice_map[text]
        if text:
            answers.append(text)
    return answers


def _is_multiple(item: dict) -> bool:
    for key in ("multiple", "isMultiple", "multi", "isMultipleChoice"):
        value = item.get(key)
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip():
            return value.lower() in {"true", "1", "yes", "y"}
    kind = item.get("questionType") or item.get("type")
    if isinstance(kind, str):
        return any(token in kind.lower() for token in ("multi", "checkbox", "multiple"))
    return isinstance(kind, (int, float)) and int(kind) in {2, 3, 4}


def extract_question_items(payload) -> list[dict]:
    queue = [payload]
    seen = set()
    while queue:
        current = queue.pop(0)
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, list):
            if current and all(isinstance(item, dict) for item in current):
                if any(_extract_question_text(item) for item in current):
                    return current
            queue.extend(current)
        elif isinstance(current, dict):
            for key in ("data", "result", "rows", "list", "items", "questions"):
                value = current.get(key)
                if isinstance(value, (list, dict)):
                    queue.insert(0, value)
            queue.extend(value for value in current.values() if isinstance(value, (list, dict)))
    return []


def normalize_question_bank(payload) -> list[dict]:
    items = extract_question_items(payload)
    if not items and isinstance(payload, dict):
        items = [payload]
    normalized = []
    for item in items:
        question = _extract_question_text(item)
        answers = _extract_answers(item)
        if question and answers:
            kind = item.get("questionType") or item.get("type") or ""
            normalized.append({
                "question": question,
                "answers": answers,
                "multiple": _is_multiple(item),
                "question_type": kind,
            })
    return normalized


def normalize_text(value: str) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"^[（(]?\s*\d+\s*[.、)）]\s*", "", text)
    return " ".join(text.replace("\xa0", " ").split()).strip().lower()


def similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, normalize_text(left), normalize_text(right)).ratio()


def find_best_answer(title: str, question_bank: Iterable[dict], threshold=0.72):
    scored = [(similarity(title, item["question"]), item) for item in question_bank]
    if not scored:
        return None
    score, item = max(scored, key=lambda entry: entry[0])
    return item if score >= threshold else None


def option_matches(option_text: str, expected_answers: list[str]) -> bool:
    option = normalize_text(option_text)
    for raw_answer in expected_answers:
        answer = normalize_text(raw_answer)
        if option == answer or option.startswith(answer) or answer in option:
            return True
        if answer in OPTION_LETTERS and re.match(rf"^{answer}[.、)）:\s]", option):
            return True
        aliases = TRUTHY_ALIASES if answer in TRUTHY_ALIASES else FALSY_ALIASES if answer in FALSY_ALIASES else set()
        if aliases and any(option == alias or option.startswith(alias) for alias in aliases):
            return True
    return False


class UlearningController:
    def __init__(self, context: BrowserContext):
        self.context = context
        self.page: Page | None = None

    def find_page(self, preferred_url=None):
        candidates = []
        for page in self.context.pages:
            try:
                if BrowserManager.is_ulearning_tab(page.url, page.title()):
                    candidates.append(page)
            except Exception:
                continue

        def page_priority(page: Page):
            url = page.url.lower()
            quiz_url = bool(extract_quiz_params_from_url(page.url)) or "/quiz/" in url
            preferred = bool(preferred_url and page.url == preferred_url)
            has_questions = False
            try:
                has_questions = any(
                    page.locator(selector).count() > 0
                    for selector in QUESTION_CARD_SELECTORS
                )
            except Exception:
                pass
            return quiz_url, has_questions, preferred

        # A course homework list is also a Ulearning page. Always prefer the
        # concrete quiz tab, even when the list tab was opened more recently.
        self.page = max(candidates, key=page_priority) if candidates else None
        return self.page

    def find_question_context(self):
        if not self.page:
            return None
        for frame in [self.page.main_frame, *self.page.frames]:
            try:
                cards = frame.locator(QUESTION_CARD_SELECTOR)
                if any(cards.nth(index).is_visible() for index in range(min(cards.count(), 100))):
                    return frame, QUESTION_CARD_SELECTOR
            except Exception:
                continue
        return None

    @staticmethod
    def _storage_candidates(frame: Frame) -> list[str]:
        try:
            values = frame.evaluate("""() => {
              const values = [];
              for (const store of [localStorage, sessionStorage]) {
                for (let i = 0; i < store.length; i += 1) values.push(store.getItem(store.key(i)) || '');
              }
              return values;
            }""")
        except Exception:
            return []
        candidates = []
        for value in values or []:
            if not isinstance(value, str):
                continue
            for token in re.findall(r"(?:Bearer\s+)?[A-Za-z0-9._~+/=-]{16,}", value):
                if token not in candidates:
                    candidates.append(token)
        return candidates

    def _cookie_authorization_candidates(self) -> list[str]:
        try:
            cookies = self.context.cookies()
        except Exception:
            return []
        candidates = []
        names = {"authorization", "auth", "token", "accesstoken", "access_token"}
        for cookie in cookies:
            name = str(cookie.get("name") or "").lower()
            domain = str(cookie.get("domain") or "").lower()
            value = str(cookie.get("value") or "").strip()
            if name in names and "ulearning.cn" in domain and value and value not in candidates:
                candidates.append(value)
        return candidates

    def detect_api_context(self) -> QuizApiContext:
        if not self.page:
            raise ValueError("未找到优学院页面")
        sources = [("当前页面 URL", self.page.url)]
        authorization_candidates = self._cookie_authorization_candidates()
        for frame in self.page.frames:
            sources.append(("页面 frame URL", frame.url))
            try:
                resources = frame.evaluate(
                    "() => performance.getEntriesByType('resource').map(entry => entry.name).slice(-500)"
                )
                sources.extend(("页面资源", value) for value in resources if isinstance(value, str))
            except Exception:
                pass
            try:
                sources.append(("页面源码", frame.content()))
            except Exception:
                pass
            for candidate in self._storage_candidates(frame):
                if candidate not in authorization_candidates:
                    authorization_candidates.append(candidate)

        for source, text in sources:
            api_url = extract_api_url(text)
            params = extract_quiz_params_from_url(api_url or "")
            if params:
                return QuizApiContext(
                    homework_id=params[0],
                    oc_id=params[1],
                    source=source,
                    authorization_candidates=authorization_candidates,
                    referer=self.page.url,
                )
        raise ValueError("未能从当前测验页面识别 homeworkId 和 ocId")

    def fetch_question_bank(self) -> list[dict]:
        quiz = self.detect_api_context()
        api_url = build_question_api_url(quiz.homework_id, quiz.oc_id)
        candidates = ["", *quiz.authorization_candidates]
        last_error = None
        for authorization in candidates:
            headers = {
                "accept": "application/json, text/plain, */*",
                "referer": quiz.referer,
                "origin": "https://www.ulearning.cn",
            }
            if authorization:
                headers["authorization"] = authorization
            try:
                response = self.context.request.get(api_url, headers=headers, timeout=30000)
                if not response.ok:
                    last_error = RuntimeError(f"题库接口返回 {response.status}")
                    continue
                bank = normalize_question_bank(response.json())
                if bank:
                    return bank
                last_error = ValueError("题库接口响应中未解析出题目")
            except Exception as exc:
                last_error = exc
        raise RuntimeError(f"读取优学院题库失败：{last_error}")

    @staticmethod
    def _visible_cards(frame: Frame, selector: str) -> list[Locator]:
        cards = frame.locator(selector)
        return [cards.nth(index) for index in range(cards.count()) if cards.nth(index).is_visible()]

    @staticmethod
    def _options(card: Locator):
        return card.evaluate(
            """(card, selector) => {
              const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
              const selected = el => {
                const cls = String(el.className || '').toLowerCase();
                const input = el.matches('input') ? el : el.querySelector('input');
                return el.getAttribute('aria-checked') === 'true' ||
                  /is-checked|selected|active/.test(cls) || !!(input && input.checked);
              };
              const nodes = [...card.querySelectorAll(selector)].filter(visible);
              const roots = [];
              for (const node of nodes) {
                const root = node.closest('label,.el-radio,.el-checkbox,.option-item,.answer-item,[role=radio],[role=checkbox]') || node;
                if (!roots.includes(root) && visible(root)) roots.push(root);
              }
              return roots.map((el, index) => ({ index, text: (el.innerText || el.textContent || '').trim(), selected: selected(el) }));
            }""",
            OPTION_SELECTOR,
        )

    @staticmethod
    def _click_options(card: Locator, indices: list[int]):
        return card.evaluate(
            """async (card, data) => {
              const visible = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
              const optionRoots = () => {
                const nodes = [...card.querySelectorAll(data.selector)].filter(visible);
                const roots = [];
                for (const node of nodes) {
                  const root = node.closest('label,.el-radio,.el-checkbox,.option-item,.answer-item,[role=radio],[role=checkbox]') || node;
                  if (!roots.includes(root) && visible(root)) roots.push(root);
                }
                return roots;
              };
              let clicked = 0;
              for (const index of data.indices) {
                // Ulearning's Vue components commit checkbox state asynchronously.
                // Re-query and yield after every click so later clicks see that state.
                const roots = optionRoots();
                const target = roots[index];
                if (target) {
                  target.scrollIntoView({block: 'center'});
                  target.click();
                  clicked += 1;
                  await new Promise(resolve => setTimeout(resolve, data.delay));
                }
              }
              return clicked;
            }""",
            {"selector": OPTION_SELECTOR, "indices": indices, "delay": 80},
        )

    @staticmethod
    def _text_answer_fields(card: Locator) -> list[Locator]:
        fields = card.locator(TEXT_ANSWER_SELECTOR)
        result = []
        for index in range(fields.count()):
            field = fields.nth(index)
            try:
                if not field.is_visible() or not field.is_enabled():
                    continue
                result.append(field)
            except Exception:
                continue
        return result

    @staticmethod
    def _field_value(field: Locator) -> str:
        return str(field.evaluate("""el => {
          if (el.isContentEditable) return (el.innerText || el.textContent || '').trim();
          return String(el.value || '').trim();
        }""") or "").strip()

    @classmethod
    def _fill_text_answers(cls, card: Locator, answers: list[str]):
        fields = cls._text_answer_fields(card)
        if not fields:
            return None
        normalized_answers = [html.unescape(re.sub(r"<[^>]+>", " ", str(answer))).strip() for answer in answers]
        normalized_answers = [answer for answer in normalized_answers if answer]
        if not normalized_answers:
            return {"filled": 0, "complete": False, "existing": 0, "field_count": len(fields)}

        # A single long-answer editor receives all returned answer fragments. Normal
        # fill-in questions map one answer to each visible field in DOM order.
        values = (
            ["；".join(normalized_answers)]
            if len(fields) == 1 and len(normalized_answers) > 1
            else normalized_answers
        )
        filled = 0
        existing = 0
        for index, field in enumerate(fields):
            if index >= len(values):
                break
            try:
                if cls._field_value(field):
                    existing += 1
                    continue
                field.scroll_into_view_if_needed()
                field.fill(values[index])
                # Blur commits Element UI/Vue validation models that update on change.
                field.evaluate("el => el.blur()")
                if cls._field_value(field):
                    filled += 1
            except Exception:
                continue
        expected = len(fields)
        return {
            "filled": filled,
            "existing": existing,
            "field_count": len(fields),
            "complete": expected > 0 and filled + existing >= expected,
        }

    def answer_current_page(self, frame: Frame, selector: str, question_bank: list[dict]):
        results = []
        for card in self._visible_cards(frame, selector):
            title = ""
            try:
                titles = card.locator(QUESTION_TITLE_SELECTOR)
                for index in range(titles.count()):
                    if titles.nth(index).is_visible():
                        title = titles.nth(index).inner_text().strip()
                        break
            except Exception:
                pass
            if not title:
                title = card.inner_text().splitlines()[0].strip()
            answer = find_best_answer(title, question_bank)
            if not answer:
                results.append({"title": title, "answered": False, "reason": "题库未匹配"})
                continue
            text_result = self._fill_text_answers(card, answer["answers"])
            if text_result is not None:
                results.append({
                    "title": title,
                    "answered": text_result["complete"],
                    "answers": answer["answers"],
                    "filled": text_result["filled"],
                    "existing": text_result["existing"] > 0,
                    "reason": "填空未完整写入" if not text_result["complete"] else "",
                })
                continue

            options = self._options(card)
            indices = [option["index"] for option in options if option_matches(option["text"], answer["answers"])]
            normalized_answer = normalize_text(answer["answers"][0]) if answer["answers"] else ""
            if not indices and len(options) >= 2:
                if normalized_answer in TRUTHY_ALIASES | {"a"}:
                    indices = [0]
                elif normalized_answer in FALSY_ALIASES | {"b"}:
                    indices = [1]
            if not answer.get("multiple") and indices:
                indices = indices[:1]

            selected = {option["index"] for option in options if option["selected"]}
            if indices and set(indices).issubset(selected):
                results.append({"title": title, "answered": True, "answers": answer["answers"], "existing": True})
                continue
            if selected and not answer.get("multiple"):
                results.append({"title": title, "answered": True, "answers": answer["answers"], "existing": True})
                continue

            missing_indices = [index for index in indices if index not in selected]
            clicked = self._click_options(card, missing_indices) if missing_indices else 0
            updated_options = self._options(card)
            updated_selected = {option["index"] for option in updated_options if option["selected"]}
            complete = bool(indices) and set(indices).issubset(updated_selected)
            results.append({
                "title": title,
                "answered": complete,
                "answers": answer["answers"],
                "clicked": clicked,
                "reason": "选项未完整勾选" if indices and not complete else "" if indices else "未匹配到选项",
            })
        return results

    @staticmethod
    def find_action(frame: Frame, texts: tuple[str, ...]):
        buttons = frame.locator("button, .btn-next, .next-btn, .el-button, [role='button']")
        for index in range(buttons.count()):
            button = buttons.nth(index)
            try:
                text = normalize_text(button.inner_text())
                if button.is_visible() and button.is_enabled() and any(normalize_text(target) in text for target in texts):
                    return button
            except Exception:
                continue
        return None

    def next_page(self, frame: Frame):
        button = self.find_action(frame, ("下一页", "下一个", "继续"))
        if not button:
            return False
        button.scroll_into_view_if_needed()
        button.click()
        return True

    def submit(self, frame: Frame):
        button = self.find_action(frame, ("提交", "交卷", "完成"))
        if not button:
            return False
        button.scroll_into_view_if_needed()
        button.click()
        try:
            self.page.wait_for_timeout(500)
            confirm = self.find_action(self.page.main_frame, ("确定", "确认提交", "确认交卷"))
            if confirm:
                confirm.click()
        except Exception:
            pass
        return True
