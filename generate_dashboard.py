import os
import datetime
import urllib.request
import json
import re
from zoneinfo import ZoneInfo
import icalendar
import recurring_ical_events
from playwright.sync_api import sync_playwright

# --- KONFIGURATION ---
TZ = ZoneInfo("Europe/Vienna")
LATITUDE = 48.3500   # Weikendorf, Österreich
LONGITUDE = 16.7667
WIDTH = 1072         # tolino shine 3 Breite
HEIGHT = 1360        # Angepasste Höhe abzüglich tolino-Browserleiste
START_HOUR = 8       # Zeitstrahl Start (08:00)
END_HOUR = 18        # Zeitstrahl Ende (18:00)

now = datetime.datetime.now(TZ)
today = now.date()
tomorrow = today + datetime.timedelta(days=1)

def safe_fetch(url):
    clean = "".join(c for c in url.strip() if 32 < ord(c) < 127)
    req = urllib.request.Request(clean, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=15).read()

def wind_dir_text(deg):
    dirs = ["N", "NO", "O", "SO", "S", "SW", "W", "NW"]
    return dirs[round(deg / 45) % 8]

def weather_svg(code, size=44):
    if code == 0:
        return f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2"><circle cx="12" cy="12" r="5"/><path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/></svg>'
    if code in [1, 2]:
        return f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/><path d="M12 2v2M4.93 4.93l1.41 1.41M2 12h2"/></svg>'
    if code in [3, 45, 48]:
        return f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/></svg>'
    if code in [51, 53, 55, 61, 63, 65, 80, 81, 82]:
        return f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2"><path d="M17.5 17H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/><path d="M8 19v3M12 19v3M16 19v3"/></svg>'
    if code in [71, 73, 75, 85, 86]:
        return f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2"><path d="M17.5 17H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/><circle cx="9" cy="20" r="1" fill="#000"/><circle cx="14" cy="21" r="1" fill="#000"/></svg>'
    return f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2"><path d="M17.5 17H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/><path d="M13 17l-2 4h3l-1 3"/></svg>'

# --- 1. WETTERDATEN WEIKENDORF ---
curr_temp, app_temp, curr_wind, curr_wind_dir, curr_icon = "--", "--", "--", "", weather_svg(2, 68)
hourly_html = ""
tom_max, tom_min, tom_rain, tom_wind, tom_wind_dir, tom_icon = "--", "--", "--", "--", "", weather_svg(2, 44)

try:
    weather_url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={LATITUDE}&longitude={LONGITUDE}"
        "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m,wind_direction_10m"
        "&hourly=temperature_2m,precipitation_probability,weather_code"
        "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code,wind_speed_10m_max,wind_direction_10m_dominant"
        "&timezone=Europe%2FVienna&forecast_days=2"
    )
    weather = json.loads(safe_fetch(weather_url).decode("utf-8"))
    curr_temp = round(weather["current"]["temperature_2m"])
    app_temp = round(weather["current"]["apparent_temperature"])
    curr_wind = round(weather["current"]["wind_speed_10m"])
    curr_wind_dir = wind_dir_text(weather["current"]["wind_direction_10m"])
    curr_icon = weather_svg(weather["current"]["weather_code"], 68)

    base_idx = now.hour
    for offset in range(1, 14, 3):
        idx = base_idx + offset
        if idx < len(weather["hourly"]["time"]):
            h_time = weather["hourly"]["time"][idx].split("T")[1][:5]
            h_temp = round(weather["hourly"]["temperature_2m"][idx])
            h_rain = weather["hourly"]["precipitation_probability"][idx]
            h_icon = weather_svg(weather["hourly"]["weather_code"][idx], 32)
            hourly_html += f"""
            <div class="h-item">
                <div class="h-icon">{h_icon}</div>
                <div class="h-temp">{h_temp}° <span class="h-rain">({h_rain}%)</span></div>
                <div class="h-time">{h_time}</div>
            </div>
            """

    tom_max = round(weather["daily"]["temperature_2m_max"][1])
    tom_min = round(weather["daily"]["temperature_2m_min"][1])
    tom_rain = weather["daily"]["precipitation_probability_max"][1]
    tom_wind = round(weather["daily"]["wind_speed_10m_max"][1])
    tom_wind_dir = wind_dir_text(weather["daily"]["wind_direction_10m_dominant"][1])
    tom_icon = weather_svg(weather["daily"]["weather_code"][1], 44)
except Exception as e:
    print("Wetter-Fehler:", e)

# --- 2. GOOGLE KALENDER AUSLESEN ---
ics_url = os.environ.get("GCAL_ICS_URL", "")
today_timed = []
today_allday = []
tomorrow_events = []

if not ics_url.strip():
    today_allday.append("Secret GCAL_ICS_URL ist leer")
else:
    try:
        raw_ics = safe_fetch(ics_url)
        cal = icalendar.Calendar.from_ical(raw_ics)
        events_today = recurring_ical_events.of(cal).at(today)
        events_tomorrow = recurring_ical_events.of(cal).at(tomorrow)

        for ev in events_today:
            summary = str(ev.get("SUMMARY", "Termin"))
            dtstart = ev.get("DTSTART").dt
            dtend = ev.get("DTEND").dt if ev.get("DTEND") else dtstart
            if isinstance(dtstart, datetime.datetime):
                st = dtstart.astimezone(TZ)
                en = dtend.astimezone(TZ) if isinstance(dtend, datetime.datetime) else st + datetime.timedelta(hours=1)
                today_timed.append((st, en, summary))
            else:
                today_allday.append(summary)

        for ev in events_tomorrow:
            summary = str(ev.get("SUMMARY", "Termin"))
            dtstart = ev.get("DTSTART").dt
            if isinstance(dtstart, datetime.datetime):
                st = dtstart.astimezone(TZ)
                tomorrow_events.append((st.strftime("%H:%M"), summary))
            else:
                tomorrow_events.append(("Ganztägig", summary))
    except Exception as e:
        today_allday.append(f"Kalender-Fehler: {str(e)[:45]}")

today_timed.sort(key=lambda x: x[0])
tomorrow_events.sort(key=lambda x: x[0])

total_mins = (END_HOUR - START_HOUR) * 60
timeline_hours_html = ""
for h in range(START_HOUR, END_HOUR + 1):
    top_pct = ((h - START_HOUR) * 60 / total_mins) * 100
    timeline_hours_html += f'<div class="hour-line" style="top: {top_pct}%;"><span>{h:02d}:00</span></div>'

now_mins = (now.hour - START_HOUR) * 60 + now.minute
now_line_html = ""
if 0 <= now_mins <= total_mins:
    now_pct = (now_mins / total_mins) * 100
    now_line_html = f'<div class="now-line" style="top: {now_pct}%;"><div class="now-dot"></div></div>'

events_blocks_html = ""
for st, en, summary in today_timed:
    s_mins = max(0, (st.hour - START_HOUR) * 60 + st.minute)
    e_mins = min(total_mins, (en.hour - START_HOUR) * 60 + en.minute)
    if e_mins <= 0 or s_mins >= total_mins:
        continue
    dur_mins = max(28, e_mins - s_mins)
    top_pct = (s_mins / total_mins) * 100
    height_pct = (dur_mins / total_mins) * 100
    time_label = st.strftime("%H:%M")
    events_blocks_html += f"""
    <div class="cal-event" style="top: {top_pct}%; height: {height_pct}%;">
        <b>{time_label}</b> {summary}
    </div>
    """

allday_html = ""
if today_allday:
    allday_html = f'<div class="allday-banner">Info / Ganztägig: {", ".join(today_allday)}</div>'

tomorrow_html = ""
for t_time, t_sum in tomorrow_events[:7]:
    tomorrow_html += f"""
    <div class="tom-event">
        <div class="tom-time">{t_time}</div>
        <div class="tom-title">{t_sum}</div>
    </div>
    """
if not tomorrow_html:
    tomorrow_html = '<div class="tom-empty">Keine Termine eingetragen</div>'

# --- 3. BIBELSPRUCH ---
bible_quote = "„Der Herr ist mein Hirte, nichts wird mir fehlen.“ – Ps 23,1"
try:
    rss_xml = safe_fetch("https://feed.evangeliumtagfuertag.org/v2/rss.php?language=DE&type=reading").decode("utf-8")
    match = re.search(r"&lt;b&gt;(.*?)&lt;/b&gt;", rss_xml)
    if match:
        clean_verse = re.sub(r"<.*?>", "", match.group(1)).strip()
        if len(clean_verse) > 15:
            bible_quote = f"„{clean_verse}“"
except Exception as e:
    print("Bibel-Fehler:", e)

# --- 4. HTML & CSS ---
weekdays = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
months = ["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez."]
date_str = f"{weekdays[today.weekday()]}, {today.day}. {months[today.month - 1]}"
updated_str = now.strftime("%H:%M")

html = f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: 'DejaVu Sans', Arial, sans-serif; color: #000; }}
    body {{ width: {WIDTH}px; height: {HEIGHT}px; padding: 28px 36px; background: #fff; display: flex; flex-direction: column; justify-content: space-between; }}
    .header {{ display: flex; justify-content: space-between; align-items: baseline; border-bottom: 3px solid #000; padding-bottom: 10px; }}
    .date {{ font-size: 48px; font-weight: bold; letter-spacing: -1px; }}
    .updated {{ font-size: 20px; color: #222; }}
    .weather-grid {{ display: flex; justify-content: space-between; gap: 24px; margin-top: 16px; }}
    .weather-today {{ flex: 1; }}
    .city {{ font-size: 30px; font-weight: bold; margin-bottom: 6px; }}
    .w-main {{ display: flex; align-items: center; gap: 18px; }}
    .temp-big {{ font-size: 78px; font-weight: bold; line-height: 1; }}
    .w-meta {{ font-size: 22px; line-height: 1.35; }}
    .hourly-row {{ display: flex; justify-content: space-between; margin-top: 14px; padding-top: 10px; border-top: 1px solid #bbb; text-align: center; }}
    .h-item {{ width: 19%; }}
    .h-temp {{ font-size: 19px; font-weight: bold; margin: 3px 0; }}
    .h-rain {{ font-size: 15px; font-weight: normal; }}
    .h-time {{ font-size: 17px; color: #333; }}
    .weather-tomorrow {{ width: 280px; border: 2px solid #000; border-radius: 14px; padding: 12px 16px; text-align: center; display: flex; flex-direction: column; justify-content: space-between; }}
    .box-label {{ font-size: 18px; font-weight: bold; letter-spacing: 1px; text-transform: uppercase; border-bottom: 1px solid #000; padding-bottom: 5px; }}
    .tom-w-main {{ display: flex; align-items: center; justify-content: center; gap: 10px; margin: 8px 0; }}
    .tom-temp {{ font-size: 28px; font-weight: bold; }}
    .tom-w-sub {{ font-size: 19px; line-height: 1.35; }}
    .allday-banner {{ background: #eee; border: 1.5px solid #000; border-radius: 6px; padding: 6px 12px; font-size: 19px; font-weight: bold; margin-top: 12px; }}
    .cal-section {{ display: flex; gap: 24px; flex: 1; margin: 18px 0; min-height: 0; }}
    .timeline-wrap {{ flex: 1; position: relative; margin-left: 68px; border-left: 1.5px solid #999; }}
    .hour-line {{ position: absolute; left: 0; right: 0; border-top: 1px solid #ccc; }}
    .hour-line span {{ position: absolute; left: -68px; top: -10px; font-size: 18px; color: #222; width: 58px; text-align: right; }}
    .now-line {{ position: absolute; left: -6px; right: 0; border-top: 3px dashed #000; z-index: 10; }}
    .now-dot {{ position: absolute; left: -6px; top: -7px; width: 12px; height: 12px; background: #000; border-radius: 50%; }}
    .cal-event {{ position: absolute; left: 8px; right: 4px; background: #eaeaea; border: 2px solid #000; border-left: 8px solid #000; border-radius: 6px; padding: 4px 10px; font-size: 20px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; z-index: 5; }}
    .cal-tomorrow {{ width: 280px; display: flex; flex-direction: column; }}
    .cal-tom-title {{ font-size: 20px; font-weight: bold; text-align: center; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 8px; }}
    .cal-tom-box {{ flex: 1; border: 2px solid #000; border-radius: 14px; padding: 12px; overflow: hidden; }}
    .tom-event {{ border-left: 5px solid #000; padding-left: 10px; margin-bottom: 14px; }}
    .tom-time {{ font-size: 18px; font-weight: bold; }}
    .tom-title {{ font-size: 19px; line-height: 1.25; }}
    .tom-empty {{ font-size: 18px; color: #444; text-align: center; margin-top: 24px; }}
    .footer {{ border-top: 2px solid #000; padding-top: 12px; text-align: center; font-family: 'DejaVu Serif', Georgia, serif; font-size: 22px; font-style: italic; line-height: 1.3; }}
</style>
</head>
<body>
    <div class="header">
        <div class="date">{date_str}</div>
        <div class="updated">Aktualisiert {updated_str}</div>
    </div>
    <div class="weather-grid">
        <div class="weather-today">
            <div class="city">Weikendorf</div>
            <div class="w-main">
                <div class="temp-big">{curr_temp}°</div>
                <div>{curr_icon}</div>
                <div class="w-meta">
                    Gefühlt {app_temp}°<br>
                    Wind {curr_wind_dir} {curr_wind} km/h
                </div>
            </div>
            <div class="hourly-row">{hourly_html}</div>
        </div>
        <div class="weather-tomorrow">
            <div class="box-label">Morgen</div>
            <div class="tom-w-main">
                {tom_icon}
                <div class="tom-temp">{tom_max}° / {tom_min}°</div>
            </div>
            <div class="tom-w-sub">
                Regen: {tom_rain}%<br>
                Wind {tom_wind_dir} {tom_wind} km/h
            </div>
        </div>
    </div>
    {allday_html}
    <div class="cal-section">
        <div class="timeline-wrap">
            {timeline_hours_html}
            {now_line_html}
            {events_blocks_html}
        </div>
        <div class="cal-tomorrow">
            <div class="cal-tom-title">Morgen</div>
            <div class="cal-tom-box">
                {tomorrow_html}
            </div>
        </div>
    </div>
    <div class="footer">{bible_quote}</div>
</body>
</html>
"""

with open("temp.html", "w", encoding="utf-8") as f:
    f.write(html)

os.makedirs("dist", exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
    page.goto("file://" + os.path.abspath("temp.html"))
    page.screenshot(path="dist/dashboard.png")
    browser.close()
