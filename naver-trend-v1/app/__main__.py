import argparse
import logging
import sys
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.clients.naver_datalab import NaverClient, NaverError
from app.config import credentials, yesterday
from app.db import connect
from app.models import Keyword
from app.services.collector import collect
from app.services.keywords import edit, seed
from app.services.reporter import report
from app.services.sample import SampleClient
from app.services.trend_calculator import calculate


def parser():
    root = argparse.ArgumentParser(description="NAVER DataLab 키워드 트렌드 V1")
    commands = root.add_subparsers(dest="command", required=True)
    for command in ("init-db", "seed", "keyword-list", "keyword-add", "keyword-disable",
                    "keyword-enable", "collect", "calculate", "report", "daily", "sample"):
        sub = commands.add_parser(command)
        sub.add_argument("--sample", action="store_true", help="인공 데이터 전용 DB 사용")
        if command in {"collect", "daily", "sample"}:
            sub.add_argument("--end-date", type=date.fromisoformat, default=None)
            sub.add_argument("--force", action="store_true", help="같은 기간도 다시 조회")
        if command in {"report", "daily", "sample"}:
            sub.add_argument("--top", type=int, default=10)
        if command in {"keyword-add", "keyword-disable", "keyword-enable"}:
            sub.add_argument("keyword")
        if command == "keyword-add":
            sub.add_argument("--category")
            sub.add_argument("--category-id")
            sub.add_argument("--clear-category", action="store_true")
    return root


def main(argv=None):
    # Windows pipes may default to cp949; keep Korean reports/logs valid UTF-8.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    demo = args.sample or args.command == "sample"
    try:
        if getattr(args, "top", 1) < 1:
            raise ValueError("--top은 1 이상이어야 합니다.")
        if getattr(args, "end_date", None) is not None:
            if not date(2017, 10, 29) <= args.end_date <= yesterday():
                raise ValueError("--end-date는 2017-10-29부터 한국시간 어제까지입니다 (90일 창).")
        with connect(demo) as session:
            command = args.command
            if command == "init-db":
                logging.info("DB 준비 완료: %s", session.bind.url.database)
            elif command == "seed":
                seed(session)
                logging.info("샘플 키워드 등록 완료 (실제 trend 데이터 없음)")
            elif command == "keyword-list":
                for k in session.scalars(select(Keyword).order_by(Keyword.id)):
                    print(f"{k.id}: {k.keyword} | enabled={k.enabled} | {k.category or '미설정'} / {k.category_id or 'N/A'}")
            elif command == "keyword-add":
                edit(session, args.keyword, args.category, args.category_id, clear_category=args.clear_category)
            elif command in {"keyword-enable", "keyword-disable"}:
                edit(session, args.keyword, enabled=command == "keyword-enable")
            elif command in {"collect", "daily", "sample"}:
                if demo:
                    if command == "sample":
                        seed(session)
                    collect(session, SampleClient(), args.end_date, args.force, "sample")
                else:
                    client = NaverClient(*credentials())
                    try:
                        collect(session, client, args.end_date, args.force, client.provider)
                    finally:
                        client.close()
                if command in {"daily", "sample"}:
                    calculate(session)
                    print(report(session, args.top))
            elif command == "calculate":
                calculate(session)
            elif command == "report":
                print(report(session, args.top))
        return 0
    except (ValueError, NaverError) as exc:
        logging.error("%s", exc)
        return 1
    except SQLAlchemyError:
        logging.error("DB 처리 실패: 파일 권한/잠금 상태를 확인하세요. 동시에 수집하지 마세요.")
        return 1
    except OSError:
        logging.error("로컬 파일 접근 실패: 프로젝트 data 폴더와 권한을 확인하세요.")
        return 1
    except KeyboardInterrupt:
        logging.warning("사용자 요청으로 중단했습니다.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
