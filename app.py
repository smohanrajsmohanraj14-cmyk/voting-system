"""
Blockchain-based Voting System — Flask application.

Run with:
    python app.py

Demo accounts (see config.py):
    voter1 / password123
    voter2 / password123
    voter3 / password123
    admin  / adminpass
"""

import csv
import io
import logging
import secrets
import time
from datetime import datetime
from functools import wraps

from flask import (
    Flask, abort, flash, jsonify, make_response, redirect,
    render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from blockchain import Blockchain
from config import Config
from db import Database

app = Flask(__name__)
app.config.from_object(Config)
app.secret_key = Config.SECRET_KEY
from datetime import timedelta as _timedelta
app.permanent_session_lifetime = _timedelta(seconds=Config.PERMANENT_SESSION_LIFETIME)

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("voting-system")

# --- Initialize ----------------------------------------------------------
db = Database()
db.init_db()

blockchain = Blockchain(
    db=db,
    difficulty=Config.MINING_DIFFICULTY,
    genesis_previous_hash=Config.GENESIS_PREVIOUS_HASH,
)

candidates_by_id = {}


def _refresh_candidates():
    global candidates_by_id
    candidates_by_id = {c["candidate_id"]: c for c in db.get_all_candidates()}


_refresh_candidates()


# --- Rate limiting (in-memory) -------------------------------------------
_rate_store: dict = {}


def _check_rate_limit(key: str, limit: int, window: int = 300) -> bool:
    now = time.time()
    if key not in _rate_store:
        _rate_store[key] = []
    _rate_store[key] = [t for t in _rate_store[key] if now - t < window]
    if len(_rate_store[key]) >= limit:
        return False
    _rate_store[key].append(now)
    return True


def _get_client_ip() -> str:
    if request.headers.get("X-Forwarded-For"):
        return request.headers["X-Forwarded-For"].split(",")[0].strip()
    return request.remote_addr or "unknown"


# --- CSRF protection ------------------------------------------------------
def generate_csrf_token():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_hex(32)
    return session["_csrf_token"]


app.jinja_env.globals["csrf_token"] = generate_csrf_token


def validate_csrf():
    token = request.form.get("_csrf_token") or request.headers.get("X-CSRF-Token")
    if not token or token != session.get("_csrf_token"):
        abort(403)


# --- Security headers -----------------------------------------------------
@app.context_processor
def inject_globals():
    return {
        "get_voter": db.get_voter,
        "registration_open": Config.REGISTRATION_OPEN,
    }


@app.after_request
def set_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline'"
    )
    return response


@app.before_request
def session_check():
    session.permanent = True
    if "voter_id" in session and "last_active" in session:
        elapsed = time.time() - session["last_active"]
        if elapsed > Config.PERMANENT_SESSION_LIFETIME:
            session.clear()
            flash("Session expired. Please log in again.", "warning")
            return redirect(url_for("login"))
    if "voter_id" in session:
        session["last_active"] = time.time()


# --- Helpers --------------------------------------------------------------
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "voter_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        user = db.get_voter(session["voter_id"])
        if not user or not user.get("is_active"):
            session.clear()
            flash("Account is inactive or not found.", "danger")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "voter_id" not in session:
            flash("Admin access required.", "danger")
            return redirect(url_for("login"))
        user = db.get_voter(session["voter_id"])
        if not user or not user.get("is_admin"):
            flash("Admin access required.", "danger")
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapped


def audit_log(action: str, details: str = ""):
    db.log_audit(
        voter_id=session.get("voter_id"),
        action=action,
        details=details,
        ip_address=_get_client_ip(),
        user_agent=request.headers.get("User-Agent", "")[:500],
    )


def is_election_active() -> bool:
    election = db.get_active_election()
    if not election:
        return True
    now = datetime.now()
    if election.get("start_time"):
        if now < election["start_time"]:
            return False
    if election.get("end_time"):
        if now > election["end_time"]:
            return False
    return election.get("is_active", True)


# --- Error handlers -------------------------------------------------------
@app.errorhandler(404)
def not_found(e):
    return render_template("errors/404.html"), 404


@app.errorhandler(403)
def forbidden(e):
    return render_template("errors/403.html"), 403


@app.errorhandler(500)
def server_error(e):
    return render_template("errors/500.html"), 500


# --- Public routes --------------------------------------------------------
@app.route("/")
def index():
    election = db.get_active_election()
    return render_template(
        "index.html",
        election=election,
        election_active=is_election_active(),
        logged_in="voter_id" in session,
        total_votes=blockchain.total_votes(),
        block_count=db.count_blocks(),
        chain_valid=blockchain.is_chain_valid(),
        candidates=db.get_candidates(),
    )





@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        validate_csrf()

        if not _check_rate_limit(f"login:{_get_client_ip()}", Config.RATE_LIMIT_LOGIN):
            flash("Too many login attempts. Please try again later.", "danger")
            return render_template("login.html")

        voter_id = request.form.get("voter_id", "").strip()
        password = request.form.get("password", "")

        if not voter_id or not password:
            flash("Voter ID and password are required.", "danger")
            return render_template("login.html")

        if len(voter_id) > 50:
            flash("Invalid voter ID.", "danger")
            return render_template("login.html")

        user = db.get_voter(voter_id)
        if user and check_password_hash(user["password_hash"], password):
            if not user.get("is_active"):
                flash("Account is inactive. Contact an administrator.", "danger")
                db.record_login_attempt(voter_id, _get_client_ip(), False)
                audit_log("login_failed_inactive", voter_id)
                return render_template("login.html")

            if user.get("is_admin"):
                flash("Admin accounts must use the Admin Login page.", "warning")
                return redirect(url_for("admin_login"))

            session.permanent = True
            session["voter_id"] = voter_id
            session["last_active"] = time.time()
            db.record_login_attempt(voter_id, _get_client_ip(), True)
            audit_log("login_success")
            flash(f"Welcome, {voter_id}!", "success")
            return redirect(url_for("vote"))

        db.record_login_attempt(voter_id, _get_client_ip(), False)
        audit_log("login_failed", f"voter_id={voter_id}")
        flash("Invalid voter ID or password.", "danger")

    return render_template("login.html")


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        validate_csrf()

        if not _check_rate_limit(f"admin_login:{_get_client_ip()}", Config.RATE_LIMIT_LOGIN):
            flash("Too many login attempts. Please try again later.", "danger")
            return render_template("admin/login.html")

        voter_id = request.form.get("voter_id", "").strip()
        password = request.form.get("password", "")

        if not voter_id or not password:
            flash("Voter ID and password are required.", "danger")
            return render_template("admin/login.html")

        user = db.get_voter(voter_id)
        if user and check_password_hash(user["password_hash"], password):
            if not user.get("is_admin"):
                flash("This account does not have admin privileges.", "danger")
                db.record_login_attempt(voter_id, _get_client_ip(), False)
                audit_log("login_failed_not_admin", f"voter_id={voter_id}")
                return render_template("admin/login.html")

            if not user.get("is_active"):
                flash("Account is inactive.", "danger")
                db.record_login_attempt(voter_id, _get_client_ip(), False)
                return render_template("admin/login.html")

            session.permanent = True
            session["voter_id"] = voter_id
            session["last_active"] = time.time()
            db.record_login_attempt(voter_id, _get_client_ip(), True)
            audit_log("admin_login_success")
            flash(f"Welcome, Admin {voter_id}!", "success")
            return redirect(url_for("admin_dashboard"))

        db.record_login_attempt(voter_id, _get_client_ip(), False)
        audit_log("admin_login_failed", f"voter_id={voter_id}")
        flash("Invalid voter ID or password.", "danger")

    return render_template("admin/login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if not Config.REGISTRATION_OPEN:
        flash("Registration is currently closed.", "info")
        return redirect(url_for("login"))

    if request.method == "POST":
        validate_csrf()

        if not _check_rate_limit(f"register:{_get_client_ip()}", 5):
            flash("Too many registration attempts. Please try again later.", "danger")
            return render_template("register.html")

        voter_id = request.form.get("voter_id", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        errors = []
        if not voter_id:
            errors.append("Voter ID is required.")
        if len(voter_id) < 3 or len(voter_id) > 50:
            errors.append("Voter ID must be 3-50 characters.")
        if not voter_id.isalnum():
            errors.append("Voter ID must contain only letters and numbers.")
        if len(password) < Config.MIN_PASSWORD_LENGTH:
            errors.append(f"Password must be at least {Config.MIN_PASSWORD_LENGTH} characters.")
        if password != confirm:
            errors.append("Passwords do not match.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("register.html")

        if db.create_voter(voter_id, password):
            audit_log("register", f"new_voter={voter_id}")
            flash("Registration successful. You can now log in.", "success")
            return redirect(url_for("login"))
        else:
            flash("Voter ID already exists.", "danger")

    return render_template("register.html")


@app.route("/logout")
def logout():
    audit_log("logout")
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


@app.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        validate_csrf()
        current = request.form.get("current_password", "")
        new_pw = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")

        user = db.get_voter(session["voter_id"])
        if not user or not check_password_hash(user["password_hash"], current):
            flash("Current password is incorrect.", "danger")
            return render_template("change_password.html")

        if len(new_pw) < Config.MIN_PASSWORD_LENGTH:
            flash(f"Password must be at least {Config.MIN_PASSWORD_LENGTH} characters.", "danger")
            return render_template("change_password.html")

        if new_pw != confirm:
            flash("New passwords do not match.", "danger")
            return render_template("change_password.html")

        db.update_password(session["voter_id"], new_pw)
        audit_log("password_change")
        flash("Password changed successfully.", "success")
        return redirect(url_for("index"))

    return render_template("change_password.html")


# --- Voting routes --------------------------------------------------------
@app.route("/vote", methods=["GET", "POST"])
@login_required
def vote():
    voter_id = session["voter_id"]

    user = db.get_voter(voter_id)
    if user and user.get("is_admin"):
        return redirect(url_for("admin_dashboard"))

    if blockchain.has_voted(voter_id):
        flash("You have already cast your vote. Thank you!", "info")
        return render_template("vote.html", already_voted=True,
            candidates=[], election=None, voting_type="plurality")

    if not is_election_active():
        flash("Voting is not currently active.", "info")
        return render_template("vote.html", already_voted=True,
            candidates=[], election=None, voting_type="plurality")

    election = db.get_active_election()
    voting_type = election["voting_type"] if election else "plurality"

    if request.method == "POST":
        validate_csrf()

        if not _check_rate_limit(f"vote:{voter_id}", Config.RATE_LIMIT_VOTE):
            flash("Too many voting attempts. Please try again later.", "danger")
            return redirect(url_for("vote"))

        if voting_type == "ranked":
            return _handle_ranked_vote(voter_id)
        else:
            return _handle_plurality_vote(voter_id)

    return render_template(
        "vote.html",
        candidates=db.get_candidates(),
        voting_type=voting_type,
        election=election,
    )


def _handle_plurality_vote(voter_id: str):
    candidate_id = request.form.get("candidate_id")
    if candidate_id not in candidates_by_id:
        flash("Invalid candidate selection.", "danger")
        return redirect(url_for("vote"))

    try:
        block = blockchain.cast_vote(voter_id, candidate_id)
        audit_log("vote_cast", f"candidate={candidate_id}, block={block['index']}")
        flash(
            f"Your vote was recorded in block #{block['index']} "
            f"(hash {block['hash'][:12]}...).",
            "success",
        )
        return redirect(url_for("receipt"))
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("vote"))


def _handle_ranked_vote(voter_id: str):
    candidates = db.get_candidates()
    ranked = []
    for c in candidates:
        rank = request.form.get(f"rank_{c['candidate_id']}")
        if rank:
            try:
                ranked.append((int(rank), c["candidate_id"]))
            except ValueError:
                pass

    if len(ranked) != len(candidates):
        flash("Please rank all candidates.", "danger")
        return redirect(url_for("vote"))

    ranked.sort(key=lambda x: x[0])
    if len(set(r[0] for r in ranked)) != len(ranked):
        flash("Each rank must be unique.", "danger")
        return redirect(url_for("vote"))

    ranked_ids = [r[1] for r in ranked]
    try:
        block = blockchain.cast_ranked_vote(voter_id, ranked_ids)
        audit_log("ranked_vote_cast", f"block={block['index']}")
        flash(
            f"Your ranked vote was recorded in block #{block['index']}.",
            "success",
        )
        return redirect(url_for("receipt"))
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("vote"))


@app.route("/receipt")
@login_required
def receipt():
    voter_id = session["voter_id"]
    receipt_data = db.get_receipt_by_voter(voter_id)
    vote_record = blockchain.find_vote_by_voter(voter_id)

    candidate = None
    if vote_record:
        candidate = db.get_candidate(vote_record["candidate_id"])

    return render_template(
        "receipt.html",
        receipt=receipt_data,
        vote=vote_record,
        candidate=candidate,
    )


@app.route("/verify", methods=["GET", "POST"])
def verify_vote():
    receipt_data = None
    candidate = None
    error = None

    if request.method == "POST":
        validate_csrf()
        code = request.form.get("receipt_code", "").strip().upper()
        if not code:
            error = "Please enter a receipt code."
        else:
            receipt_data = db.verify_receipt(code)
            if receipt_data:
                candidate = db.get_candidate(receipt_data["candidate_id"])
            else:
                error = "Invalid receipt code. Please check and try again."

    return render_template(
        "verify.html",
        receipt=receipt_data,
        candidate=candidate,
        error=error,
    )


# --- Results routes -------------------------------------------------------
@app.route("/results")
def results():
    voter_id = session.get("voter_id")
    if voter_id:
        user = db.get_voter(voter_id)
        if user and not user.get("is_admin"):
            flash("Access restricted.", "danger")
            return redirect(url_for("vote"))

    tally = blockchain.tally_votes()
    total = blockchain.total_votes()
    candidates = db.get_candidates()
    election = db.get_active_election()
    voting_type = election["voting_type"] if election else "plurality"

    results_list = []
    for candidate in candidates:
        cid = candidate["candidate_id"]
        count = tally.get(cid, 0)
        pct = round((count / total) * 100, 1) if total else 0.0
        results_list.append({
            "id": cid,
            "name": candidate["name"],
            "party": candidate["party"],
            "votes": count,
            "percentage": pct,
        })

    results_list.sort(key=lambda c: c["votes"], reverse=True)

    return render_template(
        "results.html",
        results=results_list,
        total_votes=total,
        chain_valid=blockchain.is_chain_valid(),
        block_count=db.count_blocks(),
        voting_type=voting_type,
        election=election,
    )


@app.route("/api/results")
def api_results():
    tally = blockchain.tally_votes()
    total = blockchain.total_votes()
    candidates = db.get_candidates()
    results = []
    for c in candidates:
        cid = c["candidate_id"]
        count = tally.get(cid, 0)
        results.append({
            "id": cid,
            "name": c["name"],
            "party": c["party"],
            "votes": count,
            "percentage": round((count / total) * 100, 1) if total else 0.0,
        })
    results.sort(key=lambda x: x["votes"], reverse=True)
    return jsonify({
        "results": results,
        "total_votes": total,
        "block_count": db.count_blocks(),
        "chain_valid": blockchain.is_chain_valid(),
    })


@app.route("/results/export/<fmt>")
def export_results(fmt):
    tally = blockchain.tally_votes()
    total = blockchain.total_votes()
    candidates = db.get_candidates()

    if fmt == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Candidate", "Party", "Votes", "Percentage"])
        for c in candidates:
            cid = c["candidate_id"]
            count = tally.get(cid, 0)
            pct = round((count / total) * 100, 1) if total else 0.0
            writer.writerow([c["name"], c["party"], count, f"{pct}%"])
        writer.writerow([])
        writer.writerow(["Total Votes", total])
        writer.writerow(["Chain Valid", blockchain.is_chain_valid()])

        response = make_response(output.getvalue())
        response.headers["Content-Type"] = "text/csv"
        response.headers["Content-Disposition"] = "attachment; filename=vote_results.csv"
        return response

    elif fmt == "json":
        results = []
        for c in candidates:
            cid = c["candidate_id"]
            count = tally.get(cid, 0)
            results.append({
                "name": c["name"],
                "party": c["party"],
                "votes": count,
                "percentage": round((count / total) * 100, 1) if total else 0.0,
            })
        return jsonify({
            "results": results,
            "total_votes": total,
            "chain_valid": blockchain.is_chain_valid(),
            "exported_at": datetime.now().isoformat(),
        })

    abort(404)


# --- Blockchain explorer ---------------------------------------------------
@app.route("/explorer")
def explorer():
    blocks = blockchain.to_list()
    return render_template(
        "explorer.html",
        blocks=blocks,
        chain_valid=blockchain.is_chain_valid(),
    )


@app.route("/explorer/block/<int:block_index>")
def block_detail(block_index):
    block = blockchain.get_block_detail(block_index)
    if not block:
        abort(404)
    return render_template("block_detail.html", block=block)


# --- Admin routes ---------------------------------------------------------
@app.route("/admin")
@admin_required
def admin_dashboard():
    stats = db.get_dashboard_stats()
    recent_logs = db.get_audit_logs(limit=10)
    election = db.get_active_election()
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        recent_logs=recent_logs,
        election=election,
    )


@app.route("/admin/users")
@admin_required
def admin_users():
    users = db.get_all_voters()
    return render_template("admin/users.html", users=users)


@app.route("/admin/users/add", methods=["GET", "POST"])
@admin_required
def admin_add_user():
    if request.method == "POST":
        validate_csrf()
        voter_id = request.form.get("voter_id", "").strip()
        password = request.form.get("password", "")
        is_admin = request.form.get("is_admin") == "on"

        if not voter_id or not password:
            flash("Voter ID and password are required.", "danger")
        elif len(voter_id) < 3 or len(voter_id) > 50:
            flash("Voter ID must be 3-50 characters.", "danger")
        elif len(password) < Config.MIN_PASSWORD_LENGTH:
            flash(f"Password must be at least {Config.MIN_PASSWORD_LENGTH} characters.", "danger")
        elif db.create_voter(voter_id, password, is_admin):
            audit_log("admin_add_user", f"voter={voter_id}")
            flash(f"User '{voter_id}' created.", "success")
            return redirect(url_for("admin_users"))
        else:
            flash("Voter ID already exists.", "danger")

    return render_template("admin/add_user.html")


@app.route("/admin/users/<voter_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_edit_user(voter_id):
    user = db.get_voter(voter_id)
    if not user:
        abort(404)

    if request.method == "POST":
        validate_csrf()
        is_active = request.form.get("is_active") == "on"
        is_admin = request.form.get("is_admin") == "on"
        weight = request.form.get("weight", "1.00")
        new_password = request.form.get("new_password", "").strip()

        try:
            weight_val = float(weight)
            if weight_val < 0 or weight_val > 10:
                raise ValueError
        except (ValueError, TypeError):
            flash("Weight must be a number between 0 and 10.", "danger")
            return render_template("admin/edit_user.html", user=user)

        db.update_voter(voter_id, is_active=is_active, is_admin=is_admin, weight=weight_val)
        if new_password and len(new_password) >= Config.MIN_PASSWORD_LENGTH:
            db.update_password(voter_id, new_password)
        elif new_password:
            flash(f"Password not changed (min {Config.MIN_PASSWORD_LENGTH} chars).", "warning")

        audit_log("admin_edit_user", f"voter={voter_id}")
        flash(f"User '{voter_id}' updated.", "success")
        return redirect(url_for("admin_users"))

    return render_template("admin/edit_user.html", user=user)


@app.route("/admin/users/<voter_id>/delete", methods=["POST"])
@admin_required
def admin_delete_user(voter_id):
    validate_csrf()
    if voter_id == session["voter_id"]:
        flash("You cannot delete your own account.", "danger")
    elif db.delete_voter(voter_id):
        audit_log("admin_delete_user", f"voter={voter_id}")
        flash(f"User '{voter_id}' deleted.", "success")
    else:
        flash("Could not delete user.", "danger")
    return redirect(url_for("admin_users"))


@app.route("/admin/candidates")
@admin_required
def admin_candidates():
    candidates = db.get_all_candidates()
    return render_template("admin/candidates.html", candidates=candidates)


@app.route("/admin/candidates/add", methods=["GET", "POST"])
@admin_required
def admin_add_candidate():
    if request.method == "POST":
        validate_csrf()
        cid = request.form.get("candidate_id", "").strip().lower()
        name = request.form.get("name", "").strip()
        party = request.form.get("party", "").strip()
        bio = request.form.get("bio", "").strip()

        if not cid or not name or not party:
            flash("Candidate ID, name, and party are required.", "danger")
        elif len(cid) > 50 or len(name) > 100 or len(party) > 100:
            flash("Input too long.", "danger")
        elif db.create_candidate(cid, name, party, bio):
            _refresh_candidates()
            audit_log("admin_add_candidate", f"candidate={cid}")
            flash(f"Candidate '{name}' added.", "success")
            return redirect(url_for("admin_candidates"))
        else:
            flash("Candidate ID already exists.", "danger")

    return render_template("admin/add_candidate.html")


@app.route("/admin/candidates/<cid>/edit", methods=["GET", "POST"])
@admin_required
def admin_edit_candidate(cid):
    candidate = db.get_candidate(cid)
    if not candidate:
        abort(404)

    if request.method == "POST":
        validate_csrf()
        name = request.form.get("name", "").strip()
        party = request.form.get("party", "").strip()
        bio = request.form.get("bio", "").strip()
        is_active = request.form.get("is_active") == "on"

        if not name or not party:
            flash("Name and party are required.", "danger")
        else:
            db.update_candidate(cid, name=name, party=party, bio=bio, is_active=is_active)
            _refresh_candidates()
            audit_log("admin_edit_candidate", f"candidate={cid}")
            flash(f"Candidate '{name}' updated.", "success")
            return redirect(url_for("admin_candidates"))

    return render_template("admin/edit_candidate.html", candidate=candidate)


@app.route("/admin/candidates/<cid>/delete", methods=["POST"])
@admin_required
def admin_delete_candidate(cid):
    validate_csrf()
    if db.delete_candidate(cid):
        _refresh_candidates()
        audit_log("admin_delete_candidate", f"candidate={cid}")
        flash("Candidate deleted.", "success")
    else:
        flash("Could not delete candidate.", "danger")
    return redirect(url_for("admin_candidates"))


@app.route("/admin/elections", methods=["GET", "POST"])
@admin_required
def admin_elections():
    if request.method == "POST":
        validate_csrf()
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        voting_type = request.form.get("voting_type", "plurality")
        start_time = request.form.get("start_time", "").strip() or None
        end_time = request.form.get("end_time", "").strip() or None

        if not title:
            flash("Title is required.", "danger")
        else:
            db.create_election(title, description, voting_type, start_time, end_time)
            audit_log("admin_create_election", f"title={title}")
            flash(f"Election '{title}' created.", "success")
            return redirect(url_for("admin_elections"))

    elections = db.get_all_elections()
    return render_template("admin/elections.html", elections=elections)


@app.route("/admin/elections/<int:eid>/edit", methods=["GET", "POST"])
@admin_required
def admin_edit_election(eid):
    elections = db.get_all_elections()
    election = next((e for e in elections if e["election_id"] == eid), None)
    if not election:
        abort(404)

    if request.method == "POST":
        validate_csrf()
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        voting_type = request.form.get("voting_type", "plurality")
        start_time = request.form.get("start_time", "").strip() or None
        end_time = request.form.get("end_time", "").strip() or None
        is_active = request.form.get("is_active") == "on"

        db.update_election(eid, title=title, description=description,
                           voting_type=voting_type, start_time=start_time,
                           end_time=end_time, is_active=is_active)
        audit_log("admin_edit_election", f"election={eid}")
        flash("Election updated.", "success")
        return redirect(url_for("admin_elections"))

    return render_template("admin/edit_election.html", election=election)


@app.route("/admin/audit")
@admin_required
def admin_audit():
    page = request.args.get("page", 1, type=int)
    per_page = 50
    offset = (page - 1) * per_page
    logs = db.get_audit_logs(limit=per_page, offset=offset)
    total = db.count_audit_logs()
    total_pages = (total + per_page - 1) // per_page
    return render_template(
        "admin/audit.html",
        logs=logs,
        page=page,
        total_pages=total_pages,
        total=total,
    )


@app.route("/chain")
@admin_required
def view_chain():
    return {
        "valid": blockchain.is_chain_valid(),
        "length": db.count_blocks(),
        "chain": blockchain.to_list(),
    }


# --- Main -----------------------------------------------------------------
if __name__ == "__main__":
    app.run(debug=Config.DEBUG, host="0.0.0.0", port=5000)
