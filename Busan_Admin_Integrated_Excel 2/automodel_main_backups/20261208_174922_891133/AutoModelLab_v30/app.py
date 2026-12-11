"""Compatibility entry point for the separated, automatically linked AutoModel app."""
from pathlib import Path
import runpy
runpy.run_path(str(Path(__file__).resolve().parents[1]/'automodel_app.py'),run_name='__main__')
