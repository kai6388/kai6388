import functools
import logging

from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from bot.keyboards import (
    cinema_chain_keyboard,
    confirm_keyboard,
    screen_type_keyboard,
    skip_keyboard,
    theater_select_keyboard,
)
from config import ADMIN_TELEGRAM_ID
from db.models import (
    create_watch,
    delete_watch,
    get_active_watches,
    get_all_watches,
    get_theaters,
    toggle_watch,
)

logger = logging.getLogger(__name__)

# ConversationHandler states
CHAIN, THEATER, SCREEN, MOVIE, NAME, CONFIRM = range(6)


# ── 관리자 인증 데코레이터 ──

def admin_only(func):
    @functools.wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        if user_id != ADMIN_TELEGRAM_ID:
            logger.warning("비인가 접근 시도: user_id=%s", user_id)
            return
        return await func(update, context)
    return wrapper


# ── 기본 커맨드 ──

@admin_only
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎬 영화 상영 알림 봇\n\n"
        "관리자 인증 완료! 사용 가능한 커맨드:\n"
        "/watch - 새 알림 조건 등록\n"
        "/list - 알림 조건 목록\n"
        "/delete <번호> - 알림 조건 삭제\n"
        "/toggle <번호> - 활성/비활성 토글\n"
        "/theaters <cgv|lotte|megabox> - 극장 목록\n"
        "/check - 수동 체크 실행\n"
        "/status - 봇 상태"
    )


@admin_only
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📖 사용법\n\n"
        "1. /watch 로 알림 조건을 등록하세요.\n"
        "   예: CGV 용산 IMAX에 새 영화가 걸릴 때 알림\n"
        "2. 봇이 매 분 상영 스케줄을 체크합니다.\n"
        "3. 새 상영이 발견되면 채널에 자동 전송됩니다.\n\n"
        "/list - 등록된 알림 조건 확인\n"
        "/delete <번호> - 조건 삭제\n"
        "/toggle <번호> - 활성/비활성 전환\n"
        "/check - 지금 바로 체크 실행\n"
        "/status - 봇 상태 확인"
    )


# ── /list ──

@admin_only
async def cmd_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    watches = await get_all_watches()
    if not watches:
        await update.message.reply_text("등록된 알림 조건이 없습니다.\n/watch 로 등록하세요.")
        return

    lines = ["📋 알림 조건 목록\n"]
    for w in watches:
        status = "✅" if w["is_active"] else "⏸"
        chain = w["cinema_chain"] or "전체"
        theater = w["theater_name"] or "전체 지점"
        screen = w["screen_type"] or "전체"
        movie = w["movie_title"] or "모든 영화"
        lines.append(
            f"{status} #{w['id']} {w['name']}\n"
            f"   🏢 {chain.upper()} / {theater}\n"
            f"   📺 {screen} | 🎥 {movie}"
        )
    await update.message.reply_text("\n".join(lines))


# ── /delete ──

@admin_only
async def cmd_delete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("사용법: /delete <번호>\n예: /delete 1")
        return
    try:
        watch_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("번호를 숫자로 입력하세요.")
        return

    deleted = await delete_watch(watch_id)
    if deleted:
        await update.message.reply_text(f"✅ #{watch_id} 알림 조건이 삭제되었습니다.")
    else:
        await update.message.reply_text(f"❌ #{watch_id}를 찾을 수 없습니다.")


# ── /toggle ──

@admin_only
async def cmd_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("사용법: /toggle <번호>\n예: /toggle 1")
        return
    try:
        watch_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("번호를 숫자로 입력하세요.")
        return

    new_state = await toggle_watch(watch_id)
    if new_state is None:
        await update.message.reply_text(f"❌ #{watch_id}를 찾을 수 없습니다.")
    else:
        emoji = "✅ 활성" if new_state else "⏸ 비활성"
        await update.message.reply_text(f"#{watch_id} → {emoji}")


# ── /theaters ──

@admin_only
async def cmd_theaters(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("사용법: /theaters <cgv|lotte|megabox>")
        return

    chain = context.args[0].lower()
    if chain not in ("cgv", "lotte", "megabox"):
        await update.message.reply_text("cgv, lotte, megabox 중 하나를 입력하세요.")
        return

    theaters = await get_theaters(chain)
    if not theaters:
        await update.message.reply_text(f"{chain.upper()} 극장 정보가 없습니다.\n봇이 시작되면 자동으로 캐싱됩니다.")
        return

    lines = [f"🏢 {chain.upper()} 극장 목록 ({len(theaters)}개)\n"]
    current_region = ""
    for t in theaters:
        if t["region"] != current_region:
            current_region = t["region"]
            lines.append(f"\n📍 {current_region}")
        lines.append(f"  • {t['theater_name']} ({t['theater_code']})")

    text = "\n".join(lines)
    # 텔레그램 메시지 길이 제한 (4096자)
    if len(text) > 4000:
        for i in range(0, len(text), 4000):
            await update.message.reply_text(text[i:i + 4000])
    else:
        await update.message.reply_text(text)


# ── /status ──

@admin_only
async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    watches = await get_active_watches()
    last_check = context.bot_data.get("last_check_time", "아직 실행 전")
    last_check_result = context.bot_data.get("last_check_result", "-")

    await update.message.reply_text(
        f"📊 봇 상태\n\n"
        f"활성 알림 조건: {len(watches)}개\n"
        f"마지막 체크: {last_check}\n"
        f"마지막 결과: {last_check_result}"
    )


# ── /check (수동 체크) ──

@admin_only
async def cmd_check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🔄 수동 체크를 시작합니다...")
    # checker 모듈의 run_check를 호출
    from scheduler.checker import run_check
    result = await run_check(context.application)
    await update.message.reply_text(f"✅ 체크 완료\n{result}")


# ── /watch ConversationHandler ──

@admin_only
async def watch_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["watch"] = {}
    await update.message.reply_text(
        "🎬 새 알림 조건 등록\n\n1단계: 영화관을 선택하세요.",
        reply_markup=cinema_chain_keyboard(),
    )
    return CHAIN


async def watch_chain(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ 취소되었습니다.")
        return ConversationHandler.END

    chain = query.data.split(":")[1]
    if chain == "all":
        context.user_data["watch"]["cinema_chain"] = None
        context.user_data["watch"]["theater_code"] = None
        context.user_data["watch"]["theater_name"] = None
        await query.edit_message_text(
            "2단계: 상영관 타입을 선택하세요.",
            reply_markup=screen_type_keyboard(),
        )
        return SCREEN
    else:
        context.user_data["watch"]["cinema_chain"] = chain
        theaters = await get_theaters(chain)
        context.user_data["_theaters"] = theaters
        if theaters:
            await query.edit_message_text(
                f"2단계: {chain.upper()} 지점을 선택하세요.",
                reply_markup=theater_select_keyboard(theaters),
            )
        else:
            await query.edit_message_text(
                f"2단계: {chain.upper()} 극장 캐시가 없습니다.\n'전체 지점'을 선택하거나 극장 코드를 직접 입력하세요.",
                reply_markup=theater_select_keyboard([]),
            )
        return THEATER


async def watch_theater(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ 취소되었습니다.")
        return ConversationHandler.END

    if query.data.startswith("page:"):
        page = int(query.data.split(":")[1])
        theaters = context.user_data.get("_theaters", [])
        await query.edit_message_text(
            f"2단계: 지점을 선택하세요.",
            reply_markup=theater_select_keyboard(theaters, page=page),
        )
        return THEATER

    code = query.data.split(":")[1]
    if code == "all":
        context.user_data["watch"]["theater_code"] = None
        context.user_data["watch"]["theater_name"] = None
    else:
        context.user_data["watch"]["theater_code"] = code
        theaters = context.user_data.get("_theaters", [])
        name = next((t["theater_name"] for t in theaters if t["theater_code"] == code), code)
        context.user_data["watch"]["theater_name"] = name

    await query.edit_message_text(
        "3단계: 상영관 타입을 선택하세요.",
        reply_markup=screen_type_keyboard(),
    )
    return SCREEN


async def watch_screen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ 취소되었습니다.")
        return ConversationHandler.END

    screen = query.data.split(":")[1]
    context.user_data["watch"]["screen_type"] = None if screen == "all" else screen

    await query.edit_message_text(
        "4단계: 영화 제목을 입력하세요.\n특정 영화만 알림받으려면 제목(키워드)을 입력하세요.",
        reply_markup=skip_keyboard(),
    )
    return MOVIE


async def watch_movie_skip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ 취소되었습니다.")
        return ConversationHandler.END

    context.user_data["watch"]["movie_title"] = None
    await query.edit_message_text("5단계: 이 알림 조건의 이름을 입력하세요.\n예: '용산 IMAX 전체', '전국 돌비시네마'")
    return NAME


async def watch_movie_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_TELEGRAM_ID:
        return
    context.user_data["watch"]["movie_title"] = update.message.text.strip()
    await update.message.reply_text("5단계: 이 알림 조건의 이름을 입력하세요.\n예: '용산 IMAX 전체', '전국 돌비시네마'")
    return NAME


async def watch_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_TELEGRAM_ID:
        return
    w = context.user_data["watch"]
    w["name"] = update.message.text.strip()

    chain = (w.get("cinema_chain") or "전체").upper()
    theater = w.get("theater_name") or "전체 지점"
    screen = w.get("screen_type") or "전체"
    movie = w.get("movie_title") or "모든 영화"

    summary = (
        f"📋 알림 조건 확인\n\n"
        f"📝 이름: {w['name']}\n"
        f"🏢 영화관: {chain}\n"
        f"📍 지점: {theater}\n"
        f"📺 상영관: {screen}\n"
        f"🎥 영화: {movie}\n\n"
        f"저장하시겠습니까?"
    )
    await update.message.reply_text(summary, reply_markup=confirm_keyboard())
    return CONFIRM


async def watch_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ 취소되었습니다.")
        return ConversationHandler.END

    w = context.user_data["watch"]
    watch_id = await create_watch(
        name=w["name"],
        cinema_chain=w.get("cinema_chain"),
        theater_code=w.get("theater_code"),
        theater_name=w.get("theater_name"),
        screen_type=w.get("screen_type"),
        movie_title=w.get("movie_title"),
    )
    await query.edit_message_text(f"✅ 알림 조건 #{watch_id} 등록 완료!\n\n📝 {w['name']}")
    context.user_data.pop("watch", None)
    context.user_data.pop("_theaters", None)
    return ConversationHandler.END


async def watch_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text("❌ 취소되었습니다.")
    elif update.message:
        await update.message.reply_text("❌ 취소되었습니다.")
    return ConversationHandler.END


# ── 핸들러 등록 ──

def register_handlers(app: Application):
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("delete", cmd_delete))
    app.add_handler(CommandHandler("toggle", cmd_toggle))
    app.add_handler(CommandHandler("theaters", cmd_theaters))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("check", cmd_check))

    watch_conv = ConversationHandler(
        entry_points=[CommandHandler("watch", watch_start)],
        states={
            CHAIN: [CallbackQueryHandler(watch_chain)],
            THEATER: [CallbackQueryHandler(watch_theater)],
            SCREEN: [CallbackQueryHandler(watch_screen)],
            MOVIE: [
                CallbackQueryHandler(watch_movie_skip),
                MessageHandler(filters.TEXT & ~filters.COMMAND, watch_movie_text),
            ],
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, watch_name)],
            CONFIRM: [CallbackQueryHandler(watch_confirm)],
        },
        fallbacks=[
            CommandHandler("cancel", watch_cancel),
            CallbackQueryHandler(watch_cancel, pattern="^cancel$"),
        ],
    )
    app.add_handler(watch_conv)
