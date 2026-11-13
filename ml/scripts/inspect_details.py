import os
import glob
import pandas as pd
import numpy as np

def inspect_aiclusterkpi_details():
    base_dir = r"ml\data\raw\AIClusterKPI"
    gt = pd.read_csv(os.path.join(base_dir, "groundtruth.csv"))
    test = pd.read_csv(os.path.join(base_dir, "test.csv"))
    train1 = pd.read_csv(os.path.join(base_dir, "train1.csv"))
    train2 = pd.read_csv(os.path.join(base_dir, "train2.csv"))
    
    print("=== AIClusterKPI Detailed Stats ===")
    print("train1 timestamp range:", train1['timestamp'].min(), "to", train1['timestamp'].max(), f"({len(train1)} rows)")
    print("train2 timestamp range:", train2['timestamp'].min(), "to", train2['timestamp'].max(), f"({len(train2)} rows)")
    print("test timestamp range:", test['timestamp'].min(), "to", test['timestamp'].max(), f"({len(test)} rows)")
    print("groundtruth start_time range:", gt['start_time'].min(), "to", gt['start_time'].max())
    print("groundtruth end_time range:", gt['end_time'].min(), "to", gt['end_time'].max())
    
    print("\nTest label distribution:")
    print(test['label'].value_counts(dropna=False))
    print("\nTest event_id distribution (top 10):")
    print(test['event_id'].value_counts(dropna=False).head(10))
    
    print("\nGroundtruth is_anomaly distribution:")
    print(gt['is_anomaly'].value_counts(dropna=False))
    print("\nGroundtruth events:")
    print(gt['event'].value_counts(dropna=False))
    print("\nGroundtruth nodes:")
    print(gt['node'].value_counts(dropna=False))
    
    # Check duplicates
    print("\nDuplicates:")
    print("train1 duplicate timestamps:", train1['timestamp'].duplicated().sum())
    print("train2 duplicate timestamps:", train2['timestamp'].duplicated().sum())
    print("test duplicate timestamps:", test['timestamp'].duplicated().sum())
    
    # Check metric statistics (min, max, mean) for units
    print("\nMetric ranges in test.csv:")
    for prefix in ['cpu', 'mem_gb', 'disk_io', 'net_in', 'cluster']:
        cols = [c for c in test.columns if c.startswith(prefix)]
        sub = test[cols]
        print(f"{prefix} min: {sub.min().min():.4f}, max: {sub.max().max():.4f}, mean: {sub.mean().mean():.4f}")

def inspect_codef_structure():
    print("\n" + "="*60)
    print("INSPECTING CODEF DATASET STRUCTURE")
    print("="*60)
    codef_dir = r"ml\data\raw\CODEF\HEU-101092696-CODECO-CODEF"
    all_files = glob.glob(os.path.join(codef_dir, "**", "*"), recursive=True)
    csv_files = [f for f in all_files if f.lower().endswith('.csv')]
    txt_files = [f for f in all_files if f.lower().endswith('.txt')]
    md_files = [f for f in all_files if f.lower().endswith('.md')]
    
    print(f"Total discovered files: {len(all_files)}")
    print(f"Total CSV files: {len(csv_files)}")
    print(f"Total TXT files: {len(txt_files)}")
    print(f"Total MD files: {len(md_files)}")
    
    # Group by experiment
    exp_counts = {}
    for f in csv_files:
        rel = os.path.relpath(f, codef_dir)
        parts = rel.split(os.sep)
        exp = parts[0]
        metric = parts[1] if len(parts) > 1 else 'root'
        key = f"{exp}/{metric}"
        exp_counts[key] = exp_counts.get(key, 0) + 1
    
    print("\nCSV file counts by folder:")
    for k, v in sorted(exp_counts.items()):
        print(f"  {k}: {v} files")
        
    # Inspect representative files from each experiment and metric
    print("\n--- Inspecting Representative CODEF Files ---")
    samples = {}
    for f in csv_files:
        rel = os.path.relpath(f, codef_dir)
        parts = rel.split(os.sep)
        exp = parts[0]
        metric = parts[1] if len(parts) > 1 else 'root'
        key = f"{exp}/{metric}"
        if key not in samples:
            samples[key] = f
            
    for key, fpath in samples.items():
        fname = os.path.basename(fpath)
        print(f"\nFolder: {key} | Sample file: {fname}")
        df = pd.read_csv(fpath)
        print(f"  Shape: {df.shape}")
        print(f"  Columns: {list(df.columns)}")
        print(f"  Head(2):")
        for i, row in df.head(2).iterrows():
            print(f"    Row {i}: {dict(row)}")
        # Check timestamp intervals
        if 'Time' in df.columns:
            ts = pd.to_datetime(df['Time'])
            diffs = ts.diff().dropna().unique()
            print(f"  Unique time diffs: {[str(d) for d in diffs[:5]]}")

if __name__ == "__main__":
    inspect_aiclusterkpi_details()
    inspect_codef_structure()

