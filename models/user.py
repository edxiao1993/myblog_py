from datetime import datetime
import hashlib
import secrets
from flask_login import UserMixin
from database import db
from werkzeug.security import generate_password_hash, check_password_hash


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    api_secret = db.Column(db.String(64), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def auth_version(self):
        """Short digest tied to password_hash so password resets invalidate existing sessions."""
        return hashlib.sha256((self.password_hash or '').encode()).hexdigest()[:16]

    def get_id(self):
        return f'{self.id}:{self.auth_version()}'

    @classmethod
    def load_by_session_id(cls, raw_id):
        if not raw_id or ':' not in str(raw_id):
            return None
        uid_str, _, version = str(raw_id).partition(':')
        if not uid_str.isdecimal():
            return None
        user = db.session.get(cls, int(uid_str))
        if user is None or not secrets.compare_digest(user.auth_version(), version):
            return None
        return user

    def set_password(self, password):
        """Hash and set the user's password"""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Check if the provided password matches the hash"""
        return check_password_hash(self.password_hash, password)

    def generate_api_secret(self):
        """Generate a random API secret for this user"""
        self.api_secret = secrets.token_hex(32)
        return self.api_secret

    def __repr__(self):
        return f'<User {self.username}>'
