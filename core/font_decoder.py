"""Decode Chaoxing's dynamically remapped ``font-cxsecret`` glyphs."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from functools import lru_cache
from pathlib import Path
from typing import Dict, Tuple

from playwright.sync_api import Frame


class CxSecretFontDecodeError(RuntimeError):
    """Raised when encrypted quiz text cannot be decoded without data loss."""


class CxSecretFontDecoder:
    """Decode secret-font text in a frame through Typr.js glyph fingerprints."""

    TYPR_SHA256 = "e5f59b146409f8b0779e0c9add9a81de1a484f6ca3b81c9edf2dfe0df13493b0"
    TABLE_SHA256 = "fbc6ae3c795a46ca2bd0994e68e7cb90ca4d9a046f335512657760d9a4fdf875"
    CJK_FIRST = 19968
    CJK_LAST = 40869

    _DECODE_SCRIPT = r"""table => {
        const secretElements = Array.from(document.querySelectorAll('.font-cxsecret'));
        if (!secretElements.length) return {ok: true, decoded: 0};

        try {
            const tools = globalThis.__cxSecretFontTools;
            if (!tools || !tools.Typr || !tools.md5)
                return {ok: false, error: 'Typr.js 解码组件未加载'};

            // A nested secret element must not make the same text node decode twice.
            const textNodes = [];
            const seen = new Set();
            for (const element of secretElements) {
                const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
                for (let node = walker.nextNode(); node; node = walker.nextNode()) {
                    if (!seen.has(node)) {
                        seen.add(node);
                        textNodes.push(node);
                    }
                }
            }

            const usedCodePoints = new Set();
            for (const node of textNodes) {
                for (const character of node.nodeValue || '') {
                    const codePoint = character.codePointAt(0);
                    if (codePoint >= 19968 && codePoint <= 40869)
                        usedCodePoints.add(codePoint);
                }
            }

            if (!usedCodePoints.size) {
                for (const element of secretElements) element.classList.remove('font-cxsecret');
                return {ok: true, decoded: 0};
            }

            const cssParts = Array.from(document.querySelectorAll('style'))
                .map(style => style.textContent || '');
            const appendRules = rules => {
                for (const rule of Array.from(rules || [])) {
                    cssParts.push(rule.cssText || '');
                    try { if (rule.cssRules) appendRules(rule.cssRules); } catch (_) {}
                }
            };
            for (const sheet of Array.from(document.styleSheets)) {
                try { appendRules(sheet.cssRules); } catch (_) {}
            }

            const preferredFamilies = new Set();
            for (const element of secretElements) {
                for (const family of getComputedStyle(element).fontFamily.split(',')) {
                    preferredFamilies.add(family.trim().replace(/^['\"]|['\"]$/g, '').toLowerCase());
                }
            }

            const candidates = [];
            const facePattern = /@font-face\s*\{[^{}]*\}/gi;
            for (const cssText of cssParts) {
                for (const block of cssText.match(facePattern) || []) {
                    const familyMatch = block.match(/font-family\s*:\s*(['\"]?)([^;'\"}]+)\1/i);
                    const urlMatch = block.match(/url\(\s*(['\"]?)(data:[\s\S]*?)\1\s*\)/i);
                    if (!urlMatch) continue;
                    const dataUrl = urlMatch[2];
                    const comma = dataUrl.indexOf(',');
                    if (comma < 0 || !/;base64(?:;|,|$)/i.test(dataUrl.slice(0, comma) + ',')) continue;
                    candidates.push({
                        family: familyMatch ? familyMatch[2].trim().toLowerCase() : '',
                        data: dataUrl.slice(comma + 1).replace(/\s+/g, '')
                    });
                }
            }

            let matching = candidates.filter(candidate => preferredFamilies.has(candidate.family));
            if (!matching.length)
                matching = candidates.filter(candidate => candidate.family.includes('cxsecret'));
            if (!matching.length && candidates.length === 1) matching = candidates;
            if (!matching.length)
                return {ok: false, error: '页面未找到 font-cxsecret 对应的内嵌 Base64 字体'};
            if (matching.length > 1 && new Set(matching.map(item => item.data)).size > 1)
                return {ok: false, error: '页面存在多个候选加密字体，无法安全确定映射'};

            let bytes;
            try {
                const binary = atob(matching[0].data);
                bytes = new Uint8Array(binary.length);
                for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
            } catch (_) {
                return {ok: false, error: '加密字体的 Base64 数据无效'};
            }

            let font;
            try {
                const fonts = tools.Typr.parse(bytes.buffer);
                font = fonts && fonts[0];
                if (!font) throw new Error('empty font');
            } catch (error) {
                return {ok: false, error: 'Typr.js 无法解析加密字体: ' + String(error)};
            }

            const replacements = new Map();
            const unresolved = [];
            for (const codePoint of usedCodePoints) {
                try {
                    const glyphId = tools.Typr.U.codeToGlyph(font, codePoint);
                    // Chaoxing applies font-cxsecret to whole blocks, including
                    // ordinary labels that this subset font does not contain.
                    // A zero glyph means the browser renders that character with
                    // a fallback font, so it is plain text and must stay unchanged.
                    if (glyphId === 0) continue;
                    const path = tools.Typr.U.glyphToPath(font, glyphId);
                    const fingerprint = tools.md5(JSON.stringify(path)).slice(24);
                    const plainCodePoint = table[fingerprint];
                    if (!Number.isInteger(plainCodePoint)) {
                        unresolved.push('U+' + codePoint.toString(16).toUpperCase() + '/' + fingerprint);
                    } else {
                        replacements.set(codePoint, String.fromCodePoint(plainCodePoint));
                    }
                } catch (error) {
                    unresolved.push('U+' + codePoint.toString(16).toUpperCase() + '/解析异常');
                }
            }

            // Keep the original DOM untouched unless every used glyph is known.
            if (unresolved.length) {
                return {ok: false, error: '以下字形未能匹配: ' + unresolved.join(', ')};
            }

            let decoded = 0;
            for (const node of textNodes) {
                let changed = false;
                let value = '';
                for (const character of node.nodeValue || '') {
                    const replacement = replacements.get(character.codePointAt(0));
                    if (replacement !== undefined) {
                        value += replacement;
                        changed = changed || replacement !== character;
                        decoded++;
                    } else {
                        value += character;
                    }
                }
                if (changed) node.nodeValue = value;
            }
            for (const element of secretElements) element.classList.remove('font-cxsecret');
            return {ok: true, decoded};
        } catch (error) {
            return {ok: false, error: '加密字体解码异常: ' + String(error)};
        }
    }"""

    @staticmethod
    def _asset_dir() -> Path:
        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
            return Path(sys._MEIPASS) / "assets" / "font_decoder"
        return Path(__file__).resolve().parents[1] / "assets" / "font_decoder"

    @classmethod
    @lru_cache(maxsize=1)
    def _load_resources(cls) -> Tuple[str, Dict[str, int]]:
        asset_dir = cls._asset_dir()
        bundle_path = asset_dir / "typr_md5.js"
        table_path = asset_dir / "table.json"
        try:
            bundle_bytes = bundle_path.read_bytes()
            table_bytes = table_path.read_bytes()
        except OSError as exc:
            raise CxSecretFontDecodeError(f"字体解码资源缺失: {exc}") from exc

        if hashlib.sha256(bundle_bytes).hexdigest() != cls.TYPR_SHA256:
            raise CxSecretFontDecodeError("Typr.js 资源校验失败")
        if hashlib.sha256(table_bytes).hexdigest() != cls.TABLE_SHA256:
            raise CxSecretFontDecodeError("字体匹配表资源校验失败")

        try:
            table = json.loads(table_bytes.decode("utf-8"))
            bundle = bundle_bytes.decode("utf-8")
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CxSecretFontDecodeError(f"字体解码资源格式无效: {exc}") from exc

        glyph_entries = {
            key: value for key, value in table.items()
            if re.fullmatch(r"[0-9a-f]{8}", key) and isinstance(value, int)
        }
        expected_count = cls.CJK_LAST - cls.CJK_FIRST + 1
        if (len(glyph_entries) != expected_count or
                set(glyph_entries.values()) != set(range(cls.CJK_FIRST, cls.CJK_LAST + 1))):
            raise CxSecretFontDecodeError("字体匹配表不完整")
        if table.get("license") != "MIT" or table.get("version") != "20220515.1":
            raise CxSecretFontDecodeError("字体匹配表元数据不符合预期")
        return bundle, glyph_entries

    @staticmethod
    def _loader_script(bundle: str) -> str:
        patched = bundle.replace("}(this);", "}(globalThis);")
        return """(() => {
            if (globalThis.__cxSecretFontTools?.Typr && globalThis.__cxSecretFontTools?.md5)
                return true;
        """ + patched + """
            globalThis.__cxSecretFontTools = {Typr: Typr, md5: globalThis.md5};
            return !!globalThis.__cxSecretFontTools.md5;
        })()"""

    def decode_frame(self, frame: Frame) -> int:
        """Decode all secret-font text nodes in ``frame`` and return their count."""
        try:
            has_secret = frame.evaluate(
                "() => document.querySelector('.font-cxsecret') !== null"
            )
        except Exception as exc:
            raise CxSecretFontDecodeError(f"无法检查测验加密字体: {exc}") from exc
        if not has_secret:
            return 0

        bundle, table = self._load_resources()
        try:
            loaded = frame.evaluate(self._loader_script(bundle))
            if not loaded:
                raise CxSecretFontDecodeError("Typr.js 解码组件初始化失败")
            result = frame.evaluate(self._DECODE_SCRIPT, table)
        except CxSecretFontDecodeError:
            raise
        except Exception as exc:
            raise CxSecretFontDecodeError(f"执行加密字体解码失败: {exc}") from exc

        if not isinstance(result, dict) or not result.get("ok"):
            detail = result.get("error", "未知错误") if isinstance(result, dict) else "无返回结果"
            raise CxSecretFontDecodeError(str(detail))
        return int(result.get("decoded", 0))
