# Town Story Engine CN（小镇故事引擎 · 中国本土化开源版）

![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)
![LLM](https://img.shields.io/badge/LLM-OpenAI%20Compatible-orange.svg)
![WebUI](https://img.shields.io/badge/WebUI-Gradio-purple.svg)

> **开源声明**：本项目基于 [CocajolaOffical/town-story-engine](https://github.com/CocajolaOffical/town-story-engine) 进行中国本土化重构与工程化封装，严格遵循原仓库 **MIT License** 开源协议，完整保留原作者版权声明（详见 [LICENSE](LICENSE)）以及原版 3D 骨骼与弹簧物理动画核心引擎。

只需输入一个中文故事主题（如 **“深夜便利店守则”**、**“教室后门不能在晚自习后打开”**），即可自动完成：**中文剧本创作 → 3D 分镜编排 `plan.json` → 中文配音与词级对齐 → `jieba` 动态短句字幕 → Blender 3D 渲染成片（1080×1920 竖屏短视频）**。

![内置 33 个角色全家福](assets/cast_lineup.jpg)

---

## 一、相比原版的核心本土化特性

| 维度 | 原版 `town-story-engine` | 本项目 `Town Story Engine CN` |
|---|---|---|
| **大模型依赖** | 强依赖 Claude Code 桌面端对话编排 | **完全解耦**！通过标准 `openai` SDK 支持 **DeepSeek、通义千问（DashScope）、智谱 GLM、Ollama** 等任意 OpenAI 兼容接口 |
| **剧本校验闭环** | 依赖人工/Claude 手动修改报错 | 新增 `ai/validator.py`，动态读取引擎真实 33 角色 / 19 场景 / 56 道具 / 50 动词白名单，**自动剥离 `<think>`、校验并错误回传重试** |
| **中文配音** | 默认英文 `en-US-AndrewNeural` | 默认 `zh-CN-YunxiNeural`（云希），内置晓晓/云扬/云健/晓伊/云夏/晓北等常用中文音色；支持**语速、音量可配置**并捕获 `WordBoundary` 边界流 |
| **时间轴对齐** | 依赖英文 `pocketsphinx` 与空格分词 | 重构为中文三级对齐流水线：`edge-tts WordBoundary` → `SentenceBoundary` → VAD/字重兜底，静音裁剪与变速后**时间戳精确重映射** |
| **字幕切分与样式** | 英文逐词弹出，中文无空格直接溢出 | 新增 `bounce/core/zh_text.py`：**`jieba` 分词 + 中文标点切分为 2~6 汉字短句**，尾句均衡重排（如 7 字切 `4+3`），贴合抖音/视频号阅读节奏 |
| **中文字体与编码** | 硬编码英文字体，3D 标牌破框，Windows GBK 报错 | 新增 `bounce/core/fonts.py` 跨平台自动探测 CJK 字体（Windows 微软雅黑/等线/黑体、macOS 苹方、Linux 思源黑体）；修复 **3D 标牌全角宽度**、**OpenCV 中文路径** 与全仓 UTF-8 编码 |
| **工程化体验** | 仅命令行脚本 | 新增 **Gradio 中文 WebUI（`webui.py` / `start_webui.bat`）**、**环境自检脚本（`check_env.py`）** 与 **3 句中文最小 Demo + 自动化单元测试** |

---

## 二、系统架构与流水线

```mermaid
flowchart LR
    A["中文故事主题 / 脚本"] --> B["generate_story.py<br/>(DeepSeek / 通义 / GLM)"]
    B --> C["ai/validator.py<br/>(动态白名单校验 + 自动重试)"]
    C --> D["plan.json + script.txt"]
    D --> E["audio_tools/make_voice.py<br/>(edge-tts 中文 + WordBoundary)"]
    E --> F["bounce/tools/vo_prep.py<br/>(zh_text jieba 对齐 + 时间重映射)"]
    D --> G["bounce/render/<br/>(Blender 3D 物理动画 + CJK 标牌)"]
    F --> H["bounce/tools/post.py<br/>(2~6 字短句字幕 + CJK 字体)"]
    G --> H
    H --> I["FFmpeg 合成<br/>out.mp4 (1080×1920)"]
    J["webui.py (Gradio)"] -.-> B
    J -.-> E
    J -.-> G
```

---

## 三、快速开始（国内网络友好）

### 1. 环境要求
- **Python 3.10+**（推荐 3.11 / 3.12）
- **FFmpeg + FFprobe**（仅在最终音视频合成时需要）
- **Blender 4.2+**（仅在执行 3D 渲染预览/成片时需要；免费开源）
- 约 **3 GB** 可用磁盘空间

### 2. 克隆仓库与国内镜像一键安装依赖

```bash
git clone https://github.com/Fanxing-star/town-story-engine-cn.git
cd town-story-engine-cn

# 推荐使用清华 PyPI 镜像加速安装
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
```

### 3. 一键环境自检

```bash
# 基础环境检测（Python / 依赖包 / FFmpeg / Blender / 中文字体 / .env）
python check_env.py

# 自动使用国内镜像补装缺失的 Python 包
python check_env.py --fix --mirror

# 实测大模型 API 与 edge-tts 中文配音连通性
python check_env.py --test-llm --test-tts
```

### 4. 配置大模型 API（`.env`）

```bash
# Windows
copy .env.example .env
# macOS / Linux
cp .env.example .env
```

编辑 `.env`（已加入 `.gitignore`，不会上传），填入任意 OpenAI 兼容服务：

```env
# DeepSeek 示例（默认）
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_API_KEY=sk-你的密钥
LLM_MODEL=deepseek-chat

# 通义千问 DashScope 示例
# LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
# LLM_MODEL=qwen-plus

# 智谱 GLM 示例
# LLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4
# LLM_MODEL=glm-4-plus
```

---

## 四、使用方式

### 方式一：启动轻量中文 WebUI（推荐）

- **Windows**：直接双击 `start_webui.bat`
- **命令行**：
  ```bash
  python webui.py
  # 或
  python make_video.py webui
  ```

浏览器自动打开 `http://127.0.0.1:7860`，即可一站式完成：
1. 输入故事主题 → 选择服务商与中文配音员 → **一键生成 `plan.json`**
2. 在线微调 JSON → 校验并保存 → **试听中文配音 & 预览 2~6 字字幕时间轴**
3. 一键渲染预览 / 1080p 高清成片 → 在线播放视频与查看分镜接触表
4. 内置 **33 位角色图鉴** 与 **一键环境诊断/全局配置**

### 方式二：命令行全流程

```bash
# 1. 生成中文故事剧本与分镜 plan.json（可加 --dry-run-prompt 离线预览提示词）
python generate_story.py --topic "深夜便利店守则" --style 规则怪谈 --duration 45 --name store_rule

# 2. 生成中文配音（edge-tts）并完成 jieba 时间轴对齐
python make_video.py voice store_rule --target 45

# 3. 检查画面匹配、角色穿模、遮挡、开场 Hook 动作
python make_video.py check store_rule

# 4. 渲染快速预览（540×960）或高清成片（1080×1920）
python make_video.py preview store_rule
python make_video.py final store_rule
```

也可直接测试内置 **3 句中文最小 Demo**：

```bash
python make_video.py demo          # 中文版 examples/demo_cn
python make_video.py demo --en     # 保留原版英文 examples/demo
```

### 运行自动化单元测试

```bash
python -m unittest discover -s tests -v
```

---

## 五、核心目录结构

```text
town-story-engine-cn/
├── ai/                             # 【新增】大模型编排与校验层
│   ├── llm_client.py               # OpenAI 兼容客户端（支持 JSON 模式自动降级）
│   ├── prompts.py                  # 动态注入引擎角色/场景/道具/动词白名单
│   └── validator.py                # <think> 剥离、Schema 校验、开场 Hook 检查
├── generate_story.py               # 【新增】独立剧本与 plan.json 生成 CLI
├── webui.py / start_webui.bat      # 【新增】Gradio 中文创作台与一键启动脚本
├── check_env.py                    # 【新增】中文环境自检与 API/TTS 连通性诊断
├── audio_tools/make_voice.py       # 【改造】默认中文音色、语速/音量与 WordBoundary 捕获
├── bounce/
│   ├── core/zh_text.py             # 【新增】jieba 分词、三级对齐、2~6 字短句字幕引擎
│   ├── core/fonts.py               # 【新增】跨平台 CJK 字体探测（区分 Pillow 2D / Blender 3D）
│   ├── core/picture_words.json     # 【改造】补充 169 个中文画面校验关键词
│   ├── tools/vo_prep.py            # 【改造】中文静音裁剪/变速时间戳重映射
│   ├── tools/plan_story.py         # 【改造】接入中文分词与 wN 动作索引匹配
│   ├── tools/story_render.py       # 【改造】接入动态短句字幕与 UTF-8 子进程环境
│   ├── tools/post.py / grade.py    # 【改造】CJK 折行防溢出、OpenCV 中文路径安全读写
│   └── render/                     # 【微调】仅补充 UTF-8 读取、3D 中文字体加载与全角标牌宽度
├── examples/demo_cn/               # 【新增】3 句中文最小测试 Demo
├── tests/                          # 【新增】离线单元测试套件
├── .env.example                    # 【新增】DeepSeek / 通义千问 / 智谱 GLM 配置模板
├── LICENSE                         # 原版 MIT 许可证（完整保留）
└── README.md                       # 本文件
```

---

## 六、常见问题排查（FAQ）

| 现象 | 原因与解决方法 |
|---|---|
| `未检测到 Blender 4.2+` | 从 [blender.org](https://www.blender.org/download/) 安装 Blender 4.2+，或 Windows 运行 `winget install -e --id BlenderFoundation.Blender`；若安装在非默认盘符，在 `settings.json` 中设置 `"blender": "D:/Blender/blender.exe"` |
| `未检测到 FFmpeg` | Windows：`winget install -e --id Gyan.FFmpeg`（重开终端）；macOS：`brew install ffmpeg`；Ubuntu：`sudo apt-get install -y ffmpeg` |
| `未检测到可用中文字体` | Windows 确认已安装微软雅黑/黑体；Linux 运行 `sudo apt-get install -y fonts-noto-cjk`；也可将开源字体（如 `NotoSansSC-Bold.ttf`）放入 `assets/fonts/` 并在 `settings.json` 的 `"subtitle.font"` 指定路径 |
| `未检测到 LLM_API_KEY` | 复制 `.env.example` 为 `.env` 并填写密钥，或在 WebUI 左侧/全局配置页填写保存 |
| `edge-tts` 合成失败 | 检查网络代理及 **系统时钟是否准确**；尝试升级 `pip install -U edge-tts` |
| 渲染时电脑卡顿 | 在 `settings.json` 或 WebUI 全局配置中将 `render_jobs` 调小为 `1` |
| 出现 `CRYPT_E_REVOCATION_OFFLINE` | 常见于 Windows 系统时间偏差或代理屏蔽证书吊销列表（CRL），校准系统日期或切换网络后重试 |

---

## 七、开源协议与致谢

- 代码与文档遵循 **MIT License**（完整保留原作者版权声明，详见 [LICENSE](LICENSE)）。
- **上游项目致谢**：感谢 [CocajolaOffical/town-story-engine](https://github.com/CocajolaOffical/town-story-engine) 提供出色的 Roblox 风格 3D 弹簧动画引擎与分镜管线基础。
- 随仓库附带的第三方资源遵循各自原始条款：Roblox 角色与模型归 Roblox 及对应创作者所有；音效来自 Kenney（CC0）与 BigSoundBank（详见 `assets/sfx/LICENSES.md`）；地面贴图来自 ambientCG（CC0）；英文字体 Fredoka / Montserrat 遵循 SIL Open Font License。本项目与 Roblox 官方无关。
