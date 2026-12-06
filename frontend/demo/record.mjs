/**
 * A recorded tour of Aero-Assistant on the made-up demonstration data (D21).
 *
 *   DEMO_PASSWORD=... node demo/record.mjs [address] [output folder]
 *
 * The app must already run with `demo-data` loaded. It writes a WebM video; see
 * demo/README.md for turning it into MP4.
 */
import { chromium } from "@playwright/test";
import { mkdirSync, renameSync } from "node:fs";
import path from "node:path";

const BASE = process.argv[2] ?? "http://localhost:8766";
const OUT = path.resolve(process.argv[3] ?? "demo/out");
const PASSWORD = process.env.DEMO_PASSWORD;
const SHOTS = process.env.DEMO_SHOTS; // a folder: also save a picture of every scene
if (!PASSWORD) throw new Error("Set DEMO_PASSWORD to the demo accounts' password.");
mkdirSync(OUT, { recursive: true });

const SIZE = { width: 1440, height: 900 };
const browser = await chromium.launch();
const context = await browser.newContext({
  viewport: SIZE,
  locale: "he-IL",
  timezoneId: "Asia/Jerusalem",
  recordVideo: { dir: OUT, size: SIZE },
});

// A visible pointer and a caption bar, put back on every page load.
await context.addInitScript(() => {
  const style = document.createElement("style");
  style.textContent = `
    #demo-cursor { position: fixed; z-index: 99999; width: 22px; height: 22px; margin: -11px 0 0 -11px;
      border-radius: 50%; background: rgba(230, 90, 20, .35); border: 2px solid #e65a14;
      pointer-events: none; transition: transform .15s; }
    #demo-cursor.down { transform: scale(.6); }
    #demo-caption { position: fixed; z-index: 99998; bottom: 28px; left: 50%; transform: translateX(-50%);
      max-width: 1000px; direction: rtl; text-align: center; font: 600 24px/1.45 system-ui, sans-serif;
      color: #fff; background: rgba(20, 22, 28, .86); padding: 14px 30px; border-radius: 16px;
      box-shadow: 0 10px 30px rgba(0,0,0,.25); pointer-events: none; opacity: 0; transition: opacity .35s; }
    #demo-caption.on { opacity: 1; }
    #demo-caption small { display: block; font-weight: 400; font-size: 18px; opacity: .85; }
    #demo-card { position: fixed; inset: 0; z-index: 99997; display: flex; flex-direction: column;
      align-items: center; justify-content: center; gap: 18px; direction: rtl; color: #fff;
      background: radial-gradient(circle at 30% 20%, #f08a3c, #b8400e 55%, #5a1d05);
      font-family: system-ui, sans-serif; text-align: center; opacity: 0; transition: opacity .6s; }
    #demo-card.on { opacity: 1; }
    #demo-card h1 { font-size: 72px; margin: 0; letter-spacing: 1px; }
    #demo-card .en { font-size: 22px; opacity: .8; letter-spacing: .5px; }
    #demo-card p { font-size: 30px; margin: 0; opacity: .95; max-width: 1000px; }
    #demo-card .plane { font-size: 90px; animation: fly 3s ease-in-out infinite; }
    @keyframes fly { 0%,100% { transform: translate(0,0) rotate(-8deg); } 50% { transform: translate(-40px,-14px) rotate(4deg); } }
  `;
  const add = () => {
    document.head.appendChild(style);
    const cursor = document.createElement("div");
    cursor.id = "demo-cursor";
    const caption = document.createElement("div");
    caption.id = "demo-caption";
    document.body.append(cursor, caption);
    const last = sessionStorage.getItem("demo-pointer");
    if (last) [cursor.style.left, cursor.style.top] = JSON.parse(last);
    addEventListener("mousemove", (e) => {
      cursor.style.left = `${e.clientX}px`;
      cursor.style.top = `${e.clientY}px`;
      sessionStorage.setItem("demo-pointer", JSON.stringify([cursor.style.left, cursor.style.top]));
    });
    addEventListener("mousedown", () => cursor.classList.add("down"));
    addEventListener("mouseup", () => cursor.classList.remove("down"));
  };
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", add);
  else add();
});

const page = await context.newPage();
const wait = (ms) => page.waitForTimeout(ms);
let scene = 0;

async function shot() {
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${String(++scene).padStart(2, "0")}.png`) });
}

/** A caption at the bottom. Reading time grows with the text. */
async function say(title, detail = "", extra = 0) {
  await page.evaluate(
    ([t, d]) => {
      const el = document.getElementById("demo-caption");
      el.innerHTML = "";
      el.append(t);
      if (d) {
        const small = document.createElement("small");
        small.textContent = d;
        el.append(small);
      }
      el.classList.add("on");
    },
    [title, detail],
  );
  await shot();
  await wait(1800 + (title.length + detail.length) * 45 + extra);
}

async function quiet() {
  await page.evaluate(() => document.getElementById("demo-caption")?.classList.remove("on"));
}

async function card(title, line, ms = 4000, english = "") {
  await page.evaluate(
    ([t, l, e]) => {
      const el = document.createElement("div");
      el.id = "demo-card";
      el.innerHTML = `<div class="plane">✈</div><h1></h1><p></p><p class="en" dir="ltr"></p>`;
      el.querySelector("h1").textContent = t;
      el.querySelector("p").textContent = l;
      el.querySelector(".en").textContent = e;
      document.body.append(el);
      requestAnimationFrame(() => el.classList.add("on"));
    },
    [title, line, english],
  );
  await wait(700);
  await shot();
  await wait(ms);
  await page.evaluate(() => {
    const el = document.getElementById("demo-card");
    el.classList.remove("on");
    setTimeout(() => el.remove(), 700);
  });
  await wait(700);
}

/** Moves the pointer there smoothly, then clicks. */
async function click(locator, pause = 500) {
  await locator.scrollIntoViewIfNeeded();
  const box = await locator.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 28 });
  await wait(250);
  await locator.click();
  await wait(pause);
}

async function type(locator, text) {
  await click(locator, 150);
  await locator.pressSequentially(text, { delay: 70 });
}

async function scroll(by, steps = 12) {
  await page.mouse.move(700, 450, { steps: 8 });
  for (let i = 0; i < steps; i++) {
    await page.mouse.wheel(0, by / steps);
    await wait(60);
  }
}

/** Opens a screen from the side menu, by its address. */
async function open(address) {
  await click(page.getByRole("navigation").locator(`a[href="${address}"]`).first(), 1400);
  await page.mouse.move(700, 450, { steps: 15 }); // over the page, so the wheel scrolls it
}

async function login(username) {
  await page.goto(`${BASE}/login`);
  await type(page.getByLabel("שם משתמש"), username);
  await type(page.getByLabel("סיסמה"), PASSWORD);
  await click(page.getByRole("button", { name: "כניסה" }), 1500);
  await page.waitForURL(`${BASE}/`);
}

async function logout() {
  await click(page.getByRole("button", { name: "התנתקות" }), 1200);
}

// The tour

await page.goto(`${BASE}/login`);
await card("Aero-Assistant", "שיבוץ צוותים למבצעי רחפנים: מהאילוצים של העובדים ועד סידור מפורסם", 4500);
await say("נכנסים כרכזת התפעול", "כל השמות והנתונים בסרטון בדויים");
await login("manager");

await say("מסך הבית: השבוע במבט אחד", "עמדות חסרות, מי שלח את השבוע הבא, וכל משמרת עם הצוות שלה", 800);

await open("/weeks/current/plan");
await say("תכנון השבוע הנוכחי, שכבר פורסם לעובדים", "לכל משמרת: כלי, אתר, שעות, מנהל משמרת, מוביל טכני וצוות");
await scroll(500);
await wait(800);
await click(page.getByText("עמודות", { exact: true }), 1200);
await say("תצוגת עמודות: כל השבוע בשורה אחת, כמו בגיליון", "עמודה לכל משמרת, בצבע של הכלי שלה");
await scroll(-500, 6);

await open("/weeks/next/demand");
await say("השבוע הבא מתחיל מדרישות הלקוח", "בוחרים אתר, והשעות מתמלאות לפי זמני הנסיעה והטיסה שלו");
await scroll(400);
await wait(600);

await open("/weeks/next/constraints");
await say("האילוצים שהעובדים שלחו", "לימודים, תור לרופא, חופשה, וימים שהם מעדיפים");
await scroll(400);
await wait(600);

await open("/weeks/next/plan");
await say("השבוע הבא עוד ריק. נריץ את השיבוץ האוטומטי");
await click(page.getByRole("button", { name: "הרץ שיבוץ" }), 900);
await say("האלגוריתם לא שובר אף כלל קשיח", "הסמכות, אילוצים, 12 שעות מנוחה, ואף אחד לא מעבר למה שביקש");
await click(page.getByRole("button", { name: "חשב אפשרויות" }), 2500);
await page.getByRole("article").first().waitFor();
await say("עד שלוש אפשרויות, זו לצד זו", "מה שונה בין האפשרויות מסומן בצהוב");
const explained = page.getByRole("article", { name: "אפשרות 1" }).getByText(/מתוך|מאוישות/).first();
const spot = await explained.boundingBox();
if (spot) await page.mouse.move(spot.x + spot.width / 2, spot.y + spot.height / 2, { steps: 30 });
await say("בכל אפשרות: הסבר קצר בעברית", "מה היא משיגה ובמה היא עדיפה. נבנה מהעובדות שנמדדו, בלי בינה מלאכותית", 1500);
for (const [number, name] of [[2, "טיוטה ב׳"], [3, "טיוטה ג׳"]]) {
  const option = page.getByRole("article", { name: `אפשרות ${number}` });
  if (!(await option.count())) continue;
  await click(option.getByRole("button", { name: "שמירה כטיוטה" }), 500);
  await type(option.getByLabel("שם הטיוטה"), name);
  await click(option.getByRole("button", { name: "שמירה" }), 1200);
  if (number === 2) await say("שומרים אפשרויות כטיוטות, בלי להחיל אותן");
}
await click(page.getByRole("button", { name: /החל את אפשרות 1/ }), 2500);
await say("אפשרות 1 הוחלה ונשמרה", "העמדות שנשארו חסרות מסומנות, ולידן מי שאפשר לשאול");
await scroll(500);
await wait(1500);
await page.keyboard.press("Escape");
await wait(1000);
await scroll(-2000, 6);
await say("הסידור החדש בתכנון השבועי", "אזהרות על נהגים, מנוחה קצרה או רכב כפול מופיעות כאן");
await scroll(700);
await wait(1200);
await scroll(-700, 6);

await click(page.getByRole("button", { name: "טיוטות" }), 1200);
await say("טיוטות: אפשר לחזור לכל גרסה ששמרנו ולהשוות עד שלוש");
const boxes = page.getByRole("dialog").getByRole("checkbox");
if (await boxes.count()) {
  await click(boxes.nth(0), 400);
  if ((await boxes.count()) > 1) await click(boxes.nth(1), 400);
  await click(page.getByRole("dialog").getByRole("button", { name: /הצגת הטיוטה|השוואת הטיוטות/ }), 1800);
  await say("השוואה בין טיוטות: לפני ההחלה רואים בדיוק מה ישתנה", "מי יוסר, מי ישובץ, וכל המדדים", 1000);
  await scroll(500);
  await wait(1500);
}
await page.keyboard.press("Escape");
await wait(800);

await open("/sites");
await say("אתרים: לכל אתר זמני נסיעה, טיסה וסיום", "מהם מחושבות שעות המשמרת");
await open("/vehicles");
await say("רכבים: רישיון נדרש וקילומטראז׳", "עובדים מדווחים קילומטרים, ומנהל מאשר");
await open("/tools");
await say("כלים והסמכות: 2C ו־3B, ואפשר להוסיף עוד");
await open("/calendar");
await say("לוח שנה: היעדרויות מאושרות ואירועים כלליים", "תרגיל בטיחות, ישיבת צוות שבועית");
await open("/users");
await say("משתמשים: תפקיד, הסמכות, חוזה, חסימה והשבתה", "כל פעולה רגישה נרשמת ביומן");
await open("/audit-log");
await say("יומן הפעולות: מי עשה מה ומתי");

await open("/profile");
await scroll(600);
await say("סוכן אישי: כל עובד יכול לחבר סוכן AI משלו (MCP)", "הסוכן מקבל רק את ההרשאות של העובד. פרסום ומחיקה מחכים לאישור", 800);
await scroll(-600, 6);

await logout();
await say("ועכשיו מצד העובד");
await login("worker3");
await say("עובד רואה רק את הנתונים שלו ואת הסידור שפורסם");
await open("/weeks/current/mine");
await say("המשמרות שלי, עם כל פרטי המשמרת");
await open("/me/weeks/next");
await say("כאן העובד מזין אילוצים וימים מועדפים, ושולח את השבוע");
await scroll(400);
await wait(1000);
await open("/weeks/current/roster");
await say("והסידור המפורסם של כל הצוות", "השבוע הבא יופיע רק אחרי שהרכזת תפרסם אותו");
await quiet();

await card("Aero-Assistant", "אלגוריתם שיבוץ משלנו, כללים קשיחים שלא נשברים, וסידור שכל אחד מבין", 5500, "FastAPI · PostgreSQL · React · PWA · MCP · compared with OR-Tools CP-SAT");

const video = page.video();
await context.close();
await browser.close();
const final = path.join(OUT, "aero-assistant-demo.webm");
renameSync(await video.path(), final);
console.log(final);
