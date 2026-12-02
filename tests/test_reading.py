"""📖 오늘의 토익 독해: 생성·하루 캐시·검증·화면 흐름 (FakeProvider, 실제 API 호출 없음)."""
import json
import re

import pytest

from services.ai import AIError, AIService, DailyReading, FakeProvider
from services.config import app_tz, utcnow
from services.store import LocalStore
from views.reading import pick_words


def reading_handler(prompt, schema, broken_word=None):
    words = json.loads(re.search(r"단어: (\[.*\])", prompt).group(1))
    items = []
    for i, w in enumerate(words):
        word = w["word"]
        en = f"All staff are required to {broken_word or word} the form by Friday, which costs $50."
        items.append({"target_word": word, "part": "Part 5", "en": en,
                      "chunks_en": f"All staff / are required to {word} the form / by Friday",
                      "chunks_ko": "모든 직원은 / 그 양식을 처리해야 한다 / 금요일까지",
                      "ko": "모든 직원은 금요일까지 양식을 처리해야 한다.", "tip": "be required to = ~해야 한다"})
    return json.dumps({"items": items})


WORDS = [{"id": f"w{i}", "no": i, "word": w, "meaning": f"뜻{i}"}
         for i, w in enumerate(["submit", "be responsible for", "approve", "postpone", "attend", "renew"])]


def make(tmp_path, handler):
    fake = FakeProvider(handler=handler)
    ai = AIService(fake, LocalStore(str(tmp_path / "r.db")), model_main="main", model_lite="lite", daily_budget=10)
    return ai, fake


def test_generates_five_and_caches_for_the_day(tmp_path):
    ai, fake = make(tmp_path, reading_handler)
    chosen = pick_words(WORDS, "2026-12-02")
    assert len(chosen) == 5 and chosen == pick_words(WORDS, "2026-12-02")   # 같은 날 = 같은 단어
    assert ai.daily_reading(chosen, "2026-12-02", cached_only=True) is None  # 화면 로드만으로는 호출 안 함
    res = ai.daily_reading(chosen, "2026-12-02")
    assert isinstance(res, DailyReading) and len(res.items) == 5
    assert ai.daily_reading(chosen, "2026-12-02", cached_only=True) == res and len(fake.calls) == 1
    assert fake.calls[0]["model"] == "main" and "TOEIC" in fake.calls[0]["prompt"]
    ai.daily_reading(chosen, "2026-12-02", fresh=True)                       # 다시 만들기 → 새 호출
    assert len(fake.calls) == 2


def test_sentence_missing_target_word_is_rejected(tmp_path):
    ai, _ = make(tmp_path, lambda p, s: reading_handler(p, s, broken_word="process"))
    with pytest.raises(AIError) as e:
        ai.daily_reading(WORDS[:5], "2026-12-02")
    assert e.value.kind == "invalid"


def test_wrong_number_of_items_is_rejected(tmp_path):
    ai, _ = make(tmp_path, lambda p, s: json.dumps({"items": json.loads(reading_handler(p, s))["items"][:4]}))
    with pytest.raises(AIError) as e:
        ai.daily_reading(WORDS[:5], "2026-12-02")
    assert e.value.kind == "invalid"


def test_reading_screen_flow(app_test, monkeypatch):
    from services import config
    from views import ai_ui
    fake = FakeProvider(handler=reading_handler)
    monkeypatch.setattr(ai_ui, "PROVIDER_OVERRIDE", fake)
    # AppTest는 위젯 재실행 때 실제 secrets.toml을 읽을 수 있어(모델 이름이 바뀌면 캐시 키도 바뀜) AI 설정을 고정한다
    pinned = {"AI_PROVIDER": "gemini", "GEMINI_MODEL_MAIN": "main", "GEMINI_MODEL_LITE": "lite"}
    real = config.get_setting
    fixed = lambda name, default=None: pinned.get(name) or real(name, default)  # noqa: E731
    monkeypatch.setattr(config, "get_setting", fixed)
    monkeypatch.setattr(ai_ui, "get_setting", fixed)
    at = app_test()
    assert not fake.calls                                    # 탭을 여는 것만으로 API 호출 없음
    at.button(key="reading_make").click().run()
    assert not at.exception and len(fake.calls) == 1
    day = utcnow().astimezone(app_tz()).date().isoformat()
    at.toggle(key=f"reading_show_{day}_1").set_value(True).run()
    assert not at.exception
    table = next(t.value for t in at.table if "끊어 읽기" in list(t.value.columns))
    assert list(table.columns) == ["끊어 읽기", "직독직해"] and len(table) == 3
    assert any("해석 포인트" in m.value for m in at.markdown)
    assert any("\\$50" in m.value for m in at.markdown)       # 가격 '$'가 수식으로 해석되지 않게 이스케이프
    at = app_test()                                          # 새 세션: 캐시에서 바로 표시, 재호출 없음
    assert len(fake.calls) == 1 and any(b.key == "reading_fresh" for b in at.button)
