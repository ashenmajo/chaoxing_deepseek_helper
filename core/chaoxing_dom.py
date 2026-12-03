"""DOM helpers shared by extraction, answer filling and chapter navigation."""

CARD_DOM = r"""
const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
const label = el => (el.getAttribute('title') || el.getAttribute('data-title') || el.textContent || '').trim().replace(/\s+/g, ' ');
const navigationLabel = el => /^(目录|课程目录|讨论|课程讨论|笔记|标注|通知|课程介绍|课程评价|资料|统计|章节|catalog|discussion|notes|annotations)$/i
    .test(label(el).replace(/\s+/g, ''));
const safe = el => !navigationLabel(el) && !el.closest('#side, .leftMenu, .side_bar, .head, .header, .nav_left, #coursetree') &&
    !el.closest('a[target="_blank"]') && !el.matches('[target="_blank"]');
// Generic tab styles are also used by 目录/讨论/笔记/标注. Only the site's
// content strip or an explicit content-switch handler establishes a task tab.
const stripSelector = '#prev_tab .prev_ul, #prev_tab, .prev_ul';
const handlerSelector = '[onclick*="changeDisplayContent"]';
const rawItemsFor = group => {
    let entries = Array.from(group.querySelectorAll('li, [role="tab"]'));
    if (!entries.length) entries = Array.from(group.querySelectorAll('a, .prev_title, ' + handlerSelector));
    return entries.filter(el => !entries.some(parent => parent !== el && parent.contains(el)));
};
const groups = Array.from(document.querySelectorAll(stripSelector))
    .filter(el => visible(el) && safe(el) && !rawItemsFor(el).some(navigationLabel));
const itemsFor = group => {
    return rawItemsFor(group).filter(el => visible(el) && safe(el));
};
let items = [];
let owner = null;
for (const group of groups) {
    const candidates = itemsFor(group);
    if (candidates.length > items.length) { items = candidates; owner = group; }
}
if (!items.length) {
    const explicit = Array.from(document.querySelectorAll(handlerSelector))
        .filter(el => visible(el) && safe(el));
    for (const el of explicit) {
        const group = el.closest('ul, ol, [role="tablist"]') || el.parentElement;
        if (!group || !safe(group) || rawItemsFor(group).some(navigationLabel)) continue;
        const candidates = explicit.filter(item => group.contains(item));
        if (candidates.length > items.length) { items = candidates; owner = group; }
    }
}
// State and click must still refer to the same strip, even if the DOM changes.
if (!window.__cxTaskCardGroups) window.__cxTaskCardGroups = {ids: new WeakMap(), next: 0};
const registry = window.__cxTaskCardGroups;
if (owner && !registry.ids.has(owner)) registry.ids.set(owner, String(++registry.next));
const groupKey = owner ? registry.ids.get(owner) : '';
const active = el => el.matches('.active, .cur, .curr, .on, .current, [aria-selected="true"]') ||
    !!el.querySelector('.active, .cur, .curr, .on, .current, [aria-selected="true"]');
const describe = (el, index) => {
    const titleEl = el.querySelector('[title], .prev_title') || el;
    const title = (titleEl.getAttribute('title') || el.getAttribute('title') || el.textContent || '').trim().replace(/\s+/g, ' ');
    // Index disambiguates different cards that have identical labels.
    return {key: String(index), group: groupKey, index, title, active: active(el),
        is_quiz: /测验|测试|作业|考试|随堂|自测|答题|习题|考核|小测|课后测/.test(title)};
};
"""

CARD_STATE = r"""() => {
""" + CARD_DOM + r"""
    return items.map(describe);
}"""

CARD_CLICK = r"""({key, group, title}) => {
""" + CARD_DOM + r"""
    const el = items[Number(key)];
    if (!el || group !== groupKey || title !== describe(el, Number(key)).title ||
        !safe(el) || el.matches('.disabled, [aria-disabled="true"]')) return false;
    const target = el.matches('[onclick], a, button, [role="tab"]') ? el :
        el.querySelector('[onclick], a, button') || el;
    const link = target.closest('a[href]');
    if (link) {
        if (link.target === '_blank') return false;
        const href = link.getAttribute('href') || '';
        if (/^https?:/i.test(href) && new URL(href, location.href).origin !== location.origin) return false;
    }
    target.click();
    return true;
}"""

TASK_CONTENT_STATE = r"""() => {
    const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
    const media = Array.from(document.querySelectorAll('video, .TiMu, .questionLi, .Py-mian1, .single_item, .marBom60, .ans-doc, .ans-ppt, embed, object, .mark_score, .answer-detail'))
        .filter(visible);
    if (!window.__cxTaskDocumentId) window.__cxTaskDocumentId = String(performance.timeOrigin) + ':' + Math.random();
    return {documentId: window.__cxTaskDocumentId, ready: document.readyState !== 'loading' &&
        (media.length > 0 || /modules\/(ppt|document|pdf|audio)/i.test(location.href) && !!document.body?.textContent.trim() ||
         /提交成功|已提交|待批阅|已批阅/.test(document.body?.innerText || '')),
        content: media.map(el => el.outerHTML.slice(0, 2000)).join('|')};
}"""

QUIZ_DOM = r"""
const visible = el => !!el && el.getClientRects().length > 0 &&
    getComputedStyle(el).visibility !== 'hidden';
const questionSelector = '.Py-mian1, .TiMu, [class*="TiMu"], .single_item, .marBom60, ' +
    '.questionLi, .stem_item, .topic_item, div[id^="question_"]';
const textControlSelector = 'textarea:not(.edui-common), input[type="text"], input:not([type]), [contenteditable="true"]';
// One slot per actual answer control. Blank wrappers can nest, and UEditor
// places the submitting textarea beside (rather than inside) its visible UI.
const textSlotsFor = q => {
    const fields = Array.from(q.querySelectorAll(textControlSelector))
        .filter(el => !el.closest('.edui-toolbar, .edui-dialog, .edui-popup'));
    const instances = Object.values(window.UE?.instants || {})
        .filter(editor => editor && (q.contains(editor.container) || q.contains(editor.textarea)));
    let roots = Array.from(q.querySelectorAll('.edui-editor, iframe[id^="ueditor_"]'));
    for (const editor of instances) if (editor.container && q.contains(editor.container)) roots.push(editor.container);
    roots = Array.from(new Set(roots));
    roots = roots.filter(el => !roots.some(parent => parent !== el && parent.contains(el)));
    const used = new Set();
    const slots = roots.map(root => {
        const editor = instances.find(e => e.container === root || root.contains(e.container) || e.container?.contains(root));
        const frame = root.matches('iframe') ? root : root.querySelector('iframe');
        const scope = root.closest('.blankItemInp, .blankItemDiv') || root.parentElement || q;
        const localFields = fields.filter(el => el.matches('textarea') && scope.contains(el));
        let field = editor?.textarea;
        if (!field?.matches?.('textarea, input')) field = null;
        if (!field && editor?.key) {
            field = fields.find(el => el.id === editor.key || el.getAttribute('name') === editor.key);
        }
        if (!field) field = root.querySelector('textarea');
        if (!field && localFields.length === 1) field = localFields[0];
        if (used.has(field)) field = null;
        if (field) used.add(field);
        fields.filter(el => root.contains(el)).forEach(el => used.add(el));
        return {anchor: root, field, frame, editor, rich: true};
    });
    for (const field of fields) {
        if (used.has(field) || field.closest('.edui-editor')) continue;
        // A contenteditable may itself contain other editable markup.
        if (fields.some(parent => parent !== field && parent.contains(field))) continue;
        slots.push({anchor: field, field, rich: false});
    }
    return slots.sort((a, b) => a.anchor.compareDocumentPosition(b.anchor) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
};
const optionsFor = q => {
    let candidates = Array.from(q.querySelectorAll(
        '.Zy_ulTop > li, .Zy_ulBottom > li, ul.answer > li, .answer > li, .answerBg, ul.list_answer > li, .answer_p'
    )).filter(el => !el.querySelector('.edui-editor, ' + textControlSelector + ', iframe[id^="ueditor_"], .blankItemDiv'));
    if (!candidates.length) {
        candidates = Array.from(q.querySelectorAll('ul > li'))
            .filter(el => !el.querySelector('.edui-editor, ' + textControlSelector + ', iframe[id^="ueditor_"], .blankItemDiv'));
    }
    // Retain outermost candidate containers; do not let rich-text child lists discard valid option wrappers.
    let options = candidates.filter(el => !candidates.some(parent => parent !== el && parent.contains(el)));
    if (!options.length) {
        const inputs = Array.from(q.querySelectorAll('input[type="radio"], input[type="checkbox"]'));
        if (inputs.length) {
            options = Array.from(new Set(inputs.map(inp => inp.closest('li, label, .answerBg, p, div') || inp)));
        } else {
            const hasEditor = !!q.querySelector('.edui-editor, ' + textControlSelector + ', iframe[id^="ueditor_"], .blankItemDiv');
            if (!hasEditor) {
                options = Array.from(q.querySelectorAll('label'));
            }
        }
    }
    return options;
};
const questions = () => {
    const candidates = Array.from(document.querySelectorAll(questionSelector))
        .filter(visible)
        .filter(el => optionsFor(el).length > 0 || el.matches(
            '.TiMu, .single_item, .questionLi, .stem_item, .topic_item, div[id^="question_"]'
        ) || !!el.querySelector(textControlSelector + ', iframe[id^="ueditor_"]'));
    // Layout wrappers and title classes also match the site's broad selectors.
    // Keep only the innermost containers that actually own answer options.
    return candidates.filter(el => !candidates.some(child => child !== el && el.contains(child)));
};
const getRealInput = el => {
    if (el.matches('input[type="radio"], input[type="checkbox"]')) {
        return el.disabled ? null : el;
    }
    const inputs = Array.from(el.querySelectorAll('input[type="radio"], input[type="checkbox"]'));
    return inputs.find(inp => !inp.disabled && !inp.closest('.after, .choices, .fontLabel, .fl.after'));
};
const selected = el => {
    if (el.getAttribute('aria-checked') === 'true' || el.getAttribute('aria-pressed') === 'true') return true;
    const isSelectedClass = node => {
        if (!node) return false;
        if (node.matches && node.matches('.check_answer, .check_answer_dx, .check_answer_pd, .cur, .active, .selected, [class*="check_answer"]')) return true;
        const cls = typeof node.className === 'string' ? node.className : '';
        return /(^|\s)(check_answer|check_answer_dx|check_answer_pd|cur|active|selected)(\s|$)/i.test(cls);
    };
    if (isSelectedClass(el)) return true;
    if (el.querySelector('.check_answer, .check_answer_dx, .check_answer_pd, [aria-checked="true"], [class*="check_answer"]')) return true;

    const realInput = getRealInput(el);
    if (realInput) return realInput.checked;
    return false;
};
const optionText = el => (el.innerText || el.labels?.[0]?.innerText || el.value || '').trim();
"""

QUIZ_COMPLETED = r"""() => {
""" + QUIZ_DOM + r"""
    const text = document.body?.innerText || '';
    if (/请重做|未达到及格线/.test(text)) return false;
    const submit = Array.from(document.querySelectorAll(
        'a, button, input[type="submit"], input[type="button"], [role="button"], .Btn_blue_1, .sub-btn'
    )).some(el => visible(el) && !el.disabled && (
        /^(提交|提交作业|提交测验|提交答案|保存并提交|交卷)$/.test((el.innerText || el.value || '').trim()) ||
        /btnsubmit|btnbluesubmit|submitwork/i.test((el.getAttribute('onclick') || '') + ' ' + el.id + ' ' + el.className)
    ));
    if (submit) return false;
    if (Array.from(document.querySelectorAll('input[type="radio"], input[type="checkbox"]'))
        .some(el => !el.disabled && visible(el))) return false;
    // A question's possible score (总分/得分) is not a submission receipt.
    return /提交成功|已提交|待批阅|已批阅|本次成绩\s*[:：]?\s*\d+/.test(text) ||
        text.trim() === '已完成' ||
        /selectworkquestionyipiyue/i.test(location.href) ||
        Array.from(document.querySelectorAll('.mark_score, .Py_score, .Zy_score, .mark_answer, .answer-detail')).some(visible) ||
        (text.includes('我的答案') && /正确答案|查看解析|回答正确|回答错误/.test(text));
}"""

FILL_ANSWER = r"""({targetIdx, answerStr, verifyOnly = false}) => {
""" + QUIZ_DOM + r"""
    const q = questions()[targetIdx];
    if (!q) return {success: false, reason: '题目索引超出范围'};
    const options = optionsFor(q);
    const raw = answerStr.trim();
    const answer = raw.toUpperCase().replace(/[\s,，、;；]+/g, '');
    const meta = el => {
        if (!el) return '';
        const num = el.querySelector('.num_option, [data], [class*="num_option"], [class*="option_num"]') || el;
        let val = el.getAttribute('aria-label') || num.getAttribute('aria-label') ||
                  num.getAttribute('data') || el.getAttribute('data') ||
                  (el.matches('input') ? el.value : '') ||
                  num.innerText || '';
        val = val.trim().toUpperCase();
        const m = val.match(/^[A-Z]/);
        if (m && val.length <= 4) return m[0];
        return val;
    };

    const slots = textSlotsFor(q);
    if (!options.length || slots.length) {
        const fail = reason => ({success: false, kind: 'text', reason});
        if (!slots.length) return fail('未找到文本输入框');
        if (!raw) return fail('答案内容为空');
        let parts = [raw];
        if (slots.length > 1) {
            // Never repeat the last answer to disguise missing blanks. Only use
            // a separator when it produces exactly one nonempty answer per slot.
            const candidates = [/\r?\n+/, /[;；]/, /、/, /[,，]/, /\s+/]
                .map(separator => raw.split(separator).map(s => s.trim()));
            parts = candidates.find(values => values.length === slots.length && values.every(Boolean));
            if (!parts) return fail('答案数量与 ' + slots.length + ' 个空位不一致，请按空位顺序用分号分隔');
        }
        const normalize = text => String(text || '').replace(/\u00a0/g, ' ').replace(/\s+/g, ' ').trim();
        const htmlText = html => {
            const node = document.createElement('div');
            node.innerHTML = String(html || '').replace(/<br\s*\/?\s*>/gi, '\n').replace(/<\/(p|div)>/gi, '\n');
            return normalize(node.textContent);
        };
        const toHtml = text => {
            const node = document.createElement('div');
            node.textContent = text;
            return '<p>' + node.innerHTML.replace(/\r?\n/g, '<br>') + '</p>';
        };
        const emit = el => {
            const win = el.ownerDocument.defaultView;
            for (const type of ['input', 'change', 'blur']) el.dispatchEvent(new win.Event(type, {bubbles: true}));
        };
        const setValue = (el, value) => {
            const win = el.ownerDocument.defaultView;
            const proto = el.matches('textarea') ? win.HTMLTextAreaElement.prototype : win.HTMLInputElement.prototype;
            Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
            emit(el);
        };
        const sourceFor = slot => slot.field || slot.editor?.textarea;
        const bodyFor = slot => slot.editor?.body || slot.frame?.contentDocument?.body;
        const editable = slot => {
            const field = sourceFor(slot);
            if (field?.disabled || field?.readOnly || slot.editor?.isReady === false) return false;
            if (slot.rich) return !!bodyFor(slot) && !!sourceFor(slot);
            return visible(field);
        };
        const matches = (slot, expected) => {
            try {
                if (!editable(slot)) return false;
                const field = sourceFor(slot);
                if (slot.rich) {
                    if (htmlText(field.value) !== normalize(expected)) return false;
                    if (htmlText(bodyFor(slot).innerHTML) !== normalize(expected)) return false;
                    if (slot.editor?.getContent && htmlText(slot.editor.getContent()) !== normalize(expected)) return false;
                    return true;
                }
                return normalize(field.isContentEditable ? field.innerText : field.value) === normalize(expected);
            } catch (_) { return false; }
        };
        if (!verifyOnly) slots.forEach((slot, index) => {
            try {
                // Some UEditor versions create their hidden textarea on sync.
                if (slot.rich && slot.editor?.isReady && !sourceFor(slot)) slot.editor.sync?.();
                if (!editable(slot)) return;
                const text = parts[index];
                if (slot.rich) {
                    const html = toHtml(text);
                    if (slot.editor?.setContent) {
                        slot.editor.setContent(html);
                        slot.editor.fireEvent?.('contentchange');
                        slot.editor.fireEvent?.('blur');
                        slot.editor.sync?.();
                    } else {
                        bodyFor(slot).innerHTML = html;
                    }
                    emit(bodyFor(slot));
                    // UEditor.sync and native events both matter: the visible
                    // document and the field serialized by the form must agree.
                    const content = slot.editor?.getContent ? slot.editor.getContent() : bodyFor(slot).innerHTML;
                    setValue(sourceFor(slot), content);
                } else if (slot.field.isContentEditable) {
                    slot.field.innerText = text;
                    emit(slot.field);
                } else {
                    setValue(slot.field, text);
                }
            } catch (_) { /* A failed slot must fail verification below. */ }
        });
        const actual = slots.map((slot, index) => matches(slot, parts[index]));
        const count = actual.filter(Boolean).length;
        const success = count === slots.length;
        return {success, matched: success, kind: 'text', filledCount: count, slotCount: slots.length,
            selectedTexts: success ? parts : [],
            reason: success ? '' : '仅核验 ' + count + '/' + slots.length + ' 个文本输入框，未匹配空位：' +
                actual.flatMap((ok, index) => ok ? [] : [index + 1]).join('、')};
    }
    const titleText = (q.querySelector('.Zy_TItle, .title, h3') || q).innerText || '';
    const multiple = !!q.querySelector('input[type="checkbox"], li[qtype="1"]') || /多选题/.test(titleText);
    const judgmentOptions = options.length === 2 &&
        options.some(el => /^(TRUE|1)$/.test(meta(el)) || /正确|(^|[.、\s])对$/.test(optionText(el))) &&
        options.some(el => /^(FALSE|0)$/.test(meta(el)) || /错误|(^|[.、\s])错$/.test(optionText(el)));
    const isJudgment = !multiple && (
        /判断题/.test(titleText) || !!q.querySelector('li[qtype="3"]') || judgmentOptions
    );
    let desired = [];
    if (isJudgment) {
        const yes = /^(正确|对|TRUE|T|√|A|1)$/.test(answer);
        const no = /^(错误|错|FALSE|F|×|B|0)$/.test(answer);
        if (!yes && !no) return {success: false, reason: '无法识别判断答案'};
        let found = options.find(el => yes ? /^(TRUE|1)$/.test(meta(el)) : /^(FALSE|0)$/.test(meta(el)));
        if (!found) found = options.find(el => yes ? /正确|(^|[.、\s])对$/.test(optionText(el)) : /错误|(^|[.、\s])错$/.test(optionText(el)));
        desired = [found || options[yes ? 0 : 1]].filter(Boolean);
    } else if (/^[A-Z]+$/.test(answer)) {
        for (const letter of new Set(answer)) {
            const letterIdx = letter.charCodeAt(0) - 65;
            const found = options.find(el => meta(el) === letter) ||
                options.find(el => new RegExp('^' + letter + '(?:[.、:：\\s]|$)').test(optionText(el).toUpperCase())) ||
                options[letterIdx];
            if (!found) return {success: false, reason: '未匹配到选项 ' + letter};
            desired.push(found);
        }
    } else {
        desired = options.filter(el => optionText(el) === raw);
        if (!desired.length) desired = options.filter(el => optionText(el).includes(raw));
        if (desired.length !== 1) return {success: false, reason: '答案文本无法唯一匹配'};
    }
    if (!desired.length || (!multiple && desired.length !== 1))
        return {success: false, reason: '答案与题型不匹配'};
    const clickOption = el => {
        const realInput = getRealInput(el);
        if (realInput) {
            realInput.click();
            return;
        }
        let target = el.querySelector('.num_option, .num_option_dx, label.before, [data], .circle_check, label');
        if (!target) {
            const links = Array.from(el.querySelectorAll('[onclick], a, button, span'));
            target = links.find(node => {
                if (node.closest('.after, .choices, .fontLabel, .fl.after')) return false;
                const href = node.getAttribute('href') || '';
                return !/^https?:/i.test(href);
            });
        }
        const beforeState = selected(el);
        if (target && target !== el) {
            target.click();
        }
        if (selected(el) === beforeState) {
            el.click();
        }
    };
    if (!verifyOnly && multiple) {
        for (const el of options) if (selected(el) && !desired.includes(el)) clickOption(el);
    }
    if (!verifyOnly) for (const el of desired) if (!selected(el)) clickOption(el);
    const actual = options.filter(selected);
    const success = actual.length === desired.length && desired.every(el => actual.includes(el));
    return {success, matched: success, selectedTexts: actual.map(optionText),
        reason: success ? '' : '页面勾选状态与目标答案不一致'};
}"""

SUBMIT_QUIZ = r"""() => {
""" + QUIZ_DOM + r"""
    const candidates = Array.from(document.querySelectorAll(
        'a, button, input[type="submit"], input[type="button"], [role="button"], .Btn_blue_1, .sub-btn'
    ));
    const btn = candidates.find(el => visible(el) && !el.disabled && !el.closest('#workpop, #submitBack') && (
        /^(提交|提交作业|提交测验|提交答案|保存并提交|交卷)$/.test((el.innerText || el.value || '').trim()) ||
        /btnsubmit|btnbluesubmit|submitwork/i.test((el.getAttribute('onclick') || '') + ' ' + el.id + ' ' + el.className)
    ));
    if (btn) { btn.click(); return true; }
    return false;
}"""

CONFIRM_QUIZ = r"""token => {
""" + QUIZ_DOM + r"""
    for (const box of document.querySelectorAll('#workpop, #submitBack, .layui-layer-dialog, [role="dialog"]')) {
        if (!visible(box)) continue;
        let btn = box.querySelector('#popok, .bluebtn, a[onclick*="submitCheckTimes"]');
        if (!btn) btn = Array.from(box.querySelectorAll('a, button, [role="button"]')).find(el =>
            /^(确定|确认|确认提交|确定提交|提交|交卷)$/.test((el.innerText || '').trim()));
        if (btn && visible(btn) && !btn.disabled) {
            if (btn.dataset.helperConfirmed === token) continue;
            btn.dataset.helperConfirmed = token;
            btn.click();
            return true;
        }
    }
    return false;
}"""

CHAPTER_DOM = r"""
const idFromURL = url => {
    try {
        const params = new URL(url, location.href).searchParams;
        for (const [key, value] of params) if (/^(chapterid|knowledgeid)$/i.test(key)) return value;
    } catch (_) {}
    return '';
};
const root = document.querySelector('#coursetree, .posCatalog, #contentList') || document;
const nodeSelector = '.posCatalog_select, .ncells[id^="cur"], [data-chapterid], [data-knowledgeid]';
const nodeId = el => {
    const id = el.getAttribute('data-chapterid') || el.getAttribute('data-knowledgeid') ||
        (el.id || '').match(/^cur(.+)$/)?.[1];
    if (id) return id;
    const link = el.matches('a') ? el : el.querySelector('a[href]');
    const urlId = link && idFromURL(link.getAttribute('href'));
    if (urlId) return urlId;
    const code = (el.getAttribute('onclick') || '') + ' ' +
        Array.from(el.querySelectorAll('[onclick]')).map(n => n.getAttribute('onclick')).join(' ');
    return code.match(/getTeacherAjax\s*\(\s*['"][^'"]*['"]\s*,\s*['"][^'"]*['"]\s*,\s*['"]([^'"]+)['"]/)?.[1] || '';
};
const candidates = Array.from(root.querySelectorAll(nodeSelector));
const seen = new Set();
const nodes = candidates.filter(el => {
    const id = nodeId(el);
    if (!id || candidates.some(child => child !== el && el.contains(child) && nodeId(child) !== id)) return false;
    if (el.classList.contains('firstLayer') && !el.hasAttribute('onclick') &&
        !el.querySelector('[onclick], a[href], .catalog_points_sa, .icon_Completed, .icon_completed')) return false;
    if (seen.has(id)) return false;
    seen.add(id);
    return true;
});
const currentId = () => {
    for (const selector of ['#chapterIdid', '#chapterId', 'input[name="chapterId"]', 'input[name="knowledgeId"]']) {
        const value = document.querySelector(selector)?.value;
        if (value) return value;
    }
    const active = root.querySelector('.posCatalog_active, .currents, .ncells.current, [aria-current="true"]');
    const activeNode = active && (active.closest(nodeSelector) || active.querySelector(nodeSelector));
    return (activeNode && nodeId(activeNode)) || idFromURL(location.href);
};
const completed = el => el.matches('.icon_Completed, .icon_completed') ||
    !!el.querySelector('.icon_Completed, .icon_completed, .catalog_points_yi, .roundpointStudent .finish');
const locked = el => !!el.querySelector('.lock, .icon_lock, .icon_suo, .b_suo, .locked') ||
    el.matches('.locked, [data-locked="true"]') || /未解锁|锁定/.test(el.getAttribute('title') || '');
const describe = el => ({id: nodeId(el), completed: completed(el), locked: locked(el),
    title: (el.querySelector('.posCatalog_name, .catalog_name') || el).textContent.trim().replace(/\s+/g, ' ')});
"""

CHAPTER_STATE = r"""() => {
""" + CHAPTER_DOM + r"""
    const active = root.querySelector('.posCatalog_active, .currents, .ncells.current, [aria-current="true"]');
    const activeNode = active && (active.closest(nodeSelector) || active.querySelector(nodeSelector));
    return {id: currentId(), nodes: nodes.map(describe), identities: {
        current: currentId(), url: idFromURL(location.href), active: activeNode ? nodeId(activeNode) : ''
    }};
}"""

CHAPTER_CLICK = r"""({targetId, nativeNext}) => {
""" + CHAPTER_DOM + r"""
    let el;
    if (targetId) {
        const node = nodes.find(el => nodeId(el) === targetId);
        if (!node || locked(node)) return false;
        el = node.querySelector('.posCatalog_name[onclick], [onclick], a[href]') || node;
    } else if (nativeNext) {
        el = Array.from(document.querySelectorAll(
            '#prevNextFocusNext, .nextChapter, a.next, button.next, span.next, [title="下一节"], [title="下一章"]'
        )).find(el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden' &&
            !el.disabled && el.getAttribute('aria-disabled') !== 'true' && !el.matches('.disabled, .preChapter, .prevChapter') &&
            !/上一|previous/i.test((el.innerText || '') + ' ' + (el.getAttribute('title') || '')));
    }
    if (!el) return false;
    el.click();
    return true;
}"""
