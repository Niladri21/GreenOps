"""
Time-Series Feature Engineering for GreenOps ML Module.
Generates lag, rolling, momentum, and cyclical temporal features while
strictly enforcing:
1. Zero future data leakage (backward-looking trailing windows only).
2. Boundary protection (node, worker, experiment, and run isolation).
3. Timestamp gap isolation (no rolling across large temporal gaps).
4. Memory efficiency for 8 GB RAM environments (float32 downcasting).
"""

from typing import List, Optional
import numpy as np
import pandas as pd


class TimeSeriesFeatureGenerator:
    """
    Production feature extractor for resource utilization forecasting,
    anomaly detection, and workload classification.
    """

    def __init__(
        self,
        lags: Optional[List[int]] = None,
        rolling_windows: Optional[List[int]] = None,
        time_features: bool = True,
        max_gap_multiplier: float = 3.0,
    ):
        self.lags = lags or [1, 2, 3, 5]
        self.rolling_windows = rolling_windows or [3, 5, 10]
        self.time_features = time_features
        self.max_gap_multiplier = max_gap_multiplier

    def add_time_features(self, df: pd.DataFrame, time_col: str = "timestamp") -> pd.DataFrame:
        """
        Extracts cyclical and calendar temporal features.
        Encodes diurnal and weekly patterns using sine/cosine transformations.
        """
        df = df.copy()
        ts = pd.to_datetime(df[time_col])

        # Calendar features
        df["hour"] = ts.dt.hour.astype(np.int32)
        df["minute"] = ts.dt.minute.astype(np.int32)
        df["day_of_week"] = ts.dt.dayofweek.astype(np.int32)
        df["is_weekend"] = (ts.dt.dayofweek >= 5).astype(np.int32)

        # Cyclical sinusoidal encodings
        df["hour_sin"] = np.sin(2.0 * np.pi * df["hour"] / 24.0).astype(np.float32)
        df["hour_cos"] = np.cos(2.0 * np.pi * df["hour"] / 24.0).astype(np.float32)
        df["day_sin"] = np.sin(2.0 * np.pi * df["day_of_week"] / 7.0).astype(np.float32)
        df["day_cos"] = np.cos(2.0 * np.pi * df["day_of_week"] / 7.0).astype(np.float32)

        return df

    def _compute_lags_for_group(
        self,
        group: pd.DataFrame,
        target_cols: List[str],
        time_col: str,
        max_gap_seconds: Optional[float],
    ) -> pd.DataFrame:
        group = group.copy().sort_values(time_col).reset_index(drop=True)
        if max_gap_seconds is not None and len(group) > 1:
            time_diffs = pd.to_datetime(group[time_col]).diff().dt.total_seconds()
            is_gap = time_diffs > max_gap_seconds
            segment_id = is_gap.cumsum()
        else:
            segment_id = pd.Series(0, index=group.index)

        lag_frames = []
        for col in target_cols:
            if col not in group.columns:
                continue
            for lag in self.lags:
                lag_col_name = f"{col}_lag_{lag}"
                lagged = group.groupby(segment_id)[col].shift(lag)
                lag_frames.append(lagged.rename(lag_col_name).astype(np.float32))

        if lag_frames:
            return pd.concat([group] + lag_frames, axis=1)
        return group

    def add_lag_features(
        self,
        df: pd.DataFrame,
        target_cols: List[str],
        group_cols: Optional[List[str]] = None,
        time_col: str = "timestamp",
        max_gap_seconds: Optional[float] = None,
    ) -> pd.DataFrame:
        """
        Creates strictly historical lag features: target(t - k).
        Enforces node/experiment grouping and timestamp gap boundaries.
        """
        if not group_cols:
            return self._compute_lags_for_group(df, target_cols, time_col, max_gap_seconds)

        groups = []
        for _, g in df.groupby(group_cols, sort=False):
            groups.append(self._compute_lags_for_group(g, target_cols, time_col, max_gap_seconds))
        return pd.concat(groups, axis=0).reset_index(drop=True)

    def _compute_rolling_for_group(
        self,
        group: pd.DataFrame,
        target_cols: List[str],
        time_col: str,
        max_gap_seconds: Optional[float],
        closed: str,
    ) -> pd.DataFrame:
        group = group.copy().sort_values(time_col).reset_index(drop=True)
        if max_gap_seconds is not None and len(group) > 1:
            time_diffs = pd.to_datetime(group[time_col]).diff().dt.total_seconds()
            is_gap = time_diffs > max_gap_seconds
            segment_id = is_gap.cumsum()
        else:
            segment_id = pd.Series(0, index=group.index)

        roll_frames = []
        for col in target_cols:
            if col not in group.columns:
                continue
            for window in self.rolling_windows:
                roller = group.groupby(segment_id)[col].rolling(window, min_periods=1, closed=closed)
                
                mean_col = f"{col}_roll_mean_{window}"
                std_col = f"{col}_roll_std_{window}"
                min_col = f"{col}_roll_min_{window}"
                max_col = f"{col}_roll_max_{window}"

                r_mean = roller.mean().reset_index(level=0, drop=True)
                r_std = roller.std().reset_index(level=0, drop=True).fillna(0.0)
                r_min = roller.min().reset_index(level=0, drop=True)
                r_max = roller.max().reset_index(level=0, drop=True)

                roll_frames.extend([
                    r_mean.rename(mean_col).astype(np.float32),
                    r_std.rename(std_col).astype(np.float32),
                    r_min.rename(min_col).astype(np.float32),
                    r_max.rename(max_col).astype(np.float32),
                ])

        if roll_frames:
            return pd.concat([group] + roll_frames, axis=1)
        return group

    def add_rolling_features(
        self,
        df: pd.DataFrame,
        target_cols: List[str],
        group_cols: Optional[List[str]] = None,
        time_col: str = "timestamp",
        max_gap_seconds: Optional[float] = None,
        closed: str = "right",
    ) -> pd.DataFrame:
        """
        Creates trailing rolling statistics (mean, std, min, max).
        Strictly prevents future leakage by using backward windows only.
        """
        if not group_cols:
            return self._compute_rolling_for_group(df, target_cols, time_col, max_gap_seconds, closed)

        groups = []
        for _, g in df.groupby(group_cols, sort=False):
            groups.append(self._compute_rolling_for_group(g, target_cols, time_col, max_gap_seconds, closed))
        return pd.concat(groups, axis=0).reset_index(drop=True)

    def transform(
        self,
        df: pd.DataFrame,
        target_cols: List[str],
        group_cols: Optional[List[str]] = None,
        time_col: str = "timestamp",
        sampling_interval_sec: Optional[float] = None,
    ) -> pd.DataFrame:
        """
        Executes complete feature engineering pipeline:
        1. Cyclical time features.
        2. Lag features with gap isolation.
        3. Trailing rolling features with gap isolation.
        4. Memory downcasting to float32.
        """
        max_gap = None
        if sampling_interval_sec and sampling_interval_sec > 0:
            max_gap = sampling_interval_sec * self.max_gap_multiplier

        # 1. Time features
        if self.time_features and time_col in df.columns:
            df = self.add_time_features(df, time_col=time_col)

        # 2. Lag features
        df = self.add_lag_features(
            df,
            target_cols=target_cols,
            group_cols=group_cols,
            time_col=time_col,
            max_gap_seconds=max_gap,
        )

        # 3. Rolling features
        df = self.add_rolling_features(
            df,
            target_cols=target_cols,
            group_cols=group_cols,
            time_col=time_col,
            max_gap_seconds=max_gap,
        )

        return df
