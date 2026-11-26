"""
Module IA : prévision de la production solaire + détection de fraude.

1) Un modèle de régression apprend à prédire la production par kWc à partir de l'heure,
   de la couverture nuageuse et de la température.
     - modèle retenu : Random Forest (scikit-learn) ;
     - REPLI automatique si scikit-learn est absent ou bloqué (par exemple par Smart App Control
       sous Windows) : régression par créneau horaire écrite avec numpy seul.
2) Détection d'anomalie : si un compteur déclare une production nettement supérieure à ce que
   prédit le modèle (seuil = max(3 écarts-types des erreurs, 0,04 kW/kWc)), la mesure est suspecte.

Les données d'entraînement sont SYNTHÉTIQUES (générées par solar.py).
"""
import random

import numpy as np

try:  # scikit-learn est optionnel : le projet doit tourner même s'il est indisponible
    from sklearn.ensemble import RandomForestRegressor
    HAS_SKLEARN = True
except Exception:  # ImportError, DLL bloquée, etc.
    HAS_SKLEARN = False

from .solar import HOURS, Weather, pv_output_per_kwp

NAME_RF = "Random Forest (modèle retenu)"
NAME_HOURLY = "Régression par créneau horaire"
NAME_HOURLY_FALLBACK = "Régression par créneau horaire (modèle retenu, repli sans scikit-learn)"
NAME_LINEAR = "Régression linéaire"
NAME_MEAN = "Moyenne par heure (sans météo)"


def generate_dataset(n_days: int = 300, seed: int = 123) -> np.ndarray:
    """Jeu de données SYNTHÉTIQUE : colonnes = jour, heure, nuages, température, production/kWc."""
    weather = Weather(seed)
    noise_rng = random.Random(seed + 1)
    rows = []
    for day in range(n_days):
        weather.new_day()
        for hour in HOURS:
            cloud, temp = weather.sample(hour)
            y = pv_output_per_kwp(hour, cloud, temp, noise=noise_rng.uniform(0.97, 1.03))
            rows.append((day, hour, cloud, temp, y))
    return np.array(rows)


def _metrics(y: np.ndarray, pred: np.ndarray) -> dict:
    """MAE (erreur moyenne), RMSE (pénalise les grosses erreurs), R² (1 = parfait)."""
    err = y - pred
    return {
        "MAE": float(np.mean(np.abs(err))),
        "RMSE": float(np.sqrt(np.mean(err ** 2))),
        "R2": float(1 - np.sum(err ** 2) / np.sum((y - y.mean()) ** 2)),
    }


class HourlyRegression:
    """Une petite régression linéaire (nuages, température) pour CHAQUE créneau horaire. numpy seul."""

    def fit(self, X: np.ndarray, y: np.ndarray):
        self.coef = {}
        for h in HOURS:
            m = X[:, 0] == h
            A = np.column_stack([np.ones(m.sum()), X[m, 1], X[m, 2]])
            self.coef[h], *_ = np.linalg.lstsq(A, y[m], rcond=None)
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        out = np.zeros(len(X))
        for i, (h, c, t) in enumerate(X):
            b = self.coef[min(self.coef, key=lambda k: abs(k - h))]
            out[i] = b[0] + b[1] * c + b[2] * t
        return np.maximum(out, 0.0)


class SolarForecaster:
    def __init__(self, seed: int = 123, n_days: int = 300, train_days: int = 240, use_sklearn: bool = True):
        data = generate_dataset(n_days, seed)
        train = data[:, 0] < train_days  # séparation PAR JOURS : le test porte sur des jours jamais vus
        X, y = data[:, 1:4], data[:, 4]
        X_tr, y_tr, X_te, y_te = X[train], y[train], X[~train], y[~train]

        # --- Modèle retenu ---
        if use_sklearn and HAS_SKLEARN:
            self.model = RandomForestRegressor(
                n_estimators=150, min_samples_leaf=3, random_state=0, n_jobs=1
            ).fit(X_tr, y_tr)
            self.main_name = NAME_RF
            self.feature_importance = {
                name: float(v)
                for name, v in zip(["heure", "nuages", "température"], self.model.feature_importances_)
            }
        else:
            self.model = HourlyRegression().fit(X_tr, y_tr)
            self.main_name = NAME_HOURLY_FALLBACK
            self.feature_importance = {}
        pred_main = self.model.predict(X_te)

        # --- Modèles de comparaison (baselines) ---
        A_tr = np.column_stack([np.ones(len(X_tr)), X_tr])
        beta, *_ = np.linalg.lstsq(A_tr, y_tr, rcond=None)
        pred_lin = np.column_stack([np.ones(len(X_te)), X_te]) @ beta
        hour_mean = {h: y_tr[X_tr[:, 0] == h].mean() for h in HOURS}  # ignore la météo
        pred_hour = np.array([hour_mean[h] for h in X_te[:, 0]])

        self.metrics = {self.main_name: _metrics(y_te, pred_main)}
        if self.main_name == NAME_RF:
            pred_hourly = HourlyRegression().fit(X_tr, y_tr).predict(X_te)
            self.metrics[NAME_HOURLY] = _metrics(y_te, pred_hourly)
        self.metrics[NAME_LINEAR] = _metrics(y_te, pred_lin)
        self.metrics[NAME_MEAN] = _metrics(y_te, pred_hour)
        self.n_train, self.n_test = len(y_tr), len(y_te)

        # --- Seuil de détection d'anomalie ---
        residuals = y_te - pred_main  # > 0 : la mesure dépasse la prévision
        self.sigma = float(residuals.std())
        self.threshold = max(3 * self.sigma, 0.04)  # kW par kWc
        self.false_positive_rate = float((residuals > self.threshold).mean())
        self.test_data = (X_te, y_te, pred_main)

    def predict(self, hour: float, cloud: float, temp: float) -> float:
        """Production prévue (kW par kWc)."""
        value = self.model.predict(np.array([[hour, cloud, temp]]))[0]
        return float(max(0.0, value))
