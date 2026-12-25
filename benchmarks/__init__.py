import os

# The benchmarks measure the fixed query pipeline, not the free-form assistant.
os.environ["AI_ANSWERS"] = "off"
