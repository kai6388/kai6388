from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class MovieSchedule:
    cinema_chain: str       # cgv / lotte / megabox
    theater_code: str       # 지점 코드
    theater_name: str       # 지점 이름
    movie_title: str        # 영화 제목
    screen_name: str        # 상영관 이름 (예: "1관", "IMAX관")
    screen_type: str        # 상영관 타입 (일반, IMAX, 4DX 등)
    show_date: str          # 상영일 YYYY-MM-DD
    show_time: str          # 상영시간 HH:MM
    booking_url: str        # 예매 링크


@dataclass
class TheaterInfo:
    cinema_chain: str
    theater_code: str
    theater_name: str
    region: str


class BaseCrawler(ABC):
    CHAIN_NAME: str = ""

    @abstractmethod
    async def fetch_theaters(self) -> list[TheaterInfo]:
        """극장 지점 목록 크롤링."""

    @abstractmethod
    async def fetch_schedules(self, theater_code: str, date: str) -> list[MovieSchedule]:
        """특정 극장의 특정 날짜 상영 스케줄 크롤링.
        date: YYYYMMDD 형식
        """

    def classify_screen_type(self, screen_name: str) -> str:
        """상영관 이름으로 타입 분류."""
        name = screen_name.upper()
        if "IMAX" in name:
            return "IMAX"
        if "4DX" in name or "4D" in name:
            return "4DX"
        if "DOLBY" in name or "돌비" in name:
            return "DOLBY"
        if "SCREENX" in name or "스크린X" in name:
            return "SCREENX"
        if "CINE" in name and "LUXE" in name:
            return "CINE_LUXE"
        if "COMFORT" in name or "컴포트" in name:
            return "COMFORT"
        if "SUITE" in name or "스위트" in name:
            return "SUITE"
        return "일반"
