import logging
import re

import aiohttp
from bs4 import BeautifulSoup

from crawlers.base import BaseCrawler, MovieSchedule, TheaterInfo

logger = logging.getLogger(__name__)


class CGVCrawler(BaseCrawler):
    CHAIN_NAME = "cgv"

    SCHEDULE_URL = "http://www.cgv.co.kr/common/showtimes/iframeTheater.aspx"
    THEATERS_URL = "http://www.cgv.co.kr/theaters/"

    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": "http://www.cgv.co.kr/",
    }

    async def fetch_theaters(self) -> list[TheaterInfo]:
        theaters = []
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.THEATERS_URL, headers=self.HEADERS, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                    html = await resp.text()

            soup = BeautifulSoup(html, "html.parser")
            # CGV 극장 목록은 지역별 div > li > a 구조
            for area in soup.select(".sect-area .area-detail"):
                region_el = area.select_one("h3, .title")
                region = region_el.get_text(strip=True) if region_el else "기타"

                for link in area.select("li a"):
                    href = link.get("href", "")
                    # /theaters/?areacode=01&theaterCode=0013
                    match = re.search(r"theaterCode=(\w+)", href)
                    if match:
                        code = match.group(1)
                        name = link.get_text(strip=True)
                        if name:
                            theaters.append(TheaterInfo(
                                cinema_chain=self.CHAIN_NAME,
                                theater_code=code,
                                theater_name=name,
                                region=region,
                            ))
        except Exception:
            logger.exception("CGV 극장 목록 크롤링 실패")
        return theaters

    async def fetch_schedules(self, theater_code: str, date: str) -> list[MovieSchedule]:
        schedules = []
        try:
            params = {
                "TheaterCd": theater_code,
                "date": date,
            }
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.SCHEDULE_URL,
                    data=params,
                    headers=self.HEADERS,
                    timeout=aiohttp.ClientTimeout(total=30),
                ) as resp:
                    html = await resp.text()

            soup = BeautifulSoup(html, "html.parser")
            theater_name = self._parse_theater_name(soup, theater_code)

            # 영화별 상영 정보 파싱
            for movie_section in soup.select(".col-times"):
                title_el = movie_section.select_one(".info-movie a, .info-movie strong")
                if not title_el:
                    continue
                movie_title = title_el.get_text(strip=True)

                for hall in movie_section.select(".type-hall"):
                    screen_name_el = hall.select_one(".info-hall li:first-child")
                    screen_name = screen_name_el.get_text(strip=True) if screen_name_el else "일반관"
                    screen_type = self.classify_screen_type(screen_name)

                    for time_el in hall.select(".info-timetable a"):
                        show_time = time_el.get_text(strip=True).replace(" ", "")
                        # HH:MM 형식 추출
                        time_match = re.search(r"(\d{2}:\d{2})", show_time)
                        if not time_match:
                            continue

                        href = time_el.get("href", "")
                        booking_url = f"http://www.cgv.co.kr{href}" if href.startswith("/") else href

                        show_date = f"{date[:4]}-{date[4:6]}-{date[6:8]}"
                        schedules.append(MovieSchedule(
                            cinema_chain=self.CHAIN_NAME,
                            theater_code=theater_code,
                            theater_name=theater_name,
                            movie_title=movie_title,
                            screen_name=screen_name,
                            screen_type=screen_type,
                            show_date=show_date,
                            show_time=time_match.group(1),
                            booking_url=booking_url,
                        ))
        except Exception:
            logger.exception("CGV 상영 스케줄 크롤링 실패: theater=%s date=%s", theater_code, date)
        return schedules

    def _parse_theater_name(self, soup: BeautifulSoup, theater_code: str) -> str:
        name_el = soup.select_one(".theater-name, .sect-showtimes h3")
        if name_el:
            return name_el.get_text(strip=True)
        return f"CGV {theater_code}"
