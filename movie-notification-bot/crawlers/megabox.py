import logging

import aiohttp

from crawlers.base import BaseCrawler, MovieSchedule, TheaterInfo

logger = logging.getLogger(__name__)


class MegaboxCrawler(BaseCrawler):
    CHAIN_NAME = "megabox"

    THEATERS_URL = "https://www.megabox.co.kr/on/oh/ohc/Brch/brchList.do"
    SCHEDULE_URL = "https://www.megabox.co.kr/on/oh/ohc/Brch/schedulePage.do"

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Content-Type": "application/json;charset=UTF-8",
        "Referer": "https://www.megabox.co.kr/",
    }

    async def fetch_theaters(self) -> list[TheaterInfo]:
        theaters = []
        try:
            payload = {
                "brchNo": "",
                "brchNm": "",
                "areaGroupCd": "",
            }
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.THEATERS_URL,
                    json=payload,
                    headers=self.HEADERS,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    data = await resp.json(content_type=None)

            branch_list = data.get("megaMap", {}).get("brchList", [])
            if not branch_list:
                branch_list = data.get("brchList", data if isinstance(data, list) else [])

            for item in branch_list:
                code = item.get("brchNo", "")
                name = item.get("brchNm", "")
                region = item.get("areaCdNm", item.get("areaGroupCdNm", "기타"))

                if code and name:
                    theaters.append(TheaterInfo(
                        cinema_chain=self.CHAIN_NAME,
                        theater_code=code,
                        theater_name=name,
                        region=region,
                    ))
        except Exception:
            logger.exception("메가박스 극장 목록 크롤링 실패")
        return theaters

    async def fetch_schedules(self, theater_code: str, date: str) -> list[MovieSchedule]:
        schedules = []
        try:
            payload = {
                "brchNo": theater_code,
                "brchNm": "",
                "playDe": date,
                "movieNo": "",
            }
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.SCHEDULE_URL,
                    json=payload,
                    headers=self.HEADERS,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    data = await resp.json(content_type=None)

            mega_map = data.get("megaMap", {})
            movie_list = mega_map.get("movieFormList", [])
            theater_name = f"메가박스 {theater_code}"

            # 극장 이름 추출
            if movie_list:
                first = movie_list[0]
                brch_nm = first.get("brchNm", "")
                if brch_nm:
                    theater_name = brch_nm

            show_date = f"{date[:4]}-{date[4:6]}-{date[6:8]}"

            for movie in movie_list:
                movie_title = movie.get("movieNm", "")
                if not movie_title:
                    continue

                # 메가박스는 movieFormList 안에 playSchdlList가 있음
                play_list = movie.get("playSchdlList", [])
                for play in play_list:
                    screen_name = play.get("hallNm", "")
                    show_time_raw = play.get("playStartTime", play.get("playTm", ""))
                    play_schdl_no = play.get("playSchdlNo", "")

                    if not show_time_raw:
                        continue

                    # "1430" → "14:30"
                    if len(show_time_raw) == 4 and show_time_raw.isdigit():
                        show_time = f"{show_time_raw[:2]}:{show_time_raw[2:]}"
                    else:
                        show_time = show_time_raw

                    screen_type = self.classify_screen_type(screen_name)
                    booking_url = (
                        f"https://www.megabox.co.kr/booking?brchNo={theater_code}"
                        f"&playDe={date}&playSchdlNo={play_schdl_no}"
                    )

                    schedules.append(MovieSchedule(
                        cinema_chain=self.CHAIN_NAME,
                        theater_code=theater_code,
                        theater_name=theater_name,
                        movie_title=movie_title,
                        screen_name=screen_name,
                        screen_type=screen_type,
                        show_date=show_date,
                        show_time=show_time,
                        booking_url=booking_url,
                    ))
        except Exception:
            logger.exception("메가박스 상영 스케줄 크롤링 실패: theater=%s date=%s", theater_code, date)
        return schedules
