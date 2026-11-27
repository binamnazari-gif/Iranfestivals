import argparse
import datetime
import html
import json
import os
import re
from zoneinfo import ZoneInfo

import jdatetime
import requests

MONTHS = [
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
]
G_MONTHS = [
    "ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن",
    "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر",
]

FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
MULTI_SEP = "\n\n• • •\n\n"


def to_fa_digits(text: str) -> str:
    """همهٔ ارقام لاتین در متن را به ارقام فارسی تبدیل می‌کند."""
    return text.translate(FA_DIGITS)


def esc(text: str) -> str:
    """متن را برای HTML تلگرام امن و ارقام آن را فارسی می‌کند."""
    return to_fa_digits(html.escape(text.strip(), quote=False))


# ───────────── قواعد تاریخ ─────────────

def last_day_of_year(year: int) -> int:
    """آخرین روز سال شمسی: ۳۰ اسفند در سال کبیسه، وگرنه ۲۹."""
    return 30 if jdatetime.date(year, 1, 1).isleap() else 29


def nth_weekday(year: int, month: int, weekday: int, n: int) -> datetime.date:
    """n‌امین روز مشخص هفته در یک ماه میلادی (دوشنبه=۰ ... یکشنبه=۶)."""
    first = datetime.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + datetime.timedelta(days=offset + 7 * (n - 1))


def thanksgiving_date(year: int) -> datetime.date:
    """روز شکرگزاری آمریکا: پنجشنبهٔ چهارم نوامبر."""
    return nth_weekday(year, 11, 3, 4)


# هر قاعدهٔ خاص دو ورودی می‌گیرد: تاریخ شمسی و تاریخ میلادی امروز (به وقت تهران)
def is_chaharshanbe_suri(j: jdatetime.date, g: datetime.date) -> bool:
    """غروب سه‌شنبهٔ پیش از آخرین چهارشنبهٔ سال شمسی."""
    d = jdatetime.date(j.year, 12, last_day_of_year(j.year))
    while d.togregorian().weekday() != 2:  # 2 = چهارشنبه
        d -= jdatetime.timedelta(days=1)
    return j == d - jdatetime.timedelta(days=1)


def is_panjeh(j: jdatetime.date, g: datetime.date) -> bool:
    """آغاز پنج روز پایانی سال شمسی (پنجه / اندرگاه)."""
    return j == jdatetime.date(j.year, 12, last_day_of_year(j.year) - 4)


def is_us_mothers_day(j: jdatetime.date, g: datetime.date) -> bool:
    return g == nth_weekday(g.year, 5, 6, 2)  # یکشنبهٔ دوم مه


def is_us_fathers_day(j: jdatetime.date, g: datetime.date) -> bool:
    return g == nth_weekday(g.year, 6, 6, 3)  # یکشنبهٔ سوم ژوئن


def is_us_labor_day(j: jdatetime.date, g: datetime.date) -> bool:
    return g == nth_weekday(g.year, 9, 0, 1)  # دوشنبهٔ اول سپتامبر


def is_world_philosophy_day(j: jdatetime.date, g: datetime.date) -> bool:
    return g == nth_weekday(g.year, 11, 3, 3)  # پنجشنبهٔ سوم نوامبر (یونسکو)


def is_us_thanksgiving(j: jdatetime.date, g: datetime.date) -> bool:
    return g == thanksgiving_date(g.year)  # پنجشنبهٔ چهارم نوامبر


def is_black_friday(j: jdatetime.date, g: datetime.date) -> bool:
    return g == thanksgiving_date(g.year) + datetime.timedelta(days=1)


RULES = {
    "chaharshanbe_suri": is_chaharshanbe_suri,
    "panjeh": is_panjeh,
    "us_mothers_day": is_us_mothers_day,
    "us_fathers_day": is_us_fathers_day,
    "us_labor_day": is_us_labor_day,
    "world_philosophy_day": is_world_philosophy_day,
    "us_thanksgiving": is_us_thanksgiving,
    "black_friday": is_black_friday,
}


def matches(item: dict, j: jdatetime.date, g: datetime.date) -> bool:
    """آیا مناسبت امروز است؟ سه نوع: قاعده‌ای، میلادی ثابت، شمسی ثابت."""
    if "rule" in item:
        return RULES[item["rule"]](j, g)
    if "gmonth" in item:
        return item["gmonth"] == g.month and item["gday"] == g.day
    return item["month"] == j.month and item["day"] == j.day


# ───────────── قالب‌بندی پیام ─────────────

def format_date_line(j: jdatetime.date, g: datetime.date) -> str:
    jalali_str = f"{j.day} {MONTHS[j.month - 1]} {j.year}"
    greg_str = f"{g.day} {G_MONTHS[g.month - 1]} {g.year}"
    return to_fa_digits(f"📅 {jalali_str}  |  {greg_str}")


def format_item(item: dict, date_line: str = "") -> str:
    """یک مناسبت را با چیدمان تمیز و خوانا به HTML تلگرام تبدیل می‌کند."""
    emoji = item.get("emoji", "✨").strip()
    title = esc(item["title"])
    lead = esc(item["lead"]) if item.get("lead") else ""
    text = esc(item["text"]) if item.get("text") else ""
    fact = esc(item["fact"]) if item.get("fact") else ""
    note = esc(item["note"]) if item.get("note") else ""

    header = f"{emoji} <b>{title}</b>"
    if date_line:
        header += f"\n<i>{date_line}</i>"

    blocks = [header]
    if lead:
        blocks.append(f"<i>{lead}</i>")
    if text:
        blocks.append(text)
    if fact:
        blocks.append(f"<blockquote>💡 {fact}</blockquote>")
    if note:
        blocks.append(f"🗓 <i>{note}</i>")

    return "\n\n".join(blocks)


def build_message(
    items: list[dict],
    j: jdatetime.date,
    g: datetime.date,
    handle: str = "",
) -> str:
    date_line = format_date_line(j, g)

    if len(items) == 1:
        # تک‌مناسبت: تاریخ مستقیم زیر عنوان می‌آید تا پیام جمع‌وجور و شکیل باشد
        msg = format_item(items[0], date_line=date_line)
    else:
        # چندمناسبت: تاریخ یک بار در بالا و مناسبت‌ها با جداکنندهٔ مینیمال
        body = MULTI_SEP.join(format_item(x) for x in items)
        msg = f"<b>{date_line}</b>\n\n{body}"

    if handle:
        # آیدی کانال بدون تبدیل ارقام اضافه می‌شود تا @username دست‌نخورده بماند
        msg += f"\n\n{html.escape(handle.strip(), quote=False)}"
    return msg


def send(text: str, token: str, channel: str) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": channel,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    resp = requests.post(url, data=payload, timeout=30)
    if resp.status_code == 400:
        print(f"هشدار HTML تلگرام ({resp.text})؛ ارسال به‌صورت متن ساده...")
        plain = html.unescape(re.sub(r"<[^>]+>", "", text))
        resp = requests.post(
            url,
            data={"chat_id": channel, "text": plain, "disable_web_page_preview": True},
            timeout=30,
        )
    if not resp.ok:
        print(f"خطا در ارسال تلگرام: {resp.status_code} - {resp.text}")
    resp.raise_for_status()


def resolve_today(date_override: str | None) -> tuple[jdatetime.date, datetime.date]:
    if date_override:
        g = datetime.date.fromisoformat(date_override.strip())
    else:
        g = datetime.datetime.now(ZoneInfo("Asia/Tehran")).date()
    j = jdatetime.date.fromgregorian(date=g)
    return j, g


def main() -> None:
    parser = argparse.ArgumentParser(description="ارسال خودکار مناسبت‌های روز در تلگرام")
    parser.add_argument("--date", help="تاریخ تست میلادی (YYYY-MM-DD)")
    parser.add_argument("--dry-run", action="store_true", help="فقط چاپ پیام بدون ارسال به تلگرام")
    args = parser.parse_args()

    date_override = args.date or os.environ.get("TEST_DATE") or None
    dry_run = args.dry_run or os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")

    j, g = resolve_today(date_override)

    data_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "festivals.json")
    with open(data_path, encoding="utf-8") as f:
        festivals = json.load(f)

    items = [x for x in festivals if matches(x, j, g)]
    if not items:
        print(f"برای {g.isoformat()} ({j.strftime('%Y/%m/%d')}) مناسبتی ثبت نشده؛ چیزی ارسال نشد.")
        raise SystemExit(0)

    channel = os.environ.get("CHANNEL_ID", "")
    handle = os.environ.get("CHANNEL_HANDLE") or (channel if channel.startswith("@") else "")
    message = build_message(items, j, g, handle)

    if dry_run:
        print(message)
        return

    token = os.environ["BOT_TOKEN"]
    if not channel:
        raise RuntimeError("متغیر CHANNEL_ID تنظیم نشده است.")

    send(message, token, channel)
    print(f"ارسال شد ({len(items)} مناسبت برای {g.isoformat()}).")


if __name__ == "__main__":
    main()
