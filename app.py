\
import os
import secrets
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, abort, jsonify
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, login_required,
    logout_user, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash


# ---------------------------------------------------------------------
# Carrega variáveis do arquivo .env (mesma pasta do app.py)
# ---------------------------------------------------------------------
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))


def _normalize_db_url(url: str) -> str:
    """
    SQLAlchemy + psycopg3 expects: postgresql+psycopg://...
    Many providers give:         postgresql://...
    """
    if not url:
        return url
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    if url.startswith("postgres://"):
        # compat antigo
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    return url


def _sqlalchemy_url_to_psycopg_uri(sqlalchemy_url: str) -> str:
    # psycopg aceita 'postgresql://...' (URI), então removemos '+psycopg' se existir
    return sqlalchemy_url.replace("postgresql+psycopg://", "postgresql://", 1)


def _test_db_connection(sqlalchemy_db_url: str) -> tuple[bool, str]:
    """
    Tenta uma conexão rápida para detectar problemas (DNS/SSL etc).
    Retorna (ok, msg).
    """
    try:
        import psycopg
        uri = _sqlalchemy_url_to_psycopg_uri(sqlalchemy_db_url)
        # timeout curto só para validar
        with psycopg.connect(uri, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                cur.fetchone()
        return True, "OK"
    except Exception as e:
        return False, str(e)


def _write_env(database_url: str, secret_key: str) -> None:
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    lines = [
        f"DATABASE_URL={database_url.strip()}",
        f"SECRET_KEY={secret_key.strip()}",
        "",
    ]
    with open(env_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ---------------------------------------------------------------------
# App config (com modo de configuração quando o Postgres não conecta)
# ---------------------------------------------------------------------
app = Flask(__name__)

# se não tiver SECRET_KEY ainda, usa uma temporária (somente para entrar na tela /setup)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_urlsafe(32)

raw_db_url = os.environ.get("DATABASE_URL", "").strip()
db_url = _normalize_db_url(raw_db_url)

setup_mode = False
setup_reason = ""

if not db_url:
    setup_mode = True
    setup_reason = "DATABASE_URL não definida."
else:
    ok, msg = _test_db_connection(db_url)
    if not ok:
        setup_mode = True
        setup_reason = msg

# Se estiver em setup_mode, usa um SQLite local só pra subir o site e mostrar a tela de configuração.
# Assim você consegue corrigir a URL e reiniciar.
if setup_mode:
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///setup.db"
else:
    app.config["SQLALCHEMY_DATABASE_URI"] = db_url

app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SETUP_MODE"] = setup_mode
app.config["SETUP_REASON"] = setup_reason


db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"


# --- Models --------------------------------------------------------------
class User(db.Model, UserMixin):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class Snippet(db.Model):
    __tablename__ = "snippets"
    id = db.Column(db.String(32), primary_key=True, default=lambda: uuid.uuid4().hex)
    title = db.Column(db.String(160), nullable=False)
    language = db.Column(db.String(40), nullable=False, default="python")
    description = db.Column(db.Text, nullable=True)
    code = db.Column(db.Text, nullable=False)

    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    owner = db.relationship("User", backref=db.backref("snippets", lazy=True))

    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    def touch(self):
        self.updated_at = datetime.now(timezone.utc)


class ShareLink(db.Model):
    __tablename__ = "share_links"
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(64), unique=True, nullable=False, index=True)
    active = db.Column(db.Boolean, default=True, nullable=False)

    snippet_id = db.Column(db.String(32), db.ForeignKey("snippets.id"), nullable=False, index=True)
    snippet = db.relationship("Snippet", backref=db.backref("share_link", uselist=False))

    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))



# Link curto (fácil de escrever na lousa)
# Alfabeto sem caracteres confusos (0/O, 1/I)
_SHORT_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"

def _short_code(n: int = 6) -> str:
    import secrets
    return "".join(secrets.choice(_SHORT_ALPHABET) for _ in range(n))

def _unique_share_token(n: int = 6) -> str:
    # Gera um token curto e garante unicidade
    while True:
        t = _short_code(n)
        if not ShareLink.query.filter_by(token=t).first():
            return t

# --- Helpers -------------------------------------------------------------
def ensure_csrf():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(24)
    return session["csrf_token"]

def require_csrf():
    token = session.get("csrf_token")
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
    if not token or not sent or token != sent:
        abort(400, description="CSRF inválido. Atualize a página e tente novamente.")

def first_user_exists() -> bool:
    return db.session.query(User.id).first() is not None

def get_base_url() -> str:
    public = (os.environ.get('PUBLIC_BASE_URL') or '').strip().rstrip('/')
    if public:
        return public
    return request.host_url.rstrip('/')


# --- Bootstrap database --------------------------------------------------
with app.app_context():
    db.create_all()


# --- Routes --------------------------------------------------------------
@app.get("/")
def home():
    if app.config.get("SETUP_MODE"):
        return redirect(url_for("setup"))
    if current_user.is_authenticated:
        return redirect(url_for("snippets"))
    return redirect(url_for("login"))


@app.route("/setup", methods=["GET", "POST"])
def setup():
    ensure_csrf()
    # Em setup_mode, sempre liberar esta tela.
    # Mesmo fora de setup_mode, pode ser útil para trocar a URL.
    current = os.environ.get("DATABASE_URL", "").strip()
    reason = app.config.get("SETUP_REASON", "")

    if request.method == "POST":
        require_csrf()
        database_url = (request.form.get("database_url") or "").strip()
        secret_key = (request.form.get("secret_key") or "").strip()

        if not database_url:
            flash("Cole a External Database URL do seu Postgres.", "danger")
            return render_template("setup.html", csrf_token=session["csrf_token"], current=current, reason=reason)

        if not secret_key or len(secret_key) < 16:
            flash("SECRET_KEY precisa ter pelo menos 16 caracteres.", "danger")
            return render_template("setup.html", csrf_token=session["csrf_token"], current=current, reason=reason)

        normalized = _normalize_db_url(database_url)
        ok, msg = _test_db_connection(normalized)
        if not ok:
            flash("Não consegui conectar com essa URL. Verifique se é a EXTERNAL Database URL (host com domínio).", "danger")
            flash(f"Detalhe: {msg}", "warning")
            return render_template("setup.html", csrf_token=session["csrf_token"], current=database_url, reason=reason)

        _write_env(database_url, secret_key)
        flash("Configuração salva em .env! Agora feche e rode o servidor novamente: python app.py", "success")
        return render_template("setup_done.html", csrf_token=session["csrf_token"])

    return render_template("setup.html", csrf_token=session["csrf_token"], current=current, reason=reason)


@app.route("/login", methods=["GET", "POST"])
def login():
    ensure_csrf()

    if app.config.get("SETUP_MODE"):
        flash("Modo configuração: primeiro ajuste o banco em /setup (External Database URL).", "warning")

    if not first_user_exists():
        if request.method == "POST":
            require_csrf()
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            password2 = request.form.get("password2") or ""

            if not username or len(username) < 3:
                flash("Usuário precisa ter pelo menos 3 caracteres.", "danger")
                return render_template("first_run.html", csrf_token=session["csrf_token"])
            if len(password) < 6:
                flash("Senha precisa ter pelo menos 6 caracteres.", "danger")
                return render_template("first_run.html", csrf_token=session["csrf_token"])
            if password != password2:
                flash("As senhas não conferem.", "danger")
                return render_template("first_run.html", csrf_token=session["csrf_token"])

            u = User(username=username)
            u.set_password(password)
            db.session.add(u)
            db.session.commit()

            login_user(u)
            flash("Conta criada! Bem-vindo ao Cofre de Códigos.", "success")
            return redirect(url_for("snippets"))

        return render_template("first_run.html", csrf_token=session["csrf_token"])

    if request.method == "POST":
        require_csrf()
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        u = User.query.filter_by(username=username).first()
        if not u or not u.check_password(password):
            flash("Usuário ou senha inválidos.", "danger")
            return render_template("login.html", csrf_token=session["csrf_token"])

        login_user(u)
        flash("Login realizado.", "success")
        return redirect(url_for("snippets"))

    return render_template("login.html", csrf_token=session["csrf_token"])


@app.post("/logout")
@login_required
def logout():
    require_csrf()
    logout_user()
    flash("Você saiu.", "info")
    return redirect(url_for("login"))


@app.get("/snippets")
@login_required
def snippets():
    ensure_csrf()
    q = (request.args.get("q") or "").strip()
    query = Snippet.query.filter_by(owner_id=current_user.id).order_by(Snippet.updated_at.desc())
    if q:
        like = f"%{q}%"
        query = query.filter(db.or_(Snippet.title.ilike(like), Snippet.code.ilike(like)))
    items = query.all()
    return render_template("snippets.html", items=items, q=q, csrf_token=session["csrf_token"], setup_mode=app.config.get("SETUP_MODE"))


@app.route("/snippets/new", methods=["GET", "POST"])
@login_required
def snippet_new():
    ensure_csrf()
    if request.method == "POST":
        require_csrf()
        title = (request.form.get("title") or "").strip()
        language = (request.form.get("language") or "python").strip()
        description = (request.form.get("description") or "").strip()
        code = request.form.get("code") or ""

        if not title:
            flash("Dê um título para seu código.", "danger")
            return render_template("snippet_form.html", mode="new", item=None, csrf_token=session["csrf_token"])
        if not code.strip():
            flash("Cole seu código no editor.", "danger")
            return render_template("snippet_form.html", mode="new", item=None, csrf_token=session["csrf_token"])

        s = Snippet(title=title, language=language, description=description, code=code, owner_id=current_user.id)
        db.session.add(s)
        db.session.commit()

        flash("Código salvo!", "success")
        return redirect(url_for("snippet_view", snippet_id=s.id))

    return render_template("snippet_form.html", mode="new", item=None, csrf_token=session["csrf_token"])


@app.route("/snippets/<snippet_id>/edit", methods=["GET", "POST"])
@login_required
def snippet_edit(snippet_id):
    ensure_csrf()
    s = Snippet.query.filter_by(id=snippet_id, owner_id=current_user.id).first_or_404()
    if request.method == "POST":
        require_csrf()
        s.title = (request.form.get("title") or "").strip()
        s.language = (request.form.get("language") or "python").strip()
        s.description = (request.form.get("description") or "").strip()
        s.code = request.form.get("code") or ""
        s.touch()
        db.session.commit()
        flash("Atualizado!", "success")
        return redirect(url_for("snippet_view", snippet_id=s.id))
    return render_template("snippet_form.html", mode="edit", item=s, csrf_token=session["csrf_token"])


@app.get("/snippets/<snippet_id>")
@login_required
def snippet_view(snippet_id):
    ensure_csrf()
    s = Snippet.query.filter_by(id=snippet_id, owner_id=current_user.id).first_or_404()
    share = ShareLink.query.filter_by(snippet_id=s.id, active=True).first()
    short_path = url_for('share_view_short', token=share.token) if share else None
    share_url = f"{get_base_url()}{short_path}" if short_path else None
    return render_template("snippet_view.html", item=s, share_url=share_url, short_path=short_path, csrf_token=session["csrf_token"])


@app.post("/snippets/<snippet_id>/delete")
@login_required
def snippet_delete(snippet_id):
    require_csrf()
    s = Snippet.query.filter_by(id=snippet_id, owner_id=current_user.id).first_or_404()
    ShareLink.query.filter_by(snippet_id=s.id).delete()
    db.session.delete(s)
    db.session.commit()
    flash("Código apagado.", "info")
    return redirect(url_for("snippets"))


@app.post("/snippets/<snippet_id>/share")
@login_required
def snippet_share(snippet_id):
    require_csrf()
    s = Snippet.query.filter_by(id=snippet_id, owner_id=current_user.id).first_or_404()

    existing = ShareLink.query.filter_by(snippet_id=s.id, active=True).first()
    if existing:
        share_url = f"{get_base_url()}{url_for('share_view', token=existing.token)}"
        return jsonify({"ok": True, "share_url": share_url, "already": True})

    token = secrets.token_urlsafe(18)
    link = ShareLink(token=token, snippet_id=s.id, active=True)
    db.session.add(link)
    db.session.commit()

    short_path = url_for('share_view_short', token=token)
    share_url = f"{get_base_url()}{short_path}"
    wants_json = 'application/json' in (request.headers.get('Accept','')) or request.headers.get('X-Requested-With') == 'fetch'
    if wants_json:
        return jsonify({"ok": True, "share_url": share_url, "short_path": short_path, "already": False})
    flash("Link criado!", "success")
    return redirect(url_for('snippet_view', snippet_id=s.id))


@app.post("/snippets/<snippet_id>/revoke")
@login_required
def snippet_revoke(snippet_id):
    require_csrf()
    s = Snippet.query.filter_by(id=snippet_id, owner_id=current_user.id).first_or_404()
    link = ShareLink.query.filter_by(snippet_id=s.id, active=True).first()
    if link:
        link.active = False
        db.session.commit()
    wants_json = 'application/json' in (request.headers.get('Accept','')) or request.headers.get('X-Requested-With') == 'fetch'
    if wants_json:
        return jsonify({"ok": True})
    flash("Link revogado.", "info")
    return redirect(url_for('snippet_view', snippet_id=s.id))


@app.get("/c/<token>")
def share_view_short(token):
    link = ShareLink.query.filter_by(token=token, active=True).first()
    if not link:
        abort(404)
    s = link.snippet
    return render_template("share_view.html", item=s)



@app.get("/s/<token>")
def share_view(token):
    # Compatibilidade com links antigos
    return share_view_short(token)



@app.get("/health")
def health():
    return {"ok": True, "setup_mode": app.config.get("SETUP_MODE", False)}


if __name__ == "__main__":
    app.run(debug=True)
