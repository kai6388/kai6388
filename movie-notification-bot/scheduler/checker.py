import asyncio
import hashlib
import logging
from collections import defaultdict
from datetime import datetime, timedelta

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application

from config import TELEGRAM_CHANNEL_ID
from crawlers.base import MovieSchedule
from crawlers.cgv import CGVCrawler
from crawlers.lottecinema import LotteCinemaCrawler
from crawlers.megabox import MegaboxCrawler
from db.models import (
    get_active_watches,
    get_theaters,
    is_notified,
    mark_notified,
    upsert_theaters,
    get_theaters_cache_age,
)

logger = logging.getLogger(__name__)

CRAWLERS = {
    "cgv": CGVCrawler(),
    "lotte": LotteCinemaCrawler(),
    "megabox": MegaboxCrawler(),
}

CACHE_TTL_SECONDS = 86400  # 1일


async def refresh_theaters_cache():
    """극장 목록 캐시 갱신 (1일 간격)."""
    for chain_name, crawler in CRAWLERS.items():
        age = await get_theaters_cache_age(chain_name)
        if age is not None and age < CACHE_TTL_SECONDS:
            continue

        logger.info("극장 목록 캐시 갱신: %s", chain_name)
        try:
            theaters = await crawler.fetch_theaters()
            if theaters:
                await upsert_theaters([
                    {
                        "cinema_chain": t.cinema_chain,
                        "theater_code": t.theater_code,
                        "theater_name": t.theater_name,
                        "region": t.region,
                    }
                    for t in theaters
                ])
                logger.info("%s 극장 %d개 캐싱 완료", chain_name, len(theaters))
        except Exception:
            logger.exception("극장 목록 캐시 갱신 실패: %s", chain_name)


def make_schedule_hash(watch_id: int, schedule: MovieSchedule) -> str:
    """중복 알림 방지를 위한 해시 생성."""
    raw = (
        f"{watch_id}:{schedule.cinema_chain}:{schedule.theater_code}:"
        f"{schedule.movie_title}:{schedule.screen_name}:"
        f"{schedule.show_date}:{schedule.show_time}"
    )
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def matches_watch(watch: dict, schedule: MovieSchedule) -> bool:
    """watch 조건과 상영 스케줄 매칭."""
    # 영화관 체인
    if watch["cinema_chain"] and watch["cinema_chain"] != schedule.cinema_chain:
        return False
    # 지점
    if watch["theater_code"] and watch["theater_code"] != schedule.theater_code:
        return False
    # 상영관 타입
    if watch["screen_type"] and watch["screen_type"] != schedule.screen_type:
        return False
    # 영화 제목 (키워드 포함 매칭)
    if watch["movie_title"]:
        if watch["movie_title"].lower() not in schedule.movie_title.lower():
            return False
    return True


def format_notification(movie_title: str, items: list[dict]) -> str:
    """같은 영화+극장+상영관 타입의 시간대를 묶어서 포맷."""
    first = items[0]
    times = " / ".join(item["show_time"] for item in items)

    # 요일 계산
    try:
        dt = datetime.strptime(first["show_date"], "%Y-%m-%d")
        weekday = ["월", "화", "수", "목", "금", "토", "일"][dt.weekday()]
        date_str = f"{first['show_date']} ({weekday})"
    except ValueError:
        date_str = first["show_date"]

    chain_names = {"cgv": "CGV", "lotte": "롯데시네마", "megabox": "메가박스"}
    chain_label = chain_names.get(first["cinema_chain"], first["cinema_chain"])

    return (
        f"🎬 새 상영 등록!\n\n"
        f"🏢 {chain_label} {first['theater_name']}\n"
        f"🎥 {movie_title}\n"
        f"📺 {first['screen_name']} ({first['screen_type']})\n"
        f"📅 {date_str}\n"
        f"⏰ {times}"
    )


async def run_check(app: Application) -> str:
    """활성 watch 기반으로 크롤링 → 매칭 → 채널 전송."""
    watches = await get_active_watches()
    if not watches:
        return "활성 알림 조건이 없습니다."

    # 극장 캐시 갱신
    await refresh_theaters_cache()

    # 크롤링할 (체인, 극장코드, 날짜) 조합 수집
    today = datetime.now()
    dates = [(today + timedelta(days=d)).strftime("%Y%m%d") for d in range(7)]

    # watch별로 필요한 크롤링 대상 결정
    crawl_targets: set[tuple[str, str, str]] = set()  # (chain, theater_code, date)

    for w in watches:
        chains = [w["cinema_chain"]] if w["cinema_chain"] else list(CRAWLERS.keys())
        for chain in chains:
            if w["theater_code"]:
                for date in dates:
                    crawl_targets.add((chain, w["theater_code"], date))
            else:
                # 전체 지점 → 캐시에서 해당 체인 지점 목록
                theaters = await get_theaters(chain)
                for t in theaters:
                    for date in dates:
                        crawl_targets.add((chain, t["theater_code"], date))

    if not crawl_targets:
        return "크롤링 대상이 없습니다. 극장 캐시를 확인하세요."

    # 크롤링 대상이 너무 많으면 제한
    MAX_TARGETS = 200
    targets_list = list(crawl_targets)
    if len(targets_list) > MAX_TARGETS:
        logger.warning("크롤링 대상이 %d개로 제한(%d)을 초과. 잘라냅니다.", len(targets_list), MAX_TARGETS)
        targets_list = targets_list[:MAX_TARGETS]

    # 비동기 병렬 크롤링 (동시 요청 수 제한)
    semaphore = asyncio.Semaphore(10)
    all_schedules: list[MovieSchedule] = []

    async def crawl_one(chain: str, theater_code: str, date: str):
        async with semaphore:
            crawler = CRAWLERS[chain]
            try:
                results = await crawler.fetch_schedules(theater_code, date)
                return results
            except Exception:
                logger.exception("크롤링 실패: %s/%s/%s", chain, theater_code, date)
                return []

    tasks = [crawl_one(chain, tc, d) for chain, tc, d in targets_list]
    results = await asyncio.gather(*tasks)
    for result in results:
        all_schedules.extend(result)

    logger.info("크롤링 완료: %d개 상영 스케줄 수집", len(all_schedules))

    # 매칭 + 중복 필터링
    new_matches: list[tuple[dict, MovieSchedule]] = []
    for w in watches:
        for s in all_schedules:
            if not matches_watch(w, s):
                continue
            h = make_schedule_hash(w["id"], s)
            if not await is_notified(h):
                new_matches.append((w, s))
                await mark_notified(w["id"], h)

    if not new_matches:
        result_msg = f"체크 완료. 크롤링 {len(targets_list)}건, 스케줄 {len(all_schedules)}건, 신규 0건."
        app.bot_data["last_check_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        app.bot_data["last_check_result"] = result_msg
        return result_msg

    # 같은 영화+극장+상영관 타입 묶기
    grouped: dict[str, list[dict]] = defaultdict(list)
    for w, s in new_matches:
        key = f"{s.cinema_chain}:{s.theater_code}:{s.movie_title}:{s.screen_type}:{s.show_date}"
        grouped[key].append({
            "cinema_chain": s.cinema_chain,
            "theater_code": s.theater_code,
            "theater_name": s.theater_name,
            "movie_title": s.movie_title,
            "screen_name": s.screen_name,
            "screen_type": s.screen_type,
            "show_date": s.show_date,
            "show_time": s.show_time,
            "booking_url": s.booking_url,
        })

    # 채널에 전송
    sent_count = 0
    for key, items in grouped.items():
        movie_title = items[0]["movie_title"]
        text = format_notification(movie_title, items)

        # 예매 링크 버튼 (첫 번째 시간의 URL)
        booking_url = items[0].get("booking_url", "")
        reply_markup = None
        if booking_url:
            reply_markup = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔗 예매하기", url=booking_url)]
            ])

        try:
            await app.bot.send_message(
                chat_id=TELEGRAM_CHANNEL_ID,
                text=text,
                reply_markup=reply_markup,
            )
            sent_count += 1
        except Exception:
            logger.exception("채널 전송 실패: %s", key)

    result_msg = (
        f"체크 완료. 크롤링 {len(targets_list)}건, "
        f"스케줄 {len(all_schedules)}건, "
        f"신규 매칭 {len(new_matches)}건, "
        f"채널 전송 {sent_count}건."
    )
    app.bot_data["last_check_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    app.bot_data["last_check_result"] = result_msg
    logger.info(result_msg)
    return result_msg
