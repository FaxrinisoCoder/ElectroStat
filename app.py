from flask import Flask, jsonify, render_template
import sqlite3
import os
import random

app = Flask(__name__)
DB_PATH = "electricity.db"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()

    # Jadvallar yaratish
    c.executescript("""
        CREATE TABLE IF NOT EXISTS abonent (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ism TEXT NOT NULL,
            tur TEXT NOT NULL CHECK(tur IN ('aholi', 'korxona')),
            manzil TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS oylik_istemol (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            abonent_id INTEGER NOT NULL,
            oy INTEGER NOT NULL CHECK(oy BETWEEN 1 AND 12),
            yil INTEGER NOT NULL,
            kvt_soat REAL NOT NULL,
            FOREIGN KEY (abonent_id) REFERENCES abonent(id)
        );

        CREATE TABLE IF NOT EXISTS tekshiruv_buyruqlari (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            abonent_id INTEGER NOT NULL,
            oy INTEGER NOT NULL,
            yil INTEGER NOT NULL,
            kvt_soat REAL NOT NULL,
            ortiq_foiz REAL NOT NULL,
            yaratilgan_vaqt TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)

    # O'sish foizini hisoblovchi funksiya (SQLite UDF)
    def osish_foizi(abonent_id, oy, yil, kvt_soat):
        try:
            inner = sqlite3.connect(DB_PATH)
            row = inner.execute(
                "SELECT kvt_soat FROM oylik_istemol WHERE abonent_id=? AND oy=? AND yil=?",
                (abonent_id, oy, yil - 1)
            ).fetchone()
            inner.close()
            if row and row[0]:
                return round(((kvt_soat - row[0]) / row[0]) * 100, 2)
            return None
        except:
            return None

    conn.create_function("osish_foizi", 4, osish_foizi)

    # Trigger yaratish (tekshiruv buyrug'i)
    c.executescript("""
        DROP TRIGGER IF EXISTS istemol_tekshirish;

        CREATE TRIGGER istemol_tekshirish
        AFTER INSERT ON oylik_istemol
        BEGIN
            INSERT INTO tekshiruv_buyruqlari (abonent_id, oy, yil, kvt_soat, ortiq_foiz)
            SELECT
                NEW.abonent_id,
                NEW.oy,
                NEW.yil,
                NEW.kvt_soat,
                ROUND(((NEW.kvt_soat - avg_val) / avg_val) * 100, 2)
            FROM (
                SELECT AVG(kvt_soat) as avg_val FROM oylik_istemol
                WHERE oy = NEW.oy AND yil = NEW.yil
            )
            WHERE avg_val IS NOT NULL
              AND NEW.kvt_soat > avg_val * 1.3;
        END;
    """)

    # Demo ma'lumotlar (agar jadval bo'sh bo'lsa)
    existing = c.execute("SELECT COUNT(*) FROM abonent").fetchone()[0]
    if existing == 0:
        aholi_nomlari = [
            ("Karimov Jasur", "Toshkent, Yunusobod, 14-uy"),
            ("Rahimova Malika", "Samarqand, Registon, 7-uy"),
            ("Toshmatov Bekzod", "Namangan, Navoi, 3-uy"),
            ("Yusupova Dilnoza", "Buxoro, Markaziy, 21-uy"),
            ("Hasanov Sardor", "Andijon, Asaka, 9-uy"),
            ("Mirzayeva Shahlo", "Farg'ona, Bag'ishamol, 5-uy"),
            ("Qodirov Ulugbek", "Qo'qon, Amir Temur, 12-uy"),
            ("Nazarova Gulnora", "Nukus, Dostlik, 18-uy"),
        ]
        korxona_nomlari = [
            ("Toshkent Tekstil MChJ", "Toshkent, Sergeli, Sanoat zonas"),
            ("Samarqand Metallurg AJ", "Samarqand, Sanoat, 1-blok"),
            ("Andijon Plastik Zavod", "Andijon, Asaka tum., 5-km"),
            ("Farg'ona Neftni Qayta Ishlash", "Farg'ona, Zavod yo'li"),
            ("Buxoro Kimyo Kombinati", "Buxoro, Qorovulbozor, 3-qism"),
            ("Navoiy Metallurgiya", "Navoiy, Zafarobod, GRZ"),
            ("Qashqadaryo Agro Holding", "Qarshi, Dehqonobod yo'li"),
        ]

        abonentlar = []
        for ism, manzil in aholi_nomlari:
            c.execute("INSERT INTO abonent (ism, tur, manzil) VALUES (?,?,?)", (ism, "aholi", manzil))
            abonentlar.append((c.lastrowid, "aholi"))
        for ism, manzil in korxona_nomlari:
            c.execute("INSERT INTO abonent (ism, tur, manzil) VALUES (?,?,?)", (ism, "korxona", manzil))
            abonentlar.append((c.lastrowid, "korxona"))

        # Oylik iste'mol ma'lumotlari (2023-2024)
        for abonent_id, tur in abonentlar:
            base = random.randint(150, 400) if tur == "aholi" else random.randint(2000, 15000)
            for yil in [2023, 2024]:
                for oy in range(1, 13):
                    seasonal = 1.4 if oy in [12, 1, 2] else (0.8 if oy in [6, 7, 8] else 1.0)
                    kvt = round(base * seasonal * random.uniform(0.85, 1.25), 1)
                    c.execute(
                        "INSERT INTO oylik_istemol (abonent_id, oy, yil, kvt_soat) VALUES (?,?,?,?)",
                        (abonent_id, oy, yil, kvt)
                    )

    conn.commit()
    conn.close()


# ─── API ROUTES ────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/top10")
def top10():
    conn = get_db()
    rows = conn.execute("""
        SELECT a.ism, a.tur, a.manzil,
               ROUND(SUM(o.kvt_soat), 1) as jami_istemol,
               ROUND(AVG(o.kvt_soat), 1) as ortacha_oylik
        FROM abonent a
        JOIN oylik_istemol o ON a.id = o.abonent_id
        WHERE o.yil = 2024
        GROUP BY a.id
        ORDER BY jami_istemol DESC
        LIMIT 10
    """).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/tur_ortacha")
def tur_ortacha():
    conn = get_db()
    rows = conn.execute("""
        SELECT a.tur,
               ROUND(AVG(o.kvt_soat), 2) as ortacha_kvt,
               COUNT(DISTINCT a.id) as abonent_soni,
               ROUND(SUM(o.kvt_soat), 0) as jami_kvt
        FROM abonent a
        JOIN oylik_istemol o ON a.id = o.abonent_id
        WHERE o.yil = 2024
        GROUP BY a.tur
    """).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/oylik_trend")
def oylik_trend():
    conn = get_db()
    rows = conn.execute("""
        SELECT o.oy, o.yil, a.tur,
               ROUND(AVG(o.kvt_soat), 1) as ortacha_kvt
        FROM oylik_istemol o
        JOIN abonent a ON o.abonent_id = a.id
        GROUP BY o.yil, o.oy, a.tur
        ORDER BY o.yil, o.oy
    """).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/osish_foizi/<int:oy>/<int:yil>")
def get_osish_foizi(oy, yil):
    conn = get_db()
    rows = conn.execute("""
        SELECT a.ism, a.tur,
               o.kvt_soat as joriy,
               prev.kvt_soat as oldingi,
               CASE
                   WHEN prev.kvt_soat IS NULL OR prev.kvt_soat = 0 THEN NULL
                   ELSE ROUND(((o.kvt_soat - prev.kvt_soat) / prev.kvt_soat) * 100, 1)
               END as osish_foizi
        FROM oylik_istemol o
        JOIN abonent a ON o.abonent_id = a.id
        LEFT JOIN oylik_istemol prev
            ON prev.abonent_id = o.abonent_id
            AND prev.oy = o.oy
            AND prev.yil = o.yil - 1
        WHERE o.oy = ? AND o.yil = ?
        ORDER BY osish_foizi DESC
    """, (oy, yil)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/tekshiruvlar")
def tekshiruvlar():
    conn = get_db()
    rows = conn.execute("""
        SELECT t.*, a.ism, a.tur, a.manzil
        FROM tekshiruv_buyruqlari t
        JOIN abonent a ON t.abonent_id = a.id
        ORDER BY t.yaratilgan_vaqt DESC
        LIMIT 50
    """).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/statistika")
def statistika():
    conn = get_db()
    stats = {}

    r = conn.execute("SELECT COUNT(*) as n FROM abonent").fetchone()
    stats["jami_abonent"] = r["n"]

    r = conn.execute("""
        SELECT ROUND(SUM(kvt_soat), 0) as jami
        FROM oylik_istemol WHERE yil = 2024
    """).fetchone()
    stats["jami_istemol_2024"] = r["jami"]

    r = conn.execute("SELECT COUNT(*) as n FROM tekshiruv_buyruqlari").fetchone()
    stats["tekshiruv_soni"] = r["n"]

    r = conn.execute("""
        SELECT ROUND(AVG(kvt_soat), 1) as avg
        FROM oylik_istemol WHERE yil = 2024
    """).fetchone()
    stats["ortacha_istemol"] = r["avg"]

    conn.close()
    return jsonify(stats)


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)
