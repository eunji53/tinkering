from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert

from app.models import DailyTrend, Keyword, TrendScore, utcnow

SEED = ["제습기", "냉감패드", "휴대용 선풍기", "휴대용 제빙기", "미니건조기", "초경량 우산"]


def seed(session):
    for word in SEED:
        session.execute(insert(Keyword).values(keyword=word).on_conflict_do_nothing(
            index_elements=["keyword"]))
    session.commit()


def edit(session, word, category=None, category_id=None, enabled=None, clear_category=False):
    word = word.strip()
    if not word:
        raise ValueError("키워드를 입력하세요.")
    if category_id is not None and (not category_id.isascii() or not category_id.isdigit()):
        raise ValueError("category_id는 공식 쇼핑 분야 코드의 숫자 문자열이어야 합니다.")
    obj = session.scalar(select(Keyword).where(Keyword.keyword == word))
    if obj is None:
        if enabled is False:
            raise ValueError("등록되지 않은 키워드입니다.")
        obj = Keyword(keyword=word)
        session.add(obj)
        session.flush()
    changed_category = clear_category or (category_id is not None and category_id != obj.category_id)
    if changed_category:
        # A category change must not keep shopping values from the previous category.
        session.execute(delete(TrendScore).where(TrendScore.keyword_id == obj.id))
        session.execute(delete(DailyTrend).where(DailyTrend.keyword_id == obj.id))
    if category is not None:
        obj.category = category
    if category_id is not None:
        obj.category_id = category_id
    if clear_category:
        obj.category = obj.category_id = None
    if enabled is not None:
        obj.enabled = enabled
    obj.updated_at = utcnow()
    session.commit()


def enabled_keywords(session):
    return list(session.scalars(select(Keyword).where(Keyword.enabled.is_(True)).order_by(Keyword.id)))
