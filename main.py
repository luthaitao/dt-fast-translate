"""DT快翻 - 桌面翻译器：Dear PyGui 置顶小窗 + 全局热键 + 实时语音翻译。

- 全局热键（默认 Alt+Q，config.json 可改）呼出/隐藏窗口
- 命令行参数 --background：启动后驻留后台，只靠热键呼出（开机自启用）
- 输入中文自动译英文，输入英文自动译中文（必应免费接口，MyMemory 兜底）
- 语音按钮：点一下开始说话，说话过程中实时显示识别文字并自动翻译，再点一下结束
"""
import json
import os
import queue
import sys
import threading

import dearpygui.dearpygui as dpg

import asr
import translate_engine

# 工作线程 -> 主线程 的消息队列：(kind, payload)
_msg_q = queue.Queue()
_PARTIAL_INTERVAL = 1.6  # 语音录入时每隔多久刷新一次识别文字


def app_dir() -> str:
    """exe 或脚本所在目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def resource_path(name: str) -> str:
    """打包后资源（图标等）位于 _MEIPASS 临时目录。"""
    if getattr(sys, "frozen", False):
        return os.path.join(getattr(sys, "_MEIPASS", app_dir()), name)
    return os.path.join(app_dir(), name)


def load_config() -> dict:
    cfg = {"hotkey": "alt+q", "window_width": 520, "window_height": 420}
    try:
        with open(os.path.join(app_dir(), "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:  # noqa: BLE001 - 配置缺失时用默认值
        pass
    return cfg


CFG = load_config()
_DBG = bool(os.environ.get("TRANSLATOR_DEBUG"))


def mark(s):
    """仅调试时输出标记：TRANSLATOR_DEBUG=1 运行打包版可查看。"""
    if _DBG:
        print("DBG:", s, flush=True)
        try:
            with open(os.path.join(app_dir(), "debug.log"), "a", encoding="utf-8") as f:
                f.write(f"DBG: {s}\n")
        except Exception:
            pass


# ---------- 全局热键（Win32 RegisterHotKey，系统级、无需第三方钩子） ----------
def wrap_text(text: str, max_units: int = 56) -> str:
    """按显示宽度折行：中文/全角按 2 单位，英文按 1 单位。"""
    lines, cur, units = [], "", 0
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur, units = "", 0
            continue
        w = 2 if ord(ch) > 0x2E80 else 1
        if units + w > max_units and cur:
            lines.append(cur)
            cur, units = "", 0
        cur += ch
        units += w
    if cur:
        lines.append(cur)
    return "\n".join(lines)


def _hotkey_worker(hotkey: str):
    import ctypes
    from ctypes import wintypes

    mods = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
    mod, vk = 0, None
    for part in hotkey.lower().split("+"):
        part = part.strip()
        if part in mods:
            mod |= mods[part]
        elif len(part) == 1:
            vk = ord(part.upper()) if part.isalpha() else ord(part)
    if vk is None:
        return

    user32 = ctypes.windll.user32
    if not user32.RegisterHotKey(None, 1, mod, vk):
        _msg_q.put(("status", "热键注册失败：可能已被其它程序占用"))
        return
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:  # WM_HOTKEY
            _msg_q.put(("toggle", None))
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


# ---------- 后台任务 ----------
def _translate_worker(text: str, seq: int):
    try:
        result = translate_engine.translate(text)
        _msg_q.put(("translated", (result, seq)))
    except Exception as e:  # noqa: BLE001
        _msg_q.put(("trans_error", (str(e), seq)))


def _download_worker():
    try:
        asr.download_model(
            lambda f, g, t: _msg_q.put(("status", f"下载语音模型 {f} {g * 100 // t}%" if t else f"下载 {f}"))
        )
        _msg_q.put(("model_ready", None))
    except Exception as e:  # noqa: BLE001
        _msg_q.put(("status", f"模型下载失败：{e}"))


def _stream_worker(recognizer: asr.SpeechRecognizer, stop_evt: threading.Event):
    """录音期间周期性识别已录音频，边说边出字。"""
    while not stop_evt.wait(_PARTIAL_INTERVAL):
        try:
            text = recognizer.recognize_frames(recognizer.snapshot_frames())
            if text:
                _msg_q.put(("partial_text", text))
        except Exception as e:  # noqa: BLE001
            _msg_q.put(("status", f"实时识别失败：{e}"))


def _recognize_worker(recognizer: asr.SpeechRecognizer):
    try:
        text = recognizer.stop_and_recognize()
        if text:
            _msg_q.put(("recognized", text))
        else:
            _msg_q.put(("status", "未识别到语音"))
    except Exception as e:  # noqa: BLE001
        _msg_q.put(("status", f"识别失败：{e}"))


# ---------- 界面 ----------
class App:
    def __init__(self):
        self.recognizer = None
        self.model_ready = asr.model_ready()
        self.visible = True
        self.downloading = False
        self.last_partial = ""
        self.stream_stop = threading.Event()
        self.stream_thread = None
        self.title = "DT Fast Translate"  # 打包版中文标题会崩溃，标题用 ASCII
        self.trans_seq = 0
        self.title_font = None
        self.has_icon = False
        self.output_value = ""

    def setup(self):
        mark("setup:start")
        dpg.create_context()
        mark("context")
        self._apply_theme()
        self._load_font()
        self._load_icon()
        mark("font")

        import ctypes

        self.screen_w = ctypes.windll.user32.GetSystemMetrics(0)
        self.screen_h = ctypes.windll.user32.GetSystemMetrics(1)
        w, h = CFG["window_width"], CFG["window_height"]
        self.pos = (max(self.screen_w - w - 40, 0), max(self.screen_h - h - 140, 0))
        dpg.create_viewport(
            # 注意：打包后用中文窗口标题会导致 Dear PyGui 渲染崩溃，故标题用 ASCII
            title=self.title,
            width=w,
            height=h,
            x_pos=self.pos[0],
            y_pos=self.pos[1],
            always_on_top=True,
            resizable=True,
            small_icon=resource_path("icon.ico"),
            large_icon=resource_path("icon.ico"),
            disable_close=True,
        )

        with dpg.window(label="", tag="main_win", no_title_bar=True, no_move=True, no_collapse=True):
            with dpg.group(horizontal=True):
                if self.has_icon:
                    dpg.add_image("app_icon", width=26, height=26)
                title_text = dpg.add_text("DT快翻")
                if self.title_font:
                    dpg.bind_item_font(title_text, self.title_font)
                dpg.add_text(f"热键 {CFG['hotkey'].upper()} 呼出/隐藏", color=(145, 155, 170))
            dpg.add_separator()
            with dpg.group(horizontal=True):
                dpg.add_button(tag="btn_hide", label="隐藏", callback=self.hide_window, width=72)
                dpg.add_button(tag="btn_quit", label="退出", callback=self.quit_app, width=72)
                dpg.add_spacer(width=8)
                dpg.add_button(tag="btn_clear", label="清空输入", callback=self.clear_input, width=100)
            dpg.add_spacer(height=6)

            # 输入/输出区各自放在可拖动调整高度的 child window 中；
            # 输入用 InputText 自动换行，输出用 Text(wrap) 保证长文本换行并滚动
            with dpg.child_window(
                tag="input_panel", height=110, width=-1, resizable_y=True, border=True
            ):
                dpg.add_input_text(
                    tag="input", multiline=True, height=-1, width=CFG["window_width"] - 48,
                    hint="输入中文或英文，Enter 翻译",
                    on_enter=True, callback=self.do_translate,
                )
            dpg.add_spacer(height=6)
            with dpg.group(horizontal=True):
                dpg.add_button(tag="btn_translate", label="翻译 (Enter)", callback=self.do_translate, width=110)
                dpg.add_button(tag="mic_btn", label="开始说话", callback=self.toggle_record, width=100)
                dpg.add_button(tag="btn_copy", label="复制结果", callback=self.copy_result, width=96)
            dpg.add_spacer(height=6)
            with dpg.child_window(
                tag="output_panel", height=130, width=-1, resizable_y=True, border=True
            ):
                dpg.add_text(tag="output", default_value="", wrap=460)
            dpg.add_spacer(height=6)
            dpg.add_text(tag="status", default_value="就绪", color=(150, 160, 175))

        btn_theme = self._button_theme()
        for tag in ("btn_hide", "btn_quit", "btn_clear", "btn_translate", "mic_btn", "btn_copy"):
            dpg.bind_item_theme(tag, btn_theme)

        if os.environ.get("DT_SAMPLE"):  # 仅用于界面验证的示例文本
            dpg.set_value(
                "input",
                wrap_text(
                    "好，现在重新记录。然后呢从这个开始，你现在帮我看一下我现在有几个任务，"
                    "然后明确每个任务的优先级和截止时间，最后把它们整理成一份清单。"
                ),
            )
            self.output_value = (
                "Okay, let's start recording again now. So, starting from here, could you help me "
                "check how many tasks I have at the moment, then clarify the priority and deadline "
                "of each task, and finally organize them into a list."
            )
            dpg.set_value("output", self.output_value)
        dpg.set_primary_window("main_win", True)
        mark("widgets done")
        dpg.setup_dearpygui()
        dpg.show_viewport()
        mark("viewport shown")

        # Esc 隐藏窗口
        with dpg.handler_registry():
            dpg.add_key_press_handler(dpg.mvKey_Escape, callback=self.hide_window)

        # 全局热键（独立线程 + Win32 系统热键）
        threading.Thread(target=_hotkey_worker, args=(CFG["hotkey"],), daemon=True).start()

    def _apply_theme(self):
        """清爽的深蓝灰主题。"""
        with dpg.theme() as theme:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_WindowBg, (30, 37, 48))
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, (36, 44, 56))
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, (44, 53, 66))
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgHovered, (52, 63, 79))
                dpg.add_theme_color(dpg.mvThemeCol_Button, (48, 112, 214))
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, (66, 135, 240))
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, (36, 90, 180))
                dpg.add_theme_color(dpg.mvThemeCol_Text, (232, 238, 246))
                dpg.add_theme_color(dpg.mvThemeCol_TextDisabled, (145, 155, 170))
                dpg.add_theme_color(dpg.mvThemeCol_ScrollbarGrab, (70, 84, 103))
                dpg.add_theme_color(dpg.mvThemeCol_Border, (62, 74, 92))
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 6)
                dpg.add_theme_style(dpg.mvStyleVar_WindowRounding, 8)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 6)
                dpg.add_theme_style(dpg.mvStyleVar_ScrollbarRounding, 6)
                dpg.add_theme_style(dpg.mvStyleVar_WindowPadding, 12, 10)
                dpg.add_theme_style(dpg.mvStyleVar_FramePadding, 8, 5)
                dpg.add_theme_style(dpg.mvStyleVar_ItemSpacing, 8, 6)
        dpg.bind_theme(theme)

    def _button_theme(self):
        with dpg.theme() as theme:
            with dpg.theme_component(dpg.mvButton):
                dpg.add_theme_color(dpg.mvThemeCol_Button, (52, 116, 216))
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, (72, 140, 244))
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, (36, 88, 174))
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 6)
        return theme

    def _load_font(self):
        """加载中文字体（微软雅黑），失败则用默认字体。"""
        try:
            with dpg.font_registry():
                with dpg.font(r"C:\Windows\Fonts\msyh.ttc", 16) as f:
                    pass
                with dpg.font(r"C:\Windows\Fonts\msyhbd.ttc", 22) as tf:
                    pass
                self.title_font = tf
                dpg.bind_font(f)
        except Exception:  # noqa: BLE001 - 字体加载失败不阻塞
            pass

    def _load_icon(self):
        """加载左上角软件图标。"""
        try:
            from PIL import Image

            path = resource_path("icon.png")
            img = Image.open(path).convert("RGBA")
            w, h = img.size
            data = [b / 255.0 for b in img.tobytes()]
            with dpg.texture_registry():
                dpg.add_static_texture(w, h, data, tag="app_icon")
            self.has_icon = True
        except Exception:  # noqa: BLE001
            self.has_icon = False

    # ---------- 窗口控制 ----------
    def _hwnd(self):
        import ctypes

        return ctypes.windll.user32.FindWindowW(None, self.title)

    def toggle_window(self):
        if self.visible:
            self.hide_window()
        else:
            # 真隐藏后恢复：先移回原位置，再用 Win32 显示并置前
            dpg.set_viewport_pos((self.pos[0], self.pos[1]))
            hwnd = self._hwnd()
            if hwnd:
                import ctypes

                ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                ctypes.windll.user32.SetForegroundWindow(hwnd)
            self.visible = True

    def hide_window(self):
        # Win32 真隐藏（ShowWindow SW_HIDE），比移出屏幕更可靠
        hwnd = self._hwnd()
        if hwnd:
            import ctypes

            ctypes.windll.user32.ShowWindow(hwnd, 0)
        self.visible = False

    def quit_app(self):
        self.stream_stop.set()
        dpg.stop_dearpygui()

    # ---------- 翻译 ----------
    def do_translate(self, *_args):
        text = dpg.get_value("input").strip()
        if not text:
            return
        # 手动输入/粘贴的长文本也折行显示，避免单行截断
        dpg.set_value("input", wrap_text(text))
        self.set_status("翻译中…")
        self.trans_seq += 1
        threading.Thread(target=_translate_worker, args=(text, self.trans_seq), daemon=True).start()

    def clear_input(self):
        dpg.set_value("input", "")
        self.last_partial = ""
        self.set_status("已清空输入")

    def copy_result(self):
        text = self.output_value.strip()
        if text:
            dpg.set_clipboard_text(text)
            self.set_status("已复制")

    # ---------- 语音 ----------
    def toggle_record(self):
        if not self.model_ready:
            if not self.downloading:
                self.downloading = True
                self.set_status("首次使用语音，正在下载识别模型（约70MB）…")
                threading.Thread(target=_download_worker, daemon=True).start()
            return
        if self.recognizer is None:
            self.recognizer = asr.SpeechRecognizer()

        if not self.recognizer.is_recording:
            try:
                self.recognizer.start()
                self.last_partial = ""
                self.stream_stop.clear()
                self.stream_thread = threading.Thread(
                    target=_stream_worker, args=(self.recognizer, self.stream_stop), daemon=True
                )
                self.stream_thread.start()
                dpg.set_item_label("mic_btn", "停止")
                self.set_status("录音中，文字和翻译会实时出现…")
            except Exception as e:  # noqa: BLE001
                self.set_status(f"录音启动失败：{e}")
            return

        self.stream_stop.set()
        dpg.set_item_label("mic_btn", "开始说话")
        self.set_status("收尾识别中…")
        threading.Thread(target=_recognize_worker, args=(self.recognizer,), daemon=True).start()

    # ---------- 消息处理 ----------
    def set_status(self, msg):
        dpg.set_value("status", msg)

    def poll_messages(self):
        if _DBG:  # 调试用：放一个 toggle.txt 到 exe 目录可模拟热键
            trig = os.path.join(app_dir(), "toggle.txt")
            if os.path.isfile(trig):
                os.remove(trig)
                self.toggle_window()
        try:
            while True:
                kind, payload = _msg_q.get_nowait()
                if kind == "toggle":
                    self.toggle_window()
                elif kind == "status":
                    self.set_status(payload)
                elif kind == "translated":
                    result, seq = payload
                    if seq == self.trans_seq:  # 丢弃过期结果，避免实时识别时乱序
                        self.output_value = result
                        dpg.set_value("output", result)
                        self.set_status("完成")
                elif kind == "trans_error":
                    err, seq = payload
                    if seq == self.trans_seq:
                        self.set_status(f"翻译失败：{err}")
                elif kind == "partial_text":
                    # 说话过程中实时刷新文字并自动翻译（识别结果随语音逐步修正）
                    if payload and payload != self.last_partial:
                        self.last_partial = payload
                        dpg.set_value("input", wrap_text(payload))
                        self.set_status("识别中（实时）…")
                        self.do_translate()
                elif kind == "recognized":
                    if payload and payload != self.last_partial:
                        dpg.set_value("input", wrap_text(payload))
                        self.do_translate()
                    else:
                        self.set_status("语音识别完成")
                elif kind == "model_ready":
                    self.model_ready = True
                    self.downloading = False
                    self.set_status("语音模型就绪")
        except queue.Empty:
            pass

    def run(self):
        mark("run:start")
        self.setup()
        mark("setup done")
        if "--background" in sys.argv:  # 开机自启时驻留后台；窗口首帧渲染后才能拿到 hwnd
            dpg.render_dearpygui_frame()
            self.hide_window()
        n = 0
        while dpg.is_dearpygui_running():
            n += 1
            if _DBG and n <= 5:
                mark(f"frame {n}: before poll")
            self.poll_messages()
            if _DBG and n <= 5:
                mark(f"frame {n}: before render")
            dpg.render_dearpygui_frame()
            try:  # 输出区随 child window 宽度变化自动调整换行宽度
                dpg.configure_item(
                    "output", wrap=max(dpg.get_viewport_width() - 60, 200)
                )
            except Exception:
                pass
            if _DBG and n <= 5:
                mark(f"frame {n}: after render")
        mark("loop ended")
        dpg.destroy_context()


if __name__ == "__main__":
    App().run()
