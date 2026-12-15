/* Holiday dates: Cabinet Office CSV, verified 2026-11-24; coverage 2026/2027 only.
   Regular Wednesday/Thursday closure takes priority over national holidays.
   No real-time holiday API, storage, or knowledge of temporary closures. */
(() => {
  "use strict";
  const holidayDates = new Set(["2026-01-01", "2026-01-12", "2026-02-11", "2026-02-23", "2026-03-20", "2026-04-29", "2026-05-03", "2026-05-04", "2026-05-05", "2026-05-06", "2026-07-20", "2026-08-11", "2026-09-21", "2026-09-22", "2026-09-23", "2026-10-12", "2026-11-03", "2026-11-23", "2027-01-01", "2027-01-11", "2027-02-11", "2027-02-23", "2027-03-21", "2027-03-22", "2027-04-29", "2027-05-03", "2027-05-04", "2027-05-05", "2027-07-19", "2027-08-11", "2027-09-20", "2027-09-23", "2027-10-11", "2027-11-03", "2027-11-23"]);
  const supportedYears = new Set([2026, 2027]);
  const isEnglish = () => (document.documentElement.lang || "").toLowerCase().startsWith("en");
  const nowInJapan = () => {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Tokyo", year: "numeric", month: "2-digit", day: "2-digit",
      weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23"
    }).formatToParts(new Date()).reduce((acc, part) => { acc[part.type] = part.value; return acc; }, {});
    return { year: Number(parts.year), date: `${parts.year}-${parts.month}-${parts.day}`, weekday: parts.weekday, hour: Number(parts.hour), minute: Number(parts.minute) };
  };
  const scheduleFor = (now) => {
    if (now.weekday === "Wed" || now.weekday === "Thu") return { closedDay: true };
    if (now.weekday === "Sat" || now.weekday === "Sun") return { open: 12, close: 19 };
    if (!supportedYears.has(now.year)) return { unknown: true };
    return { open: holidayDates.has(now.date) ? 12 : 13, close: 19 };
  };
  const unknownMessage = (en) => en
    ? { className: "unknown", text: "Please contact the shop to confirm today's hours. Regular holidays: Wednesdays and Thursdays." }
    : { className: "unknown", text: "本日の営業時間は店舗へご確認ください。定休日：水曜・木曜" };
  const buildMessage = () => {
    const en = isEnglish();
    let now;
    try { now = nowInJapan(); } catch (_) { return unknownMessage(en); }
    const schedule = scheduleFor(now);
    if (schedule.closedDay) return en
      ? { className: "closed", text: "Closed today. Regular holidays: Wednesdays and Thursdays." }
      : { className: "closed", text: "本日は定休日です。定休日：水曜・木曜" };
    if (schedule.unknown) return unknownMessage(en);
    const minutes = now.hour * 60 + now.minute;
    const open = minutes >= schedule.open * 60 && minutes < schedule.close * 60;
    return en
      ? { className: open ? "open" : "closed", text: `${open ? "Open now." : "Closed now."} Today's hours: ${schedule.open}:00–${schedule.close}:00.` }
      : { className: open ? "open" : "closed", text: `${open ? "現在営業中です。" : "現在営業時間外です。"}本日の営業時間：${schedule.open}:00〜${schedule.close}:00` };
  };
  const render = () => {
    const message = buildMessage();
    document.querySelectorAll("[data-opening-status]").forEach((el) => {
      el.classList.remove("open", "closed", "unknown", "is-open", "is-closed");
      el.classList.add(message.className);
      el.textContent = message.text;
    });
  };
  let timer;
  const refresh = () => {
    render();
    clearTimeout(timer);
    timer = setTimeout(refresh, 60000 - (Date.now() % 60000) + 20);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", refresh); else refresh();
  window.addEventListener("pageshow", refresh);
  window.addEventListener("pagehide", () => clearTimeout(timer));
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
})();
