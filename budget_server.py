"""
雲記帳 / 訂閱管理 app 後端。
FastAPI + SQLite，單人用，不追求花俏，追求好用、不會忘記扣款。
"""
import sqlite3
import calendar
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "budget.db"
STATIC_DIR = BASE_DIR / "static"

app = FastAPI()


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS recurring_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            amount REAL NOT NULL,
            cycle TEXT NOT NULL DEFAULT 'monthly',       -- monthly / yearly
            next_date TEXT NOT NULL,                     -- YYYY-MM-DD，下次扣款/到期日
            category TEXT DEFAULT '',
            item_type TEXT NOT NULL DEFAULT 'subscription', -- subscription / fixed
            remind_days_before INTEGER NOT NULL DEFAULT 3,
            note TEXT DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,                           -- YYYY-MM-DD
            amount REAL NOT NULL,
            category TEXT DEFAULT '',
            note TEXT DEFAULT '',
            kind TEXT NOT NULL DEFAULT 'expense',          -- expense / income
            recurring_id INTEGER,
            FOREIGN KEY (recurring_id) REFERENCES recurring_items(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );

        CREATE TABLE IF NOT EXISTS manual_reserves (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            amount REAL NOT NULL,
            for_month TEXT NOT NULL,          -- YYYY-MM，這筆是為哪個月預留的
            note TEXT DEFAULT ''
        );
        """
    )
    # 分類第一次啟動時給預設值，之後就完全交給使用者自己編輯，不會再被覆蓋
    existing = conn.execute("SELECT COUNT(*) AS c FROM categories").fetchone()
    if existing["c"] == 0:
        default_categories = ["飲食", "交通", "訂閱", "娛樂", "購物", "醫療", "居住", "人情", "其他"]
        conn.executemany(
            "INSERT OR IGNORE INTO categories (name) VALUES (?)",
            [(c,) for c in default_categories],
        )
    conn.commit()
    conn.close()


def add_months(d: date, n: int) -> date:
    month_index = d.month - 1 + n
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def advance_date(d: date, cycle: str) -> date:
    if cycle == "yearly":
        return add_months(d, 12)
    return add_months(d, 1)


# ---------- 資料模型 ----------

class RecurringIn(BaseModel):
    name: str
    amount: float
    cycle: str = "monthly"          # monthly / yearly
    next_date: str                  # YYYY-MM-DD
    category: str = ""
    item_type: str = "subscription"  # subscription / fixed
    remind_days_before: int = 3
    note: str = ""


class RecurringUpdate(BaseModel):
    name: Optional[str] = None
    amount: Optional[float] = None
    cycle: Optional[str] = None
    next_date: Optional[str] = None
    category: Optional[str] = None
    item_type: Optional[str] = None
    remind_days_before: Optional[int] = None
    note: Optional[str] = None
    active: Optional[bool] = None


class TransactionIn(BaseModel):
    date: str                       # YYYY-MM-DD
    amount: float
    category: str = ""
    note: str = ""
    kind: str = "expense"           # expense / income


class TransactionUpdate(BaseModel):
    date: Optional[str] = None
    amount: Optional[float] = None
    category: Optional[str] = None
    note: Optional[str] = None
    kind: Optional[str] = None


class CategoryIn(BaseModel):
    name: str


class BalanceIn(BaseModel):
    starting_amount: float
    starting_date: str  # YYYY-MM-DD


class ManualReserveIn(BaseModel):
    name: str
    amount: float
    for_month: str  # YYYY-MM
    note: str = ""


def compute_current_balance(conn) -> Optional[dict]:
    """讀 settings 裡存的起始餘額，加上起始日之後的收支變化，算出目前餘額。
    沒設定過就回傳 None，前端看到 None 就不顯示這個區塊。"""
    row = conn.execute("SELECT value FROM settings WHERE key = 'balance_starting_amount'").fetchone()
    date_row = conn.execute("SELECT value FROM settings WHERE key = 'balance_starting_date'").fetchone()
    if not row or not date_row:
        return None
    starting_amount = float(row["value"])
    starting_date = date_row["value"]
    since = conn.execute(
        "SELECT kind, amount FROM transactions WHERE date >= ?", (starting_date,)
    ).fetchall()
    income = sum(r["amount"] for r in since if r["kind"] == "income")
    expense = sum(r["amount"] for r in since if r["kind"] == "expense")
    current = starting_amount + income - expense
    return {
        "starting_amount": starting_amount,
        "starting_date": starting_date,
        "current_balance": round(current, 2),
    }


# ---------- 前端 ----------

@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/tunnel-url")
def tunnel_url():
    url_file = BASE_DIR / "cloudflared_url.txt"
    if url_file.exists():
        url = url_file.read_text().strip()
        if url:
            return {"url": url}
    return {"url": None}


@app.get("/manifest.json")
def manifest():
    return JSONResponse({
        "name": "雲記帳",
        "short_name": "記帳",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#FFF7E3",
        "theme_color": "#FFF7E3",
        "icons": [
            {"src": "/icon_192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/icon.png", "sizes": "512x512", "type": "image/png"},
        ]
    })


@app.get("/icon.png")
def icon():
    return FileResponse(str(STATIC_DIR / "icon.png"), media_type="image/png")


@app.get("/icon_192.png")
def icon_192():
    return FileResponse(str(STATIC_DIR / "icon_192.png"), media_type="image/png")


# ---------- 訂閱 / 固定支出 ----------

@app.get("/api/recurring")
def list_recurring(include_inactive: bool = False):
    conn = get_db()
    if include_inactive:
        rows = conn.execute(
            "SELECT * FROM recurring_items ORDER BY next_date ASC"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM recurring_items WHERE active = 1 ORDER BY next_date ASC"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/recurring")
def create_recurring(item: RecurringIn):
    conn = get_db()
    cur = conn.execute(
        """INSERT INTO recurring_items
           (name, amount, cycle, next_date, category, item_type, remind_days_before, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (item.name, item.amount, item.cycle, item.next_date, item.category,
         item.item_type, item.remind_days_before, item.note),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return {"id": new_id}


@app.put("/api/recurring/{item_id}")
def update_recurring(item_id: int, item: RecurringUpdate):
    conn = get_db()
    existing = conn.execute("SELECT * FROM recurring_items WHERE id = ?", (item_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(404, "找不到這筆資料")

    fields = item.model_dump(exclude_unset=True)
    if not fields:
        conn.close()
        return dict(existing)

    if "active" in fields:
        fields["active"] = 1 if fields["active"] else 0

    set_clause = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [item_id]
    conn.execute(f"UPDATE recurring_items SET {set_clause} WHERE id = ?", values)
    conn.commit()
    updated = conn.execute("SELECT * FROM recurring_items WHERE id = ?", (item_id,)).fetchone()
    conn.close()
    return dict(updated)


@app.delete("/api/recurring/{item_id}")
def delete_recurring(item_id: int):
    conn = get_db()
    conn.execute("DELETE FROM recurring_items WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


@app.post("/api/recurring/{item_id}/paid")
def mark_paid(item_id: int):
    """標記這筆已扣款/已繳，順便自動記一筆帳，並把 next_date 往下一期推。"""
    conn = get_db()
    item = conn.execute("SELECT * FROM recurring_items WHERE id = ?", (item_id,)).fetchone()
    if not item:
        conn.close()
        raise HTTPException(404, "找不到這筆資料")

    today_str = date.today().isoformat()
    conn.execute(
        """INSERT INTO transactions (date, amount, category, note, kind, recurring_id)
           VALUES (?, ?, ?, ?, 'expense', ?)""",
        (today_str, item["amount"], item["category"], f"[自動記錄] {item['name']}", item_id),
    )

    old_next = datetime.strptime(item["next_date"], "%Y-%m-%d").date()
    new_next = advance_date(old_next, item["cycle"])
    conn.execute(
        "UPDATE recurring_items SET next_date = ? WHERE id = ?",
        (new_next.isoformat(), item_id),
    )
    conn.commit()
    conn.close()
    return {"ok": True, "next_date": new_next.isoformat()}


# ---------- 記帳 ----------

@app.get("/api/transactions")
def list_transactions(month: Optional[str] = None):
    conn = get_db()
    if month:
        rows = conn.execute(
            "SELECT * FROM transactions WHERE date LIKE ? ORDER BY date DESC, id DESC",
            (f"{month}%",),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM transactions ORDER BY date DESC, id DESC LIMIT 200"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/transactions")
def create_transaction(tx: TransactionIn):
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO transactions (date, amount, category, note, kind) VALUES (?, ?, ?, ?, ?)",
        (tx.date, tx.amount, tx.category, tx.note, tx.kind),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return {"id": new_id}


@app.put("/api/transactions/{tx_id}")
def update_transaction(tx_id: int, tx: TransactionUpdate):
    conn = get_db()
    existing = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(404, "找不到這筆資料")

    fields = tx.model_dump(exclude_unset=True)
    if not fields:
        conn.close()
        return dict(existing)

    set_clause = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [tx_id]
    conn.execute(f"UPDATE transactions SET {set_clause} WHERE id = ?", values)
    conn.commit()
    updated = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
    conn.close()
    return dict(updated)


@app.delete("/api/transactions/{tx_id}")
def delete_transaction(tx_id: int):
    conn = get_db()
    conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


# ---------- 分類 ----------

@app.get("/api/categories")
def list_categories():
    conn = get_db()
    rows = conn.execute("SELECT * FROM categories ORDER BY id ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/categories")
def create_category(cat: CategoryIn):
    name = cat.name.strip()
    if not name:
        raise HTTPException(400, "分類名稱不能是空的")
    conn = get_db()
    try:
        cur = conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        raise HTTPException(400, "這個分類已經有了")
    new_id = cur.lastrowid
    conn.close()
    return {"id": new_id, "name": name}


@app.delete("/api/categories/{cat_id}")
def delete_category(cat_id: int):
    conn = get_db()
    conn.execute("DELETE FROM categories WHERE id = ?", (cat_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


# ---------- 餘額 ----------

@app.get("/api/balance")
def get_balance():
    conn = get_db()
    result = compute_current_balance(conn)
    conn.close()
    return result or {"starting_amount": None, "starting_date": None, "current_balance": None}


@app.post("/api/balance")
def set_balance(b: BalanceIn):
    conn = get_db()
    conn.execute(
        "INSERT INTO settings (key, value) VALUES ('balance_starting_amount', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(b.starting_amount),),
    )
    conn.execute(
        "INSERT INTO settings (key, value) VALUES ('balance_starting_date', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (b.starting_date,),
    )
    conn.commit()
    result = compute_current_balance(conn)
    conn.close()
    return result


# ---------- 手動預留項目 ----------

@app.get("/api/reserves")
def list_reserves(month: Optional[str] = None):
    conn = get_db()
    if month:
        rows = conn.execute(
            "SELECT * FROM manual_reserves WHERE for_month = ? ORDER BY id ASC", (month,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM manual_reserves ORDER BY for_month ASC, id ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/reserves")
def create_reserve(item: ManualReserveIn):
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO manual_reserves (name, amount, for_month, note) VALUES (?, ?, ?, ?)",
        (item.name, item.amount, item.for_month, item.note),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return {"id": new_id}


@app.delete("/api/reserves/{item_id}")
def delete_reserve(item_id: int):
    conn = get_db()
    conn.execute("DELETE FROM manual_reserves WHERE id = ?", (item_id,))
    conn.commit()
    conn.close()
    return {"ok": True}


# ---------- 匯出 ----------

@app.get("/api/export/csv")
def export_csv():
    import csv
    import io

    conn = get_db()
    rows = conn.execute("SELECT * FROM transactions ORDER BY date ASC, id ASC").fetchall()
    conn.close()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["日期", "類型", "分類", "金額", "備註"])
    for r in rows:
        writer.writerow([
            r["date"],
            "收入" if r["kind"] == "income" else "支出",
            r["category"] or "未分類",
            r["amount"],
            r["note"] or "",
        ])

    import urllib.parse
    filename = f"記帳紀錄_{date.today().isoformat()}.csv"
    # Content-Disposition header 只能放 ASCII，中文檔名要用 RFC 5987 的 filename* 寫法，
    # 另外給一個純英文的 fallback 檔名給不支援的瀏覽器
    encoded_filename = urllib.parse.quote(filename)
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),  # utf-8-sig 自動帶 BOM，Excel 開中文不會亂碼
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=\"export.csv\"; filename*=UTF-8''{encoded_filename}"
        },
    )


# ---------- 儀表板 ----------

@app.get("/api/dashboard")
def dashboard():
    conn = get_db()
    today = date.today()
    month_prefix = today.strftime("%Y-%m")

    month_rows = conn.execute(
        "SELECT kind, amount, category FROM transactions WHERE date LIKE ?",
        (f"{month_prefix}%",),
    ).fetchall()

    month_expense = sum(r["amount"] for r in month_rows if r["kind"] == "expense")
    month_income = sum(r["amount"] for r in month_rows if r["kind"] == "income")

    category_totals = {}
    for r in month_rows:
        if r["kind"] != "expense":
            continue
        cat = r["category"] or "未分類"
        category_totals[cat] = category_totals.get(cat, 0) + r["amount"]

    week_later = (today + timedelta(days=7)).isoformat()
    upcoming = conn.execute(
        """SELECT * FROM recurring_items
           WHERE active = 1 AND next_date <= ?
           ORDER BY next_date ASC""",
        (week_later,),
    ).fetchall()

    active_recurring = conn.execute(
        "SELECT * FROM recurring_items WHERE active = 1"
    ).fetchall()
    # 固定支出總額：每月扣款直接算，每年扣款換算成月均攤，讓妳看到「平均每個月要準備多少」
    fixed_monthly_total = sum(
        r["amount"] if r["cycle"] == "monthly" else r["amount"] / 12
        for r in active_recurring
    )

    # 這個月要扣款的項目：跟下個月同一套邏輯，只是區間往前一個月。
    # manual_reserves 本來就是用 for_month 存的，上個月幫「這個月」存的預留項目，
    # 不用搬動任何資料，時間到了自然就落進這個區間，不用額外寫遷移邏輯。
    current_month_start = today.replace(day=1)
    current_month_end = add_months(current_month_start, 1)
    current_month_items = [
        dict(r) for r in active_recurring
        if current_month_start.isoformat() <= r["next_date"] < current_month_end.isoformat()
    ]
    current_month_key = current_month_start.strftime("%Y-%m")
    current_manual_reserve_items = [
        dict(r) for r in conn.execute(
            "SELECT * FROM manual_reserves WHERE for_month = ? ORDER BY id ASC", (current_month_key,)
        ).fetchall()
    ]
    current_month_reserve_total = (
        sum(item["amount"] for item in current_month_items)
        + sum(item["amount"] for item in current_manual_reserve_items)
    )

    # 下個月要扣款的項目：抓 next_date 落在「下個月」這個區間的
    next_month_start = add_months(today.replace(day=1), 1)
    next_month_end = add_months(today.replace(day=1), 2)
    next_month_items = [
        dict(r) for r in active_recurring
        if next_month_start.isoformat() <= r["next_date"] < next_month_end.isoformat()
    ]
    next_month_key = next_month_start.strftime("%Y-%m")
    manual_reserve_items = [
        dict(r) for r in conn.execute(
            "SELECT * FROM manual_reserves WHERE for_month = ? ORDER BY id ASC", (next_month_key,)
        ).fetchall()
    ]
    next_month_total = (
        sum(item["amount"] for item in next_month_items)
        + sum(item["amount"] for item in manual_reserve_items)
    )

    balance = compute_current_balance(conn)

    conn.close()
    return {
        "month": month_prefix,
        "month_expense": round(month_expense, 2),
        "month_income": round(month_income, 2),
        "category_totals": category_totals,
        "upcoming": [dict(r) for r in upcoming],
        "today": today.isoformat(),
        "fixed_monthly_total": round(fixed_monthly_total, 2),
        "current_month_items": current_month_items,
        "current_manual_reserve_items": current_manual_reserve_items,
        "current_month_reserve_total": round(current_month_reserve_total, 2),
        "current_month_key": current_month_key,
        "next_month_items": next_month_items,
        "manual_reserve_items": manual_reserve_items,
        "next_month_total": round(next_month_total, 2),
        "next_month_key": next_month_key,
        "balance": balance,
    }


init_db()
