import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox

from analyze_eye_margin import analyze


def main():
    root = tk.Tk()
    root.withdraw()
    try:
        sources = filedialog.askopenfilenames(parent=root, title='选择眼图 CSV（可多选）',
                                              filetypes=[('CSV 文件', '*.csv')])
        if not sources:
            return
        reports, failures = [], []
        for source in sources:
            try:
                reports.append(analyze(source)['output'])
            except Exception as error:
                failures.append(f'{source}：{error}')
        message = f'成功 {len(reports)}，失败 {len(failures)}'
        if reports:
            message += '\n\n报告目录：\n' + '\n'.join(reports)
        if failures:
            message += '\n\n失败文件：\n' + '\n'.join(failures)
        show = messagebox.showwarning if failures else messagebox.showinfo
        show('批量分析结束', message, parent=root)
    except Exception as error:
        messagebox.showerror('分析失败', str(error), parent=root)
    finally:
        root.destroy()


if __name__ == '__main__':
    main()
    if os.name == 'nt' and getattr(sys, 'frozen', False):
        # Reports are closed and the last dialog is gone; skip interpreter teardown.
        os._exit(0)
