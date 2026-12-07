"""spec 3장 공백 기간 계산 규칙(순수 함수 테스트, DB 불필요)."""
from datetime import date

from app.card.models import CardActivity, CardCareer, CardEducation
from app.card.service import compute_gaps


def edu(start, end, school="가상대"):
    return CardEducation(school=school, start_ym=start, graduated_ym=end)


def career(start, end=None, current=False, parttime=False, company="예시"):
    return CardCareer(company=company, start_ym=start, end_ym=end, is_current=current, is_parttime=parttime)


def training(start, end, name="부트캠프"):
    return CardActivity(kind="training", name=name, start_ym=start, end_ym=end)


def gaps(result):
    return [(g.start_ym, g.end_ym, g.months) for g in result.gaps]


def test_gap_between_school_and_job():
    r = compute_gaps([edu("2015-03", "2019-02")], [], [career("2019-09", "2023-12")], date(2023, 12, 10))
    assert gaps(r) == [("2019-03", "2019-08", 6)]
    assert r.unclear == []


def test_gap_under_three_months_is_hidden():
    r = compute_gaps([edu("2015-03", "2019-02")], [], [career("2019-05", current=True)], date(2026, 12, 1))
    assert gaps(r) == []


def test_overlapping_periods_are_merged():
    r = compute_gaps(
        [edu("2015-03", "2019-02")],
        [training("2018-09", "2019-06")],
        [career("2019-05", "2020-12"), career("2021-01", current=True)],
        date(2026, 12, 1),
    )
    assert gaps(r) == []


def test_short_parttime_does_not_fill_gap_but_long_one_does():
    short = compute_gaps([edu("2015-03", "2019-02")], [], [career("2019-03", "2019-04", parttime=True), career("2020-01", "2022-01")], date(2022, 1, 5))
    assert gaps(short) == [("2019-03", "2019-12", 10)]
    long_ = compute_gaps([edu("2015-03", "2019-02")], [], [career("2019-03", "2019-12", parttime=True), career("2020-01", "2022-01")], date(2022, 1, 5))
    assert gaps(long_) == []


def test_special_activity_does_not_count_as_affiliation():
    act = CardActivity(kind="activity", name="봉사 동아리", start_ym="2019-03", end_ym="2019-12")
    r = compute_gaps([edu("2015-03", "2019-02")], [act], [career("2020-01", "2021-01")], date(2021, 1, 5))
    assert gaps(r) == [("2019-03", "2019-12", 10)]


def test_unclear_periods_are_listed_and_excluded():
    r = compute_gaps(
        [CardEducation(school="가상고", graduated_ym="2014-02"), edu("2015-03", "2019-02")],
        [training(None, "2019-06", name="코딩학원")],
        [career(None, "2020-01", company="모름상사"), career("2020-06", current=True)],
        date(2026, 12, 1),
    )
    assert r.unclear == ["학력: 가상고", "교육기관: 코딩학원", "경력: 모름상사"]
    assert gaps(r) == [("2019-03", "2020-05", 15)]


def test_trailing_gap_until_application():
    r = compute_gaps([edu("2015-03", "2019-02")], [], [career("2019-03", "2024-06")], date(2025, 3, 10))
    assert gaps(r) == [("2024-07", "2025-02", 8)]
    assert r.reference_ym == "2025-03"


def test_no_periods():
    r = compute_gaps([], [], [], date(2026, 12, 1))
    assert r.gaps == [] and r.unclear == []
