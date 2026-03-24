import asyncio
import logging
import sys

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from telegram.ext import ApplicationBuilder

from bot.handlers import register_handlers
from config import CHECK_INTERVAL_SECONDS, LOG_LEVEL, TELEGRAM_BOT_TOKEN
from db.database import init_db
from db.models import cleanup_old_notifications
from scheduler.checker import run_check

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


async def scheduled_check(app):
    """스케줄러에서 호출되는 주기적 체크."""
    try:
        result = await run_check(app)
        logger.info("스케줄 체크: %s", result)
    except Exception:
        logger.exception("스케줄 체크 실패")


async def scheduled_cleanup():
    """오래된 알림 기록 정리 (1일 1회)."""
    try:
        await cleanup_old_notifications(days=30)
        logger.info("오래된 알림 기록 정리 완료")
    except Exception:
        logger.exception("알림 기록 정리 실패")


def main():
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN이 설정되지 않았습니다. .env 파일을 확인하세요.")
        sys.exit(1)

    # 텔레그램 봇 앱 생성
    app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
    register_handlers(app)

    # DB 초기화
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(init_db())
    logger.info("DB 초기화 완료")

    # APScheduler 설정
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        scheduled_check,
        "interval",
        seconds=CHECK_INTERVAL_SECONDS,
        args=[app],
        id="schedule_check",
        name="상영 스케줄 체크",
        max_instances=1,
    )
    scheduler.add_job(
        scheduled_cleanup,
        "cron",
        hour=4,
        minute=0,
        id="cleanup",
        name="오래된 알림 정리",
    )

    # 봇 시작 시 스케줄러도 함께 시작
    async def post_init(application):
        scheduler.start()
        logger.info("스케줄러 시작 (간격: %d초)", CHECK_INTERVAL_SECONDS)

    async def post_shutdown(application):
        scheduler.shutdown(wait=False)
        logger.info("스케줄러 종료")

    app.post_init = post_init
    app.post_shutdown = post_shutdown

    logger.info("봇 시작...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
