# Database models for the application.

from backend.database import db

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    roblox_id = db.Column(db.BigInteger, unique=True, nullable=True)
    name = db.Column(db.String(100), nullable=False)
    is_sus = db.Column(db.Boolean, default=False, nullable = False)

class MonitoringSession(db.Model):
    id = db.Column(db.String(36), primary_key=True)
    place_id = db.Column(db.String(30), nullable=False)
    definitions = db.Column(db.JSON, nullable=False)
    updated_at = db.Column(db.Float, nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=True)


class MonitoredPlayer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.String(36), db.ForeignKey("monitoring_session.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    last_review_at = db.Column(db.Float, nullable=False, default=0)
    last_reviewed_sequence = db.Column(db.Integer, nullable=False, default=-1)
    user = db.relationship("User", backref=db.backref("monitoring", cascade="all, delete-orphan"))
    session = db.relationship("MonitoringSession")
    __table_args__ = (db.UniqueConstraint("session_id", "user_id"),)


class MonitoringSample(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    player_id = db.Column(db.Integer, db.ForeignKey("monitored_player.id"), nullable=False)
    sequence = db.Column(db.Integer, nullable=False)
    timestamp = db.Column(db.Float, nullable=False)
    character_generation = db.Column(db.Integer, nullable=False)
    values = db.Column(db.JSON, nullable=False)
    player = db.relationship("MonitoredPlayer", backref=db.backref("samples", cascade="all, delete-orphan"))
    __table_args__ = (db.UniqueConstraint("player_id", "sequence"),)


class MonitoringReview(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    player_id = db.Column(db.Integer, db.ForeignKey("monitored_player.id"), nullable=False)
    created_at = db.Column(db.Float, nullable=False)
    suspicious = db.Column(db.Boolean, nullable=False, default=False)
    confidence = db.Column(db.String(10), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    evidence = db.Column(db.JSON, nullable=False)
    status = db.Column(db.String(12), nullable=False, default="completed")
    player = db.relationship("MonitoredPlayer", backref=db.backref("reviews", cascade="all, delete-orphan"))


class MonitoringLimits(db.Model):
    session_id = db.Column(db.String(36), db.ForeignKey("monitoring_session.id"), primary_key=True)
    settings = db.Column(db.JSON, nullable=False)
