import os
import glob
import re
import pandas as pd
import numpy as np

def check_aiclusterkpi_anomalies():
    print("="*60)
    print("CHECKING AICLUSTERKPI ANOMALIES & UNITS")
    print("="*60)
    base_dir = r"ml\data\raw\AIClusterKPI"
    
    for split in ["train1", "train2", "test"]:
        df = pd.read_csv(os.path.join(base_dir, f"{split}.csv"))
        print(f"\n--- {split}.csv ({len(df)} rows) ---")
        cpu_cols = [c for c in df.columns if c.startswith("cpu-")]
        mem_cols = [c for c in df.columns if c.startswith("mem_gb-")]
        disk_cols = [c for c in df.columns if c.startswith("disk_io-")]
        net_cols = [c for c in df.columns if c.startswith("net_in-")]
        cluster_cols = [c for c in df.columns if c.startswith("cluster_")]
        
        # Check negative or invalid values
        for cat, cols in [("CPU", cpu_cols), ("Mem_GB", mem_cols), ("Disk_IO", disk_cols), ("Net_In", net_cols), ("Cluster", cluster_cols)]:
            sub = df[cols]
            neg_count = (sub < 0).sum().sum()
            nan_count = sub.isna().sum().sum()
            min_val = sub.min().min()
            max_val = sub.max().max()
            print(f"  {cat:10s}: min={min_val:10.4f}, max={max_val:10.4f}, negatives={neg_count:5d}, NaNs={nan_count:5d}")
            if neg_count > 0:
                # Find which specific columns and values are negative
                for c in cols:
                    negs = df[df[c] < 0]
                    if len(negs) > 0:
                        print(f"    Negative in {c}: {len(negs)} rows, min={negs[c].min():.4f}")

def check_groundtruth_alignment():
    print("\n" + "="*60)
    print("CHECKING GROUNDTRUTH ALIGNMENT WITH TEST.CSV")
    print("="*60)
    base_dir = r"ml\data\raw\AIClusterKPI"
    gt = pd.read_csv(os.path.join(base_dir, "groundtruth.csv"))
    test = pd.read_csv(os.path.join(base_dir, "test.csv"))
    
    gt['start_time'] = pd.to_datetime(gt['start_time'])
    gt['end_time'] = pd.to_datetime(gt['end_time'])
    test['ts'] = pd.to_datetime(test['timestamp'])
    
    print(f"Total test rows: {len(test)}")
    print(f"Test rows with label == 1: {(test['label'] == 1).sum()}")
    print(f"Test rows with label == 0: {(test['label'] == 0).sum()}")
    print(f"Groundtruth events total: {len(gt)}")
    print(f"Groundtruth with is_anomaly == 1: {(gt['is_anomaly'] == 1).sum()}")
    print(f"Groundtruth with is_anomaly == 0: {(gt['is_anomaly'] == 0).sum()}")
    
    # Check if test['label'] matches groundtruth intervals
    # For each row in test, check if it falls inside any gt interval where is_anomaly == 1
    in_anomaly_interval = np.zeros(len(test), dtype=bool)
    in_any_interval = np.zeros(len(test), dtype=bool)
    matched_events = []
    
    for _, row in gt[gt['is_anomaly'] == 1].iterrows():
        mask = (test['ts'] >= row['start_time'].floor('min')) & (test['ts'] <= row['end_time'].ceil('min'))
        in_anomaly_interval |= mask
        
    for _, row in gt.iterrows():
        mask = (test['ts'] >= row['start_time'].floor('min')) & (test['ts'] <= row['end_time'].ceil('min'))
        in_any_interval |= mask
        
    print(f"\nTest rows falling in GT is_anomaly=1 intervals: {in_anomaly_interval.sum()}")
    print(f"Test rows with label=1: {(test['label'] == 1).sum()}")
    
    # Check agreement between test['label'] and in_anomaly_interval
    agreement = (test['label'] == in_anomaly_interval.astype(int)).mean()
    print(f"Agreement rate (test['label'] vs GT anomaly interval): {agreement*100:.2f}%")
    
    # Check event_id in test vs GT event
    print("\nTest events when label == 1:")
    print(test[test['label'] == 1]['event_id'].value_counts())
    print("\nTest events when label == 0:")
    print(test[test['label'] == 0]['event_id'].value_counts())

def check_codef_all_files():
    print("\n" + "="*60)
    print("DETAILED CODEF RECURSIVE INSPECTION")
    print("="*60)
    codef_dir = r"ml\data\raw\CODEF\HEU-101092696-CODECO-CODEF"
    all_csvs = glob.glob(os.path.join(codef_dir, "**", "*.csv"), recursive=True)
    
    columns_seen = {}
    intervals_seen = {}
    unit_formats = {'cpu': set(), 'ram': set()}
    
    for f in all_csvs:
        rel = os.path.relpath(f, codef_dir)
        exp = rel.split(os.sep)[0]
        metric = rel.split(os.sep)[1] if len(rel.split(os.sep)) > 1 else "root"
        
        df = pd.read_csv(f, nrows=50)
        cols_tuple = tuple(df.columns)
        key = f"{exp}/{metric}"
        columns_seen.setdefault(key, set()).add(cols_tuple)
        
        # Check time delta
        if 'Time' in df.columns:
            ts = pd.to_datetime(df['Time'])
            diffs = ts.diff().dropna()
            if len(diffs) > 0:
                mode_diff = diffs.mode().iloc[0].total_seconds()
                intervals_seen.setdefault(key, set()).add(mode_diff)
                
        # Check units in values
        for c in df.columns:
            if c != 'Time':
                for val in df[c].dropna().head(10):
                    val_str = str(val).strip()
                    # extract non-numeric trailing chars
                    m = re.search(r'([A-Za-z%]+)$', val_str)
                    if m:
                        if 'cpu' in metric.lower():
                            unit_formats['cpu'].add(m.group(1))
                        else:
                            unit_formats['ram'].add(m.group(1))
                            
    print("\nColumns by directory:")
    for k, v in sorted(columns_seen.items()):
        print(f"\n  {k}:")
        for cols in sorted(v):
            print(f"    - {list(cols)}")
            
    print("\nModal Sampling intervals (seconds) by directory:")
    for k, v in sorted(intervals_seen.items()):
        print(f"  {k}: {sorted(list(v))} seconds")
        
    print("\nDetected units in raw CSVs:")
    print("  CPU units:", sorted(list(unit_formats['cpu'])))
    print("  RAM units:", sorted(list(unit_formats['ram'])))

if __name__ == "__main__":
    check_aiclusterkpi_anomalies()
    check_groundtruth_alignment()
    check_codef_all_files()

