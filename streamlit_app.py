"""Streamlit Community Cloud entry point."""
import os
import runpy
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'src'))
os.environ['PEEKABOO_HOSTED'] = '1'
runpy.run_path(str(root / 'src/peekaboo/dashboard.py'), run_name='__main__')
