import asyncio
import math
import time
import uuid
from threading import Lock, Thread

from flask import Blueprint, current_app, request
from backend.database import db
from backend.player_monitoring.models import User, MonitoringSession, MonitoredPlayer, MonitoringSample, MonitoringReview
from backend.player_monitoring.activity_review import review_activity
from backend.player_monitoring.thresholds import validate_limits, threshold_events
from backend.player_monitoring.models import MonitoringLimits
from backend.script_scanning import scan_routes

monitoring_bp = Blueprint("monitoring", __name__)
ingest_lock = Lock()
REVIEW_INTERVAL = 30
MAX_SAMPLES = 300


def sample_values(sample):
    return {key: value for key, value in sample.values.items() if key != "unchanged_until"}


def expand_samples(samples):
    # Keep the start and end of a stationary period for correct speed calculations.
    readings = []
    for sample in samples:
        reading = {"sequence": sample.sequence, "timestamp": sample.timestamp,
                   "character_generation": sample.character_generation, "values": sample_values(sample)}
        readings.append(reading)
        end = sample.values.get("unchanged_until")
        if end:
            readings.append({**reading, **end})
    return readings


def validate_payload(data):
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object.")
    uuid.UUID(data["session_id"])
    if not isinstance(data.get("definitions"), list) or len(data["definitions"]) > 53:
        raise ValueError("Expected at most 53 monitored definitions.")
    if not isinstance(data.get("players"), list) or len(data["players"]) > 100:
        raise ValueError("Expected at most 100 players per upload.")
    def finite(value):
        return type(value) in (int, float) and math.isfinite(value)
    for player in data["players"]:
        if type(player.get("user_id")) is not int or not isinstance(player.get("name"), str) or not 1 <= len(player["name"]) <= 100:
            raise ValueError("Invalid player identity.")
        if not isinstance(player.get("samples"), list) or len(player["samples"]) > 60:
            raise ValueError("Expected at most 60 samples per player.")
        for sample in player["samples"]:
            if type(sample.get("sequence")) is not int or sample["sequence"] < 0 or not finite(sample.get("timestamp")):
                raise ValueError("Invalid sample sequence or timestamp.")
            if type(sample.get("character_generation")) is not int:
                raise ValueError("Missing character generation.")
            for field in ("position", "rotation"):
                if field in sample and (not isinstance(sample[field], dict) or not all(finite(sample[field].get(axis)) for axis in ("x", "y", "z"))):
                    raise ValueError("Invalid vector.")
            if "health" in sample and not finite(sample["health"]):
                raise ValueError("Invalid health.")
            # Roblox encodes empty tables as arrays.
            if sample.get("additional") == []:
                sample["additional"] = {}
            additional = sample.get("additional", {})
            if not isinstance(additional, dict) or len(additional) > 50 or not all(type(v) is bool or finite(v) for v in additional.values()):
                raise ValueError("Invalid additional values.")


@monitoring_bp.route("/monitoring/start", methods=["POST"])
def start_monitoring():
    data = request.get_json(silent=True)
    try:
        validate_payload({**data, "players": []})
        limits = validate_limits(data.get("limits"))
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"error": "Invalid monitoring session."}, 400
    with ingest_lock:
        # Retrying a successful startup must not erase samples already uploaded.
        if db.session.get(MonitoringSession, data["session_id"]) is not None:
            return {"status": "ready"}
        with scan_routes.scan_lock:
            job = scan_routes.active_scan
            if job is not None and job.get("mode") == "activity":
                job["cancelled"] = True
                if job["task"] is not None:
                    job["loop"].call_soon_threadsafe(job["task"].cancel)
        # Delete children first, keeping the schema intact.
        for model in (MonitoringReview, MonitoringSample, MonitoredPlayer, MonitoringLimits, MonitoringSession, User):
            db.session.query(model).delete(synchronize_session=False)
        db.session.add(MonitoringSession(id=data["session_id"], place_id=str(data.get("place_id", "0")),
            definitions=data["definitions"], updated_at=time.time()))
        db.session.flush()
        if limits is not None:
            db.session.add(MonitoringLimits(session_id=data["session_id"], settings=limits))
        db.session.commit()
    return {"status": "ready"}


@monitoring_bp.route("/monitoring/samples", methods=["POST"])
def ingest():
    if request.content_length and request.content_length > 4_000_000:
        return {"error": "Upload too large."}, 413
    data = request.get_json(silent=True)
    try:
        validate_payload(data)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return {"error": "Invalid monitoring payload."}, 400
    now = time.time()
    with ingest_lock:
        session = db.session.get(MonitoringSession, data["session_id"])
        if session is None:
            return {"error": "Monitoring session is no longer active. Restart the collector."}, 409
        session.updated_at = now
        limit_record = db.session.get(MonitoringLimits, session.id)
        limits = limit_record.settings if limit_record else None
        for entry in data["players"]:
            user = User.query.filter_by(roblox_id=entry["user_id"]).first()
            if user is None:
                user = User(roblox_id=entry["user_id"], name=entry["name"])
                db.session.add(user)
                db.session.flush()
            user.name = entry["name"]
            player = MonitoredPlayer.query.filter_by(session_id=session.id, user_id=user.id).first()
            if player is None:
                player = MonitoredPlayer(session_id=session.id, user_id=user.id)
                db.session.add(player)
                db.session.flush()
            latest = MonitoringSample.query.filter_by(player_id=player.id).order_by(MonitoringSample.sequence.desc()).first()
            highest = latest.values.get("unchanged_until", {}).get("sequence", latest.sequence) if latest else -1
            previous_highest = highest
            for sample in sorted(entry["samples"], key=lambda s: s["sequence"]):
                if sample["sequence"] <= highest:
                    continue
                values = {key: sample[key] for key in ("position", "rotation", "health", "additional", "unavailable") if key in sample}
                previous_time = latest.values.get("unchanged_until", {}).get("timestamp", latest.timestamp) if latest else None
                if (latest is not None and sample["character_generation"] == latest.character_generation
                        and sample["sequence"] == highest + 1 and 0 < sample["timestamp"] - previous_time <= 5
                        and values == sample_values(latest)):
                    latest.values = {**values, "unchanged_until": {"sequence": sample["sequence"], "timestamp": sample["timestamp"]}}
                else:
                    latest = MonitoringSample(player_id=player.id, sequence=sample["sequence"], timestamp=sample["timestamp"], character_generation=sample["character_generation"], values=values)
                    db.session.add(latest)
                highest = sample["sequence"]
            db.session.flush()
            if limits and highest > previous_highest:
                recent = MonitoringSample.query.filter_by(player_id=player.id).order_by(MonitoringSample.sequence.desc()).limit(MAX_SAMPLES).all()[::-1]
                readings = expand_samples(recent)
                events = [e for e in threshold_events(readings, limits) if e["after"] > previous_highest]
                if events:
                    user.is_sus = True
                    db.session.add(MonitoringReview(player_id=player.id, created_at=now, suspicious=True,
                        confidence="high", status="threshold", reason="Configured limit exceeded. " + " ".join(e["explanation"] for e in events), evidence=events))
            expired = MonitoringSample.query.filter_by(player_id=player.id).order_by(MonitoringSample.sequence.desc()).offset(MAX_SAMPLES).all()
            for sample in expired:
                db.session.delete(sample)
        db.session.commit()
        schedule_review(current_app._get_current_object(), now)
    return {"status": "stored"}, 202


def schedule_review(app, now):
    # Share the existing slot: at most one Ollama request across all features.
    with scan_routes.scan_lock:
        if scan_routes.active_scan is not None:
            return
        candidates = MonitoredPlayer.query.join(MonitoringSession).filter(MonitoringSession.enabled.is_(True), MonitoringSession.updated_at > now - 60, MonitoredPlayer.last_review_at <= now - REVIEW_INTERVAL).order_by(MonitoredPlayer.last_review_at).all()
        for player in candidates:
            samples = MonitoringSample.query.filter_by(player_id=player.id).order_by(MonitoringSample.sequence.desc()).limit(15).all()[::-1]
            if len(samples) < 2 or samples[-1].sequence <= player.last_reviewed_sequence:
                continue
            payload = expand_samples(samples)
            limit_record = db.session.get(MonitoringLimits, player.session_id)
            job = {"limits": limit_record.settings if limit_record else None, "id": "activity-" + str(player.id), "mode": "activity", "session_id": player.session_id,
                   "cancelled": False, "loop": None, "task": None}
            scan_routes.active_scan = job
            player.last_review_at = now
            db.session.commit()
            try:
                Thread(target=run_activity, args=(app, player.id, payload, player.session.definitions, job), daemon=True).start()
            except Exception:
                scan_routes.active_scan = None
                app.logger.exception("Could not start activity review")
            return


async def run_activity_request(samples, definitions, job):
    with scan_routes.scan_lock:
        if job["cancelled"]:
            raise asyncio.CancelledError
        job["loop"] = asyncio.get_running_loop()
        job["task"] = asyncio.create_task(review_activity(samples, definitions, job.get("limits")))
    try:
        return await asyncio.wait_for(job["task"], timeout=180)
    finally:
        with scan_routes.scan_lock:
            job["loop"] = None
            job["task"] = None


def run_activity(app, player_id, samples, definitions, job):
    try:
        try:
            result = asyncio.run(run_activity_request(samples, definitions, job))
            status = result.pop("status", "completed")
        except asyncio.CancelledError:
            return
        except Exception as error:
            app.logger.exception("Player activity review failed")
            result = {"suspicious": False, "confidence": "low", "reason": str(error) or "Activity review timed out.", "evidence": []}
            status = "failed"
        with app.app_context(), ingest_lock:
            player = db.session.get(MonitoredPlayer, player_id)
            if player is not None and not job["cancelled"] and player.session_id == job["session_id"]:
                db.session.add(MonitoringReview(player_id=player.id, created_at=time.time(), status=status, **result))
                if status == "completed":
                    player.last_reviewed_sequence = samples[-1]["sequence"]
                    if result["suspicious"]:
                        player.user.is_sus = True
                db.session.commit()
    finally:
        with scan_routes.scan_lock:
            if scan_routes.active_scan is job:
                scan_routes.active_scan = None


@monitoring_bp.route("/monitoring/players/<int(signed=True):roblox_id>")
def player_activity(roblox_id):
    user = User.query.filter_by(roblox_id=roblox_id).first()
    if user is None:
        return {"error": "Player not found."}, 404
    sessions = []
    for player in MonitoredPlayer.query.filter_by(user_id=user.id).all():
        samples = MonitoringSample.query.filter_by(player_id=player.id).order_by(MonitoringSample.sequence.desc()).limit(60).all()[::-1]
        reviews = MonitoringReview.query.filter_by(player_id=player.id).order_by(MonitoringReview.created_at.desc()).limit(20).all()
        limit_record = db.session.get(MonitoringLimits, player.session_id)
        sessions.append({"limits": limit_record.settings if limit_record else None, "session_id": player.session_id, "definitions": player.session.definitions,
            "samples": [{"sequence": s.sequence, "timestamp": s.timestamp, "character_generation": s.character_generation, "values": s.values} for s in samples],
            "reviews": [{"status": r.status, "timestamp": r.created_at, "suspicious": r.suspicious, "confidence": r.confidence, "reason": r.reason, "evidence": r.evidence} for r in reviews]})
    return {"user_id": user.roblox_id, "name": user.name, "suspicious": user.is_sus, "sessions": sessions}
