"""Test native PhotoStore eligibility on isolated shell-owned files, never app data."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location('photostore_art_runner', Path(__file__).with_name('test-clipboard-art.py'))
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

if __name__ == '__main__':
    runner.main(harness='PhotoStoreArt', marker='PHOTO_STORE_ART_PASS 3', group='photo-store-art')
