"""Generate a validated Chinese short-video plan.json via any OpenAI-compatible API.

Examples:
    python generate_story.py --topic "深夜便利店守则"
    python generate_story.py --topic "学校镜子里的第13级台阶" --style 校园奇闻 --duration 60 --name stairs_13
    python generate_story.py --script my_story.txt --name my_story
    python generate_story.py --topic "深夜便利店守则" --dry-run-prompt
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai import (  # noqa: E402
    LLMClient,
    build_repair_prompt,
    build_system_prompt,
    build_user_prompt,
    extract_json,
    load_engine_catalog,
    validate_and_normalize_plan,
)

STUB = '''import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import plan_story  # noqa: E402
FPS, SEGMENTS, frames_of, build = plan_story.load(os.path.dirname(os.path.abspath(__file__)))
'''


def _make_clip_name(topic, script_text=None):
    seed = (topic or script_text or "story").strip()
    ascii_part = re.sub(r"[^a-zA-Z0-9]+", "_", seed).strip("_").lower()
    if len(ascii_part) >= 3:
        return ascii_part[:32]
    digest = hashlib.md5(seed.encode("utf-8")).hexdigest()[:6]
    stamp = time.strftime("%Y%m%d_%H%M%S")
    return f"story_{stamp}_{digest}"


def _write_clip_outputs(clip_dir, plan):
    os.makedirs(os.path.join(clip_dir, "audio"), exist_ok=True)
    plan_path = os.path.join(clip_dir, "plan.json")
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)

    script_text = "\n".join(b["text"].strip() for b in plan["beats"] if b.get("text", "").strip())
    script_path = os.path.join(clip_dir, "script.txt")
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(script_text + "\n")

    story_path = os.path.join(clip_dir, "story.py")
    if not os.path.exists(story_path):
        with open(story_path, "w", encoding="utf-8") as f:
            f.write(STUB)

    return plan_path, script_path, story_path


def generate_story(
    topic=None,
    script_text=None,
    style="规则怪谈",
    duration=45.0,
    max_retries=3,
    client=None,
    repo_root=ROOT,
    output_root=None,
    clip_name=None,
    output_plan_path=None,
    write_files=True,
    verbose=True,
):
    """Run LLM generation with JSON extraction, schema validation, and auto-repair retries."""
    if not topic and not (script_text and script_text.strip()):
        raise ValueError("必须提供 --topic 或 --script/--text 中的至少一项")

    catalog = load_engine_catalog(repo_root)
    system_prompt = build_system_prompt(catalog, style=style)
    user_prompt = build_user_prompt(topic=topic or "", style=style, duration=duration, script_text=script_text)

    if client is None:
        client = LLMClient()

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    last_errors = []
    plan = None
    warnings = []

    attempts = max(1, int(max_retries))
    for attempt in range(1, attempts + 1):
        if verbose:
            print(f"[第 {attempt}/{attempts} 次] 正在调用模型 {client.model} ({client.base_url}) ...")
        raw = client.complete_json(messages)
        try:
            parsed = extract_json(raw)
        except ValueError as exc:
            last_errors = [f"JSON 解析错误：{exc}"]
            if verbose:
                print(f"  [!] 校验未通过：{last_errors[0]}")
            if attempt < attempts:
                messages.append({"role": "assistant", "content": raw})
                messages.append({"role": "user", "content": build_repair_prompt(raw, last_errors)})
            continue

        normalized, errors, warnings = validate_and_normalize_plan(parsed, catalog)
        if not errors:
            plan = normalized
            if verbose:
                print(f"  [OK] 通过 schema 校验（{len(plan['beats'])} 个分镜，{len(plan['cast'])} 名角色）")
            break

        last_errors = errors
        if verbose:
            print(f"  [!] 发现 {len(errors)} 处校验问题：")
            for err in errors[:6]:
                print(f"      - {err}")
            if len(errors) > 6:
                print(f"      ... 以及另外 {len(errors) - 6} 处问题")
        if attempt < attempts:
            messages.append({"role": "assistant", "content": json.dumps(parsed, ensure_ascii=False)})
            messages.append({"role": "user", "content": build_repair_prompt(json.dumps(parsed, ensure_ascii=False), errors)})

    if plan is None:
        raise RuntimeError(
            f"在 {attempts} 次尝试后仍未生成合法的 plan.json。最后错误：\n"
            + "\n".join(f"- {e}" for e in last_errors)
        )

    result = {
        "plan": plan,
        "warnings": warnings,
        "catalog_counts": {
            "avatars": len(catalog["avatars"]),
            "sets": len(catalog["sets"]),
            "props": len(catalog["props"]),
            "faces": len(catalog["faces"]),
        },
        "clip_dir": None,
        "plan_path": None,
        "script_path": None,
        "story_path": None,
    }

    if write_files:
        if output_plan_path:
            out_path = os.path.abspath(output_plan_path)
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(plan, f, ensure_ascii=False, indent=2)
            result["plan_path"] = out_path
        else:
            name = clip_name or _make_clip_name(topic, script_text)
            clip_dir = os.path.join(output_root or repo_root, "bounce", "clips", name)
            plan_path, script_path, story_path = _write_clip_outputs(clip_dir, plan)
            result["clip_dir"] = clip_dir
            result["clip_name"] = name
            result["plan_path"] = plan_path
            result["script_path"] = script_path
            result["story_path"] = story_path

    return result


def build_parser():
    ap = argparse.ArgumentParser(
        description="Town Story Engine CN：通过 OpenAI 兼容 API 生成符合渲染管线要求的中文故事 plan.json"
    )
    ap.add_argument("--topic", help="故事主题/创意，例如：'深夜便利店守则'")
    ap.add_argument("--script", help="已有中文脚本文本文件路径（UTF-8）")
    ap.add_argument("--text", help="直接传入已有中文脚本文本")
    ap.add_argument("--style", default="规则怪谈", help="题材风格（默认：规则怪谈，可选：都市传说/悬疑故事/校园奇闻等）")
    ap.add_argument("--duration", type=float, default=45.0, help="目标视频时长（秒，默认：45）")
    ap.add_argument("--name", help="输出到 bounce/clips/<name>/ 的项目名（默认自动生成安全英文目录名）")
    ap.add_argument("--out", help="直接将 plan.json 输出到指定文件路径")
    ap.add_argument("--provider", choices=["deepseek", "qwen", "glm", "custom"], help="覆盖默认大模型服务商预设")
    ap.add_argument("--base-url", help="覆盖 LLM_BASE_URL")
    ap.add_argument("--model", help="覆盖 LLM_MODEL")
    ap.add_argument("--api-key", help="覆盖 LLM_API_KEY")
    ap.add_argument("--max-retries", type=int, default=None, help="校验失败后的最大重试次数（默认读取 .env 或 3）")
    ap.add_argument("--dry-run-prompt", action="store_true", help="仅打印提示词统计与预览，不调用大模型 API")
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)

    script_text = args.text
    if args.script:
        with open(args.script, encoding="utf-8") as f:
            script_text = f.read()

    if not args.topic and not (script_text and script_text.strip()):
        ap.error("请至少提供 --topic、--script 或 --text 之一，例如：python generate_story.py --topic \"深夜便利店守则\"")

    catalog = load_engine_catalog(ROOT)
    if args.dry_run_prompt:
        sys_p = build_system_prompt(catalog, style=args.style)
        usr_p = build_user_prompt(topic=args.topic or "", style=args.style, duration=args.duration, script_text=script_text)
        print("=== Town Story Engine CN Prompt 预览（未调用 API）===")
        print(
            f"已加载引擎资产：角色 {len(catalog['avatars'])} 个 | 场景 {len(catalog['sets'])} 个 | "
            f"道具 {len(catalog['props'])} 个（手持 {len(catalog['hand_props'])} 个）| "
            f"表情 {len(catalog['faces'])} 个 | 动词 {len(catalog['verbs'])} 个"
        )
        print(f"System Prompt 长度：{len(sys_p)} 字符")
        print(f"User Prompt 长度：{len(usr_p)} 字符")
        print("\n--- User Prompt ---")
        print(usr_p)
        print("\n--- System Prompt（前 800 字符）---")
        print(sys_p[:800])
        return 0

    client = LLMClient(
        provider=args.provider,
        base_url=args.base_url,
        model=args.model,
        api_key=args.api_key,
    )
    if not client.api_key:
        print(
            "[错误] 未检测到 LLM_API_KEY。\n"
            "请先在项目根目录复制 .env.example 为 .env，并填入你的 API Key：\n"
            "  copy .env.example .env\n"
            "支持 DeepSeek、通义千问（DashScope）、智谱 GLM 或任意 OpenAI 兼容接口。\n"
            "提示：可使用 --dry-run-prompt 在无 API Key 时预览提示词。",
            file=sys.stderr,
        )
        return 1

    retries = args.max_retries if args.max_retries is not None else client.max_retries
    res = generate_story(
        topic=args.topic,
        script_text=script_text,
        style=args.style,
        duration=args.duration,
        max_retries=retries,
        client=client,
        repo_root=ROOT,
        clip_name=args.name,
        output_plan_path=args.out,
        write_files=True,
        verbose=True,
    )

    plan = res["plan"]
    sets_used = []
    for b in plan["beats"]:
        if b["set"] not in sets_used:
            sets_used.append(b["set"])

    print("\n=== 生成完成 ===")
    print(f"plan.json : {res['plan_path']}")
    if res.get("script_path"):
        print(f"script.txt: {res['script_path']}")
    print(f"分镜数量  : {len(plan['beats'])} 个")
    print(f"角色映射  : {', '.join(f'{k}->{v}' for k, v in plan['cast'].items())}")
    print(f"使用场景  : {', '.join(sets_used)}")
    if res["warnings"]:
        print(f"提示警告  : {len(res['warnings'])} 条")
        for w in res["warnings"][:10]:
            print(f"  - {w}")
    if res.get("clip_name"):
        print("\n下一步建议：")
        print(f"  python make_video.py voice {res['clip_name']} --target {int(round(args.duration))}")
        print(f"  python make_video.py check {res['clip_name']}")
        print(f"  python make_video.py preview {res['clip_name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
