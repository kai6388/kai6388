from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def cinema_chain_keyboard() -> InlineKeyboardMarkup:
    """영화관 체인 선택 키보드."""
    buttons = [
        [InlineKeyboardButton("CGV", callback_data="chain:cgv")],
        [InlineKeyboardButton("롯데시네마", callback_data="chain:lotte")],
        [InlineKeyboardButton("메가박스", callback_data="chain:megabox")],
        [InlineKeyboardButton("전체 (3사 모두)", callback_data="chain:all")],
        [InlineKeyboardButton("❌ 취소", callback_data="cancel")],
    ]
    return InlineKeyboardMarkup(buttons)


def theater_select_keyboard(theaters: list[dict], page: int = 0, page_size: int = 8) -> InlineKeyboardMarkup:
    """극장 지점 선택 키보드 (페이지네이션)."""
    start = page * page_size
    end = start + page_size
    page_theaters = theaters[start:end]

    buttons = [[InlineKeyboardButton("전체 지점", callback_data="theater:all")]]

    for t in page_theaters:
        label = f"{t['theater_name']}"
        if t.get("region"):
            label = f"[{t['region']}] {label}"
        buttons.append([InlineKeyboardButton(label, callback_data=f"theater:{t['theater_code']}")])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀ 이전", callback_data=f"page:{page - 1}"))
    if end < len(theaters):
        nav.append(InlineKeyboardButton("다음 ▶", callback_data=f"page:{page + 1}"))
    if nav:
        buttons.append(nav)

    buttons.append([InlineKeyboardButton("❌ 취소", callback_data="cancel")])
    return InlineKeyboardMarkup(buttons)


def screen_type_keyboard() -> InlineKeyboardMarkup:
    """상영관 타입 선택 키보드."""
    buttons = [
        [InlineKeyboardButton("IMAX", callback_data="screen:IMAX"),
         InlineKeyboardButton("DOLBY", callback_data="screen:DOLBY")],
        [InlineKeyboardButton("4DX", callback_data="screen:4DX"),
         InlineKeyboardButton("ScreenX", callback_data="screen:SCREENX")],
        [InlineKeyboardButton("전체 (모든 상영관)", callback_data="screen:all")],
        [InlineKeyboardButton("❌ 취소", callback_data="cancel")],
    ]
    return InlineKeyboardMarkup(buttons)


def confirm_keyboard() -> InlineKeyboardMarkup:
    """확인/취소 키보드."""
    buttons = [
        [InlineKeyboardButton("✅ 저장", callback_data="confirm:yes")],
        [InlineKeyboardButton("❌ 취소", callback_data="cancel")],
    ]
    return InlineKeyboardMarkup(buttons)


def skip_keyboard() -> InlineKeyboardMarkup:
    """건너뛰기 키보드."""
    buttons = [
        [InlineKeyboardButton("건너뛰기 (모든 영화)", callback_data="skip")],
        [InlineKeyboardButton("❌ 취소", callback_data="cancel")],
    ]
    return InlineKeyboardMarkup(buttons)
