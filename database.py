
import os
import sqlite3
from contextlib import contextmanager

import turso_serverless


def get_connection():
    url = os.getenv("TURSO_DATABASE_URL")
    token = os.getenv("TURSO_AUTH_TOKEN")

    if url and token:
        return turso_serverless.connect(
            url,
            auth_token=token
        )

    return sqlite3.connect(
        os.getenv("LOCAL_DATABASE", "proxi22.db"),
        timeout=15
    )


@contextmanager
def database():
    conn = get_connection()

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_database():
    with database() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY,
                display_name TEXT NOT NULL,
                bio TEXT NOT NULL,
                avatar_url TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS social_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                icon TEXT NOT NULL DEFAULT 'link',
                sort_order INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_stats (
                day TEXT PRIMARY KEY,
                views INTEGER NOT NULL DEFAULT 0
            )
        """)

        conn.execute("""
            INSERT OR IGNORE INTO profile
            (id, display_name, bio, avatar_url)
            VALUES (1, 'PROXI_22', 'Find me everywhere.', '')
        """)

        default_links = [
            ("YouTube", "https://youtube.com/", "youtube", 1),
            ("TikTok", "https://tiktok.com/", "music-2", 2),
            ("Instagram", "https://instagram.com/", "instagram", 3),
            ("Discord", "https://discord.com/", "message-circle", 4)
        ]

        for name, url, icon, order in default_links:
            conn.execute("""
                INSERT INTO social_links
                (name, url, icon, sort_order)
                SELECT ?, ?, ?, ?
                WHERE NOT EXISTS (
                    SELECT 1 FROM social_links WHERE name = ?
                )
            """, (name, url, icon, order, name))

        username = os.getenv("ADMIN_USERNAME")
        password = os.getenv("ADMIN_PASSWORD")

        if username and password:
            from werkzeug.security import generate_password_hash

            existing = conn.execute(
                "SELECT id FROM admins WHERE username = ?",
                (username,)
            ).fetchone()

            if not existing:
                conn.execute("""
                    INSERT INTO admins (username, password_hash)
                    VALUES (?, ?)
                """, (
                    username,
                    generate_password_hash(password)
                ))

        admin_count = conn.execute(
            "SELECT COUNT(*) FROM admins"
        ).fetchone()[0]

        if admin_count == 0:
            raise RuntimeError(
                "No admin exists. Set ADMIN_USERNAME and "
                "ADMIN_PASSWORD in Render Environment."
            )


def get_profile():
    with database() as conn:
        row = conn.execute("""
            SELECT display_name, bio, avatar_url
            FROM profile
            WHERE id = 1
        """).fetchone()

    if not row:
        return {
            "display_name": "PROXI_22",
            "bio": "Find me everywhere.",
            "avatar_url": ""
        }

    return {
        "display_name": row[0],
        "bio": row[1],
        "avatar_url": row[2]
    }


def get_links(active_only=True):
    with database() as conn:
        if active_only:
            rows = conn.execute("""
                SELECT id, name, url, icon, sort_order, is_active
                FROM social_links
                WHERE is_active = 1
                ORDER BY sort_order ASC, id ASC
            """).fetchall()
        else:
            rows = conn.execute("""
                SELECT id, name, url, icon, sort_order, is_active
                FROM social_links
                ORDER BY sort_order ASC, id ASC
            """).fetchall()

    return [
        {
            "id": r[0],
            "name": r[1],
            "url": r[2],
            "icon": r[3],
            "sort_order": r[4],
            "is_active": r[5]
        }
        for r in rows
    ]


def record_view():
    with database() as conn:
        conn.execute("""
            INSERT INTO daily_stats (day, views)
            VALUES (date('now'), 1)
            ON CONFLICT(day)
            DO UPDATE SET views = views + 1
        """)


def get_statistics():
    with database() as conn:
        total = conn.execute("""
            SELECT COALESCE(SUM(views), 0)
            FROM daily_stats
        """).fetchone()[0]

        today = conn.execute("""
            SELECT COALESCE(views, 0)
            FROM daily_stats
            WHERE day = date('now')
        """).fetchone()

        last_seven = conn.execute("""
            SELECT day, views
            FROM daily_stats
            WHERE day >= date('now', '-6 days')
            ORDER BY day ASC
        """).fetchall()

    return {
        "total": total,
        "today": today[0] if today else 0,
        "days": last_seven
    }
