import sys
sys.path.insert(0, 'd:/Code/chaoxing_deepseek_helper')
from core.deepseek_controller import DeepSeekController

test_prompt = """你是一个专业的网课考试答题助手。请根据以下题目，直接给出每道题的标准答案，
【特别重要要求】：请【绝对不要】输出任何推理过程、分析或解释！【绝对不要】使用 Markdown 加粗星号 **！
严格按照如下格式逐行纯文本输出：
1. 答案
2. 答案
如果是单选题或多选题，请只给出选项对应字母（如 A 或 BCD）。
如果是判断题，请只给出"正确"或"错误"。"""

print("Parsed on prompt:", DeepSeekController.parse_answers(test_prompt))
