# PythonAnywhere WSGI file: replace USERNAME (and the folder name if different).
import sys
sys.path.insert(0, '/home/USERNAME/restaurant-calculator-app')
from app import app as application
