"""Rebuild the deterministic synthetic panel and train CivicTax ML experiments."""
from generate_ml_data import generate
from app.ml import train_models

if __name__ == "__main__":
    count = generate()
    result = train_models()
    metrics = result["payment_risk"]
    revenue = result["revenue_forecast"]["evaluation"]
    print(f"Generated {count} SYNTHETIC payment-history rows")
    print(f"Random Forest held-out precision={metrics['precision_late']}, recall={metrics['recall_late']}, F1={metrics['f1_late']}; confusion={metrics['confusion_matrix']}")
    print(f"Revenue backtest folds={len(revenue['fold_predictions'])}; selected={revenue['selected_model']}; metrics={revenue['models']}")
    print("Models saved under backend/models")
