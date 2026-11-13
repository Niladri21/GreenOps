"""
Tests for Dataset Adapters in GreenOps ML Module.
Verifies dataset loading, nested discovery, timestamp parsing, missing values,
duplicate handling, unit normalization, and data cleaning.
"""

import os
import pytest
import pandas as pd
import numpy as np

from ml.data.adapters.aiclusterkpi_adapter import AIClusterKPIAdapter
from ml.data.adapters.codef_adapter import CODEFAdapter


@pytest.fixture
def aiclusterkpi_adapter():
    return AIClusterKPIAdapter()


@pytest.fixture
def codef_adapter():
    return CODEFAdapter()


class TestAIClusterKPIAdapter:
    """Test suite for AIClusterKPI adapter."""

    def test_file_discovery(self, aiclusterkpi_adapter):
        files = aiclusterkpi_adapter.discover_files()
        assert len(files) == 4
        basenames = [os.path.basename(f) for f in files]
        for expected in ["groundtruth.csv", "test.csv", "train1.csv", "train2.csv"]:
            assert expected in basenames

    def test_inspection_structure(self, aiclusterkpi_adapter):
        report = aiclusterkpi_adapter.inspect()
        assert report["dataset_name"] == "AIClusterKPI"
        assert report["files_discovered"] == 4
        assert "test.csv" in report["files"]
        assert report["files"]["test.csv"]["sampling_interval_sec"] == 60.0
        assert report["files"]["test.csv"]["missing_values"] == 0
        assert report["files"]["test.csv"]["duplicate_timestamps"] == 0

    def test_negative_cpu_clamping(self, aiclusterkpi_adapter):
        df_dummy = pd.DataFrame({
            "timestamp": ["2026-04-01 10:00:00", "2026-04-01 10:01:00", "2026-04-01 10:02:00"],
            "cpu-N1": [10.5, -5.2, 20.0],
            "cpu-N2": [-674.64, 4.4, -0.01],
            "mem_gb-N1": [200.0, 200.0, 200.0],
            "mem_gb-N2": [190.0, 190.0, 190.0],
            "disk_io-N1": [0.1, 0.1, 0.1],
            "disk_io-N2": [0.1, 0.1, 0.1],
            "net_in-N1": [2.0, 2.0, 2.0],
            "net_in-N2": [1.5, 1.5, 1.5],
        })
        cleaned, stats = aiclusterkpi_adapter.clean_telemetry(df_dummy)
        assert (cleaned["cpu-N1"] >= 0.0).all()
        assert (cleaned["cpu-N2"] >= 0.0).all()
        assert stats["negative_cpu_clamped"] == 3
        assert cleaned["cpu-N1"].iloc[1] == 0.0
        assert cleaned["cpu-N2"].iloc[0] == 0.0

    def test_net_in_unit_normalization(self, aiclusterkpi_adapter):
        # Raw bytes burst (> 10000 B/s) vs MB/s
        df_dummy = pd.DataFrame({
            "timestamp": ["2026-04-01 10:00:00", "2026-04-01 10:01:00"],
            "cpu-N1": [5.0, 5.0],
            "mem_gb-N1": [200.0, 200.0],
            "disk_io-N1": [0.1, 0.1],
            "net_in-N1": [2.5, 2500000.0],  # 2.5 MB/s vs 2,500,000 B/s
        })
        cleaned, stats = aiclusterkpi_adapter.clean_telemetry(df_dummy)
        assert stats["net_in_scaled_from_bytes"] == 1
        # 2,500,000 B/s scaled by 1e6 becomes 2.5 MB/s
        assert abs(cleaned["net_in-N1"].iloc[1] - 2.5) < 1e-4

    def test_node_level_melting(self, aiclusterkpi_adapter):
        df_dummy = pd.DataFrame({
            "timestamp": ["2026-04-01 10:00:00"],
            "cpu-N1": [10.0], "cpu-N2": [20.0], "cpu-N3": [30.0],
            "cpu-N4": [40.0], "cpu-N6": [60.0], "cpu-N7": [70.0], "cpu-N8": [80.0],
            "mem_gb-N1": [100.0], "mem_gb-N2": [100.0], "mem_gb-N3": [100.0],
            "mem_gb-N4": [100.0], "mem_gb-N6": [100.0], "mem_gb-N7": [100.0], "mem_gb-N8": [100.0],
            "disk_io-N1": [0.1], "disk_io-N2": [0.1], "disk_io-N3": [0.1],
            "disk_io-N4": [0.1], "disk_io-N6": [0.1], "disk_io-N7": [0.1], "disk_io-N8": [0.1],
            "net_in-N1": [1.0], "net_in-N2": [1.0], "net_in-N3": [1.0],
            "net_in-N4": [1.0], "net_in-N6": [1.0], "net_in-N7": [1.0], "net_in-N8": [1.0],
            "cluster_pending_cluster": [5.0],
            "cluster_api_latency_cluster": [20.0],
            "cluster_restarts_cluster": [0.0]
        })
        melted = aiclusterkpi_adapter.melt_to_node_level(df_dummy)
        assert len(melted) == 7
        assert set(melted["node_id"]) == set(aiclusterkpi_adapter.NODES)
        assert "cpu_utilization_pct" in melted.columns
        assert "mem_available_gb" in melted.columns


class TestCODEFAdapter:
    """Test suite for CODEF adapter."""

    def test_nested_file_discovery(self, codef_adapter):
        all_disc = codef_adapter.discover_all()
        assert len(all_disc["csv"]) == 360
        assert len(all_disc["txt"]) == 2
        assert len(all_disc["md"]) == 1
        assert len(codef_adapter.discover_files()) == 360

    def test_cpu_percentage_parsing(self):
        assert CODEFAdapter.parse_cpu_percentage("22.9%") == 22.9
        assert CODEFAdapter.parse_cpu_percentage("0.0%") == 0.0
        assert CODEFAdapter.parse_cpu_percentage("100%") == 100.0
        assert CODEFAdapter.parse_cpu_percentage(" 1.68 % ") == 1.68
        assert CODEFAdapter.parse_cpu_percentage(None) is None

    def test_ram_unit_parsing(self):
        # GiB
        assert abs(CODEFAdapter.parse_ram_to_gib("1.04 GiB") - 1.04) < 1e-4
        # MiB
        assert abs(CODEFAdapter.parse_ram_to_gib("1024 MiB") - 1.0) < 1e-4
        assert abs(CODEFAdapter.parse_ram_to_gib("512 MiB") - 0.5) < 1e-4
        # Bytes
        assert abs(CODEFAdapter.parse_ram_to_gib(f"{1024**3} B") - 1.0) < 1e-4

    def test_sampling_interval_detection(self, codef_adapter):
        report = codef_adapter.inspect()
        assert 30.0 in report["experiments"]["Experiment_1"]["observed_sampling_intervals_sec"]
        assert 5.0 in report["experiments"]["Experiment_2"]["observed_sampling_intervals_sec"]
        assert 5.0 in report["experiments"]["Experiment_3"]["observed_sampling_intervals_sec"]

    def test_experiment_loading_and_cleaning(self, codef_adapter):
        exp1 = codef_adapter.load_experiment_1()
        assert len(exp1) > 0
        assert "cpu_utilization_pct" in exp1.columns
        assert "is_idle" in exp1.columns
        assert "sampling_interval_sec" in exp1.columns
        assert (exp1["sampling_interval_sec"] == 30.0).all() or (exp1["sampling_interval_sec"] > 0).all()

        exp2 = codef_adapter.load_experiment_2()
        assert len(exp2) > 0
        assert "workload_type" in exp2.columns
        assert (exp2["workload_type"] == "two_stage_mixed").all()
        assert (exp2["sampling_interval_sec"] == 5.0).all()

