# אופקי: סוכן שירות עם ניטור מלא

"אופקי" הוא סוכן שירות לקוחות של חברת הרכב "אופק רכב". הוא עונה בעברית על שאלות על דגמים, מחירים, אחריות, טיפולים וקודי התרעה, בודק תורים פנויים במוסכים ופותח פניות לנציג.

סביב הסוכן בנויה מערכת ניטור (observability): כל תור בשיחה נרשם כ־trace ב־Langfuse ונשמר במסד SQLite, ו־Pipeline הופך את הנתונים לדוח HTML עם מדדי זמן, עלות ושגיאות, ומתריע כשהביצועים נפגעים.

החברה, הלקוחות והנתונים דמיוניים.

## איך זה בנוי

```
  לקוח (chat.py / simulate.py)
            │
            ▼
   ┌─────────────────┐        traces         ┌────────────┐
   │   הסוכן          │ ────────────────────▶ │  Langfuse  │
   │  מודל + 5 כלים   │                        └─────┬──────┘
   └────────┬────────┘                              │
            │ שיחות, תורים, צעדים                     │ API
            ▼                                       ▼
   ┌─────────────────┐   extract → transform → load → report
   │ SQLite (runs/)  │ ─────────────────────────────────────▶ דוח HTML + התראה
   └─────────────────┘
```

## הסוכן

לולאה פשוטה: המודל מקבל את השיחה, מחליט אם לקרוא לכלי, מקבל את התוצאה וממשיך, עד שיש תשובה או עד `MAX_STEPS` קריאות למודל.

| כלי | מה הוא עושה |
|---|---|
| `search_docs` | חיפוש במסמכי החברה (`data/`): מפרט, אחריות, טיפולים, אביזרים |
| `get_price` | מחיר דגם לפי קוד, למשל `OF-320` |
| `lookup_warning_code` | הסבר לקוד התרעה מלוח המחוונים, למשל `E-23` |
| `check_service_slots` | תורים פנויים במוסכים בתל אביב, בחיפה ובבאר שבע |
| `open_ticket` | פתיחת פנייה במערכת השירות |

מערכת התורים ומערכת הפניות (CRM) מדומות, עם זמני המתנה ותקלות כמו במערכות אמיתיות. למשל, `open_ticket` נכשל בכ־12% מהקריאות.

### מודלים

| `LLM_BACKEND` | מה זה | מה צריך |
|---|---|---|
| `sim` (ברירת מחדל) | מודל מדומה שבוחר כלים לפי כללים. התשובות פשוטות, אבל הטוקנים, הזמנים והטעויות מתנהגים כמו של סוכן אמיתי | כלום. חינם |
| `anthropic` | Claude האמיתי (`AGENT_MODEL`, ברירת מחדל `claude-sonnet-5-5`) | `ANTHROPIC_API_KEY`, `pip install anthropic` |
| `openai` | OpenAI דרך ה־Responses API (`OPENAI_MODEL`, ברירת מחדל `gpt-6.2-sol`) | `OPENAI_API_KEY`, `pip install openai` |

העלויות מחושבות לפי המחירונים שב־[agent/pricing.py](agent/pricing.py).

## מה נמדד

### Traces ב־Langfuse

כל תור בשיחה הוא trace אחד:

```
support-turn            (agent)       קלט הלקוח, התשובה, מספר צעדים, עלות
├── llm-call            (generation)  מודל, טוקנים (כולל cache), עלות, זמן עד הטוקן הראשון
├── search_docs         (tool)        ארגומנטים ותוצאה
├── llm-call
├── open_ticket         (tool)        level=ERROR כשהכלי נכשל
└── llm-call
```

על כל observation נרשמים גם `user_id`, `session_id` (מזהה השיחה) ו־`version` (גרסת הסוכן), כך שאפשר לסנן ב־Langfuse לפי לקוח, שיחה או גרסה.

בלי מפתחות של Langfuse, אותו קוד כותב את ה־traces לקובץ `runs/spans.jsonl`, ו־`python trace_view.py` מציג אותם כעץ בטרמינל.

### מסד הנתונים

[db/schema.sql](db/schema.sql), ב־SQLite (`runs/agent.db`):

| טבלה | מה יש בה |
|---|---|
| `users` | לקוחות ופלח (פרטי, צי רכב) |
| `conversations` | שיחות. המזהה זהה ל־`session_id` ב־Langfuse |
| `messages` | ההודעות בכל תור, עם `trace_id` שמקשר ל־Langfuse |
| `steps` | כל קריאה למודל ולכלי: זמן, סטטוס, טוקנים, עלות, וטביעת ארגומנטים לזיהוי לולאות |
| `feedback` | משוב לקוחות (👍/👎) ובדיקות איכות |

### ה־Pipeline

`python pipeline.py` מריץ ארבעה שלבים:

1. **Extract** מהמסד, או ישר מה־API של Langfuse (`--source langfuse`).
2. **Transform** ([analytics/transform.py](analytics/transform.py)): p50/p95 של זמן תגובה, עלות לשיחה, שיעור שגיאות בכלים, שיעור תורים עם לולאה (אותו כלי עם אותם ארגומנטים 3 פעמים ומעלה), שיעור משוב חיובי, ופילוח לפי יום, גרסה וצעד.
3. **Load**: המדדים נכתבים לטבלאות `metrics_*` באותו מסד.
4. **Report**: דוח HTML עם גרפים, טבלאות ותובנות, ליד קובץ המסד.

בסוף נבדקת התראה: אם ה־p95 של היום האחרון גבוה פי `ALERT_FACTOR` (ברירת מחדל 2) לפחות מהחציון של הימים שלפניו, מודפסת אזהרה, למשל:

```
⚠ ALERT: p95 on 2026-11-30 is 14.2s, 2.3x the median of the previous 13 days (6.1s)
```

### הגדרות ביצועים

| הגדרה | קובץ | ערך | מה היא עושה |
|---|---|---|---|
| `SEARCH_FULL_DOCS` | `agent/tools.py` | `False` | `search_docs` מחזיר רק את הסעיפים הרלוונטיים, לא מסמכים שלמים. פחות טוקנים בכל קריאה למודל |
| `SEARCH_TOP_K` | `agent/tools.py` | `5` | כמה סעיפים החיפוש מחזיר |
| `PARALLEL_SLOT_LOOKUP` | `agent/tools.py` | `True` | בדיקת התורים פונה לשלושת הסניפים במקביל |
| `MAX_STEPS` | `agent/agent.py` | `12` | מספר הקריאות המרבי למודל בתור אחד |
| `REPEAT_GUARD` | `agent/agent.py` | `False` | עוצר קריאה לכלי שכבר נכשלה פעמיים עם אותם ארגומנטים |
| `PROMPT_CACHING` | `agent/agent.py` | `False` | cache לפרומפט המערכת ולהגדרות הכלים |

מדידות לפני ואחרי השינויים, וממצאים נוספים, נמצאים ב־[REPORT.md](REPORT.md).

## התקנה

נדרש Python 3.10 ומעלה.

```
pip install -r requirements.txt
copy .env.example .env        # Mac/Linux: cp .env.example .env
python check_setup.py
```

ב־`.env`:

```
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com     # אזור US: https://us.cloud.langfuse.com

LLM_BACKEND=sim                                  # sim | anthropic | openai
ANTHROPIC_API_KEY=
OPENAI_API_KEY=
```

המפתחות של Langfuse נמצאים בפרויקט ב־**Settings** ← **API Keys**. התוכנית החינמית (Hobby) מספיקה. הכול עובד גם בלי מפתחות, במצב offline.

`check_setup.py` בודק שהחבילות מותקנות, שהמפתחות עובדים ושיש חיבור ל־Langfuse.

## הרצה

```
python simulate.py --n 30 --fast        # 30 שיחות של לקוחות מדומים (--fast: המתנות קצרות פי 10)
python chat.py                          # צ'אט עם הסוכן מהטרמינל
python pipeline.py                      # מדדים, דוח HTML והתראה
python sql.py "select name, count(*), avg(duration_ms) from steps group by name"
python trace_view.py                    # ה־traces האחרונים, במצב offline
```

אפשרויות שימושיות:

- `simulate.py --seed 42`: אותם לקוחות ואותן שאלות בכל הרצה, כדי להשוות לפני ואחרי שינוי.
- `simulate.py --db runs/after.db`: מסד נפרד להרצה, ואז `pipeline.py --db runs/after.db`.
- `pipeline.py --source langfuse --days 14`: מדדים ישר מ־Langfuse במקום מהמסד.

### היסטוריית דמו

```
python seed_demo.py                     # 14 ימים, ל־Langfuse ול־runs/demo.db
python pipeline.py --db runs/demo.db
```

ההיסטוריה כוללת בכוונה כמה אירועים שהניטור אמור לחשוף: מעבר מגרסה v1.2 ל־v1.3 (שמחזירה מסמכים שלמים מהחיפוש), תקלה במערכת הפניות לפני 4 ימים שגורמת לסוכן להיתקע בלולאה, ותגובות איטיות מדי פעם ממערכת המוסכים או מהמודל.

### Langfuse CLI (רשות)

לקריאת הנתונים מהטרמינל, עם אותם מפתחות (נדרש Node.js):

```
npx @langfuse/cli --env .env api observations list --level ERROR --limit 5
```

## מבנה הקבצים

| קובץ / תיקייה | מה זה |
|---|---|
| `agent/agent.py` | לולאת הסוכן, והרישום ל־Langfuse של כל תור, קריאה למודל וקריאה לכלי |
| `agent/tools.py` | חמשת הכלים, ומערכות התורים והפניות המדומות |
| `agent/llm.py` | המודל המדומה, Claude ו־OpenAI |
| `agent/kb.py` | חיפוש במסמכי החברה |
| `agent/prompts.py` | פרומפט המערכת |
| `agent/pricing.py` | מחירי המודלים וחישוב עלות |
| `agent/tracing.py` | לקוח Langfuse, ומצב offline שכותב ל־`runs/spans.jsonl` |
| `agent/scenarios.py`, `agent/simulation.py` | שיחות הלקוחות המדומים והרצתן |
| `db/` | סכמת המסד ושמירת השיחות (`schema.sql`, `store.py`) |
| `analytics/` | ה־Pipeline: `extract.py`, `transform.py`, `load.py`, `report.py` |
| `data/` | מסמכי החברה: דגמים, מחירון, אחריות, טיפולים, קודי התרעה |
| `runs/` | מסדי נתונים, דוחות ו־traces מקומיים (לא נשמר ב־git) |
| `REPORT.md` | ממצאים ומדידות מהרצות של המערכת |

הקובץ `.env` נשאר רק במחשב המקומי, ולא נשמר ב־git.
