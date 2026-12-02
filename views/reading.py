"""📖 오늘의 토익 독해 — 하루 5문장(AI 생성·하루 캐시) + 끊어 읽기·직독직해·해석 팁."""
import html
import random

import streamlit as st

from components.browser import tts_button
from services.ai import READING_COUNT, AIError

GUIDE = """
**① 동사부터 찾기** — 토익 문장은 주어가 길어요(관계사절·분사구가 붙음). 시제가 있는 **본동사**를 먼저 찾으면
그 앞까지가 주어, 뒤가 목적어·보어입니다.

**② 의미 덩어리로 끊기 (/)** — 아래 자리 **앞에서** 끊습니다.
전치사(in, for, by, prior to) · 접속사(that, because, although, unless) · 관계사(who, which, that)
· to부정사(to + 동사원형) · 분사(-ing / p.p.)로 시작하는 꾸밈말 · 쉼표

**③ 앞에서부터 순서대로 (직독직해)** — 뒤에서 거꾸로 옮기지 말고 덩어리 순서대로 뜻을 붙입니다.
`The manager / who approved the budget / will attend / the meeting.`
→ 그 매니저는 / 예산을 승인한 / 참석할 것이다 / 회의에

**④ 토익 단골 구문 해석법**
- `be + p.p.` 수동태 → "~되다/받다" (be required to → ~해야 한다)
- `have/has been + p.p.` → "~되어 왔다 / 이미 ~되었다"
- `so that ~ can` → "~할 수 있도록" · `in order to` → "~하기 위해"
- `no later than / prior to` → "늦어도 ~까지 / ~ 전에"
- `provided that / unless` → "~라면 / ~하지 않으면"
- 명사 + `-ing / p.p.` → 앞 명사를 꾸밈 ("~하는 / ~된 ○○")

**⑤ 하루 루틴 (5문장 · 약 10분)**
1. 소리 내어 한 번 읽기 (🔊 버튼으로 발음 확인)
2. 1분 동안 직접 `/` 끊고 해석해 보기
3. '해석 보기'로 끊어 읽기 → 직독직해 → 자연스러운 해석 순서로 비교
4. 틀린 덩어리와 '해석 포인트'만 다시 읽고, 마지막에 문장을 한 번 더 소리 내어 읽기
"""


def pick_words(words: list[dict], day: str) -> list[dict]:
    """날짜로 고정된 무작위 단어 5개 — 하루 동안 같은 문장 세트(=같은 캐시)를 보게 한다."""
    unique = list({w["word"].strip().lower(): w for w in words if w.get("word")}.values())
    return random.Random(f"reading:{day}").sample(unique, min(READING_COUNT, len(unique)))


def _safe(text: str) -> str:
    """AI 텍스트를 HTML·마크다운으로 해석하지 않게(가격 '$' 가 수식으로 바뀌는 것도 방지)."""
    return html.escape(text or "").replace("$", "\\$").replace("\n", "<br>")


def render(*, ai, words: list[dict], day: str):
    with st.expander("📖 오늘의 토익 독해 — 영어 문장 5개 읽고 해석하기", expanded=False):
        chosen = pick_words(words, day)
        if len(chosen) < READING_COUNT:
            st.caption(f"단어장에 단어가 {READING_COUNT}개 이상 있어야 만들 수 있어요.")
            return
        with st.popover("💡 토익 문장 해석하는 방법"):
            st.markdown(GUIDE)

        data = None
        try:
            data = ai.daily_reading(chosen, day, cached_only=True)
        except AIError:
            pass  # AI 꺼짐 등 — 아래 안내로 대체

        if data is None:
            if not ai.enabled:
                st.caption("🤖 AI가 꺼져 있어 오늘의 문장을 만들 수 없어요. (관리자 설정에서 AI 키 확인)")
                return
            st.caption("오늘의 단어 5개로 토익 Part 5·6·7 스타일 문장을 만들어요. 하루 1번만 생성되고 저장됩니다.")
            st.caption("오늘의 단어: " + ", ".join(w["word"] for w in chosen))
            if st.button("✨ 오늘의 5문장 만들기 (AI)", key="reading_make", type="primary"):
                with st.spinner("AI가 토익 문장 5개를 만들고 있어요..."):
                    try:
                        ai.daily_reading(chosen, day)
                    except AIError as exc:
                        st.warning(exc.user_message)
                        return
                st.rerun()
            return

        st.caption("먼저 🔊 소리 내어 읽고, `/`로 끊어 직접 해석해 본 뒤 **해석 보기**를 켜세요.")
        meanings = {w["word"].strip().lower(): w["meaning"] for w in chosen}
        for i, it in enumerate(data.items, 1):
            st.markdown(f"<div style='font-size:1.12rem;line-height:1.6;margin-top:.6rem'>"
                        f"<b>{i}.</b> <span style='color:#888;font-size:.85rem'>[{_safe(it.part)}]</span> "
                        f"{_safe(it.en)}</div>", unsafe_allow_html=True)
            c1, c2 = st.columns([1, 4])
            with c1:
                tts_button(it.en, key=f"reading_tts_{i}")
            show = c2.toggle("해석 보기", key=f"reading_show_{day}_{i}")
            if show:
                parts_en = [p.strip() for p in it.chunks_en.split("/") if p.strip()]
                parts_ko = [p.strip() for p in it.chunks_ko.split("/") if p.strip()]
                if parts_en and len(parts_en) == len(parts_ko):
                    st.table([{"끊어 읽기": e, "직독직해": k} for e, k in zip(parts_en, parts_ko)])
                else:
                    st.markdown(f"**끊어 읽기** {_safe(it.chunks_en)}<br>**직독직해** {_safe(it.chunks_ko)}",
                                unsafe_allow_html=True)
                st.markdown(f"**해석** {_safe(it.ko)}", unsafe_allow_html=True)
                st.markdown(f"💡 **해석 포인트** {_safe(it.tip)}", unsafe_allow_html=True)
                word = it.target_word
                st.caption(f"핵심 단어: {word} — {meanings.get(word.strip().lower(), '')}")
            st.divider()

        st.caption(f"AI 생성({ai.model_main}) — 참고용입니다. 어색한 문장이 있으면 다시 만들 수 있어요.")
        if st.button("🔄 같은 단어로 문장 다시 만들기", key="reading_fresh"):
            with st.spinner("다시 만드는 중..."):
                try:
                    ai.daily_reading(chosen, day, fresh=True)
                except AIError as exc:
                    st.warning(exc.user_message)
                    return
            for i in range(1, READING_COUNT + 1):
                st.session_state.pop(f"reading_show_{day}_{i}", None)
            st.rerun()
