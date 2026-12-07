from pathlib import Path
import pandas as pd
from types import SimpleNamespace
from app.ml import _read_payment_data, _revenue_experiment, train_models, predict_payment_risk, taxpayer_segments, detect_record_anomalies


def test_synthetic_payment_history_is_multi_year_and_labeled():
    data = _read_payment_data()
    assert len(data) == 240 * 8
    assert data.synthetic_label.eq("SYNTHETIC").all()
    assert data.financial_year.nunique() == 8
    assert data.groupby("taxpayer_id").financial_year.nunique().eq(8).all()
    assert data.loc[data.history_years.eq(0), "average_payment_delay_days"].eq(0).all()


def test_training_evaluates_group_holdout_and_persists_models(tmp_path):
    metrics = train_models(model_dir=tmp_path)
    risk = metrics["payment_risk"]
    assert risk["taxpayer_overlap"] is False
    assert risk["training_taxpayers"] + risk["test_taxpayers"] == 240
    assert risk["test_rows"] > 0
    assert all(0 <= risk[key] <= 1 for key in ("precision_late", "recall_late", "f1_late"))
    assert len(risk["confusion_matrix"]) == 2
    for artifact in ("payment_risk.joblib", "taxpayer_segments.joblib", "tax_anomaly.joblib", "revenue_forecast.joblib", "evaluation_metrics.json"):
        assert (tmp_path / artifact).exists()


def test_models_predict_segments_and_revenue_has_real_backtest():
    risk = predict_payment_risk("SYN-TX-0001")
    assert risk["synthetic"] and 0 <= risk["late_probability"] <= 1
    result = taxpayer_segments()
    assert result["synthetic"] and len(result["points"]) == 240
    assert sum(cluster["taxpayer_count"] for cluster in result["clusters"]) == 240
    revenue = _revenue_experiment()
    assert len(revenue["evaluation"]["fold_predictions"]) == 4
    assert set(revenue["evaluation"]["models"]) == {"naive_last_year", "rolling_3_year_mean", "linear_trend"}
    assert all(item["mae_crore"] >= 0 for item in revenue["evaluation"]["models"].values())
    assert revenue["forecast"]["label"].startswith("model estimate")


def test_anomaly_screen_explains_missing_and_inconsistent_records_without_fraud_claim():
    record = SimpleNamespace(id=5, reference="CT-5", category="property", amount=900.0, details={"calculation": {"final_amount": 1200.0}})
    result = detect_record_anomalies([record])[0]
    assert result["is_anomaly_indicator"] is True
    assert any("Missing expected" in reason for reason in result["reasons"])
    assert any("differs" in reason for reason in result["reasons"])
    assert "do not establish fraud" in result["review_note"]
