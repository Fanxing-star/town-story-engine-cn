"""Robust JSON extraction and plan.json schema validation for Town Story Engine CN."""

import copy
import json
import re

from .prompts import VALID_FACES, VALID_SHOT_HEIGHTS, VALID_SHOT_SIZES, VALID_VERBS

HOOK_MOTION_VERBS = frozenset({
    "run", "walk", "scurry", "carry", "fall", "fall_back", "drop",
    "slide", "backwards", "jump", "hop", "sink", "pop", "ride", "rock_race",
})

MOVE_VERBS_NEED_TO = frozenset({"walk", "run", "scurry", "carry", "ride", "rock_race"})
INTERACT_VERBS_NEED_TO = frozenset({"give", "hug", "high_five"})
VERBS_NEED_TARGET = frozenset({"help_up", "scoop"})


def _strip_reasoning_and_fences(raw_text):
    text = (raw_text or "").strip()
    # Strip DeepSeek-R1 / reasoning model <think>...</think> blocks
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE).strip()
    # Strip markdown fenced code blocks if present
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return text


def _extract_balanced_object(text):
    start = text.find("{")
    if start == -1:
        raise ValueError("响应中未找到 JSON 对象起始符号 '{'")
    depth = 0
    in_str = False
    escape = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start:idx + 1]
    raise ValueError("JSON 对象大括号未正确闭合")


def extract_json(raw_text):
    """Parse JSON from raw LLM output, handling <think> tags, markdown fences, and extra prose."""
    cleaned = _strip_reasoning_and_fences(raw_text)
    if not cleaned:
        raise ValueError("大模型返回内容为空")

    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError:
        balanced = _extract_balanced_object(cleaned)
        try:
            obj = json.loads(balanced)
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON 解析失败：{exc.msg}（第 {exc.lineno} 行第 {exc.colno} 列）") from exc

    if not isinstance(obj, dict):
        raise ValueError(f"顶层 JSON 必须是对象 dict，实际类型为 {type(obj).__name__}")
    return obj


def _is_num(val):
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _is_xy(val):
    return isinstance(val, list) and len(val) == 2 and _is_num(val[0]) and _is_num(val[1])


def _is_early_at(val):
    if val is None:
        return True
    if _is_num(val):
        return float(val) <= 0.4
    s = str(val).strip().lower()
    m = re.match(r"^w(\d+)(?:\s*([+-])\s*([\d.]+))?$", s)
    if m:
        idx = int(m.group(1))
        sign = -1.0 if m.group(2) == "-" else 1.0
        off = float(m.group(3)) * sign if m.group(3) else 0.0
        return idx == 0 and off <= 0.4
    return False


def validate_and_normalize_plan(plan, catalog):
    """Validate and lightly normalize a generated plan.json dict against the engine catalog.

    Returns:
        (normalized_plan, errors, warnings)
    """
    errors = []
    warnings = []
    if not isinstance(plan, dict):
        return plan, ["plan 必须是 JSON 对象"], warnings

    out = copy.deepcopy(plan)
    avatars_map = {k.lower(): k for k in catalog.get("avatars", {})}
    sets_set = set(catalog.get("sets", {}))
    props_set = set(catalog.get("props", []))
    hand_props_set = set(catalog.get("hand_props", []))
    surfaces_map = catalog.get("surfaces", {})
    seats_map = catalog.get("seats", {})
    valid_faces = set(catalog.get("faces", VALID_FACES))
    valid_verbs = set(catalog.get("verbs", VALID_VERBS))

    # 1. cast
    cast = out.get("cast")
    if not isinstance(cast, dict) or not cast:
        errors.append("缺少或空的顶层字段 'cast'（必须是非空对象）")
        cast = {}
    else:
        for role, avatar in list(cast.items()):
            if not isinstance(avatar, str) or not avatar.strip():
                errors.append(f"cast.{role} 的角色模型名必须是非空字符串")
                continue
            av_lower = avatar.strip().lower()
            if av_lower in avatars_map:
                cast[role] = avatars_map[av_lower]
            else:
                errors.append(f"cast.{role} 使用了未知角色模型 '{avatar}'，必须从引擎内置角色中选择")

    # 2. beats
    beats = out.get("beats")
    if not isinstance(beats, list) or not beats:
        errors.append("缺少或空的顶层字段 'beats'（必须是非空数组）")
        return out, errors, warnings

    for i, beat in enumerate(beats):
        prefix = f"beats[{i}]"
        if not isinstance(beat, dict):
            errors.append(f"{prefix} 必须是对象")
            continue

        # text
        text = beat.get("text")
        if not isinstance(text, str) or not text.strip():
            errors.append(f"{prefix}.text 必须是非空旁白字符串")
        else:
            beat["text"] = text.strip()

        # set
        set_name = beat.get("set")
        if not isinstance(set_name, str) or not set_name.strip():
            errors.append(f"{prefix}.set 必须是非空字符串")
            set_name = ""
        else:
            set_name = set_name.strip()
            beat["set"] = set_name
            if set_name not in sets_set and set_name.replace("_night", "") not in sets_set:
                errors.append(f"{prefix}.set '{set_name}' 不是合法场景")

        # place
        place = beat.get("place")
        if not isinstance(place, dict) or not place:
            errors.append(f"{prefix}.place 必须是非空对象（角色 -> [x, y, yaw]）")
            place = {}
        else:
            for role, coords in list(place.items()):
                if cast and role not in cast:
                    errors.append(f"{prefix}.place 中的角色 '{role}' 未在顶层 cast 中定义")
                if not isinstance(coords, list) or len(coords) not in (3, 4) or not all(_is_num(c) for c in coords):
                    errors.append(f"{prefix}.place.{role} 必须是 3 个（或 4 个）数字组成的 [x, y, yaw]")
                else:
                    place[role] = [round(float(c), 2) for c in coords]
            # Warn on close overlapping placements
            roles = list(place.keys())
            for a_idx in range(len(roles)):
                for b_idx in range(a_idx + 1, len(roles)):
                    ra, rb = roles[a_idx], roles[b_idx]
                    ca, cb = place[ra], place[rb]
                    if isinstance(ca, list) and len(ca) >= 2 and isinstance(cb, list) and len(cb) >= 2:
                        if all(_is_num(v) for v in (ca[0], ca[1], cb[0], cb[1])):
                            dist = ((ca[0] - cb[0]) ** 2 + (ca[1] - cb[1]) ** 2) ** 0.5
                            if dist < 2.2:
                                warnings.append(f"{prefix}: 角色 '{ra}' 与 '{rb}' 初始间距仅 {dist:.1f} studs，可能导致穿模")

        # do
        actions = beat.get("do")
        if actions is None:
            beat["do"] = []
            actions = beat["do"]
        elif not isinstance(actions, list):
            errors.append(f"{prefix}.do 必须是数组")
            actions = []

        for j, act in enumerate(actions):
            ap = f"{prefix}.do[{j}]"
            if not isinstance(act, dict):
                errors.append(f"{ap} 必须是对象")
                continue
            verb = act.get("do")
            if not isinstance(verb, str) or verb not in valid_verbs:
                errors.append(f"{ap}.do 使用了未知动词 '{verb}'")
                continue

            if verb == "sfx":
                if not act.get("name"):
                    warnings.append(f"{ap}: sfx 动作建议指定 name")
                continue

            who = act.get("who")
            if not isinstance(who, str) or who not in place:
                errors.append(f"{ap}.who '{who}' 必须在当前 beat 的 place 中定义")

            if verb in MOVE_VERBS_NEED_TO and not _is_xy(act.get("to")):
                errors.append(f"{ap} ({verb}) 需要 'to': [x, y] 两个数字")

            if verb == "face":
                fc = act.get("face")
                if not isinstance(fc, str) or fc not in valid_faces:
                    errors.append(f"{ap}.face '{fc}' 不是合法表情")
            elif "face" in act and act["face"] is not None:
                if not isinstance(act["face"], str) or act["face"] not in valid_faces:
                    errors.append(f"{ap}.face '{act['face']}' 不是合法表情")

            if verb == "hold":
                item = act.get("item", "phone")
                if item not in hand_props_set:
                    errors.append(f"{ap}.item '{item}' 不是合法可手持道具")
            elif verb in ("eat", "give") and act.get("item") is not None:
                if act["item"] not in hand_props_set:
                    errors.append(f"{ap}.item '{act['item']}' 不是合法可手持道具")

            if verb in VERBS_NEED_TARGET:
                tgt = act.get("target")
                if not isinstance(tgt, str) or tgt not in place:
                    errors.append(f"{ap}.target '{tgt}' 必须在当前 beat 的 place 中定义")

            if verb in INTERACT_VERBS_NEED_TO:
                tgt = act.get("to")
                if not isinstance(tgt, str) or tgt not in place:
                    errors.append(f"{ap}.to '{tgt}' 必须在当前 beat 的 place 中定义")

            if verb == "sit":
                on = str(act.get("on", "floor"))
                if on != "floor" and not on.startswith("swing"):
                    allowed_seats = seats_map.get(set_name, [])
                    if on not in allowed_seats:
                        errors.append(
                            f"{ap}.on '{on}' 在场景 '{set_name}' 中不存在（可用：floor"
                            + (f", {', '.join(allowed_seats)}" if allowed_seats else "")
                            + "）"
                        )

            if verb == "point" and "xy" in act and not _is_xy(act["xy"]):
                errors.append(f"{ap}.xy 必须是 [x, y] 两个数字")

        # props
        props = beat.get("props")
        if props is not None:
            if not isinstance(props, list):
                errors.append(f"{prefix}.props 必须是数组")
            else:
                for k, pr in enumerate(props):
                    pp = f"{prefix}.props[{k}]"
                    if not isinstance(pr, dict):
                        errors.append(f"{pp} 必须是对象")
                        continue
                    if "prop" in pr:
                        if pr["prop"] not in props_set:
                            errors.append(f"{pp}.prop '{pr['prop']}' 不是合法道具")
                    if "on" in pr:
                        allowed_surfs = surfaces_map.get(set_name, [])
                        if pr["on"] not in allowed_surfs:
                            errors.append(
                                f"{pp}.on '{pr['on']}' 在场景 '{set_name}' 中不存在（可用：{', '.join(allowed_surfs) or '无'}）"
                            )

        # shots
        shots = beat.get("shots")
        if shots is not None:
            if not isinstance(shots, list):
                errors.append(f"{prefix}.shots 必须是数组")
            else:
                for k, sh in enumerate(shots):
                    sp = f"{prefix}.shots[{k}]"
                    if not isinstance(sh, dict):
                        errors.append(f"{sp} 必须是对象")
                        continue
                    if "size" in sh and sh["size"] not in VALID_SHOT_SIZES:
                        errors.append(f"{sp}.size '{sh['size']}' 不合法（可选：{', '.join(sorted(VALID_SHOT_SIZES))}）")
                    if "height" in sh and sh["height"] not in VALID_SHOT_HEIGHTS:
                        errors.append(f"{sp}.height '{sh['height']}' 不合法（可选：{', '.join(sorted(VALID_SHOT_HEIGHTS))}）")

    # 3. Beat 0 Hook check
    b0 = beats[0] if isinstance(beats[0], dict) else {}
    b0_actions = b0.get("do") if isinstance(b0.get("do"), list) else []
    has_hook_verb = any(
        isinstance(a, dict)
        and a.get("do") in HOOK_MOTION_VERBS
        and _is_early_at(a.get("at", 0))
        for a in b0_actions
    )
    has_moving_prop = any(
        isinstance(p, dict) and isinstance(p.get("path"), list) and len(p["path"]) >= 2
        for p in (b0.get("props") if isinstance(b0.get("props"), list) else [])
    )
    has_followers = bool(b0.get("followers"))
    if not (has_hook_verb or has_moving_prop or has_followers):
        errors.append(
            "beats[0] 缺少开场 Hook 强动作：第 0 个 beat 必须在 at: 0 或 \"w0\" 触发至少一个大动作"
            "（如 run/walk/fall/drop/slide/sink/jump/ride 等）或移动道具 path"
        )

    return out, errors, warnings
