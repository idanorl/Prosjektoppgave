"""Betingede fordelinger og en enkel tidsdelt forklaringsmodell."""
import numpy as np
import pandas as pd

from .external import aware_dates
from .features import apply_scenarios, build_features


def conditional_summary(df, scenarios, target, split, min_hours, freq):
    rows = []
    holdout = df.index >= split
    hours_per_row = pd.Timedelta(freq).total_seconds() / 3600
    for variable in scenarios:
        paired = pd.DataFrame({"group": scenarios[variable], "value": df[target]}).loc[holdout].dropna()
        for label, values in paired.groupby("group").value:
            rows.append(dict(scenario_variable=variable, group=label, target=target,
                             n=len(values), hours=len(values) * hours_per_row,
                             sufficient=len(values) * hours_per_row >= min_hours,
                             mean=values.mean(), median=values.median(), p10=values.quantile(.1),
                             p90=values.quantile(.9), p99=values.quantile(.99)))
    return pd.DataFrame(rows)


def baseline_models(df, split):
    """Ridge med fast styrke. Ingen tuning på testperioden eller tilfeldig split.

    Dette er retrospektiv forklaring, ikke en operativ prisprognose: uttakene
    har ikke komplette publiseringsvintager og faktisk produksjon er ex post.
    """
    if "reserve_target" not in df:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), "Reserveprodukt er ikke importert."
    expected = ["load_forecast_MW", "wind_forecast_MW", "da_price_EUR_MWh", "reservoir_deviation_z"]
    unexpected = ["abs_load_error_MW", "abs_wind_error_MW", "net_import_selected_borders_MW"]
    calendar = ["hour_sin", "hour_cos", "year_sin", "year_cos"]
    # Velg bare egenskaper med god dekning i treningsperioden.
    usable = [c for c in expected + unexpected + calendar if c in df and df.loc[df.index < split, c].notna().mean() >= .9]
    exp = [c for c in expected + calendar if c in usable]
    full = [c for c in expected + unexpected + calendar if c in usable]
    sample = df[full + ["reserve_target"]].dropna()
    train, test = sample.loc[sample.index < split], sample.loc[sample.index >= split]
    if len(train) < max(100, 10 * (len(full) + 1)) or len(test) < 48 or not exp:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), "For få komplette trenings-/testobservasjoner for baseline."
    ytrain, ytest = train.reserve_target, test.reserve_target
    predictions = pd.DataFrame({"actual": ytest, "training_median": ytrain.median()}, index=test.index)
    coefficients = []
    for label, columns in [("expected_state", exp), ("expected_plus_realised", full)]:
        mean = train[columns].mean()
        scale = train[columns].std().replace(0, 1).fillna(1)
        x = ((train[columns] - mean) / scale).to_numpy(dtype=float)
        xtest = ((test[columns] - mean) / scale).to_numpy(dtype=float)
        intercept = float(ytrain.mean())
        beta = np.linalg.solve(x.T @ x + np.eye(len(columns)), x.T @ (ytrain.to_numpy() - intercept))
        predictions[label] = xtest @ beta + intercept
        for column, b in zip(columns, beta):
            coefficients.append(dict(model=label, feature=column, beta_per_training_std=b,
                                     training_mean=mean[column], training_std=scale[column], intercept=intercept))
    metrics = []
    for label in predictions.columns.drop("actual"):
        error = predictions[label] - ytest
        metrics.append(dict(model=label, n_train=len(train), n_test=len(test),
                            MAE=error.abs().mean(), RMSE=np.sqrt(error.pow(2).mean()),
                            bias=error.mean(), train_end=train.index.max(), test_start=test.index.min()))
    return pd.DataFrame(metrics), predictions, pd.DataFrame(coefficients), "Retrospektiv tidsdelt baseline; ingen kausal eller operativ prognosetolkning."


def model_scenario_summary(path, cfg, thresholds):
    df = pd.read_csv(path)
    if not {"timestamp", "scenario_id", "area"} <= set(df) or df.empty:
        raise ValueError("Modellfilen må ha timestamp, scenario_id og area.")
    if df[["timestamp", "scenario_id", "area"]].isna().any().any() or set(df.area) != {cfg["area"]}:
        raise ValueError("Modellscenarioene mangler identifikator eller har feil geografi.")
    df.timestamp = aware_dates(df.timestamp)
    if df.duplicated(["scenario_id", "timestamp"]).any():
        raise ValueError("Dupliserte tidsstempler innen modellscenario.")
    rows = []
    for scenario, values in df.groupby("scenario_id"):
        values = values.set_index("timestamp").sort_index().drop(columns=["scenario_id", "area"])
        values = values.apply(pd.to_numeric, errors="raise")
        if not np.isfinite(values.to_numpy(dtype=float)[~values.isna().to_numpy()]).all():
            raise ValueError("Uendelige modellverdier.")
        if len(values) > 1 and not (values.index.to_series().diff().dropna() == pd.Timedelta(hours=1)).all():
            raise ValueError("Modellimport krever sammenhengende timemidler per scenario.")
        features = build_features(values, cfg)
        states = apply_scenarios(features, thresholds)
        for variable in states:
            for group, count in states[variable].value_counts().items():
                row = dict(scenario_id=scenario, scenario_variable=variable, group=group,
                           n=int(count), share_of_all_hours=count / len(values), source="model")
                if "reserve_target" in features:
                    outcomes = features.loc[states[variable] == group, "reserve_target"].dropna()
                    row.update(target_n=len(outcomes), target_median=outcomes.median(), target_p90=outcomes.quantile(.9))
                rows.append(row)
    return pd.DataFrame(rows)
