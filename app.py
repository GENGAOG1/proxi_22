
import os
import re
import secrets
import threading

from urllib.parse import urlparse

from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash, abort
)

from dotenv import load_dotenv
from werkzeug.security import check_password_hash

load_dotenv()

from database import (
    initialize_database,
    database,
    get_profile,
    get_links,
    record_view,
    get_statistics
)


app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY", "")

if not app.secret_key and os.getenv("RENDER"):
    raise RuntimeError("SECRET_KEY is missing!")

if not app.secret_key:
    app.secret_key = secrets.token_hex(32)


app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=bool(os.getenv("RENDER")),
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=3600
)


# -------------------------
# DATABASE INITIALIZATION
# -------------------------

database_initialized = False
database_lock = threading.Lock()


def ensure_database():
    global database_initialized

    if database_initialized:
        return

    with database_lock:
        if database_initialized:
            return

        initialize_database()
        database_initialized = True


@app.before_request
def prepare_database():
    if request.endpoint == "health":
        return None

    ensure_database()


# -------------------------
# HEALTH CHECK
# -------------------------

@app.route("/health")
def health():
    return "OK", 200


# -------------------------
# SECURITY
# -------------------------

@app.before_request
def csrf_protection():
    if request.method == "POST":
        supplied = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")

        if not expected or not secrets.compare_digest(
            supplied, expected
        ):
            abort(400, description="Invalid CSRF token.")


@app.context_processor
def inject_csrf():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)

    return {
        "csrf_token": session["csrf_token"]
    }


def is_admin():
    return session.get("admin_logged_in") is True


def admin_required():
    if not is_admin():
        return redirect(url_for("admin_login"))

    return None


def valid_url(value):
    try:
        parsed = urlparse(value)

        return (
            parsed.scheme in ("https", "http")
            and bool(parsed.hostname)
            and not parsed.username
            and not parsed.password
        )
    except Exception:
        return False


# -------------------------
# PUBLIC WEBSITE
# -------------------------

@app.route("/")
def home():
    record_view()

    return render_template(
        "index.html",
        profile=get_profile(),
        links=get_links()
    )


# -------------------------
# ADMIN LOGIN
# -------------------------

@app.route("/admin", methods=["GET", "POST"])
def admin_login():

    if is_admin():
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        with database() as conn:
            admin = conn.execute("""
                SELECT id, username, password_hash
                FROM admins
                WHERE username = ?
            """, (username,)).fetchone()

        if admin and check_password_hash(admin[2], password):
            session.clear()

            session["admin_logged_in"] = True
            session["admin_id"] = admin[0]
            session["admin_username"] = admin[1]
            session["csrf_token"] = secrets.token_urlsafe(32)
            session.permanent = True

            flash("Willkommen zurück!", "success")

            return redirect(url_for("dashboard"))

        flash("Benutzername oder Passwort falsch.", "error")

    return render_template("login.html")


@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    session.clear()

    flash("Du wurdest abgemeldet.", "success")

    return redirect(url_for("admin_login"))


# -------------------------
# DASHBOARD
# -------------------------

@app.route("/admin/dashboard")
def dashboard():
    check = admin_required()

    if check:
        return check

    return render_template(
        "dashboard.html",
        profile=get_profile(),
        links=get_links(active_only=False),
        stats=get_statistics()
    )


# -------------------------
# ADD SOCIAL LINK
# -------------------------

@app.route("/admin/links/add", methods=["POST"])
def add_link():
    check = admin_required()

    if check:
        return check

    name = request.form.get("name", "").strip()
    link = request.form.get("url", "").strip()
    icon = request.form.get("icon", "link").strip()

    if not name or len(name) > 40:
        flash("Bitte einen gültigen Namen eingeben.", "error")
        return redirect(url_for("dashboard"))

    if not valid_url(link):
        flash("Bitte eine gültige HTTP(S)-URL verwenden.", "error")
        return redirect(url_for("dashboard"))

    if not re.fullmatch(r"[a-z0-9-]{1,30}", icon):
        icon = "link"

    with database() as conn:
        order = conn.execute("""
            SELECT COALESCE(MAX(sort_order), 0) + 1
            FROM social_links
        """).fetchone()[0]

        conn.execute("""
            INSERT INTO social_links
            (name, url, icon, sort_order, is_active)
            VALUES (?, ?, ?, ?, 1)
        """, (name, link, icon, order))

    flash("Social-Media-Link hinzugefügt!", "success")

    return redirect(url_for("dashboard"))


# -------------------------
# TOGGLE SOCIAL LINK
# -------------------------

@app.route("/admin/links/<int:link_id>/toggle", methods=["POST"])
def toggle_link(link_id):
    check = admin_required()

    if check:
        return check

    with database() as conn:
        conn.execute("""
            UPDATE social_links
            SET is_active = CASE
                WHEN is_active = 1 THEN 0
                ELSE 1
            END
            WHERE id = ?
        """, (link_id,))

    flash("Link-Status aktualisiert.", "success")

    return redirect(url_for("dashboard"))


# -------------------------
# DELETE SOCIAL LINK
# -------------------------

@app.route("/admin/links/<int:link_id>/delete", methods=["POST"])
def delete_link(link_id):
    check = admin_required()

    if check:
        return check

    with database() as conn:
        conn.execute(
            "DELETE FROM social_links WHERE id = ?",
            (link_id,)
        )

    flash("Link gelöscht.", "success")

    return redirect(url_for("dashboard"))


# -------------------------
# UPDATE PROFILE
# -------------------------

@app.route("/admin/profile", methods=["POST"])
def update_profile():
    check = admin_required()

    if check:
        return check

    name = request.form.get("display_name", "").strip()
    bio = request.form.get("bio", "").strip()
    avatar = request.form.get("avatar_url", "").strip()

    if not name or len(name) > 50 or len(bio) > 250:
        flash("Bitte Profilangaben überprüfen.", "error")
        return redirect(url_for("dashboard"))

    if avatar and not valid_url(avatar):
        flash("Avatar muss eine gültige HTTP(S)-URL sein.", "error")
        return redirect(url_for("dashboard"))

    with database() as conn:
        conn.execute("""
            UPDATE profile
            SET display_name = ?,
                bio = ?,
                avatar_url = ?
            WHERE id = 1
        """, (name, bio, avatar))

    flash("Profil erfolgreich aktualisiert!", "success")

    return redirect(url_for("dashboard"))


# -------------------------
# ERROR PAGES
# -------------------------

@app.errorhandler(400)
def bad_request(error):
    return "Ungültige Anfrage. Bitte Seite neu laden.", 400


@app.errorhandler(404)
def not_found(error):
    return "Diese Seite existiert nicht.", 404


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", 5000)),
        debug=False
    )
