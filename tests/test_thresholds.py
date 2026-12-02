import asyncio
import math
import unittest
from unittest.mock import patch, AsyncMock
from backend.player_monitoring.thresholds import threshold_events, validate_limits, rotation_distance
from backend.player_monitoring.script_generation import generate_monitoring_script
from backend.player_monitoring import monitoring_routes as routes
from backend.player_monitoring.models import User, MonitoringReview
import test_monitoring

LIMITS = {"max_speed": 30, "max_rotation_speed": 45, "duration": 4}

def sample(i, x, generation=1, yaw=0):
    return {"sequence": i, "timestamp": i*2, "character_generation": generation,
            "values": {"position": {"x": x, "y": 0, "z": 0}, "rotation": {"x": 0, "y": yaw, "z": 0}}}

class ThresholdMathTests(unittest.TestCase):
    def test_sustained_speed_and_short_burst(self):
        self.assertEqual(threshold_events([sample(1,0),sample(2,80)],LIMITS), [])
        events = threshold_events([sample(1,0),sample(2,80),sample(3,160)],LIMITS)
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]["peak_speed"],40)
        self.assertEqual(events[0]["duration"],4)
        self.assertEqual(threshold_events([sample(1,0),sample(2,60),sample(3,120)],LIMITS), [])

    def test_respawn_gap_and_normal_interval_break_streak(self):
        for tail in (sample(3,160,2), sample(4,160), sample(3,80)):
            self.assertEqual(threshold_events([sample(1,0),sample(2,80),tail],LIMITS), [])

    def test_rotation_wrap_and_sustained_turn(self):
        before = {"x":0,"y":math.radians(179),"z":0}
        after = {"x":0,"y":math.radians(-179),"z":0}
        self.assertAlmostEqual(rotation_distance(before,after),2)
        events = threshold_events([sample(1,0,yaw=0),sample(2,0,yaw=math.radians(120)),sample(3,0,yaw=math.radians(240))],LIMITS)
        self.assertEqual(events[0]["field"],"rotation")
        self.assertAlmostEqual(events[0]["peak_speed"],60)

    def test_generation_embeds_limits(self):
        report = asyncio.run(generate_monitoring_script([], {"values":[], "limits":LIMITS}))
        self.assertEqual(report["limits"],LIMITS)
        self.assertIn("max_speed = 30",report["source"])
        self.assertNotIn("__LIMITS__",report["source"])
        self.assertIn("definitions = definitions, limits = limits",report["source"])

    def test_ai_receives_limits_and_calculated_events(self):
        import json
        from backend.player_monitoring.activity_review import review_activity
        result = {"suspicious": False, "confidence": "low", "reason": "Review context", "evidence": []}
        with patch('backend.player_monitoring.activity_review._chat_text', new=AsyncMock(return_value=json.dumps(result))) as chat:
            asyncio.run(review_activity([sample(1,0),sample(2,80),sample(3,160)], [], LIMITS))
            context = json.loads(chat.call_args.kwargs['messages'][1]['content'])
            self.assertEqual(context['limits'], LIMITS)
            self.assertEqual(len(context['threshold_events']), 1)

    def test_invalid_limits(self):
        for value in (0,-1,float('nan'),float('inf'),True,"30"):
            with self.assertRaises(ValueError):
                validate_limits({**LIMITS,"max_speed":value})

class ThresholdStorageTests(unittest.TestCase):
    setUp = test_monitoring.MonitoringTests.setUp
    tearDown = test_monitoring.MonitoringTests.tearDown

    def test_flag_during_ingestion_and_retry_deduplication(self):
        self.payload.update(session_id="080bcf7c-3285-4559-8391-3a035bca99f0", limits=LIMITS)
        self.assertEqual(self.client.post('/monitoring/start',json=self.payload).status_code,200)
        def upload(readings):
            self.payload['players'][0]['samples'] = [{**s, **s['values']} for s in readings]
            return self.client.post('/monitoring/samples',json=self.payload)
        with patch.object(routes,'schedule_review'):
            upload([sample(1,0),sample(2,80)])
            self.assertFalse(User.query.first().is_sus)
            upload([sample(1,0),sample(2,80),sample(3,160)])
            self.assertTrue(User.query.first().is_sus)
            upload([sample(1,0),sample(2,80),sample(3,160)])
        self.assertEqual(MonitoringReview.query.count(),1)
        self.assertEqual(MonitoringReview.query.first().status,'threshold')
        self.assertEqual(self.client.get('/monitoring/players/123').json['sessions'][0]['limits'],LIMITS)

    def test_stationary_period_does_not_dilute_speed(self):
        self.payload.update(session_id="080bcf7c-3285-4559-8391-3a035bca99f0", limits=LIMITS)
        self.client.post('/monitoring/start',json=self.payload)
        readings = [sample(i, 0) for i in range(1, 11)] + [sample(11, 80), sample(12, 160)]
        self.payload['players'][0]['samples'] = [{**s, **s['values']} for s in readings]
        with patch.object(routes,'schedule_review'):
            self.client.post('/monitoring/samples',json=self.payload)
        self.assertTrue(User.query.first().is_sus)
        self.assertEqual(MonitoringReview.query.first().evidence[0]['peak_speed'], 40)
