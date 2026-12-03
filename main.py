# main.py

import tkinter as tk
from tkinter import filedialog
import os
import sys

from modules import process_data, functions, constants_


"""
***********************************************************************
MAIN / DRIVER PROGRAM FOR CUSTOMER DATA AGGREGATION
***********************************************************************
"""


def get_input_path():
    """Opens folder selector and returns selected path."""
    root = tk.Tk()
    root.withdraw()
    folder_path = filedialog.askdirectory(title='Select Input Entity Folder')
    root.destroy()
    return folder_path


def prepare_output_folder():
    """Create output folder if not exists."""
    output_path = os.path.join(
        constants_.COLLATED_OUTPUT_PATH,
        constants_.OUTPUT_FOLDER_NAME
    )

    os.makedirs(output_path, exist_ok=True)

    return output_path


try:
    if __name__ == "__main__":

        # Step 1: Select Input Path
        inputPath = get_input_path()

        if not inputPath:
            sys.exit("No input folder selected")

        print(f"Input Path: {inputPath}")

        # Step 2: Extract folder name
        directoryName = os.path.basename(inputPath)

        # Step 3: Prepare Output Path
        outputPath = prepare_output_folder()
        print(f"Output Path: {outputPath}")

        # Step 4: Process Data
        if directoryName == "ALL_Entity":

            process_data.collate_data(
                input_path=inputPath,
                output_path=outputPath
            )

            print("\n✅ Data processing completed successfully")

        else:
            sys.exit("❌ ERROR: Folder name must be 'ALL_Entity'")


except Exception as e:
    print(f"\n❌ Unexpected Error: {e}")