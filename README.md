# DT快翻 (DT Fast Translate)

> 一个小巧的 Windows 桌面翻译器：全局热键一键呼出，中文/英文自动互译，支持语音实时录入并自动翻译，可打包成单文件 exe 双击运行。

## ✨ 特性

- **全局热键一键呼出** —— 任意界面按 `Alt+Q`（可在 `config.json` 修改）呼出/隐藏置顶小窗；配合开机自启实现「按键即用」，无需手动找程序
- **中英文自动互译** —— 输入中文自动译英文，输入英文自动译中文；必应免费接口 + MyMemory 兜底，**无需申请任何 API Key**
- **语音实时识别翻译** —— 内置离线 sherpa-onnx SenseVoice 模型，说话过程中每 1.6 秒刷新识别文字**并自动翻译**，结果逐步补全，说完点「停止」收尾；说完无需再点翻译
- **长文本友好** —— 输入区按显示宽度自动折行、输出区自动换行，超出高度出现竖向滚动条；输入/输出面板可拖动调整高度，窗口可自由拉伸
- **轻量单文件** —— PyInstaller 打包成约 45MB 的 exe，免装 Python；源码运行仅需 `pip install -r requirements.txt`

## 🚀 快速开始

### 方式一：直接用打包版（推荐）

从 Releases 下载 `DT快翻.exe`，双击即可。窗口出现在屏幕右下角并置顶。

### 方式二：源码运行

需要 **Python 3.10+**（已在 3.13 验证）：

```bash
pip install -r requirements.txt
python main.py
```

Windows 上也可直接双击 `run.bat`。若 `python` 不在 PATH，可设置环境变量 `PYTHON_EXE` 指向你的解释器。

### 重新打包 exe

```bash
python -m PyInstaller --noconfirm --onefile --noconsole --name DTFastTranslate \
  --collect-all sherpa_onnx --collect-all sounddevice --collect-all dearpygui --collect-all PIL \
  --add-data "icon.png;." --add-data "icon.ico;." main.py
```

或直接双击 `build.bat`（生成的 `DTFastTranslate.exe` 会被复制为 `DT快翻.exe`）。

## 📁 目录结构

```
dt-fast-translate/
├── main.py              # 主程序：Dear PyGui 界面 / 全局热键 / 消息循环 / 流式语音
├── translate_engine.py  # 翻译引擎：必应免费接口 + MyMemory 兜底
├── asr.py               # 语音识别：sherpa-onnx SenseVoice 离线模型与下载逻辑
├── config.json          # 热键与窗口尺寸配置
├── icon.png / icon.ico  # 程序图标
├── requirements.txt     # Python 依赖
├── run.bat              # 源码一键运行
├── build.bat            # 重新打包 exe
└── autostart.ps1        # 开机自启管理脚本
```

## 📖 使用说明

- **翻译**：输入中文或英文，按 `Enter` 或点「翻译」；结果可一键复制。「清空输入」按钮一键清空输入框。
- **语音翻译**：点「开始说话」→ 讲话（过程中文字与译文实时出现）→ 点「停止」收尾。首次使用语音会自动下载约 70MB 离线识别模型。
- **隐藏/退出**：点「隐藏」退到后台，按 `Alt+Q` 再呼出；点「退出」真正关闭程序。
- **开机自启**：`powershell -ExecutionPolicy Bypass -File autostart.ps1`；取消自启加 `-Uninstall`。自启后程序后台驻留，直接按 `Alt+Q` 呼出。

## 🔧 环境依赖

- Python 3.10+（源码运行；打包版不需要）
- Windows 10/11（全局热键与置顶窗口使用 Win32 API）
- `requests` / `dearpygui` / `sherpa-onnx` / `sounddevice` / `Pillow`
- 翻译需要联网；语音识别模型下载后离线可用

## ⚠️ 注意事项

- 系统窗口标题刻意使用 ASCII（`DT Fast Translate`）：Dear PyGui 打包后设置中文标题会在首帧渲染崩溃，**窗口内所有文字仍是中文**，不影响使用。
- 翻译走免费网页接口，请勿用于高频商业调用；网络不可用时结果可能为空。
- 热键若被其他软件占用，状态栏会显示「热键注册失败」，改 `config.json` 的 `hotkey` 后重启即可。
- 开机自启写入当前用户的 `HKCU\...\Run`，可用 `autostart.ps1 -Uninstall` 取消。

## 📄 License

本项目采用 MIT 许可，详见 [LICENSE](LICENSE)。

## 👤 作者

**设备人** — luthaitao@qq.com
