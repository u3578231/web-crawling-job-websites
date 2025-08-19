import pandas as pd
import os

# Define input and output file paths
input_file = ['liepin_job_details.json']
output_file = ['liepin_finance_jobs.csv']
selected_columns = ['title', 'salary', 'location', 'url', 'job_description', 'company_name']
# Load JSON data into DataFrame
for i in range(len(input_file)):
    if not os.path.exists(input_file[i]):
        print(f"File {input_file[i]} does not exist. Please check the file path.")
        exit()
    else:
        
        df = pd.read_json(input_file[i])
        missing_mask = df[selected_columns].isna().any(axis=1)

        # Loop over these entries
        for idx, row in df[missing_mask].iterrows():
            print(f"Row {idx} is missing some columns:")
            # Show which columns are missing
            missing_cols = [col for col in selected_columns if pd.isna(row.get(col, None))]
            print("   Missing:", missing_cols)
            print("   Data:", row.to_dict())
    
        # Select required columns
        filtered_df = df[selected_columns]

        # Save to CSV
        filtered_df.to_csv(output_file[i], index=False, encoding='utf-8-sig')

        print(f"CSV file saved to: {output_file[i]}")
