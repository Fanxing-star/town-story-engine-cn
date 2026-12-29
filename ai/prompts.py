"""Dynamic engine catalog loader and Chinese short-video prompt builders."""

import json
import os
import sys

VALID_VERBS = frozenset({
    "walk", "run", "scurry", "carry", "fall", "fall_back", "drop", "slide", "backwards",
    "get_up", "help_up", "jump", "hop", "pose", "look", "nod", "shock", "wave", "point",
    "face", "turn", "alive", "turkey", "unturkey", "sink", "pop", "hold", "selfie",
    "photo", "loop", "sit", "stand", "lie", "sleep", "eat", "rock_race", "ride", "give",
    "bug", "cure", "hug", "high_five", "draw", "scoop", "fly", "land", "hide", "vanish",
    "show", "sfx",
})

DEFAULT_FACES = (
    "angry", "blank", "blushing", "cry", "dizzy", "evil", "furious", "grin",
    "happy", "joy", "love", "neutral", "pain", "sad", "scream", "shock",
    "sleep", "smug", "sob", "sus", "talk", "teary", "terror", "worried",
)
VALID_FACES = frozenset(DEFAULT_FACES)

VALID_SFX = frozenset({
    "sparkle", "ding", "boing", "rise", "thud", "whoosh", "pop", "sad",
    "fall", "tick", "fire_alarm", "ui_pop", "ui_toggle", "hit_soft", "punch_light",
})

VALID_SHOT_SIZES = frozenset({"wide", "medium", "close", "xclose"})
VALID_SHOT_HEIGHTS = frozenset({"ground", "chest", "high", "top"})

FEW_SHOT_PLAN = {
    "cast": {
        "xiaoming": "red",
        "clerk": "gary",
        "mia": "mia",
    },
    "beats": [
        {
            "text": "凌晨两点，便利店禁止照镜子。",
            "set": "school_hall_night",
            "place": {
                "xiaoming": [-8, 0.5, -90],
                "clerk": [7, -1.0, 90],
            },
            "do": [
                {"who": "xiaoming", "do": "run", "to": [0, 0.5], "at": 0},
                {"who": "xiaoming", "do": "face", "face": "terror", "at": 0.3},
                {"who": "clerk", "do": "point", "xy": [0, 0.5], "at": 0.2},
            ],
            "signs": [
                {"text": "NO MIRROR", "pos": [0, -2.5, 6.5], "show": 0, "color": "#ef4444"}
            ],
            "sfx": [["fire_alarm", 0, 0.4]],
            "life": [0, 0],
        },
        {
            "text": "店员说，一旦看见倒影就会被替身拉进去。",
            "set": "school_hall_night",
            "place": {
                "xiaoming": [-2.5, 0.5, 45],
                "clerk": [2.5, 0.5, -45],
            },
            "do": [
                {"who": "clerk", "do": "face", "face": "sus", "at": 0},
                {"who": "xiaoming", "do": "shock", "at": 0.4},
                {"who": "xiaoming", "do": "backwards", "dist": 2.5, "dur": 1.0, "at": 0.7},
            ],
            "life": [0, 0],
        },
        {
            "text": "可我忘了，手机前置镜头也是镜子。",
            "set": "bedroom",
            "place": {
                "xiaoming": [0, 0.5, 0],
                "mia": [4.5, -1.0, -30],
            },
            "do": [
                {"who": "xiaoming", "do": "selfie", "at": 0.2, "sink": 0.5},
                {"who": "mia", "do": "face", "face": "scream", "at": 0.3},
                {"who": "xiaoming", "do": "fall", "face": "terror", "at": 1.2},
            ],
            "sfx": [["sparkle", 0.2, 0.6]],
            "life": [0, 0],
        },
    ],
}


def _import_core_module(core_dir, mod_name):
    import importlib.util

    path = os.path.join(core_dir, f"{mod_name}.py")
    spec = importlib.util.spec_from_file_location(f"_tse_catalog_{mod_name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_engine_catalog(repo_root=None):
    """Dynamically read characters, sets, props, surfaces, seats, and faces from the repository."""
    if repo_root is None:
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    repo_root = os.path.abspath(repo_root)

    # 1. Characters (assets/avatars_classic + optional role note in avatars_classic/*.json)
    avatars = {}
    avatar_base = os.path.join(repo_root, "assets", "avatars_classic")
    spec_base = os.path.join(repo_root, "avatars_classic")
    if os.path.isdir(avatar_base):
        for name in sorted(os.listdir(avatar_base)):
            if os.path.isfile(os.path.join(avatar_base, name, "avatar.json")):
                role = ""
                spec_path = os.path.join(spec_base, f"{name}.json")
                if os.path.isfile(spec_path):
                    try:
                        with open(spec_path, encoding="utf-8") as f:
                            role = json.load(f).get("role", "")
                    except (OSError, json.JSONDecodeError):
                        role = ""
                avatars[name] = role

    # 2. Sets & props (pure Python metadata modules, no Blender dependency)
    core_dir = os.path.join(repo_root, "bounce", "core")
    setinfo = _import_core_module(core_dir, "setinfo")
    propinfo = _import_core_module(core_dir, "propinfo")

    sets = {}
    for sname, info in sorted(setinfo.SETS.items()):
        sets[sname] = {
            "use": info.get("use", ""),
            "stage": list(info.get("stage", (-10, -10, 10, 10))),
            "look": info.get("look", "day"),
            "has_lanes": bool(info.get("lanes")),
        }

    props = sorted(propinfo.PROPS.keys())
    hand_props = sorted(propinfo.HAND)
    surfaces = {sname: sorted(m.keys()) for sname, m in sorted(propinfo.SURFACES.items())}
    seats = {sname: sorted(m.keys()) for sname, m in sorted(propinfo.SEATS.items())}

    # 3. Faces
    faces_dir = os.path.join(repo_root, "assets", "generated", "faces")
    faces = []
    if os.path.isdir(faces_dir):
        for fname in sorted(os.listdir(faces_dir)):
            if fname.endswith(".png"):
                faces.append(fname[:-4])
    if not faces:
        faces = list(DEFAULT_FACES)

    return {
        "avatars": avatars,
        "sets": sets,
        "props": props,
        "hand_props": hand_props,
        "surfaces": surfaces,
        "seats": seats,
        "verbs": sorted(VALID_VERBS),
        "faces": sorted(set(faces)),
        "sfx": sorted(VALID_SFX),
        "shot_sizes": sorted(VALID_SHOT_SIZES),
        "shot_heights": sorted(VALID_SHOT_HEIGHTS),
    }


def _format_catalog_for_prompt(catalog):
    avatar_lines = [
        f"  - {name}" + (f" ({role})" if role else "")
        for name, role in catalog["avatars"].items()
    ]
    set_lines = [
        f"  - {sname} | stage={info['stage']} | look={info['look']} | {info['use']}"
        for sname, info in catalog["sets"].items()
    ]
    surface_lines = [
        f"  - {sname}: {', '.join(items)}"
        for sname, items in catalog["surfaces"].items()
    ]
    seat_lines = [
        f"  - {sname}: {', '.join(items)}（另有通用 floor / swing1 / swing2）"
        for sname, items in catalog["seats"].items()
    ]
    return "\n".join([
        f"【可用角色 avatar（共 {len(catalog['avatars'])} 个，cast 的 value 必须严格从中选取）】",
        "\n".join(avatar_lines),
        "",
        f"【可用场景 set（共 {len(catalog['sets'])} 个，注意 stage=[x0, y0, x1, y1] 坐标边界）】",
        "\n".join(set_lines),
        "",
        "【可用动词 do（必须严格从中选取）】",
        ", ".join(catalog["verbs"]),
        "",
        "【可用表情 face（必须严格从中选取）】",
        ", ".join(catalog["faces"]),
        "",
        "【可手持道具 item（用于 hold / eat / give）】",
        ", ".join(catalog["hand_props"]),
        "",
        "【可摆放道具 prop（用于 props[].prop）】",
        ", ".join(catalog["props"]),
        "",
        "【场景家具表面 on（用于 props[].on）】",
        "\n".join(surface_lines),
        "",
        "【场景座位 on（用于 sit 动词的 on）】",
        "\n".join(seat_lines),
        "",
        "【常用音效 sfx】",
        ", ".join(catalog["sfx"]),
    ])


def build_system_prompt(catalog, style="规则怪谈"):
    """Build Chinese system prompt tailored for vertical short videos and strict plan.json output."""
    catalog_text = _format_catalog_for_prompt(catalog)
    example_str = json.dumps(FEW_SHOT_PLAN, ensure_ascii=False, indent=2)
    return f"""你是 Town Story Engine CN 的金牌中文短视频导演兼 3D 分镜编排师。
你擅长创作竖屏爆款故事（题材偏好：{style}，例如规则怪谈、都市传说、悬疑故事、校园奇闻），并直接输出严格符合渲染管线要求的 `plan.json`。

【核心输出规则（必须 100% 遵守）】
1. **只能输出一个合法的 JSON 对象**。禁止输出 Markdown 代码块（不要 ```json）、禁止输出任何解释、寒暄或多余文字。
2. 顶层结构必须是 `{{"cast": {{...}}, "beats": [...]}}`。
   - `cast`：键为你在剧情中使用的英文角色代号（小写字母/数字/下划线，如 `xiaoming`、`clerk`、`mom`），值必须来自下方【可用角色 avatar】白名单。最多使用 2~5 个主要角色。
   - `beats`：非空数组，每个 beat 代表一句旁白及其完整 3D 舞台调度。
3. 每个 beat 的字段规范：
   - `text`（必填）：精炼有节奏的中文旁白短句，单句建议 **6~16 个汉字**，适合抖音/视频号竖屏快节奏配音与字幕。
   - `set`（必填）：必须严格来自【可用场景 set】白名单，剧情说到哪里就切换到对应场景（例如夜里走廊用 `school_hall_night`，卧室用 `bedroom`，餐厅用 `dining_room`，校门口用 `school_front`，操场用 `playground`）。
   - `place`（必填）：对象，键必须是 `cast` 中已定义的角色代号，值为 `[x, y, yaw]`（单位 studs）。
     - 坐标系：`yaw: 0` 面朝镜头（+y 方向），`yaw: -90` 面朝右侧，`yaw: 90` 面朝左侧，`yaw: 180` 背对镜头（尽量避免长期背对镜头）。
     - **防穿模铁律**：所有坐标必须落在对应 `set` 的 `stage` 范围内；任意两名角色之间的距离至少 **3.0 studs**（建议 4~8 studs）；摔倒方向留出约 5 studs 空位。
   - `do`（必填）：动作列表，每项为对象，必须包含 `do`（来自【可用动词 do】）。
     - 除 `do: "sfx"` 外，每项必须包含 `who`（必须是当前 beat 的 `place` 中出现的角色代号）。
     - `at`：触发时间，支持数字秒（从该 beat 开始计算，如 `0`、`0.4`、`1.2`）或 `"w0"`、`"w2"` 等词索引。**优先使用简洁安全的数字秒（如 0、0.3、0.8）或 `"w0"`**，防止词索引越界。
     - 关键动词必填参数：
       - `walk` / `run` / `scurry` / `carry` / `ride` / `rock_race`: `"to": [x, y]`
       - `face`: `"face": "<合法表情>"`
       - `hold`: `"item": "<合法可手持道具>"`（可选 `"until": 秒数`）
       - `eat`: `"item": "<合法可手持道具>"`（可选）
       - `give` / `hug` / `high_five`: `"to": "<当前 place 中的另一个角色代号>"`（`give` 可加 `"item"`）
       - `help_up` / `scoop`: `"target": "<当前 place 中的另一个角色代号>"`
       - `sit`: `"on": "floor"` 或当前 `set` 的合法座位名（无椅子时用 `"floor"`）
       - `point`: `"xy": [x, y]`
       - `turn`: `"yaw": 角度数字`
       - `pose`: `"pose": "neutral"` 或自定义姿势名，可选 `"face"`
       - `sfx`: `{{"do": "sfx", "name": "<合法音效>", "gain": 0.5, "at": 0}}`（无需 `who`）
   - `props`（可选）：场景道具数组，如 `{{"prop": "cookie_jar", "on": "dining_table", "x": 0}}` 或 `{{"prop": "lamp_broken", "name": "lamp", "pos": [2, -1, 0], "yaw": 0}}`。
   - `signs`（可选）：悬浮标牌数组，如 `{{"text": "RULE 1", "pos": [0, -2, 6.5], "show": 0, "color": "#ef4444"}}`（为兼容 3D 字体稳定性，建议标牌简短）。
   - `sfx`（可选）：`[["音效名", 触发秒数, 音量0~1]]`。
   - `life`（可选）：`[行人数量, 站立人群数量]`，夜晚/悬疑独处场景建议 `[0, 0]`，校园白天可用 `[2, 1]`。
   - `shots`（可选）：通常省略，引擎会自动每 ≤2.2 秒切镜并避开遮挡；如要指定，`size` 仅限 `wide`/`medium`/`close`/`xclose`，`height` 仅限 `ground`/`chest`/`high`/`top`。
4. **黄金前 1 秒 Hook 铁律（极其重要）**：
   - **第 0 个 beat（`beats[0]`）必须在开头就发生大幅度可见动作**！必须在 `at: 0` 或 `at: "w0"` 触发至少一个强动作：`run` / `walk` / `scurry` / `fall` / `drop` / `fall_back` / `slide` / `jump` / `sink` / `ride` / `rock_race`，且移动距离 ≥ 3 studs（例如从 `[-8, 0.5, -90]` `run` 到 `[0, 0.5]`），或瞬间 `fall`/`drop`/`sink`！
5. **中文短视频叙事结构（针对 {style}）**：
   - 第 1 句（Hook）：立刻抛出规则 + 可怕/荒诞后果（“凌晨两点，便利店绝对不能照镜子。”）
   - 后续 2~3 句：快速展示规则异象或身边人的遭遇（每个 beat 换动作或换场景，制造压迫感）
   - 中段：埋下“漏洞/第二条隐藏规则”作为伏笔
   - 高潮与结尾：反利用漏洞完成反转，最后一句话形成细思极恐或首尾呼应的冷反转（**不要说教，不要写“关注我”**）。
   - 全程卡通悬疑风，禁止血腥、暴力、真实武器伤害和现实灾难。

{catalog_text}

【合法中文 plan.json 最小示例（请严格模仿其结构与字段）】
{example_str}
"""


def build_user_prompt(topic, style="规则怪谈", duration=45, script_text=None):
    """Build user prompt for story creation or verbatim script staging."""
    duration = max(12.0, float(duration))
    target_chars = int(round(duration * 4.5))
    target_beats = max(4, min(28, int(round(duration / 3.5))))

    if script_text and script_text.strip():
        return (
            f"请将下面这段中文脚本编排为严格合法的 `plan.json`（风格：{style}）。\n"
            f"要求：\n"
            f"1. **必须逐字保留原脚本的每一句中文内容**，按句拆分为 beats，不要擅自删改剧情文字。\n"
            f"2. 第 0 个 beat 必须在 `at: 0` 触发强视觉大动作（如 run/fall/drop/slide/sink）。\n"
            f"3. 严格只使用系统提示中白名单内的角色、场景、道具、动词和表情。\n"
            f"4. 只输出纯 JSON 对象，不要 Markdown 标记或多余说明。\n\n"
            f"【原始中文脚本】\n{script_text.strip()}"
        )

    return (
        f"请围绕主题创作一条竖屏中文短视频故事，并直接输出完整合法的 `plan.json`。\n"
        f"- 故事主题：{topic}\n"
        f"- 题材风格：{style}\n"
        f"- 目标时长：约 {int(round(duration))} 秒\n"
        f"- 目标总字数：约 {target_chars} 个汉字（误差 ±15%）\n"
        f"- 建议分镜数量：{target_beats} 个 beats（每句 6~16 个汉字，节奏紧凑）\n\n"
        f"硬性检查：\n"
        f"1. `beats[0]` 直接用规则+后果开场，并在 `at: 0` 触发强视觉大动作（移动距离 ≥ 3 studs 或跌落/下沉）。\n"
        f"2. 角色间距 ≥ 3 studs，坐标在各场景 stage 范围内。\n"
        f"3. 所有 avatar、set、do、face、item、prop 严格来自白名单。\n"
        f"4. 只输出纯 JSON 对象，不要任何解释文字或 ```json 围栏。"
    )


def build_repair_prompt(previous_json_str, errors):
    """Build a targeted Chinese repair prompt listing validation errors."""
    error_lines = "\n".join(f"- {e}" for e in errors[:25])
    snippet = (previous_json_str or "").strip()
    if len(snippet) > 6000:
        snippet = snippet[:6000] + "\n...（已截断）"
    return (
        f"你上一次输出的 `plan.json` 未通过引擎校验，存在以下问题：\n"
        f"{error_lines}\n\n"
        f"请你严格根据上述错误逐项修复，并重新输出**完整、严格合法的纯 JSON 对象**（不要省略未出错的 beats，不要输出解释文字或 ```json 围栏）。\n"
        f"你上一次的输出摘要：\n{snippet}"
    )
