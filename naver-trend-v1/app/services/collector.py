"""Atomic refresh: retain provenance so values from different windows never mix."""
import hashlib
import json
import logging
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import delete, select

from app.clients.naver_datalab import batches
from app.config import WINDOW_DAYS, yesterday
from app.db import upsert
from app.models import CollectionRun, DailyTrend, TrendScore, utcnow
from app.services.keywords import enabled_keywords

log = logging.getLogger(__name__)


def latest_run(session):
    return session.scalar(select(CollectionRun).order_by(CollectionRun.id.desc()).limit(1))


def collect(session, client, end=None, force=False, source="hub"):
    end = end or yesterday()
    start = end - timedelta(days=WINDOW_DAYS - 1)
    words = enabled_keywords(session)
    if not words:
        raise ValueError("활성 키워드가 없습니다. 먼저 seed 또는 keyword-add를 실행하세요.")
    signature = json.dumps([source, str(start), str(end),
                            [(k.id, k.keyword, k.category_id, k.updated_at.isoformat()) for k in words]],
                           ensure_ascii=False)
    fingerprint = hashlib.sha256(signature.encode()).hexdigest()
    previous = latest_run(session)
    if previous and previous.fingerprint == fingerprint and not force:
        log.info("같은 기간/키워드의 최신 수집이 존재합니다. 재조회는 --force를 사용하세요.")
        return previous

    searches, shops = {}, {}
    for index, batch in enumerate(batches(words), 1):
        log.info("collecting search batch %s", index)
        searches.update(client.fetch("search", [k.keyword for k in batch], start, end))
    groups = defaultdict(list)
    for k in words:
        if k.category_id:
            groups[k.category_id].append(k)
        elif source != "sample":
            log.warning("%s: category_id 미설정; 쇼핑 값은 N/A", k.keyword)
    if source == "sample":
        # The demo generates artificial shopping ratios without pretending to use a real category.
        shops = client.sample_shopping([k.keyword for k in words], start, end)
    else:
        for category, items in groups.items():
            for batch in batches(items):
                log.info("collecting shopping category %s (%s keywords)", category, len(batch))
                shops.update(client.fetch("shopping", [k.keyword for k in batch], start, end, category))

    # All API calls/validation finish before any data mutation. One commit for all sources.
    run = CollectionRun(fingerprint=fingerprint, source=source, window_start=start,
                        window_end=end, call_count=client.call_count)
    try:
        session.add(run)
        session.flush()
        now = utcnow()
        count = 0
        for keyword in words:
            session.execute(delete(TrendScore).where(TrendScore.keyword_id == keyword.id))
            for offset in range(WINDOW_DAYS):
                day = start + timedelta(days=offset)
                # Missing observations explicitly overwrite previous observations with NULL.
                upsert(session, DailyTrend, dict(date=day, keyword_id=keyword.id,
                       search_ratio=searches.get(keyword.keyword, {}).get(day),
                       shopping_ratio=shops.get(keyword.keyword, {}).get(day),
                       collected_at=now, run_id=run.id), ["date", "keyword_id"])
                count += 1
        session.commit()
    except Exception:
        session.rollback()
        raise
    log.info("upserted %s trend rows; API calls=%s", count, client.call_count)
    return run
