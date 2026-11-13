import os
import glob
import pandas as pd
import numpy as np

def inspect_aiclusterkpi():
    print("="*60)
    print("INSPECTING AICLUSTERKPI DATASET")
    print("="*60)
    base_dir = r"ml\data\raw\AIClusterKPI"
    files = ["groundtruth.csv", "test.csv", "train1.csv", "train2.csv"]
    
    for fname in files:
        fpath = os.path.join(base_dir, fname)
        if not os.path.exists(fpath):
            print(f"File not found: {fpath}")
            continue
        print(f"\n--- File: {fname} ---")
        size_mb = os.path.getsize(fpath) / (1024 * 1024)
        print(f"Size: {size_mb:.2f} MB")
        
        # Read header and first 5 rows
        df_head = pd.read_csv(fpath, nrows=5)
        print("Columns:", list(df_head.columns))
        print("Dtypes (from head):")
        for col in df_head.columns:
            print(f"  {col}: sample val = {df_head[col].iloc[0]!r}")
        
        # Read with chunksize or full if small
        # To save memory on 8GB RAM, read specific stats
        total_rows = 0
        missing_counts = {}
        for chunk in pd.read_csv(fpath, chunksize=50000):
            total_rows += len(chunk)
            for col in chunk.columns:
                missing_counts[col] = missing_counts.get(col, 0) + chunk[col].isna().sum()
        
        print(f"Total Rows: {total_rows}")
        print("Missing Values:", missing_counts)
        
        # Read small sample to inspect timestamps and unique entities
        df_sample = pd.read_csv(fpath, nrows=1000)
        time_cols = [c for c in df_sample.columns if 'time' in c.lower() or 'date' in c.lower() or 'ts' in c.lower()]
        print("Candidate time columns:", time_cols)
        for tc in time_cols:
            print(f"Sample {tc} values: {df_sample[tc].head(3).tolist()}")
            # check diff
            try:
                sample_s = df_sample[tc].dropna()
                if pd.api.types.is_numeric_dtype(sample_s):
                    diffs = sample_s.diff().dropna().unique()
                    print(f"Numeric diffs on first 1000 rows for {tc}: {diffs[:10]}")
                else:
                    dt_s = pd.to_datetime(sample_s)
                    diffs = dt_s.diff().dropna().unique()
                    print(f"Datetime diffs on first 1000 rows for {tc}: {diffs[:10]}")
            except Exception as e:
                print(f"Could not compute diff for {tc}: {e}")

if __name__ == "__main__":
    inspect_aiclusterkpi()

