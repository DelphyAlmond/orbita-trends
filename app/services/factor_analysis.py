"""Factor analysis: PCA / principal axis factoring with optional varimax rotation."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.decomposition import FactorAnalysis, PCA
from sklearn.preprocessing import StandardScaler

from .errors import InsufficientData


def varimax(phi: np.ndarray, gamma: float = 1.0, q: int = 100, tol: float = 1e-6):
    """Orthogonal varimax rotation; returns (rotated_loadings, rotation_matrix)."""
    p, k = phi.shape
    if k < 2:
        return phi.copy(), np.eye(k)
    rotation = np.eye(k)
    d = 0.0
    for _ in range(q):
        lam = phi @ rotation
        u, s, vh = np.linalg.svd(
            phi.T @ (lam**3 - (gamma / p) * lam @ np.diag(np.diag(lam.T @ lam)))
        )
        rotation = u @ vh
        d_old = d
        d = float(np.sum(s))
        if d_old != 0 and d / d_old < 1.0 + tol:
            break
    return phi @ rotation, rotation


def run_factor_analysis(
    matrix: pd.DataFrame,
    *,
    n_factors: int = 3,
    method: str = "pca",
    rotation: str = "varimax",
) -> dict:
    """Factorize a topics x intervals interest matrix.

    Returns dict with:
      loadings   — DataFrame topics x factors,
      scores     — DataFrame intervals x factors,
      variance_share — {factor_code: share},
      explained_total, method, rotation, n_factors, n_topics, n_intervals.
    """
    if matrix.empty or matrix.shape[0] < 2 or matrix.shape[1] < 2:
        raise InsufficientData("Для факторного анализа нужна матрица минимум 2×2 (темы × интервалы)")

    topic_ids = [int(x) for x in matrix.index.tolist()]
    intervals = [str(x) for x in matrix.columns.tolist()]
    n_topics, n_intervals = matrix.shape

    # Standardize each topic's series; constant series get zero deviation.
    values = matrix.to_numpy(dtype=float).T  # observations (intervals) x variables (topics)
    scaler = StandardScaler()
    with np.errstate(invalid="ignore", divide="ignore"):
        x_scaled = scaler.fit_transform(values)
    x_scaled = np.nan_to_num(x_scaled, nan=0.0, posinf=0.0, neginf=0.0)

    k = max(1, min(int(n_factors), n_topics, max(1, n_intervals - 1)))
    if k < 1:
        raise InsufficientData("Не удалось определить число факторов")

    if method == "paf":
        model = FactorAnalysis(
            n_components=k,
            rotation=None,
            random_state=42,
            svd_method="randomized",
            max_iter=500,
        )
        scores = model.fit_transform(x_scaled)
        loadings = model.components_.T
        total = float(np.sum(loadings**2))
        variance_share = (
            np.sum(loadings**2, axis=0) / total if total > 0 else np.full(k, 1.0 / k)
        )
    else:
        method = "pca"
        model = PCA(n_components=k, random_state=42)
        scores = model.fit_transform(x_scaled)
        loadings = model.components_.T
        variance_share = np.asarray(model.explained_variance_ratio_, dtype=float)

    if rotation == "varimax" and k > 1:
        loadings, rotation_matrix = varimax(loadings)
        scores = scores @ rotation_matrix
        total = float(np.sum(loadings**2))
        variance_share = (
            np.sum(loadings**2, axis=0) / total if total > 0 else np.full(k, 1.0 / k)
        )
    else:
        rotation = "none"

    # Resolve sign ambiguity: a factor's dominant loading direction is positive.
    for j in range(k):
        if np.sum(loadings[:, j]) < 0:
            loadings[:, j] *= -1.0
            scores[:, j] *= -1.0

    factor_codes = [f"F{j + 1}" for j in range(k)]
    loadings_df = pd.DataFrame(loadings, index=topic_ids, columns=factor_codes)
    scores_df = pd.DataFrame(scores, index=intervals, columns=factor_codes)

    # Share of the total standardized variance explained by each factor.
    # Using score variance works for both PCA and PAF and for rotated factors;
    # it also keeps the sum below 1 (unlike normalizing over retained factors only).
    total_variance = float(np.var(x_scaled, axis=0, ddof=0).sum()) or 1.0
    shares = np.array([float(np.var(scores[:, j], ddof=0)) / total_variance for j in range(k)])
    shares = np.clip(shares, 0.0, 1.0)
    if float(shares.sum()) <= 0:
        shares = np.full(k, 1.0 / k)
    if method == "pca" and rotation == "none":
        shares = np.asarray(variance_share, dtype=float)
    return {
        "loadings": loadings_df,
        "scores": scores_df,
        "variance_share": {code: float(shares[j]) for j, code in enumerate(factor_codes)},
        "explained_total": float(np.sum(shares)),
        "method": method,
        "rotation": rotation,
        "n_factors": k,
        "requested_factors": int(n_factors),
        "n_topics": n_topics,
        "n_intervals": n_intervals,
    }
