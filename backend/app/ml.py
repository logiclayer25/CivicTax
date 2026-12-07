"""Reproducible ML experiments for CivicTax's synthetic and public aggregates.

Risk and segmentation learn only from the labeled SYNTHETIC payment panel.
The revenue experiment uses a separate public BBMP aggregate series.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from functools import lru_cache
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import confusion_matrix, f1_score, mean_absolute_error, mean_squared_error, precision_score, recall_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler
from sklearn.cluster import KMeans
from sklearn.linear_model import LinearRegression

ROOT=Path(__file__).resolve().parents[1]
DATA_DIR=ROOT/"data"/"ml"
MODEL_DIR=Path(os.getenv("CIVICTAX_MODEL_DIR",str(ROOT/"models")))
PAYMENT_FEATURES=["average_payment_delay_days","previous_late_payment_frequency","previous_outstanding_dues_inr","payment_consistency","tax_category"]
BEHAVIOUR_FEATURES=PAYMENT_FEATURES[:-1]
ANOMALY_CATEGORIES=["property","income","professional","vehicle"]

def _read_payment_data(path:Path|str|None=None)->pd.DataFrame:
    file=Path(path) if path else DATA_DIR/"payment_behavior_history.csv"
    frame=pd.read_csv(file)
    if "synthetic_label" not in frame or not frame["synthetic_label"].eq("SYNTHETIC").all():
        raise ValueError("ML payment history must be explicitly labeled SYNTHETIC")
    required=set(PAYMENT_FEATURES+ ["taxpayer_id","financial_year","late_payment","history_years","assessed_amount_inr"])
    missing=required-set(frame.columns)
    if missing:raise ValueError(f"Payment history is missing required columns: {sorted(missing)}")
    return frame

def _revenue_experiment(path:Path|str|None=None)->dict[str,Any]:
    file=Path(path) if path else DATA_DIR/"bbmp_revenue_history.csv"
    frame=pd.read_csv(file).sort_values("financial_year").reset_index(drop=True)
    years=frame["financial_year"].astype(str).tolist()
    values=frame["tax_and_cess_revenue_crore"].astype(float).to_numpy()
    if len(values)<4:raise ValueError("At least four annual BBMP revenue observations are required for backtesting")
    predictions={"naive_last_year":[],"rolling_3_year_mean":[],"linear_trend":[]}
    actual=[];folds=[]
    for target_index in range(3,len(values)):
        train=values[:target_index];observed=float(values[target_index]);actual.append(observed)
        year_index=np.arange(target_index,dtype=float).reshape(-1,1)
        linear=LinearRegression().fit(year_index,train).predict([[target_index]])[0]
        forecast_map={"naive_last_year":float(train[-1]),"rolling_3_year_mean":float(np.mean(train[-3:])),"linear_trend":float(linear)}
        for model,value in forecast_map.items():predictions[model].append(value)
        folds.append({"financial_year":years[target_index],"actual_crore":observed,**{f"{k}_crore":round(v,2) for k,v in forecast_map.items()}})
    metrics={}
    actual_array=np.asarray(actual)
    for model,preds in predictions.items():
        p=np.asarray(preds)
        metrics[model]={"mae_crore":round(float(mean_absolute_error(actual_array,p)),3),"rmse_crore":round(float(np.sqrt(mean_squared_error(actual_array,p))),3),"mape_percent":round(float(np.mean(np.abs((actual_array-p)/actual_array))*100),3)}
    selected=min(metrics,key=lambda name:(metrics[name]["mae_crore"],metrics[name]["rmse_crore"]))
    if selected=="naive_last_year":next_value=float(values[-1])
    elif selected=="rolling_3_year_mean":next_value=float(np.mean(values[-3:]))
    else:next_value=float(LinearRegression().fit(np.arange(len(values)).reshape(-1,1),values).predict([[len(values)]])[0])
    start=int(years[-1][:4])+1
    return {"source":"public BBMP tax-and-cess aggregates reported in the Karnataka State Finance Commission report","unit":"INR crore","history":[{"financial_year":y,"collection_crore":round(float(v),2),"series_type":str(r.series_type)} for y,v,r in zip(years,values,frame.itertuples())],"evaluation":{"method":"expanding-window one-year-ahead backtest","initial_training_years":3,"test_folds":len(actual),"models":metrics,"selected_by":"lowest MAE, then RMSE","selected_model":selected,"fold_predictions":folds,"limitation":"Seven annual observations support a small comparison experiment, not a statistically reliable or official forecast."},"forecast":{"financial_year":f"{start}-{(start+1)%100:02d}","collection_crore":round(next_value,2),"model":selected,"label":"model estimate; not an official target"}}

def train_models(history_path:Path|str|None=None,model_dir:Path|str|None=None)->dict[str,Any]:
    """Train, evaluate, and persist all three requested ML models."""
    destination=Path(model_dir) if model_dir else MODEL_DIR
    destination.mkdir(parents=True,exist_ok=True)
    frame=_read_payment_data(history_path)
    # Use rows with at least one prior fiscal year for learned behavior.
    trainable=frame.loc[frame.history_years>=1].copy().reset_index(drop=True)
    splitter=GroupShuffleSplit(n_splits=1,test_size=.25,random_state=42)
    train_idx,test_idx=next(splitter.split(trainable[PAYMENT_FEATURES],trainable.late_payment,groups=trainable.taxpayer_id))
    train=trainable.iloc[train_idx];test=trainable.iloc[test_idx]
    train_groups=set(train.taxpayer_id);test_groups=set(test.taxpayer_id)
    if train_groups & test_groups:raise AssertionError("Group leakage detected in payment risk split")
    preprocessor=ColumnTransformer([("tax_category",OneHotEncoder(handle_unknown="ignore"),["tax_category"])],remainder="passthrough")
    risk_model=Pipeline([("features",preprocessor),("classifier",RandomForestClassifier(n_estimators=300,max_depth=8,min_samples_leaf=3,class_weight="balanced_subsample",random_state=42,n_jobs=1))])
    risk_model.fit(train[PAYMENT_FEATURES],train.late_payment.astype(int))
    predicted=risk_model.predict(test[PAYMENT_FEATURES])
    metrics={"algorithm":"Random Forest classifier","target":"late_payment in the current synthetic assessment","features":PAYMENT_FEATURES,"data_source":"SYNTHETIC payment_behavior_history.csv","split":"GroupShuffleSplit by taxpayer_id (75%/25% taxpayers); features contain prior years only","training_rows":len(train),"test_rows":len(test),"training_taxpayers":len(train_groups),"test_taxpayers":len(test_groups),"taxpayer_overlap":False,"positive_rate_test":round(float(test.late_payment.mean()),4),"precision_late":round(float(precision_score(test.late_payment,predicted,zero_division=0)),4),"recall_late":round(float(recall_score(test.late_payment,predicted,zero_division=0)),4),"f1_late":round(float(f1_score(test.late_payment,predicted,zero_division=0)),4),"confusion_matrix_labels":["on_time","late"],"confusion_matrix":confusion_matrix(test.late_payment,predicted,labels=[0,1]).tolist()}
    transformed_names=risk_model.named_steps["features"].get_feature_names_out()
    metrics["feature_importance"]=[{"feature":str(name),"importance":round(float(value),5)} for name,value in sorted(zip(transformed_names,risk_model.named_steps["classifier"].feature_importances_),key=lambda pair:pair[1],reverse=True)]
    joblib.dump({"model":risk_model,"metrics":metrics,"feature_columns":PAYMENT_FEATURES},destination/"payment_risk.joblib")

    profiles=trainable.groupby("taxpayer_id").agg({"tax_category":"first",**{feature:"mean" for feature in BEHAVIOUR_FEATURES}}).reset_index()
    scaler=StandardScaler();scaled=scaler.fit_transform(profiles[BEHAVIOUR_FEATURES])
    cluster_model=KMeans(n_clusters=4,n_init=25,random_state=42).fit(scaled)
    profiles["cluster_id"]=cluster_model.labels_
    centers=scaler.inverse_transform(cluster_model.cluster_centers_)
    # Explain groups by their measured profiles and sort stable names from lower
    # to higher behavior risk; cluster integer IDs themselves have no meaning.
    risk_weights=np.asarray([.30,.40,.20,-.10])
    center_scores=cluster_model.cluster_centers_@risk_weights
    ordered=np.argsort(center_scores)
    names=["Consistent payer","Mostly timely","Variable payment pattern","Frequent late-payment pattern"]
    name_by_id={int(cluster_id):names[rank] for rank,cluster_id in enumerate(ordered)}
    segment_profiles=[]
    for cluster_id in ordered:
        subset=profiles[profiles.cluster_id==cluster_id]
        avg_delay,late_freq,dues,consistency=centers[cluster_id]
        segment_profiles.append({"cluster_id":int(cluster_id),"label":name_by_id[int(cluster_id)],"taxpayer_count":len(subset),"average_payment_delay_days":round(float(avg_delay),2),"previous_late_payment_frequency":round(float(late_freq),3),"average_outstanding_dues_inr":round(float(dues),2),"payment_consistency":round(float(consistency),3),"explanation":f"Cluster profile: {avg_delay:.1f} average prior delay days, {late_freq:.0%} prior late frequency, and {consistency:.0%} payment consistency. This is a synthetic behavior grouping, not an individual judgment."})
    points=[{"taxpayer_id":str(row.taxpayer_id),"average_payment_delay_days":round(float(row.average_payment_delay_days),2),"previous_late_payment_frequency":round(float(row.previous_late_payment_frequency),4),"previous_outstanding_dues_inr":round(float(row.previous_outstanding_dues_inr),2),"cluster_id":int(row.cluster_id),"segment":name_by_id[int(row.cluster_id)]} for row in profiles.itertuples()]
    segmentation={"algorithm":"K-Means (k=4) on StandardScaler-transformed historical behavior profiles","features":BEHAVIOUR_FEATURES,"data_source":"SYNTHETIC multi-year payment history aggregated by taxpayer","clusters":segment_profiles,"points":points,"limitation":"Cluster labels describe synthetic cohort patterns; they are not official taxpayer classifications."}
    joblib.dump({"scaler":scaler,"model":cluster_model,"features":BEHAVIOUR_FEATURES,"labels":name_by_id,"profiles":segment_profiles},destination/"taxpayer_segments.joblib")

    anomaly_columns=["assessed_amount_inr","tax_category"]
    amount_transform=Pipeline([("log1p",FunctionTransformer(np.log1p,feature_names_out="one-to-one")),("scale",StandardScaler())])
    anomaly_preprocessor=ColumnTransformer([("amount",amount_transform,["assessed_amount_inr"]),("category",OneHotEncoder(handle_unknown="ignore"),["tax_category"])])
    anomaly_model=Pipeline([("features",anomaly_preprocessor),("isolation_forest",IsolationForest(n_estimators=300,contamination=.025,random_state=42,n_jobs=1))])
    anomaly_model.fit(frame[anomaly_columns])
    joblib.dump({"model":anomaly_model,"reference":"SYNTHETIC assessed_amount_inr values","contamination":.025,"features":anomaly_columns},destination/"tax_anomaly.joblib")

    revenue=_revenue_experiment()
    revenue_last_year=int(revenue["history"][-1]["financial_year"][:4])
    year_indices=np.arange(len(revenue["history"]),dtype=float).reshape(-1,1)
    final_estimator=LinearRegression().fit(year_indices,[r["collection_crore"] for r in revenue["history"]])
    joblib.dump({"selected_model":revenue["evaluation"]["selected_model"],"linear_estimator":final_estimator,"last_observed_year":revenue_last_year,"forecast":revenue["forecast"]},destination/"revenue_forecast.joblib")
    (destination/"evaluation_metrics.json").write_text(json.dumps({"payment_risk":metrics,"segmentation":segmentation["clusters"],"revenue_forecast":revenue["evaluation"]},indent=2),encoding="utf-8")
    clear_cache()
    return {"payment_risk":metrics,"segmentation":segmentation,"revenue_forecast":revenue}

@lru_cache(maxsize=1)
def _load_bundle(name:str)->dict[str,Any]:
    path=MODEL_DIR/f"{name}.joblib"
    if not path.exists():train_models()
    return joblib.load(path)

def clear_cache()->None:
    _load_bundle.cache_clear()

def model_summary()->dict[str,Any]:
    risk=_load_bundle("payment_risk")
    segments=_load_bundle("taxpayer_segments")
    revenue=_revenue_experiment()
    return {"payment_risk":risk["metrics"],"segmentation":{"algorithm":"K-Means","clusters":segments["profiles"],"synthetic":True},"revenue_forecast":revenue}

def predict_payment_risk(taxpayer_id:str)->dict[str,Any]:
    frame=_read_payment_data()
    matches=frame[frame.taxpayer_id==taxpayer_id]
    if matches.empty:raise KeyError(taxpayer_id)
    row=matches.sort_values("financial_year").iloc[-1]
    bundle=_load_bundle("payment_risk")
    features=pd.DataFrame([{key:row[key] for key in PAYMENT_FEATURES}])
    model=bundle["model"]
    classes=list(model.named_steps["classifier"].classes_)
    probability=float(model.predict_proba(features)[0][classes.index(1)])
    return {"taxpayer_id":taxpayer_id,"financial_year":str(row.financial_year),"tax_category":str(row.tax_category),"late_probability":round(probability,4),"risk_band":"high" if probability>=.66 else "moderate" if probability>=.33 else "low","prediction":"likely_late" if probability>=.5 else "likely_on_time","input_features":{key:float(row[key]) if key!="tax_category" else str(row[key]) for key in PAYMENT_FEATURES},"synthetic":True,"method":"Random Forest trained on prior-year behavior; held-out taxpayer evaluation metrics available in analytics summary","evaluation":bundle["metrics"]}

def taxpayer_segments()->dict[str,Any]:
    frame=_read_payment_data()
    profiles=frame.loc[frame.history_years>=1].groupby("taxpayer_id").agg({"tax_category":"first",**{feature:"mean" for feature in BEHAVIOUR_FEATURES}}).reset_index()
    bundle=_load_bundle("taxpayer_segments")
    clusters=bundle["model"].predict(bundle["scaler"].transform(profiles[BEHAVIOUR_FEATURES]))
    profiles["cluster_id"]=clusters
    labels=bundle["labels"]
    points=[{"taxpayer_id":str(r.taxpayer_id),"average_payment_delay_days":round(float(r.average_payment_delay_days),2),"previous_late_payment_frequency":round(float(r.previous_late_payment_frequency),4),"previous_outstanding_dues_inr":round(float(r.previous_outstanding_dues_inr),2),"cluster_id":int(r.cluster_id),"segment":labels[int(r.cluster_id)]} for r in profiles.itertuples()]
    return {"algorithm":"K-Means (k=4)","features":BEHAVIOUR_FEATURES,"synthetic":True,"clusters":bundle["profiles"],"points":points,"limitation":"Cluster labels describe synthetic cohort patterns; they are not official taxpayer classifications."}

def detect_record_anomalies(records:list[Any])->list[dict[str,Any]]:
    bundle=_load_bundle("tax_anomaly");model=bundle["model"]
    rows=[]
    for record in records:
        details=record.details or {}
        rows.append({"assessed_amount_inr":float(record.amount or 0),"tax_category":record.category if record.category in ANOMALY_CATEGORIES else "property"})
    matrix=pd.DataFrame(rows,columns=["assessed_amount_inr","tax_category"])
    if rows:
        predictions=model.predict(matrix);scores=model.decision_function(matrix)
    else:predictions=[];scores=[]
    required={"property":["built_up_area"],"income":["salary"],"professional":["monthly_salary"],"vehicle":["vehicle_cost"]}
    results=[]
    for record,pred,score in zip(records,predictions,scores):
        details=record.details or {};reasons=[]
        missing=[field for field in required.get(record.category,[]) if details.get(field) in (None,"")]
        if missing:reasons.append("Missing expected input field(s): "+", ".join(missing))
        if float(record.amount or 0)<=0:reasons.append("Assessment amount is zero or negative")
        calculation=details.get("calculation") or {}
        calculated=calculation.get("final_amount")
        if calculated is not None and abs(float(calculated)-float(record.amount))>0.01:reasons.append("Stored amount differs from its saved calculation result")
        ml_flag=int(pred)==-1
        if ml_flag:reasons.append("Isolation Forest score is unusual against the SYNTHETIC reference distribution")
        results.append({"record_id":record.id,"reference":record.reference,"category":record.category,"amount":float(record.amount),"is_anomaly_indicator":bool(reasons),"isolation_forest_flag":ml_flag,"anomaly_score":round(float(score),5),"reasons":reasons or ["No anomaly indicator from the current checks"],"review_note":"Anomaly indicators are prioritization aids only; they do not establish fraud or wrongdoing."})
    return results

def revenue_forecast()->dict[str,Any]:
    return _revenue_experiment()

def segment_demo_ids()->list[str]:
    return _read_payment_data().taxpayer_id.drop_duplicates().tolist()
