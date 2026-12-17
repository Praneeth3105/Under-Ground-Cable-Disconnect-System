"""Train a Random Forest only from operator-labeled, real collected sessions."""
import json
import random
from pathlib import Path
from collections import defaultdict, Counter
from datetime import datetime, timezone
import os
import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, classification_report
from core import DB, MODEL, CLASSES, FEATURES, connect, initialize, features

MIN_SESSIONS = 4
MIN_ROWS = 15

def eligible_sessions(path=DB):
    initialize(path)
    with connect(path) as con:
        rows = con.execute("""SELECT sending,receiving,label,session_id FROM readings
            WHERE label IS NOT NULL AND session_id IS NOT NULL ORDER BY id""").fetchall()
    groups = defaultdict(list)
    for r in rows:
        if r["label"] in CLASSES:
            groups[r["session_id"]].append(r)
    valid = {k: v for k, v in groups.items()
             if len(v) >= MIN_ROWS and len({r["label"] for r in v}) == 1}
    by_class = {c: [] for c in CLASSES}
    for session, group in valid.items():
        by_class[group[0]["label"]].append(session)
    return valid, by_class

def train(db=DB, model_file=MODEL):
    groups, by_class = eligible_sessions(db)
    missing = [f"{c}: {len(by_class[c])}/{MIN_SESSIONS}" for c in CLASSES if len(by_class[c]) < MIN_SESSIONS]
    if missing:
        raise ValueError("Collect more independent sessions (at least 15 readings each). " + "; ".join(missing))
    # Hold out entire physical sessions, stratified by operator label.
    rng = random.Random(42)
    train_ids, test_ids = [], []
    for label in CLASSES:
        ids = sorted(by_class[label])
        rng.shuffle(ids)
        n_test = max(1, round(len(ids)*0.25))
        test_ids.extend(ids[:n_test])
        train_ids.extend(ids[n_test:])

    def dataset(ids):
        data = [r for session in ids for r in groups[session]]
        return [features(r["sending"],r["receiving"]) for r in data], [r["label"] for r in data]

    X_train, y_train = dataset(train_ids)
    X_test, y_test = dataset(test_ids)
    model = RandomForestClassifier(n_estimators=150, random_state=42,
                                   class_weight="balanced", min_samples_leaf=2, n_jobs=1)
    model.fit(X_train,y_train)
    pred = model.predict(X_test)
    report = {
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "algorithm": "Random Forest",
        "train_rows": len(y_train), "test_rows": len(y_test),
        "train_sessions": len(train_ids), "test_sessions": len(test_ids),
        "sessions_by_class": {c: len(by_class[c]) for c in CLASSES},
        "train_by_class": dict(Counter(y_train)), "test_by_class": dict(Counter(y_test)),
        "accuracy": float(accuracy_score(y_test,pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_test,pred)),
        "classes": list(CLASSES),
        "confusion_matrix": confusion_matrix(y_test,pred,labels=list(CLASSES)).tolist(),
        "classification_report": classification_report(y_test,pred,labels=list(CLASSES),output_dict=True,zero_division=0),
        "limitations": "Evaluation covers held-out sessions from this bench prototype only; not field accuracy."
    }
    bundle = {"model": model, "report": report, "features": FEATURES}
    model_file = Path(model_file)
    model_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = model_file.with_suffix(".tmp")
    joblib.dump(bundle,tmp)
    os.replace(tmp,model_file)
    report_file = model_file.with_name("metrics.json")
    tmp_report = report_file.with_suffix(".tmp")
    tmp_report.write_text(json.dumps(report,indent=2),encoding="utf-8")
    os.replace(tmp_report,report_file)
    return report

if __name__ == "__main__":
    try:
        print(json.dumps(train(),indent=2))
    except ValueError as e:
        raise SystemExit(str(e))
