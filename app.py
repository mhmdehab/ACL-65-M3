"""Run with: python -m streamlit run app.py."""
from pathlib import Path
from f1_assistant.ui.application import main

main(Path(__file__).resolve().parent)
