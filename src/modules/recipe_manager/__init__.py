# At the very start of your app/main.py or __init__.py
from dotenv import load_dotenv
import os

load_dotenv()  # This MUST run BEFORE importing any code that uses env vars
os.environ["RECIPE_API_KEY"] = os.environ.get("RECIPE_API_KEY")