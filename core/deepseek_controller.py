import re
import time
import requests
from typing import Optional, Dict
from playwright.sync_api import Page, BrowserContext

class DeepSeekController:
    """
    Automates interaction with the user's opened DeepSeek web chat page,
    or falls back to the DeepSeek API if enabled.
    """

    def __init__(self, context: Optional[BrowserContext] = None):
        self.context = context
        self.page: Optional[Page] = None

    def find_or_open_page(self) -> Page:
        """Find an already opened DeepSeek tab or open a new one."""
        if not self.context:
            raise RuntimeError("BrowserContext 未初始化")

        from core.browser_manager import BrowserManager
        # Search existing tabs
        for p in self.context.pages:
            try:
                url = p.url
                title = p.title()
                if BrowserManager.is_deepseek_tab(url, title):
                    self.page = p
                    p.bring_to_front()
                    return p
            except Exception:
                pass

        # If not found, open chat.deepseek.com
        new_p = self.context.new_page()
        new_p.goto("https://chat.deepseek.com")
        self.page = new_p
        return new_p

    def send_prompt_and_get_answer(
        self,
        questions_text: str,
        expected_count: int = 1,
        timeout_seconds: int = 90,
        logger=None
    ) -> Dict[int, str]:
        """
        Sends the quiz questions to the DeepSeek web tab, waits for answer generation,
        and parses the returned answers.
        """
        prompt = (
            "你是一个专业的大学网课考试答题助手。请根据以下题目，直接输出每道题的标准答案。\n"
            "【特别重要要求】：请【绝对不要】输出任何推理过程、分析或解释！【绝对不要】使用 Markdown 加粗星号 **！\n"
            f"严格按照如下格式逐行纯文本输出，必须完整输出全部 {expected_count} 道题目的答案：\n"
            "1. 答案\n"
            "2. 答案\n"
            "如果是单选题或多选题，请只输出选项对应字母（如 A 或 BCD）。\n"
            "如果是判断题，请只输出“正确”或“错误”。\n"
            "如果是填空题，请按空位顺序给出每个空的答案，多个输入框必须用中文分号“；”分隔，答案数量必须与空位数一致。\n"
            "如果是简答题，或只有一个输入框但题干包含多个小题，请给出清晰准确的简明回答，并在同一题答案中用“【换行】”分隔各小题，不要把小题另起为新的题号。例如：7. 1. 第一小题答案【换行】2. 第二小题答案。\n"
            "【特别注意】：若题目或选项中存在个别由网课平台动态字体混淆替换的偏僻生僻字，请务必根据语境、上下文和文学历史常识自动还原题意并给出最权威的正确答案！\n\n"
            f"题目列表如下（共 {expected_count} 题）：\n"
            f"{questions_text}"
        )

        p = self.find_or_open_page()
        if logger:
            logger(f"已定位到 DeepSeek 标签页: {p.url}")

        # Record initial assistant message count BEFORE sending so we only read the NEW message
        initial_assistant_count = 0
        try:
            initial_assistant_count = p.evaluate("""() => {
                const isUser = (el) => {
                    if (!el) return false;
                    if (el.closest('.ds-message--user, [class*="user"], [class*="User"]')) return true;
                    const txt = el.innerText || '';
                    return txt.includes('网课考试答题助手') || txt.includes('题目列表如下');
                };
                return Array.from(document.querySelectorAll('.ds-markdown')).filter(m => !isUser(m)).length;
            }""")
        except Exception:
            pass

        # Locate chat input textarea
        input_selectors = [
            "textarea#chat-input",
            "textarea[placeholder*='发送消息']",
            "textarea[placeholder*='Message DeepSeek']",
            "textarea[placeholder*='给 DeepSeek 发送消息']",
            "textarea[placeholder*='输入']",
            "textarea"
        ]
        input_loc = None
        for sel in input_selectors:
            loc = p.locator(sel)
            if loc.count() > 0:
                input_loc = loc.first
                break

        if not input_loc:
            raise RuntimeError("未在 DeepSeek 页面上找到聊天输入框，请确认页面已完全加载并处于登录状态。")

        if logger:
            logger("正在将题目输入 DeepSeek 文本框...")

        # Focus and fill using React property setter to ensure component state sync
        try:
            input_loc.click()
            p.evaluate("""(text) => {
                const el = document.querySelector('textarea#chat-input') || document.querySelector('textarea');
                if (el) {
                    el.focus();
                    const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value')?.set;
                    if (nativeSetter) {
                        nativeSetter.call(el, text);
                    } else {
                        el.value = text;
                    }
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                }
            }""", prompt)
        except Exception as e:
            if logger:
                logger(f"输入框填写警告: {e}")

        time.sleep(0.6)

        # Trigger send
        if logger:
            logger("正在发送题目给 DeepSeek...")
        
        def _try_click_send_btn() -> bool:
            try:
                return p.evaluate("""() => {
                    // 1. Primary circle action button (current DeepSeek UI)
                    const circleBtn = document.querySelector('.ds-button--primary.ds-button--circle, .ds-button--circle, div[role="button"]:has(svg path[d*="M8.3125"]), button:has(svg path[d*="M8.3125"])');
                    if (circleBtn && !circleBtn.classList.contains('ds-button--disabled') && circleBtn.getAttribute('aria-disabled') !== 'true' && !circleBtn.disabled) {
                        circleBtn.click();
                        return true;
                    }

                    // 2. Fallback to all button elements with send labels/svgs
                    const btns = Array.from(document.querySelectorAll('div[role="button"], button'));
                    for (let i = btns.length - 1; i >= 0; i--) {
                        const b = btns[i];
                        const aria = b.getAttribute('aria-label') || '';
                        const title = b.getAttribute('title') || '';
                        const hasSendSvg = b.querySelector('svg path[d*="M8.3125"]') || 
                                           b.querySelector('svg path[d*="M3 13"]') || 
                                           b.querySelector('svg path[d*="M2."]') ||
                                           b.id === 'send-button';
                        if (aria.includes('发送') || title.includes('发送') || hasSendSvg) {
                            if (!b.classList.contains('ds-button--disabled') && b.getAttribute('aria-disabled') !== 'true' && !b.disabled) {
                                b.click();
                                return true;
                            }
                        }
                    }
                    return false;
                }""")
            except Exception:
                return False

        sent = _try_click_send_btn()
        time.sleep(0.8)

        # Check if submitted (textarea cleared)
        submitted = p.evaluate("""() => {
            const el = document.querySelector('textarea#chat-input') || document.querySelector('textarea');
            return !el || !el.value.trim();
        }""")

        if not submitted:
            # Fallback 1: dispatch keyboard enter
            try:
                p.evaluate("""() => {
                    const el = document.querySelector('textarea#chat-input') || document.querySelector('textarea');
                    if (el) {
                        el.focus();
                        el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
                    }
                }""")
            except Exception:
                pass
            time.sleep(0.5)

            # Fallback 2: press Enter via Playwright locator
            try:
                input_loc.press("Enter")
            except Exception:
                pass
            time.sleep(0.5)

            # Fallback 3: click send button again
            _try_click_send_btn()
            time.sleep(0.5)

        if logger:
            logger(f"等待 DeepSeek 思考与生成答案 (预期 {expected_count} 道题目)...")

        # Wait for streaming response to finish
        raw_answer = self._wait_for_response(
            p,
            min_assistant_index=initial_assistant_count,
            expected_count=expected_count,
            timeout_seconds=timeout_seconds,
            logger=logger
        )
        if logger:
            logger("DeepSeek 生成完成，正在解析答案...")

        parsed = self.parse_answers(raw_answer)
        if logger:
            logger(f"成功解析出 {len(parsed)} 道题目的答案: {parsed}")
        return parsed

    def _extract_latest_assistant_text(self, p: Page, min_assistant_index: int = 0) -> str:
        """
        Extracts the text of the latest assistant message, strictly stripping reasoning blocks
        and properly extracting structured list items.
        """
        try:
            return p.evaluate("""(minIdx) => {
                const isUser = (el) => {
                    if (!el) return false;
                    if (el.className && typeof el.className === 'string' && (el.className.includes('d29f3d7d') || el.className.includes('user'))) return true;
                    if (el.closest('.ds-message--user, [class*="user"], [class*="User"]')) return true;
                    const txt = el.innerText || '';
                    return txt.includes('网课考试答题助手') || txt.includes('题目列表如下');
                };

                // 1. Locate the latest assistant message
                const allMsgs = Array.from(document.querySelectorAll('.ds-message'));
                let targetAssistant = null;

                // Find the last user message that sent the quiz prompt
                let lastUserIdx = -1;
                allMsgs.forEach((m, idx) => {
                    if (isUser(m)) lastUserIdx = idx;
                });

                if (lastUserIdx !== -1) {
                    // Find assistant message after this user prompt
                    for (let i = lastUserIdx + 1; i < allMsgs.length; i++) {
                        if (!isUser(allMsgs[i])) {
                            targetAssistant = allMsgs[i];
                            break;
                        }
                    }
                }

                if (!targetAssistant) {
                    const markdowns = Array.from(document.querySelectorAll('.ds-markdown')).filter(m => !isUser(m));
                    if (minIdx > 0 && markdowns.length <= minIdx) {
                        return "";
                    }
                    if (markdowns.length > 0) {
                        targetAssistant = markdowns[markdowns.length - 1];
                    }
                }

                if (!targetAssistant) return "";

                const mdNode = targetAssistant.querySelector('.ds-markdown') || targetAssistant;
                const clone = mdNode.cloneNode(true);
                clone.querySelectorAll('.ds-think, [class*="think"], [class*="reasoning"], details').forEach(t => t.remove());

                // If assistant output contains ordered lists <ol> (most standard for DeepSeek answers)
                const ols = clone.querySelectorAll('ol');
                if (ols.length > 0) {
                    let lines = [];
                    ols.forEach(ol => {
                        const start = parseInt(ol.getAttribute('start') || '1', 10);
                        const lis = Array.from(ol.children).filter(c => c.tagName === 'LI');
                        lis.forEach((li, idx) => {
                            const num = start + idx;
                            const txt = (li.innerText || li.textContent || '').trim();
                            lines.push(num + '. ' + txt);
                        });
                    });
                    if (lines.length > 0) {
                        return lines.join('\\n');
                    }
                }

                // If assistant output contains unordered lists <ul>
                const uls = clone.querySelectorAll('ul');
                if (uls.length > 0) {
                    let lines = [];
                    uls.forEach(ul => {
                        const lis = Array.from(ul.children).filter(c => c.tagName === 'LI');
                        lis.forEach((li, idx) => {
                            const txt = (li.innerText || li.textContent || '').trim();
                            lines.push((idx + 1) + '. ' + txt);
                        });
                    });
                    if (lines.length > 0) {
                        return lines.join('\\n');
                    }
                }

                return (clone.innerText || clone.textContent || '').trim();
            }""", min_assistant_index)
        except Exception:
            return ""

    def _wait_for_response(
        self,
        p: Page,
        min_assistant_index: int = 0,
        expected_count: int = 1,
        timeout_seconds: int = 90,
        logger=None
    ) -> str:
        """
        Monitors the response generation until completed.
        Ensures all expected questions are parsed before exiting early.
        """
        start_time = time.time()
        last_text = ""
        stable_count = 0
        retry_sent = False

        # Wait initial 1.5 seconds for generation to register
        time.sleep(1.5)

        # Allow longer generation window if DeepSeek is actively reasoning or generating
        max_wait = max(timeout_seconds, 150)

        while time.time() - start_time < max_wait:
            current_text = self._extract_latest_assistant_text(p, min_assistant_index=min_assistant_index)

            # Check if generation is actively ongoing
            is_generating = p.evaluate("""() => {
                // 1. Check for stop button or square icon inside action button
                const stopBtn = document.querySelector('div[aria-label*="停止"], div[aria-label*="Stop"], .ds-icon-button:has(svg rect), button:has(rect), div[role="button"]:has(rect), div[title*="停止"], .ds-button--circle:has(rect)');
                if (stopBtn) return true;
                
                // 2. Check for blinking streaming cursor or loading indicator
                const cursor = document.querySelector('.ds-cursor, span[class*="cursor"], [class*="streaming"], .ds-loading');
                if (cursor) return true;

                // 3. Check if textarea is disabled
                const textarea = document.querySelector('textarea#chat-input') || document.querySelector('textarea');
                if (textarea && textarea.disabled) return true;

                return false;
            }""")

            # If 6 seconds passed, not generating, no text received, and textarea still has value or send button is active, try to re-trigger send once
            if not retry_sent and (time.time() - start_time >= 6) and not is_generating and not current_text:
                retry_sent = True
                try:
                    p.evaluate("""() => {
                        const circleBtn = document.querySelector('.ds-button--primary.ds-button--circle, .ds-button--circle');
                        if (circleBtn && !circleBtn.classList.contains('ds-button--disabled')) {
                            circleBtn.click();
                        }
                    }""")
                except Exception:
                    pass

            # Check parsed answers count
            current_parsed = self.parse_answers(current_text) if current_text else {}
            has_all_answers = len(current_parsed) >= expected_count and expected_count > 0

            # Only consider complete if current_text is non-empty and has answers
            if current_text and current_text == last_text:
                stable_count += 1
                if not is_generating:
                    # 答案已全部解析完成，稳定 2 秒即返回
                    if has_all_answers and stable_count >= 2:
                        return current_text
                    # 若生成已完全停止且文本稳定 4 秒以上，哪怕题数略有差异也立即返回，绝不无谓死等
                    elif len(current_parsed) > 0 and stable_count >= 4:
                        if logger:
                            logger(f"DeepSeek 已停止输出，当前解析到 {len(current_parsed)}/{expected_count} 道题目答案，继续填入流程...")
                        return current_text
            else:
                stable_count = 0
                last_text = current_text

            # If we've passed standard timeout_seconds and it's NOT generating and we already have some answers, return them
            if (time.time() - start_time >= timeout_seconds) and not is_generating and last_text:
                return last_text

            time.sleep(1)

        if last_text:
            return last_text
        raise TimeoutError("等待 DeepSeek 生成答案超时")

    @staticmethod
    def parse_answers(text: str) -> Dict[int, str]:
        """
        Parses text into {question_num: answer}.
        Supports:
        - 1. A / 1、A / 1: A / 1：A / 第1题: A
        - 1. **A** / **第1题：** A (markdown bold/italic stripping)
        - 1. 正确 / 1. 对 / 1. 错误 / 1. 错
        - 1. ABCD / 1. ACD
        - 填空题与简答题: 6. JavaSE、JavaEE / 7. 跨平台、面向对象...
        - Table rows: | 1 | A |
        """
        answers = {}
        lines = text.strip().split("\n")
        current_q_num = None
        current_ans_parts = []

        def restore_line_breaks(answer: str) -> str:
            return re.sub(r'\s*【换行】\s*', '\n', answer).strip()

        def save_current():
            nonlocal current_q_num, current_ans_parts
            if current_q_num is not None:
                combined = restore_line_breaks("\n".join(current_ans_parts))
                upper = combined.upper()
                if re.fullmatch(r"[A-Z]+", upper):
                    answers[current_q_num] = upper
                elif upper in ["对", "正确", "√", "TRUE", "T"]:
                    answers[current_q_num] = "正确"
                elif upper in ["错", "错误", "×", "FALSE", "F"]:
                    answers[current_q_num] = "错误"
                else:
                    answers[current_q_num] = combined
            current_q_num = None
            current_ans_parts = []

        for raw_line in lines:
            line = raw_line.strip()
            if not line:
                continue

            clean = re.sub(r'[*_`#]', '', line)
            clean = re.sub(r'^\s*[-+•]\s*', '', clean).strip()

            table_m = re.match(r'^\|\s*(\d+)\s*\|\s*([^|]+)\|?', clean)
            if table_m:
                candidate_num = int(table_m.group(1))
                if current_q_num is None or candidate_num > current_q_num:
                    save_current()
                    q_num = candidate_num
                    ans = restore_line_breaks(table_m.group(2))
                    upper = ans.upper()
                    if upper in ["对", "正确", "√", "TRUE", "T"]:
                        answers[q_num] = "正确"
                    elif upper in ["错", "错误", "×", "FALSE", "F"]:
                        answers[q_num] = "错误"
                    elif re.fullmatch(r"[A-Z]+", upper):
                        answers[q_num] = upper
                    else:
                        answers[q_num] = ans
                    continue

            m = re.match(
                r'^(?:第\s*)?[（(\[【]?(\d+)[）)\]】]?\s*(?:题|[.、:：\s]|\([^)]*\)|\[[^\]]*\]|【[^】]*】)+'
                r'(?:(?:答案|参考答案|标准答案)?(?:为|是|：|:|\s)+)?'
                r'(.*)$',
                clean
            )
            if m:
                candidate_num = int(m.group(1))
                if current_q_num is None or candidate_num > current_q_num:
                    save_current()
                    current_q_num = candidate_num
                    ans_content = m.group(2).strip()
                    if ans_content:
                        current_ans_parts.append(ans_content)
                    continue

            if current_q_num is not None:
                current_ans_parts.append(clean)

        save_current()

        # Pattern 3 fallback: Global scan across whole text if lines didn't catch all
        if len(answers) == 0:
            clean_all = re.sub(r'[*_`#]', '', text)
            all_matches = re.findall(
                r'(?:^|[^\d])(?:第\s*)?[（(\[【]?(\d+)[）)\]】]?'
                r'(?:题|[.、:：\s]|\([^)]*\)|\[[^\]]*\]|【[^】]*】)*'
                r'.*?(?:答案(?:为|是)?|选择|选|应该选|为|是|：|:)?\s*'
                r'([A-Za-z]+|正确|错误|对|错|√|×)(?=[^\w]|$)',
                clean_all
            )
            for num_str, ans_str in all_matches:
                q_num = int(num_str)
                ans = ans_str.strip().upper()
                if ans in ["对", "正确", "√", "TRUE", "T"]:
                    ans = "正确"
                elif ans in ["错", "错误", "×", "FALSE", "F"]:
                    ans = "错误"
                if q_num not in answers:
                    answers[q_num] = ans

        # Pattern 4 fallback: Pure answer tokens line by line without numbers
        if len(answers) == 0:
            pure_tokens = []
            for raw_line in lines:
                clean_line = re.sub(r'[*_`#\s]', '', raw_line).upper()
                if not clean_line:
                    continue
                if clean_line in ["对", "正确", "√", "TRUE", "T"]:
                    pure_tokens.append("正确")
                elif clean_line in ["错", "错误", "×", "FALSE", "F"]:
                    pure_tokens.append("错误")
                elif re.match(r'^[A-Z]+$', clean_line) and len(clean_line) <= 6:
                    pure_tokens.append(clean_line)
            if len(pure_tokens) > 0:
                for idx, ans in enumerate(pure_tokens, start=1):
                    answers[idx] = ans

        return answers

    @staticmethod
    def query_via_api(
        api_key: str,
        api_url: str,
        questions_text: str,
        model: str = "deepseek-chat"
    ) -> Dict[int, str]:
        """Fallback querying via DeepSeek Official API."""
        endpoint = f"{api_url.rstrip('/')}/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        prompt = (
            "你是一个专业的网课考试答题助手。请根据以下题目，直接输出每道题的标准答案。\n"
            "【特别重要要求】：请【绝对不要】输出任何推理过程、分析或解释！\n"
            "严格按照如下格式逐行输出：\n"
            "第1题：答案\n"
            "第2题：答案\n"
            "如果是单选题或多选题，请输出选项对应字母（如 A 或 BCD）。\n"
            "如果是判断题，请只输出“正确”或“错误”。\n"
            "如果是填空题，请按空位顺序给出每个空的答案，多个输入框必须用中文分号“；”分隔，答案数量必须与空位数一致。\n"
            "如果是简答题，或只有一个输入框但题干包含多个小题，请给出标准答案内容，并在同一题答案中用“【换行】”分隔各小题，不要把小题另起为新的题号。例如：7. 1. 第一小题答案【换行】2. 第二小题答案。\n\n"
            f"{questions_text}"
        )
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are a helpful quiz answering assistant."},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.1
        }
        resp = requests.post(endpoint, headers=headers, json=payload, timeout=45)
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        return DeepSeekController.parse_answers(content)
