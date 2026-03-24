import json
import logging

import aiohttp

from crawlers.base import BaseCrawler, MovieSchedule, TheaterInfo

logger = logging.getLogger(__name__)


class LotteCinemaCrawler(BaseCrawler):
    CHAIN_NAME = "lotte"

    BASE_URL = "https://www.lottecinema.co.kr/LCWS"
    CINEMA_URL = f"{BASE_URL}/Cinema/CinemaData.aspx"
    SCHEDULE_URL = f"{BASE_URL}/Ticketing/TicketingData.aspx"

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    }

    async def fetch_theaters(self) -> list[TheaterInfo]:
        theaters = []
        try:
            payload = {
                "paramList": json.dumps({
                    "MethodName": "GetCinemaItems",
                    "channelType": "HO",
                    "osType": "Chrome",
                    "osVersion": "Windows 10",
                }),
            }
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.CINEMA_URL,
                    data=payload,
                    headers=self.HEADERS,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    data = await resp.json(content_type=None)

            cinema_items = data.get("CinemaItems", data.get("cinemaItems", []))
            if not cinema_items and "Cinemas" in data:
                cinema_items = data["Cinemas"].get("Items", [])

            for item in cinema_items:
                division_code = str(item.get("DivisionCode", "1"))
                detail_code = str(item.get("DetailDivisionCode", item.get("CinemaID", "")))
                cinema_name = item.get("CinemaNameKR", item.get("CinemaName", ""))
                region = item.get("RegionNameKR", item.get("RegionName", "기타"))

                if detail_code and cinema_name:
                    theaters.append(TheaterInfo(
                        cinema_chain=self.CHAIN_NAME,
                        theater_code=f"{division_code}|{detail_code}",
                        theater_name=cinema_name,
                        region=region,
                    ))
        except Exception:
            logger.exception("롯데시네마 극장 목록 크롤링 실패")
        return theaters

    async def fetch_schedules(self, theater_code: str, date: str) -> list[MovieSchedule]:
        schedules = []
        try:
            # theater_code: "1|1013" → division=1, cinema_id=1013
            parts = theater_code.split("|")
            division_code = parts[0] if len(parts) > 1 else "1"
            cinema_id = parts[-1]

            payload = {
                "paramList": json.dumps({
                    "MethodName": "GetPlaySequence",
                    "channelType": "HO",
                    "osType": "Chrome",
                    "osVersion": "Windows 10",
                    "playDate": date,
                    "cinemaID": f"{division_code}|{cinema_id}",
                    "representationMovieCode": "",
                }),
            }
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.SCHEDULE_URL,
                    data=payload,
                    headers=self.HEADERS,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    data = await resp.json(content_type=None)

            play_items = data.get("PlaySeqs", data.get("PlaySeqsHeader", {}).get("Items", []))
            if not play_items and "Plays" in data:
                play_items = data["Plays"].get("Items", [])

            theater_name = f"롯데시네마 {cinema_id}"
            show_date = f"{date[:4]}-{date[4:6]}-{date[6:8]}"

            for item in play_items:
                movie_title = item.get("MovieNameKR", item.get("MovieName", ""))
                screen_name = item.get("ScreenNameKR", item.get("ScreenName", ""))
                show_time = item.get("StartTime", "")
                screen_id = item.get("ScreenID", "")

                if not movie_title or not show_time:
                    continue

                # 시간 포맷: "1430" → "14:30"
                if len(show_time) == 4 and show_time.isdigit():
                    show_time = f"{show_time[:2]}:{show_time[2:]}"

                screen_type = self.classify_screen_type(screen_name)

                booking_url = (
                    f"https://www.lottecinema.co.kr/NLCHS/Ticketing"
                    f"?cinemaID={division_code}%7C{cinema_id}"
                    f"&playDate={date}&screenID={screen_id}"
                )

                # 극장 이름 (첫 아이템에서)
                cinema_name = item.get("CinemaNameKR", item.get("CinemaName", ""))
                if cinema_name:
                    theater_name = cinema_name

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
            logger.exception("롯데시네마 상영 스케줄 크롤링 실패: theater=%s date=%s", theater_code, date)
        return schedules
