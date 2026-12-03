import unittest
from core.deepseek_controller import DeepSeekController


class TestDeepSeekController(unittest.TestCase):
    def test_parse_composite_answer_restores_requested_line_breaks(self):
        parsed = DeepSeekController.parse_answers(
            "9. 1. 编译不通过【换行】2. 超出作用域【换行】3. 打印结果为3【换行】4. 打印结果为：9、8、7"
        )

        self.assertEqual(
            parsed[9],
            "1. 编译不通过\n2. 超出作用域\n3. 打印结果为3\n4. 打印结果为：9、8、7",
        )

    def test_parse_mixed_answers(self):
        text = """
        1. C
        2. A
        3. ACD
        4. ABCD
        5. 正确
        6. JavaSE、JavaEE、JavaME
        7. 1. 跨平台性：一次编写，到处运行；
        2. 面向对象；
        3. 健壮性与安全性。
        8. JRE是Java运行环境，JDK是Java开发工具包。
        9. public class HelloWorld { public static void main(String[] args) {} }
        """
        parsed = DeepSeekController.parse_answers(text)
        self.assertEqual(parsed[1], "C")
        self.assertEqual(parsed[2], "A")
        self.assertEqual(parsed[3], "ACD")
        self.assertEqual(parsed[4], "ABCD")
        self.assertEqual(parsed[5], "正确")
        self.assertEqual(parsed[6], "JavaSE、JavaEE、JavaME")
        self.assertTrue("跨平台性" in parsed[7] and "面向对象" in parsed[7])
        self.assertTrue("JRE" in parsed[8])
        self.assertTrue("HelloWorld" in parsed[9])


if __name__ == "__main__":
    unittest.main()
