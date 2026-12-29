"""Unified Chinese/bilingual text utilities: tokenization, timing alignment, and short-clause captions.

Pure Python (uses `jieba` when installed, with a graceful rule-based fallback).
Shared by:
  - bounce/tools/vo_prep.py       (voice timing alignment)
  - bounce/tools/plan_story.py    (wN action index matching)
  - bounce/tools/story_render.py  (2-6 char dynamic short-clause captions)
  - bounce/tools/post.py          (CJK visual width & wrapping)
"""
import difflib
import re

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]")
CJK_RUN_RE = re.compile(r"([\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]+)")
PUNCT_CHARS = "，。！？；：“”‘’、《》【】（）……—·\"'“”‘’.,!?;:¿¡()[]{}"
CLAUSE_BREAK_RE = re.compile(r"[，。！？；：、,.!?;:\n]")
SOFT_PAUSE_RE = re.compile(r"[，、；：,:;]")
HARD_PAUSE_RE = re.compile(r"[。！？.!?]")
STRONG_PUNCT_SET = set("！？!?")
OPEN_PUNCT_SET = set("“‘《【（([{\"")
LEADING_NO_BREAK = set("，。！？；：、,.!?;:）)】》”’'\"")
KEEP_NORM_RE = re.compile(r"[^\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaffa-z0-9']")


def has_cjk(text):
    """Return True if text contains any CJK Unified Ideograph."""
    return bool(text and CJK_RE.search(text))


def strip_punct(text, keep_strong=False):
    """Strip Chinese and ASCII punctuation; optionally preserve trailing ! / ? / ！ / ？."""
    s = (text or "").strip()
    if not s:
        return ""
    trailing = ""
    if keep_strong:
        i = len(s)
        while i > 0 and s[i - 1] in STRONG_PUNCT_SET:
            i -= 1
        trailing = s[i:]
        if len(trailing) > 1:
            trailing = trailing[-1]
        s = s[:i]
    # Remove punctuation inside/around text
    s = "".join(ch for ch in s if ch not in PUNCT_CHARS)
    s = re.sub(r"\s+", " ", s).strip()
    return (s + trailing) if s else ""


def norm_token(tok):
    """Normalize a word/token while preserving CJK characters, ASCII letters, digits, and apostrophes."""
    return KEEP_NORM_RE.sub("", (tok or "").lower().replace("’", "'"))


def visual_width(text):
    """Estimate width in Chinese full-width character units (CJK/full-width = 1.0, ASCII = 0.55)."""
    w = 0.0
    for ch in (text or ""):
        if ch.isspace():
            w += 0.25
        elif ch in PUNCT_CHARS:
            w += 0.35 if ord(ch) < 128 else 0.5
        elif ord(ch) > 127:
            w += 1.0
        else:
            w += 0.55
    return w


def char_weight(tok):
    """Estimate relative speaking duration weight for a Chinese or mixed token."""
    s = tok or ""
    cjk_n = len(CJK_RE.findall(s))
    ascii_n = len(re.findall(r"[a-zA-Z0-9]", s))
    w = cjk_n * 1.0 + ascii_n * 0.45
    if HARD_PAUSE_RE.search(s):
        w += 0.45
    elif SOFT_PAUSE_RE.search(s):
        w += 0.25
    return max(0.35, w)


def _segment_cjk_run(run):
    try:
        import jieba  # noqa: PLC0415
        parts = [p for p in jieba.lcut(run, HMM=True) if p.strip()]
        if parts:
            return parts
    except ImportError:
        pass
    # Fallback: group into 2-char chunks (no bare 1-char tail when avoidable)
    out = []
    i = 0
    n = len(run)
    while i < n:
        if n - i == 3:
            out.append(run[i:i + 3])
            break
        out.append(run[i:i + 2])
        i += 2
    return out


def _is_pure_punct(s):
    return bool(s) and all(ch in PUNCT_CHARS or ch.isspace() for ch in s)


def tokenize(text):
    """Tokenize English by whitespace, or Chinese/mixed text with jieba + punctuation attachment.

    Attached punctuation stays on its neighboring token so no bare punctuation takes a `wN` slot.
    """
    raw = (text or "").strip()
    if not raw:
        return []
    if not has_cjk(raw):
        return [w for w in raw.split() if w.strip()]

    # Break into runs of CJK, ASCII words/numbers, and punctuation/whitespace
    pieces = []
    pattern = re.compile(
        r"[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]+"
        r"|[a-zA-Z0-9]+(?:['\-][a-zA-Z0-9]+)*"
        r"|\s+"
        r"|."
    )
    for m in pattern.finditer(raw):
        seg = m.group(0)
        if seg.isspace():
            continue
        if CJK_RE.fullmatch(seg[0]):
            pieces.extend(_segment_cjk_run(seg))
        else:
            pieces.append(seg)

    tokens = []
    pending_prefix = ""
    for p in pieces:
        if _is_pure_punct(p):
            if p in OPEN_PUNCT_SET or not tokens:
                pending_prefix += p
            else:
                tokens[-1] += p
        else:
            tokens.append(pending_prefix + p)
            pending_prefix = ""
    if pending_prefix and tokens:
        tokens[-1] += pending_prefix
    elif pending_prefix:
        tokens.append(pending_prefix)
    return tokens


def _fill_missing(times, tokens, duration):
    n = len(tokens)
    out = [list(t) if t is not None else None for t in times]
    i = 0
    while i < n:
        if out[i] is not None:
            i += 1
            continue
        j = i
        while j < n and out[j] is None:
            j += 1
        s = out[i - 1][1] if i > 0 else 0.0
        e = out[j][0] if j < n else duration
        if e <= s:
            e = min(duration, s + 0.06 * (j - i))
        weights = [char_weight(tokens[k]) for k in range(i, j)]
        total_w = sum(weights) or 1.0
        cur = s
        for k, w in zip(range(i, j), weights):
            d = (e - s) * (w / total_w)
            out[k] = [cur, cur + d]
            cur += d
        i = j
    return out


def _normalize_times(times, duration):
    dur = max(0.08, float(duration))
    n = len(times)
    out = []
    for i, (s, e) in enumerate(times):
        s = max(0.0, min(dur - 0.04, float(s)))
        e = max(s + 0.04, min(dur, float(e)))
        if i > 0 and s < out[i - 1][0] + 0.034:
            s = min(dur - 0.04, out[i - 1][0] + 0.034)
            e = max(s + 0.04, min(dur, e))
        out.append([round(s, 3), round(e, 3)])
    return out


def _align_from_marks(tokens, marks, duration):
    """Align tokens against [[start, end, text], ...] marks via character-level SequenceMatcher."""
    tok_chars = []
    tok_idx_of_char = []
    for ti, tok in enumerate(tokens):
        nt = norm_token(tok)
        for ch in nt:
            tok_chars.append(ch)
            tok_idx_of_char.append(ti)

    mark_chars = []
    mark_char_spans = []
    for m in marks:
        if len(m) < 3:
            continue
        ms, me, mtxt = float(m[0]), float(m[1]), norm_token(str(m[2]))
        if not mtxt or me < ms:
            continue
        m_len = len(mtxt)
        span = max(0.02, me - ms)
        for ci, ch in enumerate(mtxt):
            cs = ms + span * (ci / m_len)
            ce = ms + span * ((ci + 1) / m_len)
            mark_chars.append(ch)
            mark_char_spans.append((cs, ce))

    if not tok_chars or not mark_chars:
        return None

    sm = difflib.SequenceMatcher(None, tok_chars, mark_chars, autojunk=False)
    matched_ratio = sum(block.size for block in sm.get_matching_blocks()) / max(1, len(tok_chars))
    if matched_ratio < 0.35:
        return None

    T = [None] * len(tokens)
    for i, j, size in sm.get_matching_blocks():
        for k in range(size):
            ti = tok_idx_of_char[i + k]
            cs, ce = mark_char_spans[j + k]
            if T[ti] is None:
                T[ti] = [cs, ce]
            else:
                T[ti][0] = min(T[ti][0], cs)
                T[ti][1] = max(T[ti][1], ce)
    return _normalize_times(_fill_missing(T, tokens, duration), duration)


def _align_from_intervals(tokens, intervals, duration):
    if not intervals:
        return _normalize_times(_fill_missing([None] * len(tokens), tokens, duration), duration)

    # Split tokens into clauses to distribute across speech intervals if counts align reasonably
    clauses = []
    cur = []
    for i, tok in enumerate(tokens):
        cur.append(i)
        if CLAUSE_BREAK_RE.search(tok) or i == len(tokens) - 1:
            clauses.append(cur)
            cur = []

    if len(clauses) == len(intervals):
        T = [None] * len(tokens)
        for idxs, (is_, ie) in zip(clauses, intervals):
            ws = [char_weight(tokens[k]) for k in idxs]
            tot = sum(ws) or 1.0
            t = float(is_)
            for k, w in zip(idxs, ws):
                d = max(0.04, (float(ie) - float(is_)) * (w / tot))
                T[k] = [t, t + d]
                t += d
        return _normalize_times(T, duration)

    # Otherwise map proportionally across total active speech duration
    total_speech = sum(max(0.01, e - s) for s, e in intervals)
    weights = [char_weight(t) for t in tokens]
    total_w = sum(weights) or 1.0

    def map_pos(frac):
        target = frac * total_speech
        acc = 0.0
        for s, e in intervals:
            seg = max(0.01, e - s)
            if acc + seg >= target:
                return s + (target - acc)
            acc += seg
        return intervals[-1][1]

    T = []
    acc_w = 0.0
    for w in weights:
        s = map_pos(acc_w / total_w)
        acc_w += w
        e = map_pos(acc_w / total_w)
        T.append([s, e])
    return _normalize_times(T, duration)


def align_tokens_with_marks(tokens, duration, word_marks=None, sentence_marks=None, speech_intervals=None):
    """Align tokenized script to audio duration using 3-tier priority fallback:

    1. edge-tts WordBoundary marks (most accurate)
    2. edge-tts SentenceBoundary marks (sentence-exact + char-weighted inside)
    3. Speech energy intervals / pure char-weight fallback
    """
    if not tokens:
        return []
    if word_marks:
        res = _align_from_marks(tokens, word_marks, duration)
        if res is not None:
            return res
    if sentence_marks:
        res = _align_from_marks(tokens, sentence_marks, duration)
        if res is not None:
            return res
    return _align_from_intervals(tokens, speech_intervals, duration)


def _split_long_token(tok, t0, t1, max_chars):
    """Hard-split an overly long single token proportionally by time."""
    clean = tok
    step = max(2, int(max_chars))
    parts = [clean[i:i + step] for i in range(0, len(clean), step)]
    if len(parts) == 1:
        return [(clean, t0, t1)]
    total = sum(max(1.0, visual_width(p)) for p in parts)
    out = []
    cur = t0
    for p in parts:
        w = max(1.0, visual_width(p))
        nxt = cur + (t1 - t0) * (w / total)
        out.append((p, cur, nxt))
        cur = nxt
    return out


def _group_clause_items(items, max_chars, min_chars):
    """Group (text, t0, t1) token items inside one clause into 2..max_chars chunks."""
    if not items:
        return []
    # Expand any single item exceeding max_chars
    expanded = []
    for txt, t0, t1 in items:
        if visual_width(txt) > max_chars and has_cjk(txt):
            expanded.extend(_split_long_token(txt, t0, t1, max_chars))
        else:
            expanded.append((txt, t0, t1))

    chunks = []
    cur = []
    cur_w = 0.0
    for txt, t0, t1 in expanded:
        tw = visual_width(txt)
        if cur and cur_w + tw > max_chars + 0.05:
            chunks.append(cur)
            cur = [(txt, t0, t1)]
            cur_w = tw
        else:
            cur.append((txt, t0, t1))
            cur_w += tw
    if cur:
        chunks.append(cur)

    # Rebalance trailing tiny chunk (e.g. 6+1 -> 4+3)
    if len(chunks) >= 2:
        last_w = sum(visual_width(x[0]) for x in chunks[-1])
        if last_w < min_chars and len(chunks[-2]) >= 2:
            moved = chunks[-2].pop()
            chunks[-1].insert(0, moved)

    out = []
    for ch in chunks:
        joined = "".join(x[0] for x in ch) if any(has_cjk(x[0]) for x in ch) else " ".join(x[0] for x in ch)
        out.append([ch[0][1], ch[-1][2], joined])
    return out


def build_captions(tokens, times, duration, mode="clause", max_chars=6, min_chars=2, keep_strong_punct=False):
    """Build dynamic short-clause captions [[t0, t1, text], ...] from aligned tokens.

    - For pure English with mode='word', preserves legacy 1-word-at-a-time lowercase style.
    - For Chinese (or mode='clause'), splits at punctuation and groups jieba tokens into
      punchy 2~max_chars (default 6) short phrases with merged timestamps.
    """
    if not tokens or not times:
        return []
    n = min(len(tokens), len(times))
    tokens = tokens[:n]
    times = times[:n]

    is_cjk = has_cjk("".join(tokens))
    if not is_cjk and mode == "word":
        caps = []
        for k, tok in enumerate(tokens):
            t0 = float(times[k][0])
            t1 = float(times[k + 1][0]) if k + 1 < n else float(duration)
            txt = strip_punct(tok, keep_strong=keep_strong_punct).lower()
            if txt:
                caps.append([round(t0, 3), round(t1, 3), txt])
        return caps

    # Split into natural sub-clauses at punctuation boundaries
    clauses = []
    cur = []
    for k in range(n):
        raw_tok = tokens[k]
        t0, t1 = float(times[k][0]), float(times[k][1])
        clean = strip_punct(raw_tok, keep_strong=keep_strong_punct)
        if clean:
            cur.append((clean, t0, t1))
        if CLAUSE_BREAK_RE.search(raw_tok) and cur:
            clauses.append(cur)
            cur = []
    if cur:
        clauses.append(cur)

    # Group tokens inside each sub-clause
    raw_caps = []
    for cl in clauses:
        raw_caps.extend(_group_clause_items(cl, max_chars=max_chars, min_chars=min_chars))

    # Stretch each caption cleanly to the next caption's start (no blank flicker frames)
    caps = []
    for i, (t0, t1, txt) in enumerate(raw_caps):
        end = raw_caps[i + 1][0] if i + 1 < len(raw_caps) else float(duration)
        if end <= t0:
            end = max(t1, t0 + 0.08)
        caps.append([round(t0, 3), round(end, 3), txt])
    return caps
