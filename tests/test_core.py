import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import core
from train_model import train, MIN_ROWS, MIN_SESSIONS

def reading(i, label="NORMAL", boot="a"):
    values = {"NORMAL":(5.18,5.19),"CABLE BREAKDOWN":(5.18,0.0),"SUPPLY FAILURE":(0.0,0.0)}
    v1,v2 = values[label]
    return {"boot_id":boot,"sample_id":i,"uptime_ms":i*500,"sending":v1,"receiving":v2,
            "candidate":label,"status":label,"buzzer":label!="NORMAL"}

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name)/"test.sqlite3"
        core.initialize(self.db)

    def test_invalid(self):
        for bad in (float("nan"),-1,True,99,"5"):
            d=reading(1)
            d["sending"]=bad
            with self.assertRaises(ValueError): core.validate(d)

    def test_dedup_and_alert_transitions(self):
        self.assertTrue(core.store_reading(reading(1),path=self.db))
        self.assertFalse(core.store_reading(reading(1),path=self.db))
        core.store_reading(reading(2,"CABLE BREAKDOWN"),path=self.db)
        core.store_reading(reading(3,"CABLE BREAKDOWN"),path=self.db)
        core.store_reading(reading(4,"NORMAL"),path=self.db)
        with core.connect(self.db) as c:
            rows=c.execute("SELECT message FROM alerts ORDER BY id").fetchall()
            count=c.execute("SELECT count(*) n FROM readings").fetchone()["n"]
        self.assertEqual(count,4)
        self.assertEqual(len(rows),2)
        self.assertIn("Sensor 2",rows[0]["message"])
        self.assertIn("recovered",rows[1]["message"])

    def test_alert_retry_and_success(self):
        core.store_reading(reading(1,"CABLE BREAKDOWN"),path=self.db)
        with patch("core.telegram_send",side_effect=RuntimeError):
            self.assertFalse(core.deliver_one("mock","mock",self.db))
        with core.connect(self.db) as c:
            r=c.execute("SELECT * FROM alerts").fetchone()
            self.assertEqual(r["attempts"],1)
            self.assertIsNone(r["sent_at"])
            c.execute("UPDATE alerts SET next_attempt=0")
        with patch("core.telegram_send") as send:
            self.assertTrue(core.deliver_one("mock","mock",self.db))
            send.assert_called_once()
        with core.connect(self.db) as c:
            self.assertIsNotNone(c.execute("SELECT sent_at FROM alerts").fetchone()["sent_at"])

    def test_training_requires_data_and_heldout_sessions(self):
        model=Path(self.tmp.name)/"model.joblib"
        with self.assertRaises(ValueError): train(self.db,model)
        i=0
        for label in core.CLASSES:
            for session in range(MIN_SESSIONS):
                for _ in range(MIN_ROWS):
                    i+=1
                    core.store_reading(reading(i,label),label,f"{label}-{session}",self.db,False)
        report=train(self.db,model)
        self.assertTrue(model.is_file())
        self.assertEqual(report["train_sessions"],9)
        self.assertEqual(report["test_sessions"],3)
        self.assertEqual(report["test_rows"],45)
        self.assertEqual(sum(map(sum,report["confusion_matrix"])),45)
        # A smoke test on synthetic fixtures, not a claim of real prototype accuracy.
        import joblib
        bundle=joblib.load(model)
        self.assertEqual(bundle["model"].predict([core.features(5.18,0.0)])[0],"CABLE BREAKDOWN")

if __name__=="__main__": unittest.main()
