"""Copy the recorded run, the proof and the menu into web/data so web/ can be served as-is (GitHub Pages)."""
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.makedirs(os.path.join(ROOT, "web", "data"), exist_ok=True)
for name in ("run.json", "proof.json"):
    shutil.copy(os.path.join(ROOT, "data", name), os.path.join(ROOT, "web", "data", name))
shutil.copy(os.path.join(ROOT, "examples", "food", "menu.json"), os.path.join(ROOT, "web", "data", "menu.json"))
print("web/data updated")
