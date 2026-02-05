"""
main.py — Entry point for Product Backlog Ingestion

Menu:
1) Email Requirements
2) Meeting Transcript
3) Exit

Routes to:
- ingest_email.py
- ingest_transcript.py

Python 3.10+ required (match/case)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


BASE_DIR = Path(__file__).parent.resolve()

EMAIL_SCRIPT = BASE_DIR / "ingest-email.py"
TRANSCRIPT_SCRIPT = BASE_DIR / "ingest-transcript.py"
PDF_SCRIPT = BASE_DIR / "ingest-pdf.py"


def run_script(script_path: Path, extra_args=None):
    if not script_path.exists():
        print(f"❌ Script not found: {script_path}")
        return

    cmd = [sys.executable, str(script_path)]
    if extra_args:
        cmd.extend(extra_args)

    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as e:
        print(f"❌ Script failed: {e}")



def main_menu():
    while True:
        print("\n==============================")
        print(" Product Backlog Ingestion")
        print("==============================")
        print("1) Email Requirements")
        print("2) Meeting Transcript")
        print("3) PDF Document")
        print("4) Exit")

        choice = input("Select option (1-4): ").strip()

        match choice:
            case "1":
                run_script(EMAIL_SCRIPT)

            case "2":
                run_script(TRANSCRIPT_SCRIPT)

            case "3":
                print("\nPaste PDF file path:")
                pdf_path = input().strip()
                if not pdf_path:
                    print("❌ No path provided.")
                    continue
                print("\n🚀 Running PDF Ingest...\n")
                run_script(PDF_SCRIPT, ["--pdf", pdf_path])
            
            case "4":
                print("👋 Exiting. Goodbye!")

            case _:
                print("❌ Invalid option. Please choose 1–3.")


if __name__ == "__main__":
    main_menu()
