import subprocess
import sys
import os

def build():
    print("=" * 60)
    print("开始打包 AutoCourse为Windows可执行程序")
    print("=" * 60)

    cmd = [
        "pyinstaller",
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--name=AutoCourse",
        "--add-data=web;web",
        "--add-data=config.py;.",
        "--add-data=assets/font_decoder;assets/font_decoder",
        "--collect-all=fastapi",
        "--collect-all=uvicorn",
        "--collect-all=starlette",
        "--collect-all=playwright",
        "--exclude-module=webview",
        "--exclude-module=clr",
        "--exclude-module=pythonnet",
        "--exclude-module=clr_loader",
        "main.py"
    ]

    print("执行命令:", " ".join(cmd))
    res = subprocess.run(cmd)
    if res.returncode == 0:
        print("\n" + "=" * 60)
        print("打包完成！输出目录位于: dist\\AutoCourse\\")
        print("=" * 60)
    else:
        print("\n打包过程中出现错误，请检查错误提示。")

if __name__ == "__main__":
    build()
