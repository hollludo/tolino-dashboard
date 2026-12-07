import os
import datetime
import urllib.request
import json
import re
from zoneinfo import ZoneInfo
import icalendar
import recurring_ical_events

# --- KONFIGURATION ---
TZ = ZoneInfo("Europe/Vienna")
LATITUDE = 48.3500   # Weikendorf
LONGITUDE = 16.7667
START_HOUR = 7       # Zeitstrahl 07:00 bis 20:00
END_HOUR = 20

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

def weather_svg(code, size=36):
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

# --- 1. WETTER ---
curr_temp, app_temp, curr_wind, curr_wind_dir, curr_icon = "--", "--", "--", "", weather_svg(2, 42)
hourly_cells = ""
tom_max, tom_min, tom_rain, tom_wind, tom_wind_dir, tom_icon = "--", "--", "--", "--", "", weather_svg(2, 28)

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
    curr_icon = weather_svg(weather["current"]["weather_code"], 42)

    base_idx = now.hour
    for offset in range(1, 14, 3):
        idx = base_idx + offset
        if idx < len(weather["hourly"]["time"]):
            h_time = weather["hourly"]["time"][idx].split("T")[1][:5]
            h_temp = round(weather["hourly"]["temperature_2m"][idx])
            h_rain = weather["hourly"]["precipitation_probability"][idx]
            h_icon = weather_svg(weather["hourly"]["weather_code"][idx], 20)
            hourly_cells += f'<td>{h_icon}<br><b>{h_temp}°</b> <span class="sm">({h_rain}%)</span><br><span class="sm">{h_time}</span></td>'

    tom_max = round(weather["daily"]["temperature_2m_max"][1])
    tom_min = round(weather["daily"]["temperature_2m_min"][1])
    tom_rain = weather["daily"]["precipitation_probability_max"][1]
    tom_wind = round(weather["daily"]["wind_speed_10m_max"][1])
    tom_wind_dir = wind_dir_text(weather["daily"]["wind_direction_10m_dominant"][1])
    tom_icon = weather_svg(weather["daily"]["weather_code"][1], 28)
except Exception as e:
    print("Wetter-Fehler:", e)

# --- 2. GOOGLE KALENDER (ZEITZONENSICHER MIT BEREICHSABFRAGE) ---
ics_url = os.environ.get("GCAL_ICS_URL", "")
today_timed = []
today_allday = []
tomorrow_events = []
cal_status = "Kein Link"

def to_local_dt(dt_val):
    if isinstance(dt_val, datetime.datetime):
        if dt_val.tzinfo is None:
            return dt_val.replace(tzinfo=TZ)
        return dt_val.astimezone(TZ)
    return None

if ics_url.strip():
    try:
        raw_ics = safe_fetch(ics_url)
        cal = icalendar.Calendar.from_ical(raw_ics)
        total_vevents = len(cal.walk("VEVENT"))

        t_start = datetime.datetime(today.year, today.month, today.day, 0, 0, 0, tzinfo=TZ)
        t_end = datetime.datetime(today.year, today.month, today.day, 23, 59, 59, tzinfo=TZ)
        tom_start = datetime.datetime(tomorrow.year, tomorrow.month, tomorrow.day, 0, 0, 0, tzinfo=TZ)
        tom_end = datetime.datetime(tomorrow.year, tomorrow.month, tomorrow.day, 23, 59, 59, tzinfo=TZ)

        evs_today = recurring_ical_events.of(cal).between(t_start, t_end)
        evs_tomorrow = recurring_ical_events.of(cal).between(tom_start, tom_end)

        for ev in evs_today:
            summary = str(ev.get("SUMMARY", "")).strip() or "Gebucht / Privat"
            dtstart = ev.get("DTSTART").dt
            dtend = ev.get("DTEND").dt if ev.get("DTEND") else dtstart
            st = to_local_dt(dtstart)
            if st is not None:
                en = to_local_dt(dtend) or (st + datetime.timedelta(hours=1))
                today_timed.append((st, en, summary))
            else:
                today_allday.append(summary)

        for ev in evs_tomorrow:
            summary = str(ev.get("SUMMARY", "")).strip() or "Gebucht / Privat"
            dtstart = ev.get("DTSTART").dt
            st = to_local_dt(dtstart)
            if st is not None:
                tomorrow_events.append((st.strftime("%H:%M"), summary))
            else:
                tomorrow_events.append(("Ganztägig", summary))

        cal_status = f"{len(today_timed)+len(today_allday)} heute ({total_vevents} ges.)"
    except Exception as e:
        cal_status = "Fehler"
        today_allday.append(f"Kalender-Fehler: {str(e)[:40]}")

today_timed.sort(key=lambda x: x[0])
tomorrow_events.sort(key=lambda x: x[0])

# Termine außerhalb des Zeitstrahls nicht verschlucken, sondern oben anzeigen
out_of_range = []
visible_timed = []
for st, en, summary in today_timed:
    if en.hour < START_HOUR or st.hour >= END_HOUR:
        out_of_range.append(f"{st.strftime('%H:%M')} {summary}")
    else:
        visible_timed.append((st, en, summary))

banner_items = today_allday + out_of_range
allday_html = ""
if banner_items:
    allday_html = f'<div class="banner"><b>Ganztägig / Randzeit:</b> {" | ".join(banner_items[:4])}</div>'

total_mins = (END_HOUR - START_HOUR) * 60
timeline_hours_html = ""
for h in range(START_HOUR, END_HOUR + 1):
    top_pct = ((h - START_HOUR) * 60.0 / total_mins) * 100.0
    timeline_hours_html += f'<div class="hline" style="top:{top_pct:.2f}%;"><span>{h:02d}:00</span></div>'

now_mins = (now.hour - START_HOUR) * 60 + now.minute
now_line_html = ""
if 0 <= now_mins <= total_mins:
    now_pct = (now_mins * 100.0) / total_mins
    now_line_html = f'<div class="nowline" style="top:{now_pct:.2f}%;"><div class="nowdot"></div></div>'

events_blocks_html = ""
for st, en, summary in visible_timed:
    s_mins = max(0, (st.hour - START_HOUR) * 60 + st.minute)
    e_mins = min(total_mins, (en.hour - START_HOUR) * 60 + en.minute)
    dur_mins = max(25, e_mins - s_mins)
    top_pct = (s_mins * 100.0) / total_mins
    height_pct = (dur_mins * 100.0) / total_mins
    events_blocks_html += f'<div class="ev" style="top:{top_pct:.2f}%;height:{height_pct:.2f}%;"><b>{st.strftime("%H:%M")}</b> {summary}</div>'

if not visible_timed and not banner_items:
    events_blocks_html += '<div class="empty-today">Heute keine Termine im Kalender</div>'

tomorrow_html = ""
for t_time, t_sum in tomorrow_events[:7]:
    tomorrow_html += f'<div class="tev"><b>{t_time}</b><br>{t_sum}</div>'
if not tomorrow_html:
    tomorrow_html = '<div class="sm" style="margin-top:12px;text-align:center;">Morgen keine Termine</div>'

# --- 3. BIBELSPRUCH ---
bible_quote = "„Der Herr ist mein Hirte, nichts wird mir fehlen.“ – Ps 23,1"
try:
    rss_xml = safe_fetch("https://feed.evangeliumtagfuertag.org/v2/rss.php?language=DE&type=reading").decode("utf-8")
    match = re.search(r"&lt;b&gt;(.*?)&lt;/b&gt;", rss_xml)
    if match:
        clean_verse = re.sub(r"<.*?>", "", match.group(1)).strip()
        if len(clean_verse) > 15:
            bible_quote = f"„{clean_verse}“"
except Exception:
    pass

# --- 4. DIREKTES RESPONSIVES HTML FÜR ANDROID 4.4 / TOLINO ---
weekdays = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
months = ["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sep.", "Okt.", "Nov.", "Dez."]
date_str = f"{weekdays[today.weekday()]}, {today.day}. {months[today.month - 1]}"
updated_str = now.strftime("%H:%M")

html = f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<meta http-equiv="refresh" content="600">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; color: #000; font-family: sans-serif; }}
  html, body {{ width: 100%; height: 100%; background: #fff; overflow: hidden; }}
  table.layout {{ width: 100%; height: 100%; border-collapse: collapse; table-layout: fixed; }}
  td {{ vertical-align: top; }}
  .pad {{ padding: 8px 12px; }}
  .header {{ border-bottom: 2px solid #000; padding-bottom: 4px; }}
  .date {{ font-size: 24px; font-weight: bold; }}
  .upd {{ font-size: 11px; text-align: right; vertical-align: bottom; }}
  .city {{ font-size: 16px; font-weight: bold; margin-bottom: 2px; }}
  .temp-big {{ font-size: 38px; font-weight: bold; line-height: 1; }}
  .sm {{ font-size: 11px; }}
  .hourly {{ width: 100%; border-top: 1px solid #999; margin-top: 6px; padding-top: 4px; text-align: center; font-size: 12px; }}
  .box {{ border: 2px solid #000; border-radius: 8px; padding: 6px 8px; }}
  .box-title {{ font-size: 12px; font-weight: bold; text-transform: uppercase; text-align: center; border-bottom: 1px solid #000; padding-bottom: 3px; margin-bottom: 4px; }}
  .banner {{ background: #eee; border: 1px solid #000; border-radius: 4px; padding: 3px 6px; font-size: 12px; margin: 0 12px; }}
  .tl-cell {{ height: 100%; padding: 8px 12px; }}
  .tl-outer {{ position: relative; width: 100%; height: 100%; min-height: 240px; }}
  .tl-wrap {{ position: absolute; top: 4px; bottom: 8px; left: 42px; right: 0; border-left: 1px solid #888; }}
  .hline {{ position: absolute; left: 0; right: 0; border-top: 1px solid #ccc; }}
  .hline span {{ position: absolute; left: -42px; top: -7px; width: 38px; text-align: right; font-size: 11px; }}
  .nowline {{ position: absolute; left: -4px; right: 0; border-top: 2px dashed #000; z-index: 10; }}
  .nowdot {{ position: absolute; left: -4px; top: -5px; width: 8px; height: 8px; background: #000; border-radius: 50%; }}
  .ev {{ position: absolute; left: 5px; right: 2px; background: #eaeaea; border: 1.5px solid #000; border-left: 5px solid #000; border-radius: 4px; padding: 2px 5px; font-size: 12px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; z-index: 5; }}
  .empty-today {{ position: absolute; top: 45%; left: 10px; right: 10px; text-align: center; font-size: 13px; color: #555; }}
  .tev {{ border-left: 3px solid #000; padding-left: 6px; margin-bottom: 7px; font-size: 12px; line-height: 1.25; }}
  .footer {{ border-top: 2px solid #000; padding: 6px 12px; text-align: center; font-family: Georgia, serif; font-size: 13px; font-style: italic; }}
</style>
</head>
<body>
<table class="layout">
  <tr style="height:1%;">
    <td colspan="2" class="pad">
      <table style="width:100%;" class="header">
        <tr>
          <td class="date">{date_str}</td>
          <td class="upd">Stand {updated_str} &bull; Kal: {cal_status}</td>
        </tr>
      </table>
    </td>
  </tr>
  <tr style="height:1%;">
    <td style="width:65%;" class="pad">
      <div class="city">Weikendorf</div>
      <table style="width:100%;">
        <tr>
          <td style="width:1%;white-space:nowrap;padding-right:8px;" class="temp-big">{curr_temp}°</td>
          <td style="width:1%;padding-right:8px;">{curr_icon}</td>
          <td class="sm" style="vertical-align:middle;line-height:1.35;">Gefühlt {app_temp}°<br>Wind {curr_wind_dir} {curr_wind} km/h</td>
        </tr>
      </table>
      <table class="hourly"><tr>{hourly_cells}</tr></table>
    </td>
    <td style="width:35%;" class="pad">
      <div class="box" style="text-align:center;">
        <div class="box-title">Wetter Morgen</div>
        <div style="margin:4px 0;">{tom_icon} <b style="font-size:17px;vertical-align:middle;">{tom_max}°/{tom_min}°</b></div>
        <div class="sm">Regen {tom_rain}%<br>Wind {tom_wind_dir} {tom_wind} km/h</div>
      </div>
    </td>
  </tr>
  {"<tr style='height:1%;'><td colspan='2'>" + allday_html + "</td></tr>" if allday_html else ""}
  <tr>
    <td style="width:65%;" class="tl-cell">
      <div class="tl-outer">
        <div class="tl-wrap">
          {timeline_hours_html}
          {now_line_html}
          {events_blocks_html}
        </div>
      </div>
    </td>
    <td style="width:35%;" class="pad">
      <div class="box" style="height:100%;">
        <div class="box-title">Morgen</div>
        {tomorrow_html}
      </div>
    </td>
  </tr>
  <tr style="height:1%;">
    <td colspan="2" class="footer">{bible_quote}</td>
  </tr>
</table>
</body>
</html>
"""

os.makedirs("dist", exist_ok=True)
with open("dist/index.html", "w", encoding="utf-8") as f:
    f.write(html)
